import os
from flask import Flask, render_template, request, jsonify

from config import Config
from app.extensions import db, login_manager


def create_app(config_class=Config):
    """Application factory: builds and configures one Flask app."""
    app = Flask(__name__)
    app.config.from_object(config_class)

    # Make sure the folders we write to exist
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(os.path.join(os.path.dirname(app.root_path), "instance"), exist_ok=True)

    # Attach extensions to this app
    db.init_app(app)
    login_manager.init_app(app)

    # Import models so SQLAlchemy knows the tables before create_all()
    from app import models  # noqa: F401

    # Register route groups (blueprints)
    from app.routes.auth import auth_bp
    from app.routes.main import main_bp
    from app.routes.code_review import code_review_bp
    from app.routes.resume import resume_bp
    from app.routes.history import history_bp
    from app.routes.settings import settings_bp
    app.register_blueprint(auth_bp)
    app.register_blueprint(main_bp)
    app.register_blueprint(code_review_bp)
    app.register_blueprint(resume_bp)
    app.register_blueprint(history_bp)
    app.register_blueprint(settings_bp)
    # ---- Error pages ----
    @app.template_filter("utc_iso")
    def utc_iso(value):
        """Format a stored UTC datetime so the browser can convert it to local time."""
        return value.strftime("%Y-%m-%dT%H:%M:%SZ") if value else ""
    @app.errorhandler(404)
    def not_found(e):
        return render_template("error.html", code=404, message="Page not found."), 404

    @app.errorhandler(413)
    def too_large(e):
        if request.path.startswith("/api/"):
            return jsonify(error="File is too large (max 5 MB)."), 413
        return render_template("error.html", code=413, message="File is too large (max 5 MB)."), 413

    @app.errorhandler(500)
    def server_error(e):
        if request.path.startswith("/api/"):
            return jsonify(error="Something went wrong on our side."), 500
        return render_template("error.html", code=500, message="Something went wrong on our side."), 500
    with app.app_context():
        db.create_all()

    return app