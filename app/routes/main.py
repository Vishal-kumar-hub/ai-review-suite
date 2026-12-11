from collections import Counter
from datetime import datetime

from flask import Blueprint, render_template, redirect, url_for
from flask_login import login_required, current_user

from app.models import CodeReview, ResumeAnalysis
from app.routes.code_review import LANGUAGE_LABELS

main_bp = Blueprint("main", __name__)


def _average(values):
    return round(sum(values) / len(values)) if values else None


@main_bp.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    return redirect(url_for("auth.login"))


@main_bp.route("/dashboard")
@login_required
def dashboard():
    uid = current_user.user_id
    reviews = CodeReview.query.filter_by(user_id=uid).order_by(CodeReview.created_at).all()
    analyses = ResumeAnalysis.query.filter_by(user_id=uid).order_by(ResumeAnalysis.created_at).all()

    # One combined, time-ordered list of everything the user has done
    events = [
        {"kind": "code", "id": r.review_id, "when": r.created_at, "score": r.quality_score,
         "title": f"{LANGUAGE_LABELS.get(r.programming_language, r.programming_language)} code review"}
        for r in reviews
    ] + [
        {"kind": "resume", "id": a.analysis_id, "when": a.created_at, "score": a.match_score,
         "title": a.resume_name}
        for a in analyses
    ]
    events.sort(key=lambda e: e["when"] or datetime.min)

    recent_trend = events[-12:]
    chart = {
        "labels": [e["when"].strftime("%d %b") if e["when"] else "" for e in recent_trend],
        "code": [e["score"] if e["kind"] == "code" else None for e in recent_trend],
        "resume": [e["score"] if e["kind"] == "resume" else None for e in recent_trend],
    }

    issue_types = Counter()
    for review in reviews:
        issue_types.update(review.get_full_result().get("counts", {}).get("by_type", {}))
    chart["types"] = {
        "labels": [name.capitalize() for name, n in issue_types.items() if n],
        "values": [n for n in issue_types.values() if n],
    }

    missing = Counter()
    for analysis in analyses:
        missing.update(analysis.get_missing_skills())

    stats = {
        "review_count": len(reviews),
        "resume_count": len(analyses),
        "avg_code": _average([r.quality_score for r in reviews]),
        "avg_match": _average([a.match_score for a in analyses]),
        "avg_ats": _average([a.ats_score for a in analyses]),
    }

    return render_template(
        "dashboard.html",
        stats=stats,
        chart=chart,
        top_missing=missing.most_common(6),
        resume_total=len(analyses),
        recent=list(reversed(events[-5:])),
    )