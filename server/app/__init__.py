from __future__ import annotations

from pathlib import Path

from dotenv import load_dotenv
from flask import Flask
from flask_cors import CORS
from sqlalchemy import text

from sqlalchemy import text

from .config import Config, INSTANCE_DIR
from .extensions import db, login_manager, socketio
from .routes import admin_bp, api_bp, backup_bp
from .services.scheduler import start_scheduler
from .services.seed import ensure_seed_data


def _apply_column_migrations(app: Flask) -> None:
    """Dodaje brakujące kolumny do istniejących tabel SQLite (bez Alembic)."""
    migrations = [
        ("home", "country", "VARCHAR(80)"),
        ("home", "city", "VARCHAR(120)"),
        ("home", "postal_code", "VARCHAR(20)"),
        ("home", "street", "VARCHAR(200)"),
        ("home", "house_number", "VARCHAR(20)"),
        ("home", "apartment", "VARCHAR(20)"),
        ("schedule", "start_type", "VARCHAR(10) NOT NULL DEFAULT 'time'"),
        ("schedule", "stop_type", "VARCHAR(10) NOT NULL DEFAULT 'time'"),
        ("schedule", "start_offset", "INTEGER NOT NULL DEFAULT 0"),
        ("schedule", "stop_offset", "INTEGER NOT NULL DEFAULT 0"),
        ("user", "email", "VARCHAR(255)"),
        ("user", "home_id", "INTEGER"),
        ("user", "permissions", "TEXT DEFAULT '{}'"),
        ("yamaha_amp", "home_id", "INTEGER"),
        ("schedule", "home_id", "INTEGER"),
    ]
    with app.app_context():
        for table, column, col_type in migrations:
            try:
                with db.engine.connect() as conn:
                    result = conn.execute(text(f"PRAGMA table_info({table})"))
                    existing = {row[1] for row in result}
                    if column not in existing:
                        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"))
                        conn.commit()
                        app.logger.info("Migracja: dodano kolumnę %s.%s", table, column)
            except Exception as exc:
                app.logger.warning("Migracja kolumny %s.%s: %s", table, column, exc)


def create_app() -> Flask:
    # .env wczytane wcześniej w run.py; tu zostawiamy jako fallback
    # gdy create_app() jest wywołane bez run.py (np. w testach).
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
    INSTANCE_DIR.mkdir(parents=True, exist_ok=True)

    app = Flask(__name__)
    app.config.from_object(Config)

    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}})
    db.init_app(app)
    login_manager.init_app(app)
    socketio.init_app(app, cors_allowed_origins=app.config["CORS_ORIGINS"])

    @login_manager.user_loader
    def load_user(user_id):
        from .models import User
        return User.query.get(int(user_id))

    app.register_blueprint(api_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(backup_bp)

    with app.app_context():
        db.create_all()
        _apply_column_migrations(app)
        ensure_seed_data(app.config["API_KEY"])

    start_scheduler(app)
    return app
