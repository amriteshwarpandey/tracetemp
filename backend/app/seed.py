"""Load a demo fleet with history: python -m app.seed"""

import random
from datetime import timedelta

from sqlalchemy import select

from app.config import settings
from app.core.db import SessionLocal, utcnow
from app.core.security import hash_password
from app.models import Device, Product, Shipment, User
from app.pipeline import find_offline, process_batch
from app.simulator import reading

PASSWORD = "demo-password"
DEMO = "Demo value, not from a real product document"


def seed() -> None:
    if settings.is_production:
        raise SystemExit("The demo accounts have a public password, so they are not created in production.")
    now = utcnow()
    with SessionLocal() as db:
        if db.scalar(select(Product.id).limit(1)):
            print("Demo data is already there.")
            return
        for email, name, role in (
            ("operator", "Meera Iyer", "operator"), ("admin", "Fleet Admin", "admin"), ("viewer", "Quality Team", "viewer"),
        ):  # fmt: skip
            db.add(
                User(
                    email=f"{email}@example.com", name=name, role=role, password_hash=hash_password(PASSWORD)
                )
            )
        vaccine = Product(name="Demo vaccine", min_c=2, max_c=8, allowed_excursion_minutes=30, source=DEMO)
        plasma = Product(
            name="Demo frozen plasma", min_c=-30, max_c=-20, allowed_excursion_minutes=10, source=DEMO
        )
        db.add_all([vaccine, plasma])
        devices = [Device(serial=f"TT-00{i}", label=label) for i, label in enumerate(
            ("Truck MH-12-4471", "Truck MH-14-9023", "Van KA-05-1180", "Truck GJ-01-7764", "Freezer van DL-8-2206"), 1)]  # fmt: skip
        db.add_all(devices)
        db.flush()
        trips = [
            # reference, product, device, route, hours ago it started, hours it lasted, story, shift in minutes
            ("PX-2401", vaccine, 0, ("Pune", "Nagpur"), 74, 13, "steady", 0),
            ("PX-2402", vaccine, 1, ("Mumbai", "Surat"), 60, 7, "door_open", 0),
            ("PX-2405", vaccine, 0, ("Pune", "Hyderabad"), 6, None, "steady", 0),
            ("PX-2406", vaccine, 1, ("Mumbai", "Ahmedabad"), 3, None, "cooling_failure", 0),
            ("PX-2407", vaccine, 2, ("Bengaluru", "Chennai"), 4, None, "door_open", 0),
            ("PX-2408", vaccine, 3, ("Vadodara", "Indore"), 5, None, "steady", 0),
            ("FP-0113", plasma, 4, ("Delhi", "Jaipur"), 4, None, "steady", 0),
        ]
        plans = []
        for reference, product, device, (origin, destination), ago, lasted, story, _ in trips:
            start = now - timedelta(hours=ago)
            db.add(
                Shipment(
                    reference=reference, product_id=product.id, device_id=devices[device].id, origin=origin,
                    destination=destination, started_at=start,
                    ended_at=start + timedelta(hours=lasted) if lasted else None,
                )
            )  # fmt: skip
            silent = 70 if reference == "PX-2408" else 0  # this one stopped sending
            plans.append(
                (
                    devices[device].serial,
                    product.min_c,
                    product.max_c,
                    start,
                    (lasted or ago) * 60 - silent,
                    story,
                )
            )
        db.commit()
    for serial, low, high, start, minutes, story in plans:
        rng = random.Random(f"{serial}{start.hour}")
        rows = [reading(story, m, start + timedelta(minutes=m), low, high, rng) for m in range(0, minutes, 2)]
        for i in range(0, len(rows), 30):
            process_batch(serial, rows[i : i + 30])
    find_offline()
    print(f"Demo fleet loaded. Password for every account: {PASSWORD}")
    print("  operator@example.com, admin@example.com, viewer@example.com")
    print("Run `python -m app.simulator` for live data.")


if __name__ == "__main__":
    seed()
