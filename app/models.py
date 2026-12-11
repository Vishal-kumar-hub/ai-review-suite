import json
from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash

from app.extensions import db, login_manager


def utc_now():
    """Current time in UTC, used as the default for created_at columns."""
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------------------
# Table 1: Users
# ---------------------------------------------------------------------------
class User(UserMixin, db.Model):
    __tablename__ = "users"

    user_id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    created_at = db.Column(db.DateTime, default=utc_now)

    # One user has many reviews / analyses.
    # cascade="all, delete-orphan" means deleting a user deletes their history too.
    code_reviews = db.relationship(
        "CodeReview", backref="user", lazy=True, cascade="all, delete-orphan"
    )
    resume_analyses = db.relationship(
        "ResumeAnalysis", backref="user", lazy=True, cascade="all, delete-orphan"
    )

    def set_password(self, raw_password):
        """Store a hashed password, never the plain text."""
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password):
        return check_password_hash(self.password_hash, raw_password)

    def get_id(self):
        # Flask-Login expects an "id" attribute by default.
        # Our primary key is called user_id, so we tell it explicitly.
        return str(self.user_id)

    def __repr__(self):
        return f"<User {self.username}>"


@login_manager.user_loader
def load_user(user_id):
    """Flask-Login calls this on every request to get the logged-in user."""
    return db.session.get(User, int(user_id))


# ---------------------------------------------------------------------------
# Table 2: Code_Reviews
# ---------------------------------------------------------------------------
class CodeReview(db.Model):
    __tablename__ = "code_reviews"

    review_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.user_id"), nullable=False)
    programming_language = db.Column(db.String(20), nullable=False)
    submitted_code = db.Column(db.Text, nullable=False)

    # Lists and dictionaries are stored as JSON text (see helpers below)
    errors = db.Column(db.Text, default="[]")
    security_issues = db.Column(db.Text, default="[]")
    quality_score = db.Column(db.Integer, default=0)

    # Extra columns (beyond your spec) so we can rebuild reports and history
    improved_code = db.Column(db.Text, default="")
    full_result = db.Column(db.Text, default="{}")
    created_at = db.Column(db.DateTime, default=utc_now)

    # ---- JSON helpers ----
    def set_errors(self, data):
        self.errors = json.dumps(data)

    def get_errors(self):
        return json.loads(self.errors or "[]")

    def set_security_issues(self, data):
        self.security_issues = json.dumps(data)

    def get_security_issues(self):
        return json.loads(self.security_issues or "[]")

    def set_full_result(self, data):
        self.full_result = json.dumps(data)

    def get_full_result(self):
        return json.loads(self.full_result or "{}")

    def __repr__(self):
        return f"<CodeReview {self.review_id} {self.programming_language}>"


# ---------------------------------------------------------------------------
# Table 3: Resume_Analysis
# ---------------------------------------------------------------------------
class ResumeAnalysis(db.Model):
    __tablename__ = "resume_analysis"

    analysis_id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.user_id"), nullable=False)
    resume_name = db.Column(db.String(255), nullable=False)
    job_description = db.Column(db.Text, nullable=False)

    matched_skills = db.Column(db.Text, default="[]")
    missing_skills = db.Column(db.Text, default="[]")
    ats_score = db.Column(db.Integer, default=0)

    # Extra columns for the dashboard and reports
    match_score = db.Column(db.Integer, default=0)
    full_result = db.Column(db.Text, default="{}")
    created_at = db.Column(db.DateTime, default=utc_now)

    # ---- JSON helpers ----
    def set_matched_skills(self, data):
        self.matched_skills = json.dumps(data)

    def get_matched_skills(self):
        return json.loads(self.matched_skills or "[]")

    def set_missing_skills(self, data):
        self.missing_skills = json.dumps(data)

    def get_missing_skills(self):
        return json.loads(self.missing_skills or "[]")

    def set_full_result(self, data):
        self.full_result = json.dumps(data)

    def get_full_result(self):
        return json.loads(self.full_result or "{}")

    def __repr__(self):
        return f"<ResumeAnalysis {self.analysis_id} {self.resume_name}>"