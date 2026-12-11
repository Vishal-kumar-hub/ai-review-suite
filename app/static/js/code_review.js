const $ = (id) => document.getElementById(id);

const languageSelect = $("language");
const codeInput = $("codeInput");
const analyzeBtn = $("analyzeBtn");

let chart = null;
let currentData = null;
let currentFilter = "all";
let analyzedCode = "";

// ---------------- Sample code for each language ----------------
const SAMPLES = {
  python: `import os
import sys
import json

password = "admin123"

def get_user(db, name, items=[]):
    query = "SELECT * FROM users WHERE name = '" + name + "'"
    result = eval(name)
    try:
        value = 10 / 0
    except:
        pass
    for a in items:
        for b in items:
            for c in items:
                text = ""
                text += "x"
    if result == None:
        return 1
        print("never runs")
    return db.execute(query)
`,
  java: `public class Demo {
    static String password = "secret123";

    public static void main(String[] args) {
        String name = args[0];
        String query = "SELECT * FROM users WHERE name = '" + name + "'";
        if (name == "admin") {
            System.out.println("admin");
        }
        String out = "";
        for (int i = 0; i < 100; i++) {
            for (int j = 0; j < 100; j++) {
                out += "x";
            }
        }
        try {
            int x = 10 / 0;
        } catch (Exception e) { }
    }
}
`,
  c: `#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main() {
    char name[10];
    char buf[10];
    gets(name);
    strcpy(buf, name);
    printf(name);
    char *data = malloc(100);
    int d = 5 / 0;
    return 0;
}
`,
  javascript: `var apiKey = "sk-12345";

function run(input) {
  var result = eval(input);
  if (input == "admin") {
    document.getElementById("out").innerHTML = input;
  }
  var text = "";
  for (var i = 0; i < 10; i++) {
    for (var j = 0; j < 10; j++) {
      text += "x";
    }
  }
  console.log(result);
}
`,
};

// ---------------- Helpers ----------------
function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

const SEV_COLOR = { critical: "danger", high: "danger", medium: "warning", low: "info" };
const RISK_COLOR = { None: "success", Low: "info", Medium: "warning", High: "danger", Critical: "danger" };

function scoreColor(score) {
  if (score >= 80) return "#198754";
  if (score >= 50) return "#f59e0b";
  return "#dc3545";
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

function updateCharCount() {
  $("charCount").textContent = `${codeInput.value.length} / ${MAX_CODE_LENGTH}`;
  $("charCount").classList.toggle("text-danger", codeInput.value.length > MAX_CODE_LENGTH);
}

// ---------------- Main action ----------------
async function analyze() {
  const code = codeInput.value;
  hideError();

  if (!code.trim()) {
    showError("Please paste some code first.");
    return;
  }
  if (code.length > MAX_CODE_LENGTH) {
    showError(`Code is too long (maximum ${MAX_CODE_LENGTH} characters).`);
    return;
  }

  setLoading(true);
  try {
    const response = await fetch("/api/code-review", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ language: languageSelect.value, code }),
    });

    if (response.status === 401) {
      window.location.href = "/login";
      return;
    }

    const data = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(data.error || `Analysis failed (status ${response.status}).`);
    }

    analyzedCode = code;
    currentData = data;
    currentFilter = "all";
    renderResults(data);
  } catch (err) {
    showError(err.message || "Something went wrong. Please try again.");
  } finally {
    setLoading(false);
  }
}

// ---------------- Rendering ----------------
function renderResults(data) {
  $("results").classList.remove("d-none");

  // AI notices
  let notice = "";
  if (data.ai_error) {
    notice = `<div class="alert alert-warning">${escapeHtml(data.ai_error)}</div>`;
  } else if (data.mode === "rules+ai") {
    notice = `<div class="alert alert-success py-2"><i class="bi bi-stars"></i> This review includes AI analysis.</div>`;
  }
  $("aiNotice").innerHTML = notice;

  // Score ring
  const overall = data.scores.overall;
  const ring = $("scoreRing");
  ring.style.setProperty("--pct", overall);
  ring.style.setProperty("--ring-color", scoreColor(overall));
  $("scoreValue").textContent = overall;

  // Security risk badge
  const risk = $("riskBadge");
  risk.textContent = data.security_risk;
  risk.className = `badge text-bg-${RISK_COLOR[data.security_risk] || "secondary"}`;

  // Breakdown bars
  const bars = [
    ["Security", data.scores.security],
    ["Performance", data.scores.performance],
    ["Maintainability", data.scores.maintainability],
  ];
  $("scoreBars").innerHTML = bars.map(([label, value]) => `
    <div class="mb-3">
      <div class="d-flex justify-content-between small mb-1">
        <span>${label}</span><strong>${value}</strong>
      </div>
      <div class="progress" style="height: 8px;">
        <div class="progress-bar" style="width: ${value}%; background-color: ${scoreColor(value)};"></div>
      </div>
    </div>`).join("");

  $("summaryText").textContent = data.summary;

  renderChart(data.counts.by_severity, data.counts.total);
  renderIssues();

  // Improved code tab
  $("improvedCode").textContent = data.improved_code;
  $("fixesNote").textContent = data.changed
    ? "Review the changes before using this code."
    : "No automatic changes were possible. Fix the issues manually.";
  $("fixesList").innerHTML = (data.applied_fixes || [])
    .map((f) => `<li>${escapeHtml(f)}</li>`).join("");

  // Performance tab
  const tips = data.performance_suggestions || [];
  $("perfList").innerHTML = tips.length
    ? tips.map((t) => `<li class="mb-2">${escapeHtml(t)}</li>`).join("")
    : `<li class="text-muted list-unstyled">No performance problems were detected.</li>`;

  $("results").scrollIntoView({ behavior: "smooth", block: "start" });
}

function renderChart(bySeverity, total) {
  const labels = ["Critical", "High", "Medium", "Low"];
  const keys = ["critical", "high", "medium", "low"];
  const colors = ["#b02a37", "#dc3545", "#ffc107", "#0dcaf0"];

  $("noIssues").classList.toggle("d-none", total !== 0);
  $("severityChart").classList.toggle("d-none", total === 0);
  if (chart) chart.destroy();
  if (total === 0) return;

  chart = new Chart($("severityChart"), {
    type: "doughnut",
    data: {
      labels,
      datasets: [{ data: keys.map((k) => bySeverity[k] || 0), backgroundColor: colors, borderWidth: 0 }],
    },
    options: {
      maintainAspectRatio: false,
      cutout: "62%",
      plugins: { legend: { position: "bottom" } },
    },
  });
}

function issueCard(issue) {
  const lines = analyzedCode.split(/\r?\n/);
  const snippet = issue.line ? (lines[issue.line - 1] || "").trim() : "";
  const lineNo = Number(issue.line);

  return `
    <div class="issue-card sev-${escapeHtml(issue.severity)}">
      <div class="d-flex flex-wrap align-items-center gap-2 mb-1">
        <span class="badge text-bg-${SEV_COLOR[issue.severity] || "secondary"}">${escapeHtml(issue.severity)}</span>
        <span class="badge text-bg-light border">${escapeHtml(issue.type)}</span>
        ${issue.source === "ai" ? '<span class="badge text-bg-primary">AI</span>' : ""}
        <strong>${escapeHtml(issue.title)}</strong>
        ${lineNo ? `<button class="btn btn-link btn-sm ms-auto p-0 line-link" data-line="${lineNo}" type="button">Line ${lineNo}</button>` : ""}
      </div>
      ${snippet ? `<pre class="issue-snippet"><code>${escapeHtml(snippet)}</code></pre>` : ""}
      <p class="mb-1">${escapeHtml(issue.description)}</p>
      ${issue.suggestion ? `<p class="mb-0 small text-success-emphasis"><i class="bi bi-lightbulb"></i> ${escapeHtml(issue.suggestion)}</p>` : ""}
    </div>`;
}

function renderIssues() {
  const issues = currentData.issues.filter(
    (i) => currentFilter === "all" || i.type === currentFilter
  );
  $("issueCount").textContent = currentData.issues.length;
  $("issueList").innerHTML = issues.length
    ? issues.map(issueCard).join("")
    : `<p class="text-muted mb-0">No issues in this category.</p>`;
}

function jumpToLine(n) {
  const lines = codeInput.value.split("\n");
  const start = lines.slice(0, n - 1).join("\n").length + (n > 1 ? 1 : 0);
  const end = start + (lines[n - 1] || "").length;
  codeInput.focus();
  codeInput.setSelectionRange(start, end);
  const lineHeight = parseFloat(getComputedStyle(codeInput).lineHeight) || 22;
  codeInput.scrollTop = Math.max(0, (n - 3) * lineHeight);
  codeInput.scrollIntoView({ behavior: "smooth", block: "center" });
}

async function copyImprovedCode() {
  const text = $("improvedCode").textContent;
  const button = $("copyBtn");
  try {
    await navigator.clipboard.writeText(text);
  } catch (e) {
    // Fallback for browsers or contexts without the Clipboard API
    const helper = document.createElement("textarea");
    helper.value = text;
    document.body.appendChild(helper);
    helper.select();
    document.execCommand("copy");
    helper.remove();
  }
  button.innerHTML = '<i class="bi bi-check2"></i> Copied!';
  setTimeout(() => (button.innerHTML = '<i class="bi bi-clipboard"></i> Copy code'), 1800);
}

// ---------------- Events ----------------
analyzeBtn.addEventListener("click", analyze);
codeInput.addEventListener("input", updateCharCount);

$("sampleBtn").addEventListener("click", () => {
  codeInput.value = SAMPLES[languageSelect.value] || "";
  updateCharCount();
});

$("clearBtn").addEventListener("click", () => {
  codeInput.value = "";
  updateCharCount();
  hideError();
  $("results").classList.add("d-none");
});

$("copyBtn").addEventListener("click", copyImprovedCode);

$("filterGroup").addEventListener("click", (event) => {
  const button = event.target.closest("button[data-filter]");
  if (!button || !currentData) return;
  currentFilter = button.dataset.filter;
  document.querySelectorAll("#filterGroup button").forEach((b) => b.classList.remove("active"));
  button.classList.add("active");
  renderIssues();
});

$("issueList").addEventListener("click", (event) => {
  const link = event.target.closest(".line-link");
  if (link) jumpToLine(Number(link.dataset.line));
});

updateCharCount();