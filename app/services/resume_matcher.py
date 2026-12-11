"""
Resume vs job-description analysis.

  1. Skill matching       - skills.json + related-skill detection with embeddings
  2. Semantic similarity  - Sentence Transformers (falls back to TF-IDF if unavailable)
  3. Keyword similarity   - Scikit-learn TF-IDF
  4. Experience / education analysis
  5. ATS compatibility    - 100-point checklist
  6. Improvement suggestions
"""
import logging
import re
import threading
import time
from datetime import datetime

import numpy as np
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from app.services.skill_extractor import extract_skills, get_categories

logger = logging.getLogger(__name__)

# ===========================================================================
# 1. EMBEDDING MODEL (loaded once, only when first needed)
# ===========================================================================
_model = None
_model_lock = threading.Lock()
_retry_after = 0.0


def _get_model(name):
    """Load the Sentence Transformers model. Returns None if it is unavailable."""
    global _model, _retry_after
    if _model is not None:
        return _model
    if time.time() < _retry_after:
        return None
    with _model_lock:
        if _model is None and time.time() >= _retry_after:
            try:
                from sentence_transformers import SentenceTransformer
                _model = SentenceTransformer(name)
            except Exception as exc:  # no internet on first run, missing package ...
                logger.warning("Could not load embedding model: %s", exc)
                _retry_after = time.time() + 300  # try again in 5 minutes
    return _model


def _chunks(text, max_chunks, target_words):
    """Split text into passages. The model only reads ~200 words at a time,
    so we compare the documents passage by passage instead of as one blob."""
    lines = [re.sub(r"\s+", " ", l).strip(" •-*–·▪\t") for l in text.split("\n")]
    lines = [l for l in lines if len(l.split()) >= 3]
    chunks, current, count = [], [], 0
    for line in lines:
        current.append(line)
        count += len(line.split())
        if count >= target_words:
            chunks.append(" ".join(current))
            current, count = [], 0
    if current:
        chunks.append(" ".join(current))
    if len(chunks) > max_chunks:
        step = len(chunks) / max_chunks
        chunks = [chunks[int(i * step)] for i in range(max_chunks)]
    return chunks


def _semantic_score(resume_text, jd_text, model):
    """For each job requirement find the best matching resume passage; average them."""
    jd_chunks = _chunks(jd_text, max_chunks=40, target_words=25)
    cv_chunks = _chunks(resume_text, max_chunks=120, target_words=40)
    if not jd_chunks or not cv_chunks:
        return None
    emb = model.encode(jd_chunks + cv_chunks, normalize_embeddings=True,
                       batch_size=32, show_progress_bar=False)
    jd_emb, cv_emb = emb[:len(jd_chunks)], emb[len(jd_chunks):]
    best = (jd_emb @ cv_emb.T).max(axis=1)  # cosine similarity (vectors are normalized)
    raw = float(best.mean())
    # Calibration: MiniLM similarity of ~0.20 means unrelated, ~0.65 means a very strong match
    return round(max(0.0, min(1.0, (raw - 0.20) / 0.45)) * 100)


def _similar_skills(missing, resume_skills, categories, model):
    """Find resume skills related to missing ones (e.g. needs PostgreSQL, has MySQL)."""
    pool = list(resume_skills)
    if not missing or not pool:
        return []
    emb = model.encode(list(missing) + pool, normalize_embeddings=True, show_progress_bar=False)
    need_emb, have_emb = emb[:len(missing)], emb[len(missing):]
    sims = need_emb @ have_emb.T
    pairs = []
    for i, need in enumerate(missing):
        if categories.get(need) == "Programming Languages":
            continue  # languages are too different from each other to count as "similar"
        best_j, best_val = None, 0.0
        for j, have in enumerate(pool):
            if categories.get(have) == categories.get(need) and sims[i, j] > best_val:
                best_j, best_val = j, float(sims[i, j])
        if best_j is not None and best_val >= 0.60:
            pairs.append({"required": need, "have": pool[best_j], "similarity": round(best_val, 2)})
    return pairs


# ===========================================================================
# 2. TF-IDF KEYWORD ANALYSIS
# ===========================================================================
EXTRA_STOP = {
    "experience", "work", "working", "team", "ability", "strong", "skills", "skill", "years",
    "year", "knowledge", "required", "preferred", "looking", "role", "job", "responsibilities",
    "requirements", "candidate", "including", "etc", "will", "must", "good", "excellent",
    "understanding", "familiarity", "nice", "have", "plus", "company", "join", "using", "use",
}
_STOP = [w for w in (ENGLISH_STOP_WORDS | EXTRA_STOP) if len(w) >= 2]


def _keyword_analysis(resume_text, jd_text, skip_terms):
    try:
        vectorizer = TfidfVectorizer(
            stop_words=_STOP, ngram_range=(1, 2), sublinear_tf=True,
            token_pattern=r"(?u)\b[a-zA-Z][a-zA-Z0-9+#]+")
        matrix = vectorizer.fit_transform([jd_text, resume_text])
    except ValueError:  # empty vocabulary
        return 0, []

    similarity = float(cosine_similarity(matrix[0], matrix[1])[0][0])
    pct = round(min(1.0, similarity / 0.45) * 100)  # 0.45 cosine = an excellent keyword overlap

    terms = vectorizer.get_feature_names_out()
    jd_row, cv_row = matrix[0].toarray()[0], matrix[1].toarray()[0]
    missing = []
    for idx in np.argsort(-jd_row)[:80]:
        if jd_row[idx] <= 0:
            break
        term = terms[idx]
        if " " in term or term in skip_terms:
            continue
        if cv_row[idx] == 0:
            missing.append(term)
        if len(missing) >= 10:
            break
    return pct, missing


# ===========================================================================
# 3. EXPERIENCE ANALYSIS
# ===========================================================================
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
_MON = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
RANGE_RE = re.compile(
    rf"(?:(?P<m1>{_MON}|\d{{1,2}}[/.])[\s,]*)?(?P<y1>(?:19|20)\d{{2}})"
    rf"\s*(?:-|–|—|to|until|till)\s*"
    rf"(?:(?P<m2>{_MON}|\d{{1,2}}[/.])[\s,]*)?"
    rf"(?P<y2>(?:19|20)\d{{2}}|present|current|now|till\s+date|ongoing)",
    re.I)
CLAIMED_RE = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)(?:\s+of)?\s+(?:[a-z]+\s+){0,3}experience", re.I)
REQUIRED_RE = re.compile(
    r"(\d{1,2})\s*\+?\s*(?:-|–|to)?\s*(?:\d{1,2})?\s*\+?\s*(?:years?|yrs?)", re.I)


def _month_value(token, default):
    if not token:
        return default
    token = token.strip().rstrip("./")
    if token.isdigit():
        number = int(token)
        return number if 1 <= number <= 12 else default
    return MONTHS.get(token[:3].lower(), default)


def _experience_years(text, now):
    """Add up all date ranges (overlaps merged). Returns (years, number_of_ranges)."""
    now_idx = now.year * 12 + now.month
    spans = []
    for match in RANGE_RE.finditer(text):
        start = int(match["y1"]) * 12 + _month_value(match["m1"], 1)
        end_raw = match["y2"].lower()
        if end_raw[0].isdigit():
            end = int(end_raw) * 12 + _month_value(match["m2"], 12)
        else:
            end = now_idx
        end = min(end, now_idx)
        if start <= end and (end - start) <= 12 * 40:
            spans.append((start, end))

    spans.sort()
    merged = []
    for start, end in spans:
        if merged and start <= merged[-1][1] + 1:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    months = sum(end - start + 1 for start, end in merged)
    return round(months / 12, 1), len(spans)


def _required_years(jd_text):
    """Largest 'N years' figure that sits next to the word 'experience'."""
    found = []
    for match in REQUIRED_RE.finditer(jd_text):
        window = jd_text[max(0, match.start() - 60): match.end() + 60].lower()
        if "experience" in window:
            found.append(int(match.group(1)))
    return min(max(found), 25) if found else None


def _analyze_experience(parsed, jd_text, now):
    sections = parsed["sections"]
    text = sections.get("experience")
    approximate = False
    if not text:  # no heading found: use the whole resume but drop the education dates
        text = parsed["text"]
        if sections.get("education"):
            text = text.replace(sections["education"], "")
        approximate = True

    years, ranges = _experience_years(text, now)
    source = "dates"
    claims = [int(m.group(1)) for m in CLAIMED_RE.finditer(parsed["text"])]
    if years == 0 and claims:
        years, source = float(max(claims)), "stated"

    required = _required_years(jd_text)

    if years == 0:
        status = "unknown"
        message = ("No dated work experience was detected. List each role with start and end "
                   "dates, for example 'Jan 2022 - Present'.")
    elif required is None:
        status = "info"
        message = (f"About {years} year(s) of experience detected. "
                   "The job description does not state a required number of years.")
    elif years >= required:
        status = "meets"
        message = f"About {years} year(s) detected. The job asks for {required}+ years."
    elif years >= 0.7 * required:
        status = "close"
        message = (f"About {years} year(s) detected, slightly below the {required}+ years requested. "
                   "Highlight your most relevant projects and responsibilities.")
    else:
        status = "below"
        message = (f"About {years} year(s) detected, below the {required}+ years requested. "
                   "Emphasize relevant projects, internships and measurable results.")

    return {"years_found": years, "years_required": required, "roles_detected": ranges,
            "status": status, "message": message, "source": source, "approximate": approximate}


# ===========================================================================
# 4. EDUCATION ANALYSIS
# ===========================================================================
# (label, rank, case-insensitive patterns, case-sensitive abbreviations)
DEGREE_LEVELS = [
    ("PhD", 5, [r"\bph\.?\s?d\b", r"\bdoctorate\b", r"\bdoctor of philosophy\b"], []),
    ("Master's", 4,
     [r"\bmaster(?:'s|s)\b", r"\bmaster\s+(?:degree|of|in)\b", r"\bpost[\s-]?graduate\b"],
     [r"\bM\.?\s?Tech\b", r"\bM\.?\s?Sc\b", r"\bMBA\b", r"\bMCA\b", r"\bM\.?\s?S\.?(?=\s+in\b)"]),
    ("Bachelor's", 3, [r"\bbachelor(?:'s|s)?\b", r"\bundergraduate\b"],
     [r"\bB\.?\s?Tech\b", r"\bB\.\s?E\b", r"\bB\.?\s?Sc\b", r"\bBCA\b", r"\bBBA\b",
      r"\bB\.?\s?Com\b", r"\bB\.?E\.?(?=\s+in\b)"]),
    ("Diploma", 2, [r"\bdiploma\b", r"\bassociate(?:'s)? degree\b"], []),
    ("High School", 1, [r"\bhigh school\b", r"\bhigher secondary\b", r"\bsecondary school\b"],
     [r"\bHSC\b", r"\bSSLC\b"]),
]
FIELDS = ["computer science", "information technology", "software engineering",
          "computer engineering", "data science", "artificial intelligence", "cybersecurity",
          "information systems", "electronics", "electrical", "mechanical", "civil",
          "statistics", "mathematics", "business administration"]


def _degree_levels(text):
    """All degree levels mentioned in the text, as {label: rank}."""
    found = {}
    for label, rank, words, abbreviations in DEGREE_LEVELS:
        if any(re.search(p, text, re.I) for p in words) or \
           any(re.search(p, text) for p in abbreviations):
            found[label] = rank
    return found


def _analyze_education(parsed, jd_text):
    edu_text = parsed["sections"].get("education") or parsed["text"]
    have = _degree_levels(edu_text)
    need = _degree_levels(jd_text)
    fields_have = [f for f in FIELDS if f in edu_text.lower()][:3]
    fields_need = [f for f in FIELDS if f in jd_text.lower()][:3]

    highest = max(have, key=have.get) if have else None
    required = min(need, key=need.get) if need else None  # "Bachelor's or Master's" -> Bachelor's

    if highest is None:
        status = "unknown"
        message = ("No degree was detected. Add an Education section with your degree, field, "
                   "institution and graduation year.")
    elif required is None:
        status = "info"
        message = f"Highest qualification detected: {highest}. The job does not state a degree requirement."
    elif have[highest] >= need[required]:
        status = "meets"
        message = f"Your {highest} meets the {required} requirement."
    else:
        status = "below"
        message = (f"The job asks for a {required}; the highest qualification detected is {highest}. "
                   "Highlight relevant certifications, projects and experience.")

    if fields_need and fields_have and not set(fields_need) & set(fields_have):
        message += (f" The job prefers a degree in {', '.join(fields_need)}; "
                    f"your resume shows {', '.join(fields_have)}.")

    return {"highest_degree": highest, "fields": fields_have, "required_degree": required,
            "required_fields": fields_need, "status": status, "message": message}


# ===========================================================================
# 5. ATS COMPATIBILITY (100 points)
# ===========================================================================
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\d[\d\s().-]{8,}\d")
BULLET_RE = re.compile(r"^\s*[•\-*–·▪●◦►➢✓]\s+", re.M)
QUANT_RE = re.compile(
    r"\d+(?:\.\d+)?\s?%|[$₹€£]\s?\d|\b\d{1,3}(?:,\d{3})+\b"
    r"|\b\d+\+?\s+(?:users|customers|clients|requests|projects|members|engineers|employees|"
    r"transactions|records|applications|services|hours|days)\b", re.I)
ACTION_VERBS = {
    "developed", "built", "designed", "implemented", "led", "managed", "created", "improved",
    "optimized", "reduced", "increased", "launched", "deployed", "automated", "analyzed",
    "collaborated", "delivered", "architected", "integrated", "migrated", "maintained",
    "mentored", "established", "engineered", "resolved", "streamlined", "coordinated",
    "spearheaded", "tested", "researched", "drove", "achieved", "produced", "trained",
    "configured", "refactored", "authored", "wrote", "organized", "supported", "enhanced",
}


def _has_phone(text):
    for match in PHONE_RE.finditer(text):
        if 10 <= len(re.sub(r"\D", "", match.group())) <= 15:
            return True
    return False


def _ats_checks(parsed, keyword_basis):
    text, sections = parsed["text"], parsed["sections"]
    words = parsed["word_count"]
    lines = [l.strip() for l in text.split("\n") if l.strip()]
    checks = []

    def add(key, label, maximum, points, tip):
        points = max(0, min(maximum, int(round(points))))
        status = "pass" if points >= maximum * 0.8 else ("fail" if points == 0 else "partial")
        checks.append({"key": key, "label": label, "max": maximum, "points": points,
                       "status": status, "tip": "" if status == "pass" else tip})

    add("email", "Email address", 8, 8 if EMAIL_RE.search(text) else 0,
        "Add a professional email address at the top of your resume.")
    add("phone", "Phone number", 6, 6 if _has_phone(text) else 0,
        "Add a phone number so recruiters can reach you.")
    add("experience", "Experience section", 12, 12 if "experience" in sections else 0,
        "Add a clearly titled 'Work Experience' section. ATS software looks for standard headings.")
    add("education", "Education section", 10, 10 if "education" in sections else 0,
        "Add an 'Education' section with degree, institution and year.")
    add("skills", "Skills section", 10, 10 if "skills" in sections else 0,
        "Add a 'Skills' section listing your tools and technologies as plain text.")
    add("summary", "Summary or objective", 4, 4 if "summary" in sections else 0,
        "Add a 2-3 line professional summary at the top.")

    if 300 <= words <= 1000:
        length_points = 8
    elif 150 <= words <= 1400:
        length_points = 4
    else:
        length_points = 0
    add("length", f"Length ({words} words)", 8, length_points,
        f"Your resume has {words} words. Aim for 300-1000 words (one to two pages).")

    pages = parsed["pages"]
    page_points = 4 if pages is None or pages <= 2 else (2 if pages == 3 else 0)
    add("pages", "Page count" + (f" ({pages})" if pages else ""), 4, page_points,
        "Keep your resume to one or two pages.")
    add("tables", "No tables or columns (DOCX)", 4, 0 if parsed["has_tables"] else 4,
        "Tables and multi-column layouts can scramble the order of your text in an ATS. Use a single column.")

    bullets = len(BULLET_RE.findall(text))
    add("bullets", "Bullet points", 4, 4 if bullets >= 3 else (2 if bullets else 0),
        "Describe your experience in short bullet points.")

    quantified = len(QUANT_RE.findall(text))
    add("numbers", "Quantified achievements", 6, 6 if quantified >= 3 else (3 if quantified else 0),
        "Add numbers to your achievements, such as '40% faster' or '20,000 daily requests'.")

    verb_lines = 0
    for line in lines:
        first = re.sub(r"^[•\-*–·▪●◦►➢✓\s]+", "", line).split(" ")[0].lower().strip(",.:;")
        verb_lines += first in ACTION_VERBS
    add("verbs", "Action verbs", 6, 6 if verb_lines >= 5 else (3 if verb_lines >= 2 else 0),
        "Start bullet points with strong action verbs such as Built, Led, Reduced or Automated.")

    add("keywords", "Job keyword coverage", 18, 18 * keyword_basis / 100,
        "Your resume is missing many of the job's keywords. See the Skills and Keywords suggestions.")

    return max(0, min(100, sum(c["points"] for c in checks))), checks


# ===========================================================================
# 6. SUGGESTIONS
# ===========================================================================
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}


def _build_suggestions(match_score, missing_tech, missing_soft, similar, keywords,
                       experience, education, checks):
    items = []

    def add(priority, category, text):
        items.append({"priority": priority, "category": category, "text": text})

    if match_score < 50:
        add("high", "Tailoring",
            "This resume is a weak match for the job. Reorder your bullets so the most relevant "
            "experience comes first, and reuse the job description's wording where it is true.")
    if missing_tech:
        add("high" if len(missing_tech) >= 3 else "medium", "Skills",
            f"The job asks for skills that are not on your resume: {', '.join(missing_tech[:6])}. "
            "If you have used them, add them to your Skills section and to your project or job bullets. "
            "Do not list skills you do not have.")
    for pair in similar[:3]:
        add("medium", "Skills",
            f"The job asks for {pair['required']} and your resume shows {pair['have']}, which is related. "
            f"State {pair['required']} if you have used it, or mention that your {pair['have']} experience transfers.")
    if missing_soft:
        add("low", "Soft skills",
            f"Show evidence of {', '.join(missing_soft[:4])} with a concrete example "
            "(for example 'Led a team of 4 engineers') instead of only listing the word.")
    if keywords:
        add("medium", "Keywords",
            f"Work these job-description terms into your bullet points where they are true: {', '.join(keywords[:8])}.")
    if experience["status"] in ("below", "close"):
        add("high" if experience["status"] == "below" else "medium", "Experience", experience["message"])
    elif experience["status"] == "unknown":
        add("high", "Experience", experience["message"])
    if education["status"] == "below":
        add("medium", "Education", education["message"])
    for check in checks:
        if check["status"] != "pass" and check["tip"]:
            lost = check["max"] - check["points"]
            add("high" if lost >= 8 else "medium" if lost >= 4 else "low", "ATS format", check["tip"])

    items.sort(key=lambda i: PRIORITY_ORDER[i["priority"]])
    seen, unique = set(), []
    for item in items:
        if item["text"] not in seen:
            seen.add(item["text"])
            unique.append(item)
    return unique[:12]


# ===========================================================================
# 7. THE PUBLIC FUNCTION
# ===========================================================================
FIT = {"meets": 100, "exceeds": 100, "info": 80, "close": 70, "unknown": 60, "below": 40}


def analyze_resume(parsed, jd_text, model_name):
    resume_text = parsed["text"]
    now = datetime.now()
    categories = get_categories()

    # ---- skills ----
    cv_skills, jd_skills = extract_skills(resume_text), extract_skills(jd_text)
    cv_tech, cv_soft = set(cv_skills["technical"]), set(cv_skills["soft"])
    matched_tech = [s for s in jd_skills["technical"] if s in cv_tech]
    missing_tech = [s for s in jd_skills["technical"] if s not in cv_tech]
    matched_soft = [s for s in jd_skills["soft"] if s in cv_soft]
    missing_soft = [s for s in jd_skills["soft"] if s not in cv_soft]
    extra_tech = [s for s in cv_skills["technical"] if s not in jd_skills["technical"]][:15]
    extra_soft = [s for s in cv_skills["soft"] if s not in jd_skills["soft"]]

    # ---- AI similarity (optional) ----
    model = _get_model(model_name)
    similar, semantic_pct, engine = [], None, "tfidf"
    if model is not None:
        try:
            similar = _similar_skills(missing_tech, cv_skills["technical"], categories, model)
            semantic_pct = _semantic_score(resume_text, jd_text, model)
            if semantic_pct is not None:
                engine = "sentence-transformers"
        except Exception:
            logger.exception("Semantic analysis failed; using keyword analysis only")
            similar, semantic_pct = [], None

    # ---- skill score (technical = 1 point, soft = 0.5, related skill = half credit) ----
    similar_names = {p["required"] for p in similar}
    total = credit = 0.0
    for skill in jd_skills["technical"]:
        total += 1
        credit += 1 if skill in cv_tech else (0.5 if skill in similar_names else 0)
    for skill in jd_skills["soft"]:
        total += 0.5
        credit += 0.5 if skill in cv_soft else 0
    skill_pct = round(credit / total * 100) if total else None

    # ---- keywords ----
    skip = {s.lower() for s in jd_skills["technical"] + jd_skills["soft"]}
    keyword_pct, missing_keywords = _keyword_analysis(resume_text, jd_text, skip)

    # ---- compatibility score: weights are re-normalized if a part is unavailable ----
    parts = [(keyword_pct, 0.2)]
    if skill_pct is not None:
        parts.append((skill_pct, 0.5))
    if semantic_pct is not None:
        parts.append((semantic_pct, 0.3))
    match_score = round(sum(s * w for s, w in parts) / sum(w for _, w in parts))

    # ---- experience, education, ATS ----
    experience = _analyze_experience(parsed, jd_text, now)
    education = _analyze_education(parsed, jd_text)
    ats_score, checks = _ats_checks(parsed, skill_pct if skill_pct is not None else keyword_pct)

    exp_fit, edu_fit = FIT[experience["status"]], FIT[education["status"]]
    resume_score = round(0.5 * match_score + 0.3 * ats_score + 0.1 * exp_fit + 0.1 * edu_fit)
    label = ("Excellent" if resume_score >= 80 else "Good" if resume_score >= 65
             else "Fair" if resume_score >= 50 else "Needs work")

    components = {"Skill match": skill_pct, "Semantic match": semantic_pct,
                  "Keyword match": keyword_pct, "ATS score": ats_score,
                  "Experience fit": exp_fit, "Education fit": edu_fit}

    return {
        "resume_score": resume_score,
        "match_score": match_score,
        "ats_score": ats_score,
        "label": label,
        "engine": engine,
        "components": {k: v for k, v in components.items() if v is not None},
        "skills": {
            "matched": {"technical": matched_tech, "soft": matched_soft},
            "missing": {"technical": missing_tech, "soft": missing_soft},
            "extra": {"technical": extra_tech, "soft": extra_soft},
            "similar": similar,
            "jd_total": len(jd_skills["technical"]) + len(jd_skills["soft"]),
        },
        "keywords_missing": missing_keywords,
        "experience": experience,
        "education": education,
        "ats": {"score": ats_score, "checks": checks},
        "suggestions": _build_suggestions(match_score, missing_tech, missing_soft, similar,
                                          missing_keywords, experience, education, checks),
        "stats": {"word_count": parsed["word_count"], "pages": parsed["pages"],
                  "has_tables": parsed["has_tables"],
                  "sections_found": sorted(parsed["sections"].keys())},
    }