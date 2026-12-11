from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

# Created here, but NOT yet attached to an app.
# They are connected to the Flask app later in create_app().
db = SQLAlchemy()
login_manager = LoginManager()

# If a visitor opens a protected page without logging in,
# redirect them to the "login" route inside the "auth" blueprint.
login_manager.login_view = "auth.login"
login_manager.login_message_category = "warning"