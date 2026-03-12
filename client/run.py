from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, Response, jsonify, send_from_directory


BASE_DIR = Path(__file__).resolve().parent


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SERVER_URL"] = os.getenv("PYHOME_SERVER_URL", "http://127.0.0.1:5000")
    app.config["API_KEY"] = os.getenv("PYHOME_API_KEY", "pyhome-local-key")

    @app.get("/")
    def index():
        return send_from_directory(BASE_DIR, "index.html")

    @app.get("/src/<path:filename>")
    def assets(filename: str):
        return send_from_directory(BASE_DIR / "src", filename)

    @app.get("/src/config.js")
    def runtime_config():
        body = (
            "window.PYHOME_CONFIG = {"
            f"API_BASE_URL: '{app.config['SERVER_URL']}/api',"
            f"API_KEY: '{app.config['API_KEY']}',"
            "};"
        )
        return Response(body, mimetype="application/javascript")

    @app.get("/health")
    def health():
        return jsonify({"status": "ok", "server_url": app.config["SERVER_URL"]})

    return app


app = create_app()


if __name__ == "__main__":
    host = os.getenv("PYHOME_CLIENT_HOST", "0.0.0.0")
    port = int(os.getenv("PYHOME_CLIENT_PORT", "5001"))
    app.run(host=host, port=port, debug=True)
