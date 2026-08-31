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
        ("schedule", "start_type", "VARCHAR(10) NOT NULL DEFAULT 'time'"),
        ("schedule", "stop_type", "VARCHAR(10) NOT NULL DEFAULT 'time'"),
        ("schedule", "start_offset", "INTEGER NOT NULL DEFAULT 0"),
        ("schedule", "stop_offset", "INTEGER NOT NULL DEFAULT 0"),
        ("user", "email", "VARCHAR(255)"),
        ("user", "permissions", "TEXT DEFAULT '{}'"),
        ("yamaha_amp", "room_id", "INTEGER REFERENCES room(id)"),
        ("mibox", "last_volume", "INTEGER NOT NULL DEFAULT 7"),
        ("schedule", "start_action", "VARCHAR(3) NOT NULL DEFAULT 'on'"),
        ("automation", "start_delay", "INTEGER NOT NULL DEFAULT 0"),
        ("automation", "stop_delay", "INTEGER NOT NULL DEFAULT 0"),
        ("automation", "is_active", "INTEGER NOT NULL DEFAULT 0"),
        ("yamaha_amp", "tuner_presets", "TEXT NOT NULL DEFAULT '[]'"),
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

    # data ostatniego commita / modyfikacji (cache w instance)
    app.config["LAST_CHANGE_DATE"] = _resolve_last_change_date(
        repo_root=Path(__file__).resolve().parents[1],
        cache_file=INSTANCE_DIR / "last_change_date.txt",
    )

    @app.context_processor
    def inject_last_change_date():
        return {"last_change_date": app.config.get("LAST_CHANGE_DATE", "n/d")}

    with app.app_context():
        db.create_all()
        _apply_column_migrations(app)
        ensure_seed_data(app.config["API_KEY"])
        # Załaduj klucz API z bazy (jeśli był wygenerowany przez panel admina)
        from .models import Config as ConfigModel
        db_key_row = ConfigModel.query.filter_by(key="api_key").first()
        if db_key_row and db_key_row.value:
            app.config["API_KEY"] = db_key_row.value

    # Utwórz katalog na pliki załączników
    from .config import UPLOADS_DIR
    UPLOADS_DIR.mkdir(parents=True, exist_ok=True)

    # Ustaw ścieżkę klucza ADB dla serwisu MI Box
    from .services import mibox as mibox_service
    mibox_service._ADB_KEY_PATH = str(INSTANCE_DIR / "adbkey")

    start_scheduler(app)
    return app


def _get_git_last_change_date(repo_root: Path) -> str | None:
    """Zwraca informację ostatniego commita git: "YYYY-MM-DD HH:MM [SHA]".

    Jeśli git jest niedostępny lub repozytorium nie istnieje, zwraca None.
    """
    from datetime import datetime
    import subprocess

    try:
        # data ostatniego commita
        result_date = subprocess.run(
            ["git", "-C", str(repo_root), "log", "-1", "--format=%cd", "--date=iso"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
            check=True,
        )
        date_str = result_date.stdout.strip()

        # skrócony SHA commita
        result_hash = subprocess.run(
            ["git", "-C", str(repo_root), "rev-parse", "--short", "HEAD"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            timeout=5,
            check=True,
        )
        hash_str = result_hash.stdout.strip()

        if date_str:
            try:
                dt = datetime.fromisoformat(date_str)
                date_fmt = dt.strftime("%Y-%m-%d %H:%M")
            except ValueError:
                date_fmt = date_str

            if hash_str:
                return f"{date_fmt} [{hash_str}]"
            return date_fmt

    except Exception:
        return None


def _resolve_last_change_date(repo_root: Path, cache_file: Path) -> str:
    """Zwraca datę ostatniej zmiany z pliku cache lub z GIT, a następnie zapisuje do cache."""
    from datetime import datetime

    # Najpierw spróbuj pobrać datę z GIT (jeśli dostępny) i od razu zaktualizuj cache.
    git_date = _get_git_last_change_date(repo_root)
    if git_date:
        try:
            cache_file.parent.mkdir(parents=True, exist_ok=True)
            cache_file.write_text(git_date, encoding="utf-8")
        except Exception:
            pass
        return git_date

    # Jeśli GIT niedostępny, użyj wartości z cache (jeśli istnieje).
    if cache_file.exists():
        try:
            cached_value = cache_file.read_text(encoding="utf-8").strip()
            if cached_value:
                return cached_value
        except Exception:
            pass

    # 3) Fallback: data modyfikacji samego pliku
    try:
        ts = Path(__file__).stat().st_mtime
        fallback = datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M")
    except Exception:
        fallback = "n/d"

    try:
        cache_file.parent.mkdir(parents=True, exist_ok=True)
        cache_file.write_text(fallback, encoding="utf-8")
    except Exception:
        pass

    return fallback



