# Próba użycia eventlet jako backend WSGI (obsługa WebSocket).
# Jeśli eventlet nie jest zainstalowany, fallback do Werkzeug (mniej wydajny,
# ale funkcjonalny — wymaga allow_unsafe_werkzeug=True).
try:
    import eventlet
    eventlet.monkey_patch()
    _async_mode = "eventlet"
except ImportError:
    _async_mode = None  # Flask-SocketIO użyje Werkzeug

from app import create_app, socketio


app = create_app()


if __name__ == "__main__":
    kwargs = dict(
        host=app.config["HOST"],
        port=app.config["PORT"],
        debug=False,
    )
    if _async_mode is None:
        # eventlet niedostępny — pozwól Werkzeug obsługiwać ruch
        kwargs["allow_unsafe_werkzeug"] = True
    socketio.run(app, **kwargs)
