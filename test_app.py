"""End-to-end smoke test:  python test_app.py"""
import io
import sys

from docx import Document

from app import create_app
from config import Config


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    ANTHROPIC_API_KEY = ""  # rules mode, so no API cost


app = create_app(TestConfig)
failures = []


def check(name, condition):
    print(("PASS" if condition else "FAIL"), "-", name)
    if not condition:
        failures.append(name)


def make_resume():
    doc = Document()
    doc.add_heading("Test Candidate", level=0)
    doc.add_paragraph("test.candidate@example.com | +91 98765 43210")
    doc.add_heading("Summary", level=1)
    doc.add_paragraph("Python developer who builds REST APIs with Flask, SQL databases and Git "
                      "and works well in an Agile team with strong communication skills.")
    doc.add_heading("Skills", level=1)
    doc.add_paragraph("Python, Flask, MySQL, SQL, Git, Docker, Unit Testing, Agile")
    doc.add_heading("Experience", level=1)
    doc.add_paragraph("Python Developer, TechNova | Jun 2021 - Present")
    for text in ["Developed Flask REST APIs serving 20,000+ daily requests",
                 "Reduced query time by 40% by optimizing MySQL queries",
                 "Built automated unit tests that raised coverage to 85%"]:
        doc.add_paragraph(text, style="List Bullet")
    doc.add_heading("Education", level=1)
    doc.add_paragraph("B.E. in Computer Science, Anna University, 2017 - 2021")
    buffer = io.BytesIO()
    doc.save(buffer)
    buffer.seek(0)
    return buffer


JD = ("Python Backend Developer. 3+ years of experience with Python and Flask or Django. "
      "Strong SQL and PostgreSQL. Docker and AWS. CI/CD, Git and unit testing. Agile teams. "
      "Bachelor's degree in Computer Science. Good communication and teamwork.")

if True:  # no shared app context: every request must get its own fresh login state
    c = app.test_client()

    # ---- authentication ----
    check("dashboard redirects when logged out", c.get("/dashboard").status_code == 302)
    r = c.post("/register", data={"username": "tester", "email": "t@example.com",
                                  "password": "Test1234", "confirm_password": "Test1234"})
    check("registration works", r.status_code == 302)
    r = c.post("/register", data={"username": "x", "email": "bad", "password": "abc",
                                  "confirm_password": "abc"})
    check("weak registration is rejected", r.status_code == 200)
    r = c.post("/login", data={"identifier": "tester", "password": "wrong"})
    check("wrong password is rejected", r.status_code == 200)
    r = c.post("/login", data={"identifier": "tester", "password": "Test1234"})
    check("login works", r.status_code == 302)

    for path in ["/dashboard", "/code-review", "/resume-analyzer", "/history", "/reports", "/settings"]:
        check(f"page {path} loads", c.get(path).status_code == 200)

    # ---- code review ----
    r = c.post("/api/code-review", json={"language": "python",
                                         "code": 'password = "abc123"\nx = eval(input())\n'})
    data = r.get_json()
    check("code review returns 200", r.status_code == 200)
    check("eval is flagged as critical risk", data and data["security_risk"] == "Critical")
    review_id = data.get("review_id") if data else None
    check("code review was saved", review_id is not None)

    r = c.post("/api/code-review", json={"language": "python", "code": "def f(:\n"})
    check("syntax error is detected",
          any(i["type"] == "syntax" for i in r.get_json()["issues"]))
    r = c.post("/api/code-review", json={"language": "cobol", "code": "x"})
    check("unsupported language gives 400", r.status_code == 400)
    r = c.post("/api/code-review", json={"language": "python", "code": "   "})
    check("empty code gives 400", r.status_code == 400)

    # ---- resume analyzer (the first run may download the AI model) ----
    r = c.post("/api/resume-analyzer", content_type="multipart/form-data",
               data={"resume": (make_resume(), "resume.docx"), "job_description": JD})
    result = r.get_json()
    check("resume analysis returns 200", r.status_code == 200)
    check("resume skills are matched", result and "Python" in result["skills"]["matched"]["technical"])
    check("missing skills are found", result and "AWS" in result["skills"]["missing"]["technical"])
    analysis_id = result.get("analysis_id") if result else None
    check("resume analysis was saved", analysis_id is not None)

    r = c.post("/api/resume-analyzer", content_type="multipart/form-data",
               data={"resume": (io.BytesIO(b"this is not a pdf"), "fake.pdf"), "job_description": JD})
    check("fake PDF is rejected", r.status_code == 400)
    r = c.post("/api/resume-analyzer", content_type="multipart/form-data",
               data={"resume": (make_resume(), "resume.docx"), "job_description": "too short"})
    check("short job description is rejected", r.status_code == 400)

    # ---- history, reports, export ----
    check("code detail page loads", c.get(f"/history/code/{review_id}").status_code == 200)
    check("resume detail page loads", c.get(f"/history/resume/{analysis_id}").status_code == 200)
    r = c.get(f"/reports/code/{review_id}/pdf")
    check("code review PDF downloads", r.status_code == 200 and r.data[:4] == b"%PDF")
    r = c.get(f"/reports/resume/{analysis_id}/pdf")
    check("resume PDF downloads", r.status_code == 200 and r.data[:4] == b"%PDF")
    r = c.get("/settings/export")
    check("CSV export works", r.status_code == 200 and b"type,id,name" in r.data)

    # ---- one user cannot see another user's data ----
    other = app.test_client()
    other.post("/register", data={"username": "other", "email": "o@example.com",
                                  "password": "Test1234", "confirm_password": "Test1234"})
    other.post("/login", data={"identifier": "other", "password": "Test1234"})
    check("other user gets 404 for my review", other.get(f"/history/code/{review_id}").status_code == 404)
    check("other user gets 404 for my PDF", other.get(f"/reports/code/{review_id}/pdf").status_code == 404)

    # ---- settings ----
    r = c.post("/settings/password", data={"current_password": "wrong", "new_password": "NewPass99",
                                           "confirm_password": "NewPass99"})
    check("password change needs the right current password", r.status_code == 302)
    c.post("/settings/password", data={"current_password": "Test1234", "new_password": "NewPass99",
                                       "confirm_password": "NewPass99"})
    c.post("/logout")
    r = c.post("/login", data={"identifier": "tester", "password": "Test1234"})
    check("old password stops working", r.status_code == 200)
    r = c.post("/login", data={"identifier": "tester", "password": "NewPass99"})
    check("new password works", r.status_code == 302)

    c.post("/settings/clear-history")
    check("history can be cleared", c.get(f"/history/code/{review_id}").status_code == 404)

    c.post("/settings/delete-account", data={"password": "NewPass99"})
    r = c.post("/login", data={"identifier": "tester", "password": "NewPass99"})
    check("deleted account cannot log in", r.status_code == 200)

print()
if failures:
    print(f"{len(failures)} check(s) FAILED:")
    for name in failures:
        print("  -", name)
    sys.exit(1)
print("All checks passed.")