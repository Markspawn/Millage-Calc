from __future__ import annotations

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db


class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default="user")
    active = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def is_active(self) -> bool:
        return self.active

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    def set_password(self, password: str) -> None:
        self.password_hash = generate_password_hash(password)

    def check_password(self, password: str) -> bool:
        return check_password_hash(self.password_hash, password)


class Location(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    address = db.Column(db.String(160), nullable=False)
    city = db.Column(db.String(80), nullable=False)
    state = db.Column(db.String(40), nullable=False)
    zip_code = db.Column(db.String(12), nullable=False)
    active = db.Column(db.Boolean, nullable=False, default=True)

    @property
    def full_address(self) -> str:
        return f"{self.address}, {self.city}, {self.state} {self.zip_code}"


class Installer(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    minimum_sqft = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    standard_0_100 = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    standard_101_150 = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    standard_151_200 = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    standard_201_plus = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    drum_0_100 = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    drum_101_150 = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    drum_151_200 = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    drum_201_plus = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    active = db.Column(db.Boolean, nullable=False, default=True)

    def rate_for(
        self,
        pricing_type: str,
        miles: float,
        band_1_limit: float = 100,
        band_2_limit: float = 150,
        gdim_start_miles: float = 205,
    ):
        prefix = "drum" if pricing_type == "Drum Door" else "standard"
        if miles < band_1_limit:
            suffix = "0_100"
        elif miles < band_2_limit:
            suffix = "101_150"
        elif miles < gdim_start_miles:
            suffix = "151_200"
        else:
            suffix = "201_plus"
        return getattr(self, f"{prefix}_{suffix}")


class MileageSettings(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    band_1_limit = db.Column(db.Numeric(6, 1), nullable=False, default=100)
    band_2_limit = db.Column(db.Numeric(6, 1), nullable=False, default=150)
    gdim_start_miles = db.Column(db.Numeric(6, 1), nullable=False, default=205)
    gdim_rate = db.Column(db.Numeric(10, 2), nullable=False, default=5.5)
    truck_routing_enabled = db.Column(db.Boolean, nullable=False, default=False)
    truck_height_feet = db.Column(db.Numeric(6, 2), nullable=True)
    truck_width_feet = db.Column(db.Numeric(6, 2), nullable=True)
    truck_length_feet = db.Column(db.Numeric(6, 2), nullable=True)
    truck_weight_pounds = db.Column(db.Numeric(10, 0), nullable=True)


class Opener(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False, unique=True)
    price = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    active = db.Column(db.Boolean, nullable=False, default=True)


class FlatRateOption(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    price = db.Column(db.Numeric(10, 2), nullable=False, default=0)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    active = db.Column(db.Boolean, nullable=False, default=True)


class PricingRule(db.Model):
    """Added independently so existing SQLite databases upgrade with create_all."""
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(60), unique=True, nullable=False)
    name = db.Column(db.String(120), nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    basis = db.Column(db.String(20), nullable=False, default="flat")
    note = db.Column(db.String(300), nullable=False, default="")
    sort_order = db.Column(db.Integer, nullable=False, default=0)


class FieldOption(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    category = db.Column(db.String(40), nullable=False, index=True)
    value = db.Column(db.String(120), nullable=False)
    sort_order = db.Column(db.Integer, nullable=False, default=0)
    active = db.Column(db.Boolean, nullable=False, default=True)

    __table_args__ = (db.UniqueConstraint("category", "value"),)
