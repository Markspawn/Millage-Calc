from __future__ import annotations

import os
from pathlib import Path

from flask import Flask
from sqlalchemy import inspect, text

from .extensions import csrf, db, login_manager
from .models import User
from .seed import seed_defaults


def ensure_mileage_columns() -> None:
    """Apply the additive schema upgrade needed by existing installations."""
    columns = {column["name"] for column in inspect(db.engine).get_columns("mileage_settings")}
    additions = {
        "truck_routing_enabled": "BOOLEAN NOT NULL DEFAULT 0",
        "truck_height_feet": "NUMERIC(6, 2)",
        "truck_width_feet": "NUMERIC(6, 2)",
        "truck_length_feet": "NUMERIC(6, 2)",
        "truck_weight_pounds": "NUMERIC(10, 0)",
    }
    for name, definition in additions.items():
        if name not in columns:
            db.session.execute(text(f"ALTER TABLE mileage_settings ADD COLUMN {name} {definition}"))
    db.session.commit()


def create_app(test_config: dict | None = None) -> Flask:
    app = Flask(__name__)
    data_dir = Path(os.environ.get("DATA_DIR", "/data"))
    data_dir.mkdir(parents=True, exist_ok=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "development-only-change-me"),
        SQLALCHEMY_DATABASE_URI=os.environ.get("DATABASE_URL", f"sqlite:///{data_dir / 'garage_tools.db'}"),
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        GOOGLE_MAPS_API_KEY=os.environ.get("GOOGLE_MAPS_API_KEY", ""),
        MAX_CONTENT_LENGTH=2 * 1024 * 1024,
    )
    if test_config:
        app.config.update(test_config)

    if not app.config.get("TESTING") and app.config["SECRET_KEY"] == "development-only-change-me":
        raise RuntimeError("SECRET_KEY must be set to a long random value.")

    app.config.update(
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
    )

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    login_manager.login_view = "main.login"
    login_manager.login_message_category = "warning"

    @login_manager.user_loader
    def load_user(user_id: str):
        return db.session.get(User, int(user_id))

    from .routes import bp
    app.register_blueprint(bp)

    with app.app_context():
        db.create_all()
        ensure_mileage_columns()
        if not User.query.first() and not (os.environ.get("ADMIN_USERNAME") and os.environ.get("ADMIN_PASSWORD")):
            raise RuntimeError("ADMIN_USERNAME and ADMIN_PASSWORD are required for the first startup.")
        seed_defaults(os.environ.get("ADMIN_USERNAME"), os.environ.get("ADMIN_PASSWORD"))

    return app
