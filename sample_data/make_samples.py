"""Run once:  python sample_data/make_samples.py"""
import os

from docx import Document

HERE = os.path.dirname(os.path.abspath(__file__))

doc = Document()
doc.add_heading("Vishal Kumar", level=0)
doc.add_paragraph("Chennai | vishal.kumar@example.com | +91 98765 43210 | "
                  "linkedin.com/in/vishalkumar | github.com/vishalkumar")

doc.add_heading("Professional Summary", level=1)
doc.add_paragraph("Python developer with hands-on experience building REST APIs and web applications "
                  "using Flask, SQL databases and Git. Strong problem solving and teamwork skills.")

doc.add_heading("Technical Skills", level=1)
doc.add_paragraph("Python, Flask, REST API, MySQL, SQL, HTML, CSS, JavaScript, Git, GitHub, "
                  "Linux, Pandas, Unit Testing, Agile")

doc.add_heading("Work Experience", level=1)
doc.add_paragraph("Python Developer - TechNova Solutions, Chennai | Jun 2023 - Present")
for text in [
    "Developed and maintained Flask REST APIs serving 20,000+ daily requests",
    "Reduced database query time by 40% by optimizing MySQL queries and adding indexes",
    "Collaborated with a cross-functional team of 6 engineers in Agile sprints",
    "Wrote unit tests with Pytest, increasing code coverage from 45% to 85%",
]:
    doc.add_paragraph(text, style="List Bullet")

doc.add_paragraph("Software Intern - BrightApps, Chennai | Jan 2023 - May 2023")
for text in [
    "Built responsive web pages using HTML, CSS and JavaScript",
    "Automated data cleaning tasks using Pandas, saving 5 hours of manual work per week",
]:
    doc.add_paragraph(text, style="List Bullet")

doc.add_heading("Education", level=1)
doc.add_paragraph("B.E. in Computer Science and Engineering, Anna University, 2019 - 2023")

doc.add_heading("Projects", level=1)
doc.add_paragraph("Expense Tracker - Flask web app with MySQL and Chart.js dashboards", style="List Bullet")

doc.save(os.path.join(HERE, "sample_resume.docx"))

JD = """Job Title: Python Backend Developer

We are looking for a Python Backend Developer to design and build scalable REST APIs.

Requirements:
- 3+ years of professional experience with Python and Flask or Django
- Strong knowledge of SQL and PostgreSQL
- Experience with Docker and deploying applications on AWS
- Familiarity with CI/CD pipelines, Git and unit testing
- Experience working in Agile teams
- Bachelor's degree in Computer Science or a related field
- Excellent communication, teamwork and problem-solving skills

Nice to have: Kubernetes, Redis, Machine Learning basics.
"""
with open(os.path.join(HERE, "sample_job_description.txt"), "w", encoding="utf-8") as handle:
    handle.write(JD)

print("Created sample_resume.docx and sample_job_description.txt in", HERE)