import os
from flask import Flask, jsonify, send_from_directory
from sqlalchemy import inspect, text
from config import Config
from app.extensions import db, cors, jwt

FRONTEND_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "..", "frontend")
)


def create_app(config_class=Config):
    """Application factory for OX SMARTVOTE (OX7) backend."""
    flask_app = Flask(__name__)
    flask_app.config.from_object(config_class)

    # Bind Flask extensions
    db.init_app(flask_app)
    cors.init_app(
        flask_app,
        resources={r"/api/*": {"origins": flask_app.config["CORS_ORIGINS"]}},
    )
    jwt.init_app(flask_app)

    # Import all 17 models, create tables, and seed initial demo data
    with flask_app.app_context():
        from app import models  # noqa: F401
        from app.services.seed_service import seed_defaults

        db.create_all()
        insp = inspect(db.engine)
        if insp.has_table("candidates"):
            cand_cols = {c["name"] for c in insp.get_columns("candidates")}
            if "photo_data" not in cand_cols:
                db.session.execute(text("ALTER TABLE candidates ADD COLUMN photo_data TEXT"))
                db.session.commit()
        if insp.has_table("elections"):
            el_cols = {c["name"] for c in insp.get_columns("elections")}
            if "expected_voters" not in el_cols:
                db.session.execute(text("ALTER TABLE elections ADD COLUMN expected_voters INTEGER"))
                db.session.commit()
        if insp.has_table("voter_iris_records"):
            iris_cols = {c["name"] for c in insp.get_columns("voter_iris_records")}
            if "biometric_type" not in iris_cols:
                db.session.execute(text("ALTER TABLE voter_iris_records ADD COLUMN biometric_type VARCHAR(20) NOT NULL DEFAULT 'IRIS'"))
                db.session.commit()
        if not flask_app.config.get("TESTING"):
            seed_defaults()

    # Register all 6 API Blueprints
    from app.routes.auth_routes import auth_bp
    from app.routes.verification_routes import verification_bp
    from app.routes.management_routes import management_bp
    from app.routes.voting_routes import voting_bp
    from app.routes.ledger_routes import ledger_bp
    from app.routes.ai_offline_routes import ai_offline_bp

    flask_app.register_blueprint(auth_bp)
    flask_app.register_blueprint(verification_bp)
    flask_app.register_blueprint(management_bp)
    flask_app.register_blueprint(voting_bp)
    flask_app.register_blueprint(ledger_bp)
    flask_app.register_blueprint(ai_offline_bp)

    @flask_app.get("/api/health")
    def health_check():
        return jsonify({
            "status": "ok",
            "app": flask_app.config["APP_NAME"],
            "database_configured": bool(flask_app.config.get("SQLALCHEMY_DATABASE_URI"))
        }), 200

    # Serve Frontend directly (prevents VS Code Live Server reload on SQLite writes)
    @flask_app.get("/")
    def serve_index():
        return send_from_directory(FRONTEND_DIR, "index.html")

    @flask_app.get("/login")
    @flask_app.get("/register")
    @flask_app.get("/admin")
    def serve_login_alias():
        return send_from_directory(FRONTEND_DIR, "login.html")

    @flask_app.get("/vote")
    def serve_vote_alias():
        return send_from_directory(FRONTEND_DIR, "pages/verification/voter-otp.html")

    @flask_app.get("/iris")
    def serve_iris_alias():
        return send_from_directory(FRONTEND_DIR, "pages/verification/face-liveness.html")

    @flask_app.get("/<path:filename>")
    def serve_frontend(filename):
        if filename.startswith("api/"):
            return jsonify({"error": "API endpoint not found."}), 404
        clean_path = os.path.join(FRONTEND_DIR, filename)
        if not os.path.isfile(clean_path) and os.path.isfile(clean_path + ".html"):
            return send_from_directory(FRONTEND_DIR, filename + ".html")
        return send_from_directory(FRONTEND_DIR, filename)

    return flask_app