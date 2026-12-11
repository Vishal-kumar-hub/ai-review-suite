import logging
import os
import uuid

from flask import Blueprint, render_template, request, jsonify, current_app
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename

from app.extensions import db
from app.models import ResumeAnalysis
from app.services.resume_matcher import analyze_resume
from app.services.resume_parser import ResumeParseError, extract_plain_text, parse_resume_file
from app.utils.validators import validate_job_description, validate_upload

logger = logging.getLogger(__name__)
resume_bp = Blueprint("resume", __name__)

JD_EXTENSIONS = {"txt", "pdf", "docx"}


def _save_temp(file_storage, extension):
    """Save an upload under a random name so user filenames never touch the disk path."""
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], f"{uuid.uuid4().hex}.{extension}")
    file_storage.save(path)
    return path


@resume_bp.route("/resume-analyzer")
@login_required
def page():
    return render_template("resume.html")


@resume_bp.route("/api/resume-analyzer", methods=["POST"])
def analyze():
    if not current_user.is_authenticated:
        return jsonify(error="Your session expired. Please log in again."), 401

    resume_file = request.files.get("resume")
    jd_file = request.files.get("job_file")
    jd_text = (request.form.get("job_description") or "").strip()

    errors, resume_ext = validate_upload(
        resume_file, current_app.config["ALLOWED_RESUME_EXTENSIONS"], "resume")
    if errors:
        return jsonify(error=" ".join(errors)), 400

    temp_paths = []
    try:
        # Job description: an uploaded file wins over pasted text
        if jd_file and jd_file.filename:
            jd_errors, jd_ext = validate_upload(jd_file, JD_EXTENSIONS, "job description")
            if jd_errors:
                return jsonify(error=" ".join(jd_errors)), 400
            jd_path = _save_temp(jd_file, jd_ext)
            temp_paths.append(jd_path)
            jd_text = extract_plain_text(jd_path, jd_ext)

        jd_errors = validate_job_description(jd_text)
        if jd_errors:
            return jsonify(error=" ".join(jd_errors)), 400

        resume_path = _save_temp(resume_file, resume_ext)
        temp_paths.append(resume_path)
        parsed = parse_resume_file(resume_path, resume_ext)

        result = analyze_resume(parsed, jd_text, current_app.config["EMBEDDING_MODEL"])
    except ResumeParseError as exc:
        return jsonify(error=str(exc)), 422
    except Exception:
        logger.exception("Resume analysis failed")
        return jsonify(error="The analyzer hit an unexpected error. Please try again."), 500
    finally:
        for path in temp_paths:  # uploaded files are never kept
            try:
                os.remove(path)
            except OSError:
                pass

    # Save to the database. If saving fails the user still sees the analysis.
    try:
        skills = result["skills"]
        analysis = ResumeAnalysis(
            user_id=current_user.user_id,
            resume_name=(secure_filename(resume_file.filename) or f"resume.{resume_ext}")[:255],
            job_description=jd_text,
            ats_score=result["ats_score"],
            match_score=result["match_score"],
        )
        analysis.set_matched_skills(skills["matched"]["technical"] + skills["matched"]["soft"])
        analysis.set_missing_skills(skills["missing"]["technical"] + skills["missing"]["soft"])
        analysis.set_full_result(result)
        db.session.add(analysis)
        db.session.commit()
        result["analysis_id"] = analysis.analysis_id
    except Exception:
        db.session.rollback()
        logger.exception("Could not save resume analysis")
        result["analysis_id"] = None

    return jsonify(result)