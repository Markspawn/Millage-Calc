from __future__ import annotations

from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .models import FlatRateOption, Installer, Opener


MONEY = Decimal("0.01")


class CalculationError(ValueError):
    pass


def decimal_value(value, label: str, minimum: Decimal = Decimal("0")) -> Decimal:
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise CalculationError(f"{label} must be a number.")
    if not number.is_finite() or number < minimum:
        raise CalculationError(f"{label} must be at least {minimum}.")
    return number


def money(value: Decimal) -> Decimal:
    return value.quantize(MONEY, rounding=ROUND_HALF_UP)


def display_number(value: Decimal) -> str:
    rendered = format(value, "f")
    if "." in rendered:
        rendered = rendered.rstrip("0").rstrip(".")
    return rendered


def calculate_job(payload: dict) -> dict:
    installer = Installer.query.filter_by(id=payload.get("installer_id"), active=True).first()
    if not installer:
        raise CalculationError("Choose an active installer.")

    miles = decimal_value(payload.get("miles"), "One-way mileage")
    doors = payload.get("doors") or []
    if not doors:
        raise CalculationError("Add at least one door.")

    line_results = []
    total = Decimal("0")
    total_standard_sqft = Decimal("0")
    total_drum_sqft = Decimal("0")

    for index, door in enumerate(doors, start=1):
        quantity = decimal_value(door.get("quantity"), f"Door {index} quantity", Decimal("1"))
        width = decimal_value(door.get("width"), f"Door {index} width", Decimal("0.01"))
        height = decimal_value(door.get("height"), f"Door {index} height", Decimal("0.01"))
        pricing_type = "Drum Door" if door.get("pricing_type") == "Drum Door" else "Standard"
        sqft = quantity * width * height
        if pricing_type == "Drum Door":
            total_drum_sqft += sqft
        else:
            total_standard_sqft += sqft

        opener_total = Decimal("0")
        opener_name = "None"
        opener_qty = decimal_value(door.get("opener_quantity", 0), f"Door {index} opener quantity")
        if door.get("opener_id") and opener_qty:
            opener = Opener.query.filter_by(id=door.get("opener_id"), active=True).first()
            if not opener:
                raise CalculationError(f"Door {index} has an unavailable opener.")
            opener_name = opener.name
            opener_total = opener_qty * opener.price

        flat_rates = []
        flat_total = Decimal("0")
        raw_flat_ids = door.get("flat_rate_ids") or []
        if raw_flat_ids:
            try:
                flat_ids = set(int(value) for value in raw_flat_ids)
            except (TypeError, ValueError):
                raise CalculationError(f"Door {index} has an invalid flat-rate option.")
            options = FlatRateOption.query.filter(FlatRateOption.id.in_(flat_ids), FlatRateOption.active.is_(True)).all()
            if len(options) != len(flat_ids):
                raise CalculationError(f"Door {index} has an unavailable flat-rate option.")
            for option in options:
                flat_rates.append(option.name)
                flat_total += option.price

        rate = Decimal(str(installer.rate_for(pricing_type, float(miles))))
        installation_total = sqft * rate
        line_total = money(installation_total + opener_total + flat_total)
        total += line_total
        line_results.append({
            "quantity": display_number(quantity),
            "width": display_number(width),
            "height": display_number(height),
            "square_feet": float(sqft),
            "pricing_type": pricing_type,
            "rate": float(rate),
            "installation_total": float(money(installation_total)),
            "opener_name": opener_name,
            "opener_quantity": float(opener_qty),
            "opener_total": float(money(opener_total)),
            "flat_rates": flat_rates,
            "flat_rate_total": float(money(flat_total)),
            "line_total": float(line_total),
        })

    actual_sqft = total_standard_sqft + total_drum_sqft
    minimum_adjustment = Decimal("0")
    minimum_sqft = Decimal(str(installer.minimum_sqft or 0))
    if minimum_sqft and actual_sqft < minimum_sqft:
        missing_sqft = minimum_sqft - actual_sqft
        minimum_rate = Decimal(str(installer.rate_for("Standard", float(miles))))
        minimum_adjustment = money(missing_sqft * minimum_rate)
        total += minimum_adjustment

    return {
        "installer": installer.name,
        "miles": float(miles),
        "mileage_band": mileage_band(float(miles)),
        "actual_square_feet": float(actual_sqft),
        "minimum_square_feet": float(minimum_sqft),
        "minimum_adjustment": float(minimum_adjustment),
        "lines": line_results,
        "total": float(money(total)),
    }


def mileage_band(miles: float) -> str:
    if miles <= 100:
        return "0–100 miles"
    if miles <= 150:
        return "101–150 miles"
    if miles <= 200:
        return "151–200 miles"
    return "201+ miles"
