from flask_sqlalchemy import SQLAlchemy
from flask_cors import CORS
from flask_jwt_extended import JWTManager

# Shared Flask extension instances (bound to app inside create_app)
db = SQLAlchemy()
cors = CORS()
jwt = JWTManager()