import logging

from flask import Blueprint, render_template, request, jsonify, current_app
from flask_login import login_required, current_user

from app.extensions import db
from app.models import CodeReview
from app.services.code_analyzer import analyze_code
from app.utils.validators import validate_code_submission

logger = logging.getLogger(__name__)
code_review_bp = Blueprint("code_review", __name__)

LANGUAGE_LABELS = {"python": "Python", "java": "Java", "c": "C", "javascript": "JavaScript"}


@code_review_bp.route("/code-review")
@login_required
def page():
    languages = [
        (lang, LANGUAGE_LABELS.get(lang, lang.title()))
        for lang in current_app.config["SUPPORTED_LANGUAGES"]
    ]
    return render_template(
        "code_review.html",
        languages=languages,
        max_length=current_app.config["MAX_CODE_LENGTH"],
        ai_enabled=bool(current_app.config["ANTHROPIC_API_KEY"]),
    )


@code_review_bp.route("/api/code-review", methods=["POST"])
def analyze():
    # JSON API: answer 401 as JSON instead of redirecting to an HTML login page
    if not current_user.is_authenticated:
        return jsonify(error="Your session expired. Please log in again."), 401

    payload = request.get_json(silent=True) or {}
    language = str(payload.get("language", "")).lower().strip()
    code = payload.get("code", "")
    if not isinstance(code, str):
        code = ""

    errors = validate_code_submission(
        code, language,
        current_app.config["SUPPORTED_LANGUAGES"],
        current_app.config["MAX_CODE_LENGTH"],
    )
    if errors:
        return jsonify(error=" ".join(errors)), 400

    try:
        result = analyze_code(
            code, language,
            api_key=current_app.config["ANTHROPIC_API_KEY"],
            model=current_app.config["LLM_MODEL"],
        )
    except Exception:
        logger.exception("Code analysis failed")
        return jsonify(error="The analyzer hit an unexpected error. Please try again."), 500

    # Save to the database. If saving fails the user still sees the analysis.
    try:
        review = CodeReview(
            user_id=current_user.user_id,
            programming_language=language,
            submitted_code=code,
            quality_score=result["scores"]["overall"],
            improved_code=result["improved_code"],
        )
        review.set_errors([i for i in result["issues"] if i["type"] != "security"])
        review.set_security_issues([i for i in result["issues"] if i["type"] == "security"])
        review.set_full_result(result)
        db.session.add(review)
        db.session.commit()
        result["review_id"] = review.review_id
    except Exception:
        db.session.rollback()
        logger.exception("Could not save code review")
        result["review_id"] = None

    return jsonify(result)