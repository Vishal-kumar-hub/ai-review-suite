import io
import logging

import pandas as pd
from flask import Blueprint, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user, login_required, logout_user

from app.extensions import db
from app.models import CodeReview, ResumeAnalysis, User
from app.utils.validators import validate_new_password

logger = logging.getLogger(__name__)
settings_bp = Blueprint("settings", __name__)

CSV_COLUMNS = ["type", "id", "name", "score", "ats_score", "issues",
               "matched_skills", "missing_skills", "created_at_utc"]


def _safe_cell(value):
    """Stop spreadsheet formula injection: a cell starting with = + - @ would run as a formula."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@"):
        return "'" + value
    return value


def _stamp(moment):
    return moment.strftime("%Y-%m-%d %H:%M:%S") if moment else ""


@settings_bp.route("/settings")
@login_required
def page():
    uid = current_user.user_id
    return render_template(
        "settings.html",
        review_count=CodeReview.query.filter_by(user_id=uid).count(),
        resume_count=ResumeAnalysis.query.filter_by(user_id=uid).count(),
    )


@settings_bp.route("/settings/password", methods=["POST"])
@login_required
def change_password():
    current = request.form.get("current_password", "")
    new = request.form.get("new_password", "")
    confirm = request.form.get("confirm_password", "")

    if not current_user.check_password(current):
        flash("Your current password is incorrect.", "danger")
        return redirect(url_for("settings.page"))

    errors = validate_new_password(new, confirm)
    if not errors and new == current:
        errors.append("The new password must be different from the current one.")
    if errors:
        for message in errors:
            flash(message, "danger")
        return redirect(url_for("settings.page"))

    try:
        current_user.set_password(new)
        db.session.commit()
        flash("Your password was changed.", "success")
    except Exception:
        db.session.rollback()
        logger.exception("Password change failed")
        flash("The password could not be changed. Please try again.", "danger")
    return redirect(url_for("settings.page"))


@settings_bp.route("/settings/export")
@login_required
def export_csv():
    uid = current_user.user_id
    rows = []
    for r in CodeReview.query.filter_by(user_id=uid).all():
        rows.append({
            "type": "code", "id": r.review_id,
            "name": f"{r.programming_language} code review",
            "score": r.quality_score, "ats_score": "",
            "issues": r.get_full_result().get("counts", {}).get("total", 0),
            "matched_skills": "", "missing_skills": "",
            "created_at_utc": _stamp(r.created_at),
        })
    for a in ResumeAnalysis.query.filter_by(user_id=uid).all():
        rows.append({
            "type": "resume", "id": a.analysis_id, "name": _safe_cell(a.resume_name),
            "score": a.match_score, "ats_score": a.ats_score, "issues": "",
            "matched_skills": len(a.get_matched_skills()),
            "missing_skills": len(a.get_missing_skills()),
            "created_at_utc": _stamp(a.created_at),
        })

    frame = pd.DataFrame(rows, columns=CSV_COLUMNS).sort_values("created_at_utc", ascending=False)
    # utf-8-sig adds a marker so Excel opens the file with the right encoding
    data = io.BytesIO(frame.to_csv(index=False).encode("utf-8-sig"))
    return send_file(data, mimetype="text/csv", as_attachment=True,
                     download_name="analysis-history.csv")


@settings_bp.route("/settings/clear-history", methods=["POST"])
@login_required
def clear_history():
    uid = current_user.user_id
    try:
        CodeReview.query.filter_by(user_id=uid).delete()
        ResumeAnalysis.query.filter_by(user_id=uid).delete()
        db.session.commit()
        flash("All your saved analyses were deleted.", "info")
    except Exception:
        db.session.rollback()
        logger.exception("Clearing history failed")
        flash("History could not be cleared. Please try again.", "danger")
    return redirect(url_for("settings.page"))


@settings_bp.route("/settings/delete-account", methods=["POST"])
@login_required
def delete_account():
    if not current_user.check_password(request.form.get("password", "")):
        flash("Password incorrect. Your account was not deleted.", "danger")
        return redirect(url_for("settings.page"))

    try:
        user = db.session.get(User, current_user.user_id)
        logout_user()
        db.session.delete(user)  # the cascade also removes this user's reviews and analyses
        db.session.commit()
    except Exception:
        db.session.rollback()
        logger.exception("Account deletion failed")
        flash("The account could not be deleted. Please try again.", "danger")
        return redirect(url_for("settings.page"))

    flash("Your account and all its data were deleted.", "info")
    return redirect(url_for("auth.login"))