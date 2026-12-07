from unittest.mock import Mock, patch

from garage_tools.models import FlatRateOption, Installer, Location, MileageSettings, Opener, PricingRule


def test_login_required(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


def test_seeded_admin_can_open_calculator(logged_in_client):
    response = logged_in_client.get("/")
    assert response.status_code == 200
    assert b"Installer pricing sheet" in response.data
    assert b"Hopkinsville, KY" in response.data


def test_verified_mileage_bands(app, logged_in_client):
    with app.app_context():
        installer = Installer.query.filter_by(name="Adam Martin").one()
        installer_id = installer.id
    expected = [
        (99.9, 189.00, "Under 100 miles"),
        (100.0, 204.75, "100–150 miles"),
        (149.9, 204.75, "100–150 miles"),
        (150.0, 236.25, "150–205 miles"),
        (204.9, 236.25, "150–205 miles"),
        (205.0, 236.25, "205+ miles · GDIM"),
    ]
    for miles, total, band in expected:
        response = logged_in_client.post("/api/calculate", json={
            "installer_id": installer_id,
            "miles": miles,
            "doors": [{"quantity": 1, "width": 9, "height": 7, "pricing_type": "Standard", "opener_quantity": 0, "flat_rate_ids": []}],
        })
        assert response.status_code == 200
        result = response.get_json()["result"]
        assert result["total"] == total
        assert result["mileage_band"] == band


def test_mileage_rounds_to_tenth(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 99.94,
        "doors": [{"quantity": 1, "width": 9, "height": 7, "pricing_type": "Standard", "opener_quantity": 0, "flat_rate_ids": []}],
    })
    result = response.get_json()["result"]
    assert result["miles"] == 99.9
    assert result["mileage_band"] == "Under 100 miles"


def test_gdim_charges_only_excess_miles(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 208.4,
        "doors": [{"quantity": 1, "width": 9, "height": 7, "pricing_type": "Standard", "opener_quantity": 0, "flat_rate_ids": []}],
    })
    result = response.get_json()["result"]
    assert result["gdim_miles"] == 3.4
    assert result["gdim_rate"] == 5.5
    assert result["gdim_total"] == 18.70


def test_zero_miles_uses_local_rate(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 0,
        "doors": [{"quantity": 1, "width": 9, "height": 7, "pricing_type": "Standard", "opener_quantity": 0, "flat_rate_ids": []}],
    })
    assert response.get_json()["result"]["total"] == 189.00


def test_minimum_square_foot_rule(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="KY-Assign Installer").one().id
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 3.8,
        "doors": [{"quantity": 1, "width": 9, "height": 7, "pricing_type": "Standard", "opener_quantity": 0, "flat_rate_ids": []}],
    })
    result = response.get_json()["result"]
    assert result["total"] == 300.00
    assert result["minimum_adjustment"] == 111.00


def test_openers_and_flat_rates(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
        opener_id = Opener.query.filter_by(name="GENIE CHAIN DRIVE").one().id
        flat_id = FlatRateOption.query.filter_by(name="High Lift").one().id
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 82.1,
        "doors": [{"quantity": 1, "width": 9, "height": 7, "pricing_type": "Standard", "opener_quantity": 2, "opener_id": opener_id, "flat_rate_ids": [flat_id]}],
    })
    result = response.get_json()["result"]
    assert result["total"] == 639.00
    assert result["lines"][0]["opener_price"] == 175.00
    assert result["lines"][0]["opener_total"] == 350.00
    assert result["lines"][0]["flat_rate_items"] == [{"name": "High Lift", "price": 100.00}]


def test_admin_page(logged_in_client):
    response = logged_in_client.get("/admin")
    assert response.status_code == 200
    assert b"Installers and mileage rates" in response.data
    assert b"Calculator dropdowns" in response.data
    assert b"Mileage and GDIM rules" in response.data
    assert b"GDIM per loaded mile" in response.data


def test_admin_can_update_mileage_rules(app, logged_in_client):
    response = logged_in_client.post("/admin/mileage-settings/save", data={
        "band_1_limit": "95.0",
        "band_2_limit": "145.0",
        "gdim_start_miles": "210.0",
        "gdim_rate": "7.25",
    })
    assert response.status_code == 302
    with app.app_context():
        settings = MileageSettings.query.one()
        assert float(settings.band_1_limit) == 95.0
        assert float(settings.band_2_limit) == 145.0
        assert float(settings.gdim_start_miles) == 210.0
        assert float(settings.gdim_rate) == 7.25


def test_admin_can_enable_truck_routing(app, logged_in_client):
    response = logged_in_client.post("/admin/mileage-settings/save", data={
        "band_1_limit": "100", "band_2_limit": "150",
        "gdim_start_miles": "205", "gdim_rate": "6",
        "truck_routing_enabled": "on", "truck_height_feet": "13.5",
        "truck_width_feet": "8.5", "truck_length_feet": "65",
        "truck_weight_pounds": "80000",
    })
    assert response.status_code == 302
    with app.app_context():
        settings = MileageSettings.query.one()
        assert settings.truck_routing_enabled is True
        assert float(settings.truck_height_feet) == 13.5


def test_distance_uses_admin_truck_profile(app, logged_in_client):
    with app.app_context():
        settings = MileageSettings.query.one()
        settings.truck_routing_enabled = True
        settings.truck_height_feet = 13.5
        settings.truck_width_feet = 8.5
        settings.truck_length_feet = 65
        settings.truck_weight_pounds = 80000
        location_id = Location.query.first().id
        from garage_tools.extensions import db
        db.session.commit()
    app.config["GOOGLE_MAPS_API_KEY"] = "test-key"
    fake_response = Mock()
    fake_response.raise_for_status.return_value = None
    fake_response.json.return_value = {"routes": [{"distanceMeters": 160934.4}]}
    with patch("garage_tools.routes.requests.post", return_value=fake_response) as post:
        response = logged_in_client.post("/api/distance", json={
            "location_id": location_id, "street": "100 Main St",
            "city": "Nashville", "state": "TN", "zip_code": "37201",
        })
    assert response.status_code == 200
    assert response.get_json()["route_type"] == "truck"
    vehicle = post.call_args.kwargs["json"]["routeModifiers"]["vehicleInfo"]
    assert vehicle == {
        "totalHeightMm": "4115", "totalWidthMm": "2591",
        "totalLengthMm": "19812", "totalWeightKg": "36287",
    }


def test_admin_rate_change_updates_calculation(app, logged_in_client):
    with app.app_context():
        installer = Installer.query.filter_by(name="Adam Martin").one()
        installer_id = installer.id
    response = logged_in_client.post("/admin/installers/save", data={
        "id": installer_id,
        "name": "Adam Martin",
        "minimum_sqft": "0",
        "standard_0_100": "4.00",
        "standard_101_150": "3.25",
        "standard_151_200": "3.75",
        "standard_201_plus": "3.75",
        "drum_0_100": "3.75",
        "drum_101_150": "4.00",
        "drum_151_200": "4.50",
        "drum_201_plus": "4.50",
        "active": "on",
    })
    assert response.status_code == 302
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 25,
        "doors": [{"quantity": 1, "width": 9, "height": 7, "pricing_type": "Standard", "opener_quantity": 0, "flat_rate_ids": []}],
    })
    assert response.get_json()["result"]["total"] == 252.00


def test_print_preview_recalculates_server_side(app, logged_in_client):
    import json

    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
    payload = {
        "installer_id": installer_id,
        "miles": 82.1,
        "job": {"customer_name": "John Doe", "invoice": "TEST-PRINT"},
        "doors": [{
            "quantity": 1, "width": 9, "height": 7,
            "door_style": "Standard Short Raised Panel", "pricing_type": "Standard",
            "color": "White", "insulation": "Non-Insulated", "window": "None",
            "opener_quantity": 0, "flat_rate_ids": [],
        }],
    }
    response = logged_in_client.post("/print-preview", data={"payload": json.dumps(payload)})
    assert response.status_code == 200
    assert b"John Doe" in response.data
    assert b"$189.00" in response.data
    assert b"Warehouse &amp; Installer Check Sheet" in response.data
    assert b"STM invoice number" in response.data
    assert b"Today's date" in response.data
    for item in (
        b"Door panels", b"Quantity, size, color, insulation, glass, and brand",
        b"Springs", b"Quantity and size for each door",
        b"Vertical tracks", b"Horizontal tracks", b"radius, length, and thickness",
        b"Shaft", b"Struts", b"Opener and accessories", b"brand, style, and accessories",
        b"Hardware boxes", b"extra hardware for specialty track", b"Punch angle",
        b"Weatherstrip", b"Quantity, color, and length",
        b"Warehouse signature", b"Installer signature",
    ):
        assert item in response.data
    assert response.data.count(b'class="check-box"') == 20
    assert b"Install Issues / Missing or Damaged Parts" in response.data
    assert b"Print internal copy" in response.data
    assert b"Print crew copy" in response.data
    assert b"Garage Door Installation Sheet" in response.data
    assert b"pricing-breakdown pricing-only internal-copy-only" in response.data
    assert b'data-copy-type="internal"' in response.data
    assert b"20260929-paradigm-total" in response.data
    assert response.data.count(b'class="customer-invoice-total"') == 1
    total_field = response.data.split(b'class="customer-invoice-total"', 1)[1].split(b'</section>', 1)[0]
    assert b"Paradigm invoice total" in total_field
    assert b"(customer's job total)" in total_field
    assert b'class="handwrite-rule"' in total_field
    assert b"pricing-only" not in total_field  # Visible in both internal and crew copies.
    assert b"size: letter portrait" in response.data
    assert b"applyCopyMode" in response.data
    assert b"setProperty('display', 'none', 'important')" in response.data
    assert response.data.count(b'class="print-sheet') == 2


def test_internal_print_itemizes_prices_and_prints_concrete(app, logged_in_client):
    import json

    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
        opener_id = Opener.query.filter_by(name="GENIE CHAIN DRIVE").one().id
        flat_id = FlatRateOption.query.filter_by(name="High Lift").one().id
    payload = {
        "installer_id": installer_id,
        "miles": 82.1,
        "job": {
            "customer_name": "John Doe",
            "invoice": "DETAIL-PRINT",
            "concrete": "Yes",
        },
        "doors": [{
            "quantity": 1, "width": 9, "height": 7,
            "door_style": "Standard Short Raised Panel", "pricing_type": "Standard",
            "color": "White", "insulation": "Non-Insulated", "window": "None",
            "opener_quantity": 2, "opener_id": opener_id, "flat_rate_ids": [flat_id],
        }],
    }
    response = logged_in_client.post("/print-preview", data={"payload": json.dumps(payload)})
    assert response.status_code == 200
    assert b"Concrete" in response.data
    assert b"Yes" in response.data
    assert b"pricing-breakdown pricing-only internal-copy-only" in response.data
    assert b"Standard installation" in response.data
    assert b"63.0 sq. ft. \xc3\x97 $3.00 = $189.00" in response.data
    assert b"2 \xc3\x97 $175.00 each = $350.00" in response.data
    assert b"High Lift add-on" in response.data
    assert b"$100.00" in response.data
    assert b"$639.00" in response.data


def test_red_iron_is_per_door_and_uses_current_gdim(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 205,
        "doors": [{"quantity": 1, "width": 10, "height": 10, "pricing_type": "Drum Door", "red_iron": True},
                  {"quantity": 1, "width": 10, "height": 10, "pricing_type": "Standard"}],
    })
    result = response.get_json()["result"]
    assert [line["rate"] for line in result["lines"]] == [6.00, 3.75]
    assert result["gdim_total"] == 0.00
    assert result["total"] == 975.00


def test_replacement_work_and_trip_only(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="KY-Assign Installer").one().id
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 205,
        "doors": [{"quantity": 1, "width": 10, "height": 10, "work_type": "replacement",
                   "services": [{"code": "panel_set", "quantity": 1}, {"code": "insulation", "quantity": 1},
                                {"code": "spring", "quantity": 2}]}],
    })
    result = response.get_json()["result"]
    assert result["lines"][0]["installation_total"] == 0
    assert result["lines"][0]["service_total"] == 481.25  # 281.25 + 100 + 100
    assert result["minimum_adjustment"] == 0
    assert result["gdim_total"] == 0
    assert result["total"] == 481.25
    response = logged_in_client.post("/api/calculate", json={
        "installer_id": installer_id, "miles": 250, "doors": [], "trip_fee_code": "dry_run",
    })
    assert response.get_json()["result"]["total"] == 100


def test_flat_repair_without_dimensions_omits_install_charges(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="KY-Assign Installer").one().id
    payload = {
        "installer_id": installer_id, "miles": 205,
        "job": {"job_type": "Repair"},
        "doors": [{"quantity": 1, "width": "", "height": "",
                   "services": [{"code": "spring", "quantity": 2}]}],
    }
    response = logged_in_client.post("/api/calculate", json=payload)
    assert response.status_code == 200
    result = response.get_json()["result"]
    assert result["total"] == 100.00
    assert result["lines"][0]["work_type"] == "replacement"
    assert result["lines"][0]["width"] == result["lines"][0]["height"] == ""
    assert result["lines"][0]["installation_total"] == 0
    assert result["minimum_adjustment"] == result["gdim_total"] == 0

    payload["doors"][0]["work_type"] = "install"
    response = logged_in_client.post("/api/calculate", json=payload)
    assert response.status_code == 400
    assert "repair job cannot include a new installation" in response.get_json()["error"]


def test_repair_requires_both_dimensions_for_size_based_work(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
    payload = {
        "installer_id": installer_id, "miles": 10,
        "job": {"job_type": "Repair"},
        "doors": [{"quantity": 1, "work_type": "replacement", "services": [{"code": "panel_set", "quantity": 1}]}],
    }
    response = logged_in_client.post("/api/calculate", json=payload)
    assert response.status_code == 400
    assert "Door 1 width" in response.get_json()["error"]
    payload["doors"][0]["width"] = 9
    response = logged_in_client.post("/api/calculate", json=payload)
    assert response.status_code == 400
    assert "Door 1 height" in response.get_json()["error"]
    payload["doors"][0]["height"] = 7
    response = logged_in_client.post("/api/calculate", json=payload)
    assert response.status_code == 200
    assert response.get_json()["result"]["lines"][0]["installation_total"] == 0


def test_flat_repair_prints_without_size_or_install_price(app, logged_in_client):
    import json

    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
    payload = {
        "installer_id": installer_id, "miles": 12,
        "job": {"job_type": "Repair", "invoice": "REPAIR-NO-SIZE"},
        "doors": [{"quantity": 1, "width": "", "height": "", "work_type": "replacement",
                   "services": [{"code": "spring", "quantity": 1}]}],
    }
    response = logged_in_client.post("/print-preview", data={"payload": json.dumps(payload)})
    assert response.status_code == 200
    assert b"Not needed" in response.data
    assert b"REPAIR-NO-SIZE" in response.data
    assert b"installation</span>" not in response.data
    assert b"Replace incorrect/defective spring" in response.data


def test_admin_service_rate_and_no_double_header_charge(app, logged_in_client):
    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
        rule_id = PricingRule.query.filter_by(code="spring").one().id
        high_lift_id = FlatRateOption.query.filter_by(name="High Lift").one().id
    assert logged_in_client.post("/admin/pricing-rules/save", data={"id": rule_id, "price": "65"}).status_code == 302
    door = {"quantity": 1, "width": 9, "height": 7, "work_type": "replacement",
            "services": [{"code": "spring", "quantity": 2}]}
    payload = {"installer_id": installer_id, "miles": 12, "doors": [door]}
    assert logged_in_client.post("/api/calculate", json=payload).get_json()["result"]["total"] == 130
    door["flat_rate_ids"] = [high_lift_id]
    door["services"] = [{"code": "headers", "quantity": 1}]
    response = logged_in_client.post("/api/calculate", json=payload)
    assert response.status_code == 400
    assert "included" in response.get_json()["error"]
    door["services"] = [{"code": "loaded_mile", "quantity": 1}]
    assert logged_in_client.post("/api/calculate", json=payload).status_code == 400


def test_service_print_breakdown_and_dry_run_validation(app, logged_in_client):
    import json
    with app.app_context():
        installer_id = Installer.query.filter_by(name="Adam Martin").one().id
    payload = {"installer_id": installer_id, "miles": 15, "trip_fee_code": "service",
               "job": {"invoice": "REPAIR-1"},
               "doors": [{"quantity": 1, "width": 9, "height": 7, "work_type": "replacement",
                          "services": [{"code": "panel", "quantity": 1}]}]}
    response = logged_in_client.post("/print-preview", data={"payload": json.dumps(payload)})
    assert response.status_code == 200
    assert b"Swap panel outside installer warranty" in response.data
    assert b"Special service trip" in response.data
    assert b"pricing-breakdown pricing-only internal-copy-only" in response.data
    payload["trip_fee_code"] = "dry_run"
    payload["doors"][0]["work_type"] = "install"
    assert logged_in_client.post("/api/calculate", json=payload).status_code == 400


def test_custom_work_permissions_and_payment(app, logged_in_client, monkeypatch):
    import json
    with app.app_context():
        installer = Installer.query.filter_by(name="Adam Martin").one().id
    client = logged_in_client
    custom = {"description": "Trim <opening>", "amount": "125.25"}
    job = {"installer_id": installer, "miles": 208.4, "doors": [], "custom_work": custom}
    monkeypatch.setenv("CUSTOM_WORK_USERNAME", "someone-else")
    assert b'id="custom-amount"' not in client.get("/").data
    assert client.post("/api/calculate", json=job).status_code == 400
    assert client.post("/print-preview", data={"payload": json.dumps(job)}).status_code == 302
    monkeypatch.setenv("CUSTOM_WORK_USERNAME", "admin")
    assert b'id="custom-amount"' in client.get("/").data
    result = client.post("/api/calculate", json=job).get_json()["result"]
    assert result["total"] == 125.25 and result["gdim_total"] == 0
    sheet = client.post("/print-preview", data={"payload": json.dumps(job)}).data
    assert b"Trim &lt;opening&gt;" in sheet
    assert b'class="pricing-only"> \xc2\xb7 $125.25' in sheet
    job["doors"] = [{"quantity": 1, "width": 10, "height": 10}] * 2
    base = client.post("/api/calculate", json={k: v for k, v in job.items() if k != "custom_work"}).get_json()["result"]
    mixed = client.post("/api/calculate", json=job).get_json()["result"]
    assert mixed["total"] == base["total"] + 125.25
    assert mixed["gdim_total"] == base["gdim_total"] == 18.70
    for amount in ("0", "-12", "1.005", "NaN", "1e8", ""):
        custom["amount"] = amount
        assert client.post("/api/calculate", json=job).status_code == 400


def test_designated_standard_user_has_no_admin_access(app, logged_in_client, monkeypatch):
    import json
    from garage_tools.extensions import db
    from garage_tools.models import User

    with app.app_context():
        user = User.query.filter_by(username="admin").one()
        user.username = "operator"
        user.role = "user"
        installer = Installer.query.first().id
        db.session.commit()
    job = {"installer_id": installer, "miles": 0, "doors": [],
           "custom_work": {"description": "Trim opening", "amount": "45.25"}}
    client = logged_in_client
    monkeypatch.setenv("CUSTOM_WORK_USERNAME", "operator")
    assert client.get("/admin").status_code == 302
    assert b'id="custom-amount"' in client.get("/").data
    assert client.post("/api/calculate", json=job).get_json()["result"]["total"] == 45.25
    assert b"$45.25" in client.post("/print-preview", data={"payload": json.dumps(job)}).data
    for other in ("", "Operator", "someone-else"):
        monkeypatch.setenv("CUSTOM_WORK_USERNAME", other)
        assert b'id="custom-amount"' not in client.get("/").data
        assert client.post("/api/calculate", json=job).status_code == 400
        assert client.post("/print-preview", data={"payload": json.dumps(job)}).status_code == 302
