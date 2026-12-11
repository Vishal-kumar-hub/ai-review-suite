# AI Review Suite

A Flask web app with two AI tools and a dashboard:

- **AI Code Review** for Python, Java, C and JavaScript. It finds syntax errors, bugs,
  security risks and performance problems, scores the code, and produces corrected code.
- **AI Resume Analyzer** for PDF and DOCX resumes. It compares a resume with a job
  description and reports matched and missing skills, a job-match score, an ATS score,
  experience and education analysis, and improvement tips.

Also included: user accounts, analysis history, PDF reports, CSV export,
dark and light mode, and a responsive layout.

## How the AI works

| Part | Technology |
|---|---|
| Python code analysis | `ast` (syntax tree) plus regex rules |
| Java / C / JavaScript analysis | Regex rules, bracket matching, loop-nesting analysis |
| Logic bugs and rewritten code (optional) | Claude API, enabled by `ANTHROPIC_API_KEY` |
| Resume text extraction | pdfplumber, python-docx |
| Skill extraction | `app/data/skills.json` with aliases |
| Semantic matching | Sentence Transformers (`all-MiniLM-L6-v2`) |
| Keyword matching | Scikit-learn TF-IDF |
| ATS score | Transparent 100-point checklist |

The app works fully offline except for the first resume analysis (downloads a ~90 MB model)
and the optional Claude layer. If the model cannot load, the app falls back to TF-IDF.

## Requirements

- Python 3.12 (3.11 also works)
- About 2 GB of free disk space (PyTorch is large)
- Internet for installation and the first resume analysis

## Setup (Windows PowerShell)

```powershell
py -3.12 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Mac / Linux: use `python3.12 -m venv venv` and `source venv/bin/activate`.

Create a `.env` file (see `.env.example`):

```env
SECRET_KEY=a-long-random-string
ANTHROPIC_API_KEY=
```

Generate a secret key with `python -c "import secrets; print(secrets.token_hex(32))"`.
Leave `ANTHROPIC_API_KEY` empty to use rules mode.

## Run

```powershell
python run.py
```

Open http://127.0.0.1:5000, register an account, and log in.

## Try it with the sample data

```powershell
python sample_data/make_samples.py
python sample_data/make_weak_resume.py
```

- Code review: paste a file from `sample_data/buggy_samples/` or press **Load sample**.
- Resume analyzer: upload `sample_data/sample_resume.docx` with `sample_data/sample_job_description.txt`.
  Then try `sample_resume_weak.docx` to see the ATS checks fail.

## Automated check

```powershell
python test_app.py
```

Runs about 35 checks (login, both analyzers, PDFs, history, access control, settings)
against a temporary in-memory database.

## Project structure

```
ai_review_app/
├── run.py                  Entry point
├── config.py               Settings
├── requirements.txt
├── test_app.py             End-to-end smoke test
├── app/
│   ├── __init__.py         App factory, error pages
│   ├── extensions.py       db, login manager
│   ├── models.py           Users, Code_Reviews, Resume_Analysis
│   ├── routes/             auth, main (dashboard), code_review, resume, history, settings
│   ├── services/           code_analyzer, resume_parser, skill_extractor,
│   │                       resume_matcher, report_generator
│   ├── utils/validators.py Input and file validation
│   ├── data/skills.json    Skills database
│   ├── templates/          HTML pages
│   └── static/             CSS and JavaScript
├── sample_data/            Test resumes, job description, buggy code samples
├── instance/               SQLite database (created automatically)
└── uploads/                Temporary uploads (deleted after each analysis)
```

## Database

SQLite by default (`instance/app.db`). To use MySQL, change `SQLALCHEMY_DATABASE_URI`
in `config.py` (an example is in the file) and run `pip install pymysql`.

## Customizing

- **Add skills:** edit `app/data/skills.json` and restart. No Python changes needed.
- **Add a code rule:** add a `_rule(...)` entry to `RULES` in `app/services/code_analyzer.py`.
- **Change score weights:** see `analyze_resume` in `app/services/resume_matcher.py`.

## Security notes

- Passwords are hashed. Uploads are checked by extension and file signature, size-limited to 5 MB,
  saved under random names, and deleted after analysis.
- All pages that show user data check ownership, and destructive actions are POST-only.
- Cookies use `SameSite=Lax`.

Before deploying publicly: set a strong `SECRET_KEY`, run without debug mode,
use a production server (for example `waitress`), serve over HTTPS, and add full CSRF
tokens (Flask-WTF).

## Limits

- Java, C and JavaScript syntax checking is bracket matching plus pattern rules, not a compiler.
  Enable the AI layer for deeper logic review.
- Scanned (image-only) PDFs cannot be read. Use a text PDF or DOCX.
- Scores are guidance, not a guarantee of what any real ATS or reviewer will decide.