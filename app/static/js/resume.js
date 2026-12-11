const $ = (id) => document.getElementById(id);

const MAX_BYTES = 5 * 1024 * 1024;
const resumeInput = $("resumeFile");
const dropZone = $("dropZone");
const jdFileInput = $("jdFile");
const analyzeBtn = $("analyzeBtn");
let breakdownChart = null;

const SAMPLE_JD = `Job Title: Python Backend Developer

We are looking for a Python Backend Developer to design and build scalable REST APIs.

Requirements:
- 3+ years of professional experience with Python and Flask or Django
- Strong knowledge of SQL and PostgreSQL
- Experience with Docker and deploying applications on AWS
- Familiarity with CI/CD pipelines, Git and unit testing
- Experience working in Agile teams
- Bachelor's degree in Computer Science or a related field
- Excellent communication, teamwork and problem-solving skills

Nice to have: Kubernetes, Redis, Machine Learning basics.`;

// ---------------- Helpers ----------------
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

function scoreColor(score) {
  if (score >= 75) return "#198754";
  if (score >= 50) return "#f59e0b";
  return "#dc3545";
}

function setRing(ringId, valueId, value) {
  const ring = $(ringId);
  ring.style.setProperty("--pct", value);
  ring.style.setProperty("--ring-color", scoreColor(value));
  $(valueId).textContent = value;
}

function setLoading(on) {
  $("loader").classList.toggle("d-none", !on);
  analyzeBtn.disabled = on;
}

function showError(message) {
  const box = $("errorBox");
  box.textContent = message;
  box.classList.remove("d-none");
}

function hideError() {
  $("errorBox").classList.add("d-none");
}

function showFileName() {
  const file = resumeInput.files[0];
  $("fileName").innerHTML = file
    ? `<i class="bi bi-file-earmark-check text-success"></i> ${escapeHtml(file.name)}
       <span class="text-muted">(${Math.max(1, Math.round(file.size / 1024))} KB)</span>`
    : "PDF or DOCX, up to 5 MB";
}

// ---------------- Main action ----------------
async function analyze() {
  hideError();

  const resume = resumeInput.files[0];
  if (!resume) return showError("Please choose your resume (PDF or DOCX).");
  const ext = resume.name.split(".").pop().toLowerCase();
  if (!["pdf", "docx"].includes(ext)) return showError("The resume must be a PDF or DOCX file.");
  if (resume.size > MAX_BYTES) return showError("The resume is larger than 5 MB.");

  const form = new FormData();
  form.append("resume", resume);

  if ($("jdFileTab").classList.contains("active")) {
    const file = jdFileInput.files[0];
    if (!file) return showError("Please choose a job description file, or switch to 'Paste text'.");
    if (file.size > MAX_BYTES) return showError("The job description file is larger than 5 MB.");
    form.append("job_file", file);
  } else {
    const text = $("jdText").value.trim();
    if (!text) return showError("Please paste the job description.");
    form.append("job_description", text);
  }

  setLoading(true);
  try {
    // Do not set Content-Type: the browser adds it, including the multipart boundary
    const response = await fetch("/api/resume-analyzer", { method: "POST", body: form });

    if (response.status === 401) {
      window.location.href = "/login";
      return;
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.error || `Analysis failed (status ${response.status}).`);

    renderResults(data);
  } catch (err) {
    showError(err.message || "Something went wrong. Please try again.");
  } finally {
    setLoading(false);
  }
}

// ---------------- Rendering ----------------
const chip = (name, cls, title = "") =>
  `<span class="skill-chip ${cls}"${title ? ` title="${escapeHtml(title)}"` : ""}>${escapeHtml(name)}</span>`;

const STATUS_BADGE = {
  meets: ["success", "Meets requirement"], exceeds: ["success", "Exceeds requirement"],
  close: ["warning", "Close"], below: ["danger", "Below requirement"],
  info: ["secondary", "No requirement stated"], unknown: ["secondary", "Not detected"],
};

function statusBadge(status) {
  const [color, label] = STATUS_BADGE[status] || ["secondary", status];
  return `<span class="badge text-bg-${color}">${label}</span>`;
}

function renderResults(data) {
  $("results").classList.remove("d-none");

  $("notice").innerHTML = data.engine === "tfidf"
    ? `<div class="alert alert-warning">The AI similarity model could not be loaded (it needs internet on
       the first run), so keyword similarity was used instead. Results are still valid, but less precise.</div>`
    : `<div class="alert alert-success py-2"><i class="bi bi-stars"></i> Semantic matching with Sentence Transformers was used.</div>`;

  setRing("ringResume", "valResume", data.resume_score);
  $("subResume").textContent = data.label;
  setRing("ringMatch", "valMatch", data.match_score);
  $("subMatch").textContent = "How well your resume fits this job";
  setRing("ringAts", "valAts", data.ats_score);
  $("subAts").textContent = "How easily an ATS can read your resume";

  renderSkills(data);
  renderChart(data.components);
  renderExperience(data.experience);
  renderEducation(data.education);
  renderAts(data.ats, data.stats);
  renderSuggestions(data.suggestions);

  $("results").scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderSkills(data) {
  const skills = data.skills;
  const relatedTo = {};
  (skills.similar || []).forEach((p) => { relatedTo[p.required] = p.have; });

  const matched = [...skills.matched.technical, ...skills.matched.soft];
  const missingTech = skills.missing.technical;
  const missingSoft = skills.missing.soft;
  const extra = [...skills.extra.technical, ...skills.extra.soft];

  $("skillsNote").innerHTML = skills.jd_total === 0
    ? `<div class="alert alert-info py-2 small">No standard skills were recognised in the job description,
       so the score uses text similarity only.</div>` : "";

  $("matchedCount").textContent = `(${matched.length})`;
  $("missingCount").textContent = `(${missingTech.length + missingSoft.length})`;

  $("matchedChips").innerHTML = matched.length
    ? matched.map((s) => chip(s, "chip-match")).join("")
    : `<span class="text-muted small">No required skills were found on your resume.</span>`;

  const missingHtml = [
    ...missingTech.map((s) => relatedTo[s]
      ? chip(s, "chip-similar", `You list ${relatedTo[s]}, which is related`)
      : chip(s, "chip-missing")),
    ...missingSoft.map((s) => chip(s, "chip-missing")),
  ].join("");
  $("missingChips").innerHTML = missingHtml || `<span class="text-success small">Nothing missing. Great!</span>`;

  $("extraChips").innerHTML = extra.length
    ? extra.map((s) => chip(s, "chip-extra")).join("")
    : `<span class="text-muted small">None</span>`;

  const keywords = data.keywords_missing || [];
  $("keywordBox").innerHTML = keywords.length
    ? `<div class="fw-semibold small mb-2">Important job terms not found in your resume</div>
       ${keywords.map((k) => chip(k, "chip-extra")).join("")}` : "";
}

function renderChart(components) {
  if (breakdownChart) breakdownChart.destroy();
  const labels = Object.keys(components);
  const values = Object.values(components);
  breakdownChart = new Chart($("breakdownChart"), {
    type: "bar",
    data: {
      labels,
      datasets: [{ data: values, backgroundColor: values.map(scoreColor), borderRadius: 6 }],
    },
    options: {
      indexAxis: "y",
      maintainAspectRatio: false,
      scales: { x: { min: 0, max: 100 } },
      plugins: { legend: { display: false } },
    },
  });
}

function renderExperience(exp) {
  const required = exp.years_required ? `${exp.years_required}+ years` : "Not stated";
  $("experienceBox").innerHTML = `
    <div class="d-flex justify-content-between align-items-center mb-3">
      <div><span class="display-6 fw-bold">${exp.years_found}</span> <span class="text-muted">years found</span></div>
      ${statusBadge(exp.status)}
    </div>
    <p class="mb-2">${escapeHtml(exp.message)}</p>
    <div class="small text-muted">Required: ${required} &middot; Date ranges detected: ${exp.roles_detected}
      ${exp.source === "stated" ? "&middot; based on a stated figure, not dates" : ""}
      ${exp.approximate ? "&middot; no Experience heading found, so this is approximate" : ""}</div>`;
}

function renderEducation(edu) {
  $("educationBox").innerHTML = `
    <div class="d-flex justify-content-between align-items-center mb-3">
      <div class="fs-4 fw-bold">${escapeHtml(edu.highest_degree || "Not detected")}</div>
      ${statusBadge(edu.status)}
    </div>
    <p class="mb-2">${escapeHtml(edu.message)}</p>
    <div class="small text-muted">Required: ${escapeHtml(edu.required_degree || "Not stated")}
      ${edu.fields.length ? `&middot; Field: ${escapeHtml(edu.fields.join(", "))}` : ""}</div>`;
}

const ICONS = {
  pass: '<i class="bi bi-check-circle-fill text-success fs-5"></i>',
  partial: '<i class="bi bi-exclamation-circle-fill text-warning fs-5"></i>',
  fail: '<i class="bi bi-x-circle-fill text-danger fs-5"></i>',
};

function renderAts(ats, stats) {
  const sections = stats.sections_found.length ? stats.sections_found.join(", ") : "none";
  $("atsSummary").textContent =
    `${stats.word_count} words` + (stats.pages ? `, ${stats.pages} page(s)` : "") +
    `. Sections detected: ${sections}.`;

  $("atsChecks").innerHTML = ats.checks.map((c) => `
    <div class="ats-row">
      <div>${ICONS[c.status]}</div>
      <div class="flex-grow-1">
        <div class="d-flex justify-content-between">
          <strong>${escapeHtml(c.label)}</strong>
          <span class="text-muted small">${c.points} / ${c.max}</span>
        </div>
        ${c.tip ? `<div class="small text-muted">${escapeHtml(c.tip)}</div>` : ""}
      </div>
    </div>`).join("");
}

function renderSuggestions(items) {
  const color = { high: "danger", medium: "warning", low: "info" };
  $("suggestions").innerHTML = items.length
    ? items.map((s) => `
      <div class="sugg-item sugg-${escapeHtml(s.priority)}">
        <span class="badge text-bg-${color[s.priority] || "secondary"} me-1">${escapeHtml(s.priority)}</span>
        <span class="badge text-bg-light border me-2">${escapeHtml(s.category)}</span>
        ${escapeHtml(s.text)}
      </div>`).join("")
    : `<p class="text-success mb-0">Your resume looks great for this job. No changes needed.</p>`;
}

// ---------------- Events ----------------
analyzeBtn.addEventListener("click", analyze);
resumeInput.addEventListener("change", showFileName);

["dragenter", "dragover"].forEach((name) =>
  dropZone.addEventListener(name, (e) => { e.preventDefault(); dropZone.classList.add("dragover"); }));
["dragleave", "drop"].forEach((name) =>
  dropZone.addEventListener(name, (e) => { e.preventDefault(); dropZone.classList.remove("dragover"); }));
dropZone.addEventListener("drop", (e) => {
  if (e.dataTransfer.files.length) {
    resumeInput.files = e.dataTransfer.files;
    showFileName();
  }
});

$("sampleBtn").addEventListener("click", () => {
  $("jdText").value = SAMPLE_JD;
  bootstrap.Tab.getOrCreateInstance($("jdTextTab")).show();
});

$("clearBtn").addEventListener("click", () => {
  resumeInput.value = "";
  jdFileInput.value = "";
  $("jdText").value = "";
  showFileName();
  hideError();
  $("results").classList.add("d-none");
});