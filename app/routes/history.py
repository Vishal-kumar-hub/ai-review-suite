import io
import logging
import math

from flask import (Blueprint, abort, flash, redirect, render_template, request,
                   send_file, url_for)
from flask_login import current_user, login_required

from app.extensions import db
from app.models import CodeReview, ResumeAnalysis
from app.routes.code_review import LANGUAGE_LABELS
from app.services.report_generator import build_code_review_pdf, build_resume_pdf

logger = logging.getLogger(__name__)
history_bp = Blueprint("history", __name__)

PER_PAGE = 10
MODELS = {"code": CodeReview, "resume": ResumeAnalysis}


def _owned(kind, item_id):
    """Load a record, but only if it belongs to the logged-in user."""
    model = MODELS.get(kind)
    if model is None:
        abort(404)
    record = db.session.get(model, item_id)
    if record is None or record.user_id != current_user.user_id:
        abort(404)
    return record


def _first_line(text, limit=70):
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line if len(line) <= limit else line[:limit - 3] + "..."
    return ""


def _code_item(review):
    result = review.get_full_result()
    total = result.get("counts", {}).get("total", 0)
    language = LANGUAGE_LABELS.get(review.programming_language, review.programming_language)
    return {
        "kind": "code", "id": review.review_id,
        "title": f"{language} code review",
        "subtitle": _first_line(review.submitted_code),
        "score": review.quality_score or 0,
        "detail": f"{total} issue(s) \u00b7 Security risk: {result.get('security_risk', '-')}",
        "created_at": review.created_at,
    }


def _resume_item(analysis):
    return {
        "kind": "resume", "id": analysis.analysis_id,
        "title": analysis.resume_name,
        "subtitle": _first_line(analysis.job_description),
        "score": analysis.match_score or 0,
        "detail": (f"ATS {analysis.ats_score}% \u00b7 {len(analysis.get_matched_skills())} matched, "
                   f"{len(analysis.get_missing_skills())} missing"),
        "created_at": analysis.created_at,
    }


@history_bp.route("/history")
@login_required
def page():
    kind = request.args.get("type", "all")
    if kind not in ("all", "code", "resume"):
        kind = "all"
    q = request.args.get("q", "").strip()[:100]
    page_no = max(request.args.get("page", 1, type=int), 1)
    uid = current_user.user_id

    items = []
    if kind in ("all", "code"):
        query = CodeReview.query.filter_by(user_id=uid)
        if q:
            like = f"%{q}%"
            query = query.filter(db.or_(CodeReview.programming_language.ilike(like),
                                        CodeReview.submitted_code.ilike(like)))
        items += [_code_item(r) for r in query.all()]
    if kind in ("all", "resume"):
        query = ResumeAnalysis.query.filter_by(user_id=uid)
        if q:
            like = f"%{q}%"
            query = query.filter(db.or_(ResumeAnalysis.resume_name.ilike(like),
                                        ResumeAnalysis.job_description.ilike(like)))
        items += [_resume_item(a) for a in query.all()]

    items.sort(key=lambda item: item["created_at"], reverse=True)
    total = len(items)
    pages = max(1, math.ceil(total / PER_PAGE))
    page_no = min(page_no, pages)
    start = (page_no - 1) * PER_PAGE

    return render_template("history.html", items=items[start:start + PER_PAGE], total=total,
                           pages=pages, page_no=page_no, kind=kind, q=q)


@history_bp.route("/history/<kind>/<int:item_id>")
@login_required
def detail(kind, item_id):
    record = _owned(kind, item_id)
    result = record.get_full_result()
    if kind == "code":
        return render_template("history_code.html", review=record, result=result)
    return render_template("history_resume.html", analysis=record, result=result)


@history_bp.route("/history/<kind>/<int:item_id>/delete", methods=["POST"])
@login_required
def delete(kind, item_id):
    record = _owned(kind, item_id)
    try:
        db.session.delete(record)
        db.session.commit()
        flash("The analysis was deleted.", "info")
    except Exception:
        db.session.rollback()
        logger.exception("Could not delete record")
        flash("The analysis could not be deleted. Please try again.", "danger")
    return redirect(url_for("history.page"))


@history_bp.route("/reports")
@login_required
def reports():
    uid = current_user.user_id
    reviews = (CodeReview.query.filter_by(user_id=uid)
               .order_by(CodeReview.created_at.desc()).limit(50).all())
    analyses = (ResumeAnalysis.query.filter_by(user_id=uid)
                .order_by(ResumeAnalysis.created_at.desc()).limit(50).all())
    return render_template(
        "reports.html", reviews=reviews, analyses=analyses,
        best_code=max((r.quality_score or 0 for r in reviews), default=None),
        best_match=max((a.match_score or 0 for a in analyses), default=None),
    )


@history_bp.route("/reports/<kind>/<int:item_id>/pdf")
@login_required
def pdf(kind, item_id):
    record = _owned(kind, item_id)
    try:
        if kind == "code":
            data = build_code_review_pdf(record, current_user)
            filename = f"code-review-{item_id}.pdf"
        else:
            data = build_resume_pdf(record, current_user)
            filename = f"resume-analysis-{item_id}.pdf"
    except Exception:
        logger.exception("PDF generation failed")
        flash("The PDF report could not be created.", "danger")
        return redirect(url_for("history.page"))

    return send_file(io.BytesIO(data), mimetype="application/pdf",
                     as_attachment=True, download_name=filename)