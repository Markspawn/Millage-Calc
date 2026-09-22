from garage_tools.models import FlatRateOption, Installer, Opener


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
    expected = [(82.1, 189.00), (145.6, 204.75), (184.5, 236.25), (300.1, 236.25)]
    for miles, total in expected:
        response = logged_in_client.post("/api/calculate", json={
            "installer_id": installer_id,
            "miles": miles,
            "doors": [{"quantity": 1, "width": 9, "height": 7, "pricing_type": "Standard", "opener_quantity": 0, "flat_rate_ids": []}],
        })
        assert response.status_code == 200
        assert response.get_json()["result"]["total"] == total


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
    assert response.get_json()["result"]["total"] == 639.00


def test_admin_page(logged_in_client):
    response = logged_in_client.get("/admin")
    assert response.status_code == 200
    assert b"Installers and mileage rates" in response.data
    assert b"Calculator dropdowns" in response.data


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
    assert b"Installer Component Check Sheet" in response.data
    assert b"Panels - correct size and color" in response.data
    assert b"Hardware boxes - correct size and all parts present" in response.data
    assert b"Install Issues / Missing or Damaged Parts" in response.data
    assert b"Print internal copy" in response.data
    assert b"Print crew copy" in response.data
    assert b"Garage Door Installation Sheet" in response.data
    assert b'class="pricing-only"' in response.data
    assert b'data-copy-type="internal"' in response.data
    assert b"20260922-crew-copy-fix" in response.data
    assert b"applyCopyMode" in response.data
    assert b"setProperty('display', 'none', 'important')" in response.data
    assert response.data.count(b'class="print-sheet') == 2
