from __future__ import annotations

import os
from pathlib import Path

from flask import Flask, Response, jsonify, request, send_from_directory


BASE_DIR = Path(__file__).resolve().parent


def create_app() -> Flask:
    app = Flask(__name__)
    app.config["SERVER_URL"] = os.getenv("MYHOME_SERVER_URL", os.getenv("PYHOME_SERVER_URL", "http://127.0.0.1:5000"))
    app.config["API_KEY"] = os.getenv("MYHOME_API_KEY", os.getenv("PYHOME_API_KEY", "myhome-local-key"))

    @app.get("/")
    def index():
        return send_from_directory(BASE_DIR, "index.html")

    @app.get("/src/<path:filename>")
    def assets(filename: str):
        return send_from_directory(BASE_DIR / "src", filename)

    @app.get("/src/config.js")
    def runtime_config():
        # Pobierz hostname z żądania (np. 192.168.1.64 lub 127.0.0.1),
        # dzięki temu tablet/laptop zewnętrzny dostanie właściwy adres serwera.
        server_port = int(os.getenv("MYHOME_PORT", os.getenv("PYHOME_PORT", "5000")))
        host = request.host.split(":")[0]
        api_base_url = f"http://{host}:{server_port}/api"
        body = (
            "window.MYHOME_CONFIG = {"
            f"API_BASE_URL: '{api_base_url}',"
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
    host = os.getenv("MYHOME_CLIENT_HOST", os.getenv("PYHOME_CLIENT_HOST", "0.0.0.0"))
    port = int(os.getenv("MYHOME_CLIENT_PORT", os.getenv("PYHOME_CLIENT_PORT", "5001")))
    app.run(host=host, port=port, debug=False) # Nie używamy debug=True, bo wtedy Flask uruchamia się na Werkzeug, który nie obsługuje WebSocket.
