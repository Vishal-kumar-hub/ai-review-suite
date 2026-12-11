from flask import Flask
from config import Config
from app.extensions import db
from app.models import User, CodeReview, ResumeAnalysis

flask_app = Flask(__name__)
flask_app.config.from_object(Config)
db.init_app(flask_app)

with flask_app.app_context():
    db.create_all()
    print("Tables created.")

    user = User(username="testuser", email="test@example.com")
    user.set_password("secret123")
    db.session.add(user)
    db.session.commit()
    print("Saved:", user)

    print("Correct password works:", user.check_password("secret123"))
    print("Wrong password fails:", not user.check_password("wrong"))

    db.session.delete(user)
    db.session.commit()
    print("Cleanup done. Test passed.")