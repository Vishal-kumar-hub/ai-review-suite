from app.services.resume_parser import clean_text, detect_sections
from app.services.resume_matcher import analyze_resume

resume = clean_text("""
Vishal Kumar
vishal.kumar@example.com | +91 98765 43210
Summary
Python developer with experience building REST APIs using Flask, SQL and Git.
Skills: Python, Flask, MySQL, Git, Docker
Experience
Python Developer, TechNova | Jun 2022 - Present
• Developed Flask APIs serving 20,000+ daily requests
• Reduced query time by 40% by optimizing MySQL queries
Education
B.E. in Computer Science, Anna University, 2018 - 2022
""")
parsed = {"text": resume, "pages": 1, "has_tables": False, "word_count": len(resume.split()),
          "sections": detect_sections(resume)}

jd = "Python developer with 3+ years experience. Flask, PostgreSQL, Docker, AWS, teamwork. Bachelor's degree."
result = analyze_resume(parsed, jd, "all-MiniLM-L6-v2")

print("Engine:", result["engine"])
print("Resume / Match / ATS:", result["resume_score"], result["match_score"], result["ats_score"])
print("Matched:", result["skills"]["matched"]["technical"])
print("Missing:", result["skills"]["missing"]["technical"])
print("Similar:", result["skills"]["similar"])
print("Experience:", result["experience"]["status"], result["experience"]["years_found"])