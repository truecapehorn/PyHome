# Wczytaj .env PRZED importem app — klasa Config odczytuje os.getenv()
# przy imporcie modułu, więc load_dotenv musi być wywołany wcześniej.
from pathlib import Path
from dotenv import load_dotenv
load_dotenv(Path(__file__).resolve().parent / ".env")

# Próba użycia eventlet jako backend WSGI (pełna obsługa WebSocket).
# Jeśli eventlet nie jest zainstalowany lub nie działa — serwer startuje
# na Werkzeug (allow_unsafe_werkzeug=True) z polling jako fallback.
try:
    import eventlet
    eventlet.monkey_patch()
except ImportError:
    pass

from app import create_app, socketio


app = create_app()


if __name__ == "__main__":
    socketio.run(
        app,
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=False,
        allow_unsafe_werkzeug=False, # Pozwala uruchomić serwer na Werkzeug, jeśli eventlet nie jest dostępny. Werkzeug nie obsługuje WebSocket, ale przynajmniej serwer będzie działał.
    )

