from __future__ import annotations

import json
import os
from decimal import Decimal, InvalidOperation
from functools import wraps

import requests
from flask import (
    Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from .calculations import CalculationError, calculate_job
from .extensions import db
from .models import FieldOption, FlatRateOption, Installer, Location, MileageSettings, Opener, PricingRule, User


bp = Blueprint("main", __name__)

CATEGORY_LABELS = {
    "door_style": "Door styles",
    "color": "Colors",
    "insulation": "Insulation types",
    "window": "Window types",
    "job_type": "Job types",
    "return_day": "Return-day choices",
    "truss_type": "Truss types",
    "door_placement": "Door placements",
}


def can_price_custom_work():
    designated = os.environ.get("CUSTOM_WORK_USERNAME", "").strip()
    return bool(designated and current_user.is_active and current_user.username == designated)


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapped(*args, **kwargs):
        if not current_user.is_admin:
            flash("Administrator access is required.", "danger")
            return redirect(url_for("main.calculator"))
        return view(*args, **kwargs)
    return wrapped


@bp.route("/health")
def health():
    return jsonify(status="ok")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.calculator"))
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        user = User.query.filter_by(username=username, active=True).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for("main.calculator"))
        flash("The username or password is incorrect.", "danger")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    return redirect(url_for("main.login"))


def active_options() -> dict:
    grouped = {category: [] for category in CATEGORY_LABELS}
    rows = FieldOption.query.filter_by(active=True).order_by(FieldOption.category, FieldOption.sort_order, FieldOption.value).all()
    for row in rows:
        grouped.setdefault(row.category, []).append({"id": row.id, "value": row.value})
    return grouped


@bp.route("/")
@login_required
def calculator():
    openers = Opener.query.filter_by(active=True).order_by(Opener.sort_order, Opener.name).all()
    flat_rates = FlatRateOption.query.filter_by(active=True).order_by(FlatRateOption.sort_order, FlatRateOption.name).all()
    pricing_rules = PricingRule.query.order_by(PricingRule.sort_order).all()
    field_options = active_options()
    mileage_settings = MileageSettings.query.first()
    return render_template(
        "calculator.html",
        allow_custom=can_price_custom_work(),
        locations=Location.query.filter_by(active=True).order_by(Location.name).all(),
        installers=Installer.query.filter(Installer.active.is_(True), Installer.name != "Red Iron install").order_by(Installer.name).all(),
        openers=openers,
        flat_rates=flat_rates,
        pricing_rules=pricing_rules,
        field_options=field_options,
        calculator_data={
            "openers": [{"id": row.id, "name": row.name, "price": float(row.price)} for row in openers],
            "flat_rates": [{"id": row.id, "name": row.name, "price": float(row.price)} for row in flat_rates],
            "service_rules": [{"code": row.code, "name": row.name, "price": float(row.price), "basis": row.basis, "note": row.note} for row in pricing_rules if row.basis in ("flat", "fraction", "sqft")],
            "field_options": field_options,
        },
        maps_enabled=bool(current_app.config.get("GOOGLE_MAPS_API_KEY")),
        truck_routing_enabled=bool(mileage_settings and mileage_settings.truck_routing_enabled),
    )


@bp.route("/api/calculate", methods=["POST"])
@login_required
def api_calculate():
    try:
        result = calculate_job(request.get_json(silent=True) or {}, allow_custom=can_price_custom_work())
        return jsonify(ok=True, result=result)
    except CalculationError as exc:
        return jsonify(ok=False, error=str(exc)), 400


@bp.route("/api/distance", methods=["POST"])
@login_required
def api_distance():
    api_key = current_app.config.get("GOOGLE_MAPS_API_KEY")
    if not api_key:
        return jsonify(ok=False, error="Automatic mileage is not configured. Enter the one-way mileage manually."), 503

    payload = request.get_json(silent=True) or {}
    location = Location.query.filter_by(id=payload.get("location_id"), active=True).first()
    if not location:
        return jsonify(ok=False, error="Choose an active starting location."), 400

    parts = [payload.get("street"), payload.get("city"), payload.get("state"), payload.get("zip_code")]
    destination = ", ".join(str(part).strip() for part in parts if str(part or "").strip())
    if len(destination) < 8:
        return jsonify(ok=False, error="Enter a complete customer address."), 400

    settings = MileageSettings.query.first()
    truck_routing = bool(settings and settings.truck_routing_enabled)
    body = {
        "origin": {"address": location.full_address},
        "destination": {"address": destination},
        "travelMode": "DRIVE",
        "routingPreference": "TRAFFIC_UNAWARE",
        "units": "IMPERIAL",
    }
    if truck_routing:
        truck_values = (
            settings.truck_height_feet, settings.truck_width_feet,
            settings.truck_length_feet, settings.truck_weight_pounds,
        )
        if any(value is None or Decimal(str(value)) <= 0 for value in truck_values):
            return jsonify(ok=False, error="Truck routing is enabled, but the admin truck profile is incomplete."), 503
        body["routeModifiers"] = {"vehicleInfo": {
            "totalHeightMm": str(round(float(settings.truck_height_feet) * 304.8)),
            "totalWidthMm": str(round(float(settings.truck_width_feet) * 304.8)),
            "totalLengthMm": str(round(float(settings.truck_length_feet) * 304.8)),
            "totalWeightKg": str(round(float(settings.truck_weight_pounds) * 0.45359237)),
        }}
    try:
        response = requests.post(
            "https://routes.googleapis.com/directions/v2:computeRoutes",
            headers={
                "Content-Type": "application/json",
                "X-Goog-Api-Key": api_key,
                "X-Goog-FieldMask": "routes.distanceMeters",
            },
            json=body,
            timeout=12,
        )
        response.raise_for_status()
        data = response.json()
        meters = data["routes"][0]["distanceMeters"]
        miles = round(float(meters) / 1609.344, 1)
        return jsonify(
            ok=True, miles=miles, origin=location.full_address, destination=destination,
            route_type="truck" if truck_routing else "standard",
        )
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        current_app.logger.exception("Distance lookup failed")
        return jsonify(ok=False, error="Mileage lookup failed. Verify the address or enter mileage manually."), 502


@bp.route("/print-preview", methods=["POST"])
@login_required
def print_preview():
    try:
        payload = json.loads(request.form.get("payload", "{}"))
        result = calculate_job(payload, allow_custom=can_price_custom_work())
    except (json.JSONDecodeError, CalculationError) as exc:
        flash(f"Unable to prepare the print sheet: {exc}", "danger")
        return redirect(url_for("main.calculator"))
    return render_template("print_preview.html", job=payload.get("job", {}), doors=payload.get("doors", []), result=result)


@bp.route("/admin")
@admin_required
def admin():
    options_by_category = {}
    for key in CATEGORY_LABELS:
        options_by_category[key] = FieldOption.query.filter_by(category=key).order_by(FieldOption.sort_order, FieldOption.value).all()
    return render_template(
        "admin.html",
        installers=Installer.query.order_by(Installer.name).all(),
        locations=Location.query.order_by(Location.name).all(),
        openers=Opener.query.order_by(Opener.sort_order, Opener.name).all(),
        flat_rates=FlatRateOption.query.order_by(FlatRateOption.sort_order, FlatRateOption.name).all(),
        pricing_rules=PricingRule.query.order_by(PricingRule.sort_order).all(),
        options_by_category=options_by_category,
        category_labels=CATEGORY_LABELS,
        users=User.query.order_by(User.username).all(),
        mileage_settings=MileageSettings.query.first(),
    )


def form_decimal(name: str, default: str = "0") -> Decimal:
    try:
        value = Decimal(request.form.get(name, default))
    except InvalidOperation:
        raise ValueError(f"{name.replace('_', ' ').title()} must be a number.")
    if not value.is_finite() or value < 0:
        raise ValueError(f"{name.replace('_', ' ').title()} cannot be negative.")
    return value


@bp.route("/admin/pricing-rules/save", methods=["POST"])
@admin_required
def save_pricing_rule():
    rule = db.session.get(PricingRule, request.form.get("id", type=int))
    if rule is None:
        flash("Pricing rule not found.", "danger")
        return redirect(url_for("main.admin") + "#pricing-rules")
    try:
        rule.price = form_decimal("price")
        return save_and_redirect("Pricing rule saved.", "#pricing-rules")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("main.admin") + "#pricing-rules")


def save_and_redirect(message: str, anchor: str):
    try:
        db.session.commit()
        flash(message, "success")
    except IntegrityError:
        db.session.rollback()
        flash("That name or value already exists.", "danger")
    return redirect(url_for("main.admin") + anchor)


@bp.route("/admin/installers/save", methods=["POST"])
@admin_required
def save_installer():
    installer_id = request.form.get("id", type=int)
    installer = db.session.get(Installer, installer_id) if installer_id else Installer()
    if installer is None:
        flash("Installer not found.", "danger")
        return redirect(url_for("main.admin") + "#installers")
    try:
        installer.name = request.form.get("name", "").strip()
        if not installer.name:
            raise ValueError("Installer name is required.")
        installer.minimum_sqft = form_decimal("minimum_sqft")
        for field in [
            "standard_0_100", "standard_101_150", "standard_151_200", "standard_201_plus",
            "drum_0_100", "drum_101_150", "drum_151_200", "drum_201_plus",
        ]:
            setattr(installer, field, form_decimal(field))
        installer.active = request.form.get("active") == "on"
        db.session.add(installer)
        return save_and_redirect("Installer rates saved.", "#installers")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("main.admin") + "#installers")


@bp.route("/admin/mileage-settings/save", methods=["POST"])
@admin_required
def save_mileage_settings():
    settings = MileageSettings.query.first() or MileageSettings()
    try:
        band_1_limit = form_decimal("band_1_limit")
        band_2_limit = form_decimal("band_2_limit")
        gdim_start_miles = form_decimal("gdim_start_miles")
        if not (Decimal("0") < band_1_limit < band_2_limit < gdim_start_miles):
            raise ValueError("Mileage breakpoints must increase from the first band through the GDIM start mileage.")
        settings.band_1_limit = band_1_limit
        settings.band_2_limit = band_2_limit
        settings.gdim_start_miles = gdim_start_miles
        settings.gdim_rate = form_decimal("gdim_rate")
        settings.truck_routing_enabled = request.form.get("truck_routing_enabled") == "on"
        truck_fields = {
            "truck_height_feet": "Truck height",
            "truck_width_feet": "Truck width",
            "truck_length_feet": "Truck length",
            "truck_weight_pounds": "Truck loaded weight",
        }
        for field, label in truck_fields.items():
            raw_value = request.form.get(field, "").strip()
            value = form_decimal(field) if raw_value else None
            if settings.truck_routing_enabled and (value is None or value <= 0):
                raise ValueError(f"{label} is required when truck-safe routing is enabled.")
            setattr(settings, field, value)
        db.session.add(settings)
        return save_and_redirect("Mileage rules saved.", "#mileage-rules")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("main.admin") + "#mileage-rules")


@bp.route("/admin/locations/save", methods=["POST"])
@admin_required
def save_location():
    location_id = request.form.get("id", type=int)
    location = db.session.get(Location, location_id) if location_id else Location()
    if location is None:
        flash("Location not found.", "danger")
        return redirect(url_for("main.admin") + "#locations")
    for field in ["name", "address", "city", "state"]:
        value = request.form.get(field, "").strip()
        if not value:
            flash(f"{field.replace('_', ' ').title()} is required.", "danger")
            return redirect(url_for("main.admin") + "#locations")
        setattr(location, field, value)
    location.zip_code = request.form.get("zip_code", "").strip()
    location.active = request.form.get("active") == "on"
    db.session.add(location)
    return save_and_redirect("Location saved.", "#locations")


@bp.route("/admin/openers/save", methods=["POST"])
@admin_required
def save_opener():
    opener_id = request.form.get("id", type=int)
    opener = db.session.get(Opener, opener_id) if opener_id else Opener()
    if opener is None:
        flash("Opener not found.", "danger")
        return redirect(url_for("main.admin") + "#openers")
    try:
        opener.name = request.form.get("name", "").strip()
        if not opener.name:
            raise ValueError("Opener name is required.")
        opener.price = form_decimal("price")
        opener.sort_order = request.form.get("sort_order", 0, type=int)
        opener.active = request.form.get("active") == "on"
        db.session.add(opener)
        return save_and_redirect("Opener saved.", "#openers")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("main.admin") + "#openers")


@bp.route("/admin/flat-rates/save", methods=["POST"])
@admin_required
def save_flat_rate():
    option_id = request.form.get("id", type=int)
    option = db.session.get(FlatRateOption, option_id) if option_id else FlatRateOption()
    if option is None:
        flash("Flat-rate option not found.", "danger")
        return redirect(url_for("main.admin") + "#flat-rates")
    try:
        option.name = request.form.get("name", "").strip()
        if not option.name:
            raise ValueError("Option name is required.")
        option.price = form_decimal("price")
        option.sort_order = request.form.get("sort_order", 0, type=int)
        option.active = request.form.get("active") == "on"
        db.session.add(option)
        return save_and_redirect("Flat-rate option saved.", "#flat-rates")
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("main.admin") + "#flat-rates")


@bp.route("/admin/field-options/save", methods=["POST"])
@admin_required
def save_field_option():
    option_id = request.form.get("id", type=int)
    option = db.session.get(FieldOption, option_id) if option_id else FieldOption()
    if option is None:
        flash("Field option not found.", "danger")
        return redirect(url_for("main.admin") + "#fields")
    category = request.form.get("category", "")
    if category not in CATEGORY_LABELS:
        flash("Invalid field category.", "danger")
        return redirect(url_for("main.admin") + "#fields")
    option.category = category
    option.value = request.form.get("value", "").strip()
    option.sort_order = request.form.get("sort_order", 0, type=int)
    option.active = request.form.get("active") == "on"
    if not option.value:
        flash("Option value is required.", "danger")
        return redirect(url_for("main.admin") + "#fields")
    db.session.add(option)
    return save_and_redirect("Field option saved.", "#fields")


@bp.route("/admin/users/save", methods=["POST"])
@admin_required
def save_user():
    user_id = request.form.get("id", type=int)
    user = db.session.get(User, user_id) if user_id else User()
    if user is None:
        flash("User not found.", "danger")
        return redirect(url_for("main.admin") + "#users")
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")
    role = request.form.get("role", "user")
    if not username:
        flash("Username is required.", "danger")
        return redirect(url_for("main.admin") + "#users")
    if not user_id and len(password) < 12:
        flash("New-user passwords must be at least 12 characters.", "danger")
        return redirect(url_for("main.admin") + "#users")
    user.username = username
    if password:
        if len(password) < 12:
            flash("Passwords must be at least 12 characters.", "danger")
            return redirect(url_for("main.admin") + "#users")
        user.set_password(password)
    if user_id == current_user.id:
        user.role = "admin"
        user.active = True
    else:
        user.role = role if role in {"admin", "user"} else "user"
        user.active = request.form.get("active") == "on"
    db.session.add(user)
    return save_and_redirect("User saved.", "#users")
