"""Run once:  python sample_data/make_weak_resume.py"""
import os

from docx import Document

HERE = os.path.dirname(os.path.abspath(__file__))

doc = Document()
doc.add_paragraph("Ravi S")
# A table layout, no standard headings, no email address, no bullets, no numbers
table = doc.add_table(rows=2, cols=2)
table.cell(0, 0).text = "I worked on many websites and helped the team with different tasks at my company."
table.cell(0, 1).text = "I know some programming and databases and I like learning new things every day."
table.cell(1, 0).text = "Responsible for fixing problems and making the software better for our customers."
table.cell(1, 1).text = "Studied computer subjects at college and finished the course with good marks."
doc.add_paragraph("Phone: 98765 43210")

doc.save(os.path.join(HERE, "sample_resume_weak.docx"))
print("Created sample_resume_weak.docx")