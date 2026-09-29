from decimal import Decimal

from .extensions import db
from .models import FieldOption, FlatRateOption, Installer, Location, MileageSettings, Opener, PricingRule, User


PRICING_RULES = [
    ("red_standard_0_100", "Red iron sectional · under 100 mi", "4.50", "rate", ""),
    ("red_standard_101_150", "Red iron sectional · 100–150 mi", "4.75", "rate", ""),
    ("red_standard_151_200", "Red iron sectional · 150–205 mi", "5.25", "rate", ""),
    ("red_standard_201_plus", "Red iron sectional · GDIM band", "5.25", "rate", ""),
    ("red_drum_0_100", "Red iron drum · under 100 mi", "5.25", "rate", ""),
    ("red_drum_101_150", "Red iron drum · 100–150 mi", "5.50", "rate", ""),
    ("red_drum_151_200", "Red iron drum · 150–205 mi", "6.00", "rate", ""),
    ("red_drum_201_plus", "Red iron drum · GDIM band", "6.00", "rate", ""),
    ("furring", "Furring out both sides", "25", "flat", "Full boards only; no blocks or post mount covers."),
    ("headers", "Install headers", "25", "flat", "Full boards only. High lift/pitch track header work is already included."),
    ("faulty_opener", "Replace faulty opener", "125", "flat", "Outside installer warranty. Photo, office notification, and manufacturer warranty number required."),
    ("spring", "Replace incorrect/defective spring", "50", "flat", "Manufacturer issue."),
    ("panel_set", "Full set of panels", "0.75", "fraction", "75% of the applicable door installation fee."),
    ("panel", "Swap panel outside installer warranty", "100", "flat", "For example, swap to a glass panel."),
    ("insulation", "Replace/add insulation", "1", "sqft", "Per square foot of door area."),
    ("dry_run", "Dry run", "100", "trip", "Only when job-site conditions prevent installation; verify door, color, track, and parts first."),
    ("service", "Special service trip", "100", "trip", "For a problem not caused by this installer; may be back billed."),
]


def seed_defaults(admin_username: str | None, admin_password: str | None) -> None:
    existing_rules = {rule.code for rule in PricingRule.query.all()}
    for order, (code, name, price, basis, note) in enumerate(PRICING_RULES):
        if code not in existing_rules:
            db.session.add(PricingRule(code=code, name=name, price=Decimal(price), basis=basis, note=note, sort_order=order))
    if admin_username and admin_password and not User.query.filter_by(username=admin_username).first():
        if len(admin_password) < 12:
            raise RuntimeError("ADMIN_PASSWORD must be at least 12 characters.")
        user = User(username=admin_username, role="admin", active=True)
        user.set_password(admin_password)
        db.session.add(user)

    if not Location.query.first():
        locations = [
            ("Summertown, TN", "189 Progress Drive", "Hohenwald", "Tennessee", "38462"),
            ("Hayden, AL", "7760 County Hwy. 5", "Hayden", "Alabama", "35079"),
            ("Hopkinsville, KY", "3735 Prosperity Ln.", "Hopkinsville", "Kentucky", "42240"),
            ("Morristown, TN", "4622 Inka Hwy", "Morristown", "Tennessee", "37813"),
        ]
        for name, address, city, state, zip_code in locations:
            db.session.add(Location(name=name, address=address, city=city, state=state, zip_code=zip_code))

    if not MileageSettings.query.first():
        db.session.add(MileageSettings(
            band_1_limit=Decimal("100.0"),
            band_2_limit=Decimal("150.0"),
            gdim_start_miles=Decimal("205.0"),
            gdim_rate=Decimal("6.00"),
        ))

    if not Installer.query.first():
        normal_names = [
            "Jonathan Baker", "Caleb Guidroz", "Emilio Mendoza", "Tom Martin",
            "Adam Martin", "Chandler Blood", "Ryan Clough", "Mark Stephens",
            "Joseph Wolford", "Will Barrett", "Carmen Sharp", "Grant Baker",
            "Jonathan Porter (JP)", "Travis Unruh", "Tays Robertson",
        ]
        defaults = dict(
            standard_0_100=Decimal("3.00"), standard_101_150=Decimal("3.25"),
            standard_151_200=Decimal("3.75"), standard_201_plus=Decimal("3.75"),
            drum_0_100=Decimal("3.75"), drum_101_150=Decimal("4.00"),
            drum_151_200=Decimal("4.50"), drum_201_plus=Decimal("4.50"),
        )
        for name in normal_names:
            db.session.add(Installer(name=name, minimum_sqft=0, **defaults))
        db.session.add(Installer(name="KY-Assign Installer", minimum_sqft=100, **defaults))
        db.session.add(Installer(
            name="Red Iron install", minimum_sqft=0,
            standard_0_100=Decimal("4.50"), standard_101_150=Decimal("4.75"),
            standard_151_200=Decimal("5.25"), standard_201_plus=Decimal("5.25"),
            drum_0_100=Decimal("5.25"), drum_101_150=Decimal("5.50"),
            drum_151_200=Decimal("6.00"), drum_201_plus=Decimal("6.00"),
        ))

    if not Opener.query.first():
        openers = [
            ("GENIE CHAIN DRIVE", "175"), ("MJ LIFT MASTER", "225"),
            ("CHAIN DRIVE LIFT MASTER", "175"), ("98022 JACK SHAFT LIFT MASTER", "125"),
            ("TROLLEY MOTOR", "600"), ("GENIE JACKSHAFT", "125"),
            ("LIFTMASTER 98032", "225"), ("EASY ROLLER 14 DRUM", "125"),
            ("HERO DRUM", "225"), ("DUAL TROLLEY MOTOR", "750"),
            ("LIFT MASTER 98032-KY", "125"),
        ]
        for order, (name, price) in enumerate(openers):
            db.session.add(Opener(name=name, price=Decimal(price), sort_order=order))

    if not FlatRateOption.query.first():
        for order, name in enumerate(["High Lift", "Low Headroom", "Pitch Track", "Full View Door"]):
            db.session.add(FlatRateOption(name=name, price=Decimal("100"), sort_order=order))

    if not FieldOption.query.first():
        values = {
            "door_style": ["Standard Short Raised Panel", "Long Raised Panel", "Short Grooved Panel", "Long Grooved Panel", "Short Recessed Panel", "Long Recessed Panel", "Cross Buck Panel", "Commercial Rib", "Flush Panel", "Full View Glass", "Drum Door", "Wood Overlay"],
            "color": ["White", "Drift Wood", "Golden Oak", "Mahogany", "Walnut", "Light Gray", "Charcoal", "Terratone", "Dark Brown/Bronze", "Black", "Brown", "Almond/Ivory", "Desert Tan/Stone", "Sand/Clay"],
            "insulation": ["Non-Insulated", "Vinyl Back", "Steel Back"],
            "window": ["None", "Plane", "Grid"],
            "job_type": ["New Install", "Repair", "Garage Door Take Down"],
            "return_day": ["None", "2nd Day", "3rd Day", "4th Day"],
            "truss_type": ["Wood", "Steel", "Unknown"],
            "door_placement": ["End", "Side", "Unknown"],
        }
        for category, options in values.items():
            for order, value in enumerate(options):
                db.session.add(FieldOption(category=category, value=value, sort_order=order))

    db.session.commit()
