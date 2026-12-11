// ---------- Dark / light theme ----------
const themeToggle = document.getElementById("themeToggle");
const themeIcon = document.getElementById("themeIcon");

function applyTheme(theme) {
  document.documentElement.setAttribute("data-bs-theme", theme);
  localStorage.setItem("theme", theme);
  if (themeIcon) {
    themeIcon.className = theme === "dark" ? "bi bi-sun" : "bi bi-moon-stars";
  }
}

applyTheme(localStorage.getItem("theme") || "light");

if (themeToggle) {
  themeToggle.addEventListener("click", () => {
    const current = document.documentElement.getAttribute("data-bs-theme");
    applyTheme(current === "dark" ? "light" : "dark");
  });
}

// ---------- Mobile sidebar ----------
const sidebarToggle = document.getElementById("sidebarToggle");
const sidebar = document.getElementById("sidebar");
if (sidebarToggle && sidebar) {
  sidebarToggle.addEventListener("click", () => sidebar.classList.toggle("open"));
}
// ---------- Show stored UTC times in the viewer's local time zone ----------
document.querySelectorAll("time.local-time").forEach((el) => {
  const date = new Date(el.getAttribute("datetime"));
  if (!isNaN(date)) {
    el.textContent = date.toLocaleString([], { dateStyle: "medium", timeStyle: "short" });
  }
});