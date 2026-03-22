from flask_login import LoginManager
from flask_socketio import SocketIO
from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()
socketio = SocketIO(cors_allowed_origins="*", async_mode="threading")
login_manager = LoginManager()
login_manager.login_view = "admin.login"
login_manager.login_message = "Zaloguj się, aby uzyskać dostęp."
login_manager.login_message_category = "info"
