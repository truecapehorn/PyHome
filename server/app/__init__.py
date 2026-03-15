from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask_cors import CORS

from .config import Config, INSTANCE_DIR
from .extensions import db, socketio
from .routes import admin_bp, api_bp
from .services.scheduler import start_scheduler
from .services.seed import ensure_seed_data


def create_app() -> Flask:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    load_dotenv(env_path)
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    app = Flask(__name__)
    app.config.from_object(Config)

    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})
    db.init_app(app)
    socketio.init_app(app, cors_allowed_origins=app.config["CORS_ORIGINS"])
    app.register_blueprint(api_bp)
    app.register_blueprint(admin_bp)

    with app.app_context():
        db.create_all()
        ensure_seed_data(app.config["API_KEY"])

    start_scheduler(app)
    return app
