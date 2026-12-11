"""Finds technical and soft skills in text using app/data/skills.json."""
import json
import os
import re
from functools import lru_cache

SKILLS_PATH = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data", "skills.json")

# Single letters are too ambiguous to match anywhere in text. They only count when
# written as a standalone item, e.g. "Languages: C, Python" or "C/C++".
STRICT_SKILLS = {"C", "R"}

# A skill must not be glued to other letters/symbols. This stops "Java" matching
# inside "JavaScript", "SQL" inside "MySQL", and "js" inside "Node.js".
_LEFT = r"(?<![A-Za-z0-9_+#.])"
_RIGHT = r"(?![A-Za-z0-9_+#])"


def _body(term):
    """Regex for a term. Spaces match spaces or hyphens ('machine learning' = 'machine-learning')."""
    return r"[\s\-]+".join(re.escape(part) for part in term.split())


@lru_cache(maxsize=1)
def _load():
    """Read skills.json once and compile every pattern."""
    with open(SKILLS_PATH, encoding="utf-8") as handle:
        data = json.load(handle)

    technical = []  # (name, category, [compiled regexes])
    for category, skills in data["technical"].items():
        for name, aliases in skills.items():
            patterns = []
            terms = list(aliases) if name in STRICT_SKILLS else [name] + list(aliases)
            if terms:
                joined = "|".join(f"{_LEFT}{_body(t)}{_RIGHT}" for t in terms)
                patterns.append(re.compile(joined, re.I))
            if name in STRICT_SKILLS:
                patterns.append(re.compile(
                    rf"{_LEFT}{re.escape(name)}(?=\s*(?:[,;/)|•·]|$))", re.M))
            technical.append((name, category, patterns))

    soft = []
    for name, phrases in data["soft"].items():
        # Prefix match: "collaborat" also matches "collaborated"
        joined = "|".join(rf"(?<![A-Za-z0-9_]){_body(p)}[A-Za-z]*" for p in phrases)
        soft.append((name, re.compile(joined, re.I)))

    return technical, soft


def extract_skills(text):
    """Return {'technical': [...], 'soft': [...]} for the skills found in the text."""
    technical_list, soft_list = _load()
    technical = [name for name, _, patterns in technical_list
                 if any(p.search(text) for p in patterns)]
    soft = [name for name, regex in soft_list if regex.search(text)]
    return {"technical": technical, "soft": soft}


def get_categories():
    """Map each technical skill name to its category."""
    technical_list, _ = _load()
    return {name: category for name, category, _ in technical_list}