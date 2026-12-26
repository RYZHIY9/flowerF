import os
from flask import Flask, session
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

db = SQLAlchemy()
login_manager = LoginManager()
login_manager.login_view = 'auth.login'


def create_app():
    app = Flask(__name__)
    app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'dev-secret-key-change-me')
    app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
        'DATABASE_URL', 'sqlite:///flowershop.db')
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    db.init_app(app)
    login_manager.init_app(app)

    from app.models import User

    @login_manager.user_loader
    def load_user(uid):
        return db.session.get(User, int(uid))

    # Все blueprint'ы живут в routes.py, регистрируем разом
    from app import routes
    for bp in routes.ALL_BLUEPRINTS:
        app.register_blueprint(bp)

    # Глобальные переменные для шаблонов
    from app.services import STATUSES, STATUS_LABELS

    @app.context_processor
    def inject_globals():
        return {
            'cart_count': sum(session.get('cart', {}).values()),
            'STATUSES': STATUSES,
            'STATUS_LABELS': STATUS_LABELS,
        }

    with app.app_context():
        db.create_all()
        from app.models import seed
        seed()

    return app