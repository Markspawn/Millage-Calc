from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from .models import FlatRateOption, Installer, MileageSettings, Opener, PricingRule


MONEY = Decimal("0.01")
MILE = Decimal("0.1")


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


def calculate_job(payload: dict, *, allow_custom: bool = False) -> dict:
    installer = Installer.query.filter_by(id=payload.get("installer_id"), active=True).first()
    if not installer:
        raise CalculationError("Choose an active installer.")

    miles = decimal_value(payload.get("miles"), "One-way mileage").quantize(MILE, rounding=ROUND_HALF_UP)
    mileage_settings = MileageSettings.query.first()
    if not mileage_settings:
        raise CalculationError("Mileage settings are not configured.")
    band_1_limit = Decimal(str(mileage_settings.band_1_limit))
    band_2_limit = Decimal(str(mileage_settings.band_2_limit))
    gdim_start_miles = Decimal(str(mileage_settings.gdim_start_miles))
    gdim_rate = Decimal(str(mileage_settings.gdim_rate))
    doors = payload.get("doors") or []
    rules = {rule.code: rule for rule in PricingRule.query.all()}
    trip_code = payload.get("trip_fee_code") or ""
    if trip_code not in ("", "dry_run", "service"):
        raise CalculationError("Choose a valid trip fee.")
    custom_description = ""
    custom_total = Decimal("0")
    if "custom_work" in payload:
        if not allow_custom:
            raise CalculationError("You cannot enter custom work payments.")
        custom = payload["custom_work"]
        if not isinstance(custom, dict) or not isinstance(custom.get("description"), str):
            raise CalculationError("Enter a custom work description.")
        custom_description = custom["description"].strip()
        if not 1 <= len(custom_description) <= 200:
            raise CalculationError("Enter a custom work description of 1 to 200 characters.")
        amount = str(custom.get("amount", "")).strip()
        if not re.fullmatch(r"[0-9]{1,7}(?:[.][0-9]{1,2})?", amount):
            raise CalculationError("Enter a custom payment with up to seven digits and two decimal places.")
        custom_total = decimal_value(amount, "Custom payment", Decimal("0.01"))
    if not doors and not trip_code and not custom_total:
        raise CalculationError("Add a door or choose a dry run/service trip.")
    repair_job = (payload.get("job") or {}).get("job_type") == "Repair"
    if trip_code == "dry_run" and any(door.get("work_type", "replacement" if repair_job else "install") == "install" for door in doors):
        raise CalculationError("A dry run cannot include a new installation.")

    line_results = []
    total = Decimal("0")
    total_standard_sqft = Decimal("0")
    total_drum_sqft = Decimal("0")
    install_sqft = Decimal("0")
    service_codes = {"furring", "headers", "faulty_opener", "spring", "panel_set", "panel", "insulation"}

    for index, door in enumerate(doors, start=1):
        quantity = decimal_value(door.get("quantity"), f"Door {index} quantity", Decimal("1"))
        pricing_type = "Drum Door" if door.get("pricing_type") == "Drum Door" else "Standard"
        if door.get("pricing_type") not in ("Standard", "Drum Door", None):
            raise CalculationError(f"Door {index} has an invalid pricing type.")
        work_type = door.get("work_type", "replacement" if repair_job else "install")
        if work_type not in ("install", "replacement"):
            raise CalculationError(f"Door {index} has an invalid work type.")
        if repair_job and work_type == "install":
            raise CalculationError(f"Door {index}: a repair job cannot include a new installation.")
        selected_services = door.get("services") or []
        needs_size = work_type == "install" or any(
            isinstance(service, dict) and service.get("code") in ("panel_set", "insulation")
            for service in selected_services
        )
        raw_width, raw_height = door.get("width"), door.get("height")
        has_width, has_height = raw_width not in (None, ""), raw_height not in (None, "")
        if needs_size or has_width or has_height:
            width = decimal_value(raw_width, f"Door {index} width", Decimal("0.01"))
            height = decimal_value(raw_height, f"Door {index} height", Decimal("0.01"))
        else:
            width = height = Decimal("0")
        red_iron = door.get("red_iron") is True
        sqft = quantity * width * height
        if work_type == "install":
            install_sqft += sqft
        if pricing_type == "Drum Door":
            total_drum_sqft += sqft
        else:
            total_standard_sqft += sqft

        opener_total = Decimal("0")
        opener_price = Decimal("0")
        opener_name = "None"
        opener_qty = decimal_value(door.get("opener_quantity", 0), f"Door {index} opener quantity")
        if door.get("opener_id") and opener_qty:
            opener = Opener.query.filter_by(id=door.get("opener_id"), active=True).first()
            if not opener:
                raise CalculationError(f"Door {index} has an unavailable opener.")
            opener_name = opener.name
            opener_price = Decimal(str(opener.price))
            opener_total = opener_qty * opener_price

        flat_rates = []
        flat_rate_items = []
        flat_total = Decimal("0")
        options = []
        raw_flat_ids = door.get("flat_rate_ids") or []
        if raw_flat_ids:
            try:
                flat_ids = set(int(value) for value in raw_flat_ids)
            except (TypeError, ValueError):
                raise CalculationError(f"Door {index} has an invalid flat-rate option.")
            options = FlatRateOption.query.filter(
                FlatRateOption.id.in_(flat_ids),
                FlatRateOption.active.is_(True),
            ).order_by(FlatRateOption.sort_order, FlatRateOption.name).all()
            if len(options) != len(flat_ids):
                raise CalculationError(f"Door {index} has an unavailable flat-rate option.")
            for option in options:
                flat_rates.append(option.name)
                option_price = Decimal(str(option.price))
                flat_rate_items.append({"name": option.name, "price": float(money(option_price))})
                flat_total += option_price

        if red_iron:
            prefix = "red_drum" if pricing_type == "Drum Door" else "red_standard"
            suffix = "0_100" if miles < band_1_limit else "101_150" if miles < band_2_limit else "151_200" if miles < gdim_start_miles else "201_plus"
            rate = rules[f"{prefix}_{suffix}"].price
        else:
            rate = installer.rate_for(
                pricing_type, float(miles), float(band_1_limit), float(band_2_limit), float(gdim_start_miles),
            )
        installation_total = sqft * rate if work_type == "install" else Decimal("0")
        services = []
        service_total = Decimal("0")
        seen_codes = set()
        for selected in selected_services:
            code = selected.get("code") if isinstance(selected, dict) else None
            if code not in service_codes or code in seen_codes:
                raise CalculationError(f"Door {index} has an invalid or duplicate service option.")
            seen_codes.add(code)
            if code in ("furring", "headers") and any(option.name in ("High Lift", "Pitch Track") for option in options):
                raise CalculationError(f"Door {index}: header/furring work is included with high lift or pitch track.")
            units = decimal_value(selected.get("quantity"), f"Door {index} {code} quantity", Decimal("1"))
            if units != units.to_integral_value():
                raise CalculationError(f"Door {index} {code} quantity must be a whole number.")
            rule = rules[code]
            if rule.basis == "fraction":
                charge = units * width * height * rate * rule.price
            elif rule.basis == "sqft":
                charge = units * width * height * rule.price
            else:
                charge = units * rule.price
            charge = money(charge)
            service_total += charge
            services.append({"name": rule.name, "quantity": int(units), "total": float(charge), "note": rule.note})
        line_total = money(installation_total + opener_total + flat_total + service_total)
        total += line_total
        line_results.append({
            "quantity": display_number(quantity),
            "width": display_number(width) if width else "",
            "height": display_number(height) if height else "",
            "square_feet": float(sqft),
            "pricing_type": pricing_type,
            "work_type": work_type,
            "red_iron": red_iron,
            "rate": float(rate),
            "installation_total": float(money(installation_total)),
            "opener_name": opener_name,
            "opener_quantity": float(opener_qty),
            "opener_price": float(money(opener_price)),
            "opener_total": float(money(opener_total)),
            "flat_rates": flat_rates,
            "flat_rate_items": flat_rate_items,
            "flat_rate_total": float(money(flat_total)),
            "services": services,
            "service_total": float(service_total),
            "line_total": float(line_total),
        })

    actual_sqft = total_standard_sqft + total_drum_sqft
    minimum_adjustment = Decimal("0")
    minimum_sqft = Decimal(str(installer.minimum_sqft or 0))
    if install_sqft and minimum_sqft and install_sqft < minimum_sqft:
        missing_sqft = minimum_sqft - install_sqft
        minimum_rate = Decimal(str(installer.rate_for(
            "Standard",
            float(miles),
            float(band_1_limit),
            float(band_2_limit),
            float(gdim_start_miles),
        )))
        minimum_adjustment = money(missing_sqft * minimum_rate)
        total += minimum_adjustment

    gdim_miles = miles - gdim_start_miles if install_sqft and miles > gdim_start_miles else Decimal("0")
    gdim_total = money(gdim_miles * gdim_rate)
    total += gdim_total
    trip_fee_total = rules[trip_code].price if trip_code else Decimal("0")
    total += trip_fee_total + custom_total

    return {
        "installer": installer.name,
        "miles": float(miles),
        "mileage_band": mileage_band(miles, band_1_limit, band_2_limit, gdim_start_miles),
        "gdim_miles": float(gdim_miles),
        "gdim_rate": float(gdim_rate),
        "gdim_total": float(gdim_total),
        "trip_fee_name": rules[trip_code].name if trip_code else "",
        "trip_fee_note": rules[trip_code].note if trip_code else "",
        "custom_description": custom_description,
        "custom_total": float(custom_total),
        "trip_fee_total": float(trip_fee_total),
        "actual_square_feet": float(actual_sqft),
        "minimum_square_feet": float(minimum_sqft),
        "minimum_adjustment": float(minimum_adjustment),
        "lines": line_results,
        "total": float(money(total)),
    }


def mileage_band(miles: Decimal, band_1_limit: Decimal, band_2_limit: Decimal, gdim_start_miles: Decimal) -> str:
    first = display_number(band_1_limit)
    second = display_number(band_2_limit)
    gdim_start = display_number(gdim_start_miles)
    if miles < band_1_limit:
        return f"Under {first} miles"
    if miles < band_2_limit:
        return f"{first}–{second} miles"
    if miles < gdim_start_miles:
        return f"{second}–{gdim_start} miles"
    return f"{gdim_start}+ miles · GDIM"
