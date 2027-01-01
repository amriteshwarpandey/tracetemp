from datetime import timedelta

import pytest
from starlette.websockets import WebSocketDisconnect

from app.core.db import utcnow
from app.core.security import COOKIE
from app.pipeline import process_batch
from app.signing import device_key
from app.tasks import deliver_alert

V1 = "/api/v1"
VACCINE = {"name": "V", "min_c": 2, "max_c": 8, "allowed_excursion_minutes": 30, "source": "SOP-12"}


@pytest.fixture
def people(make_user):
    return {r: make_user(f"{r}@example.com", r)[1] for r in ("pending", "viewer", "operator", "admin")}


@pytest.fixture
def running(client, people):
    product = client.post(f"{V1}/products", json=VACCINE, headers=people["admin"]).json()
    device = client.post(f"{V1}/devices", json={"serial": "TT-700"}, headers=people["admin"]).json()
    start = (utcnow() - timedelta(hours=3)).replace(microsecond=0)
    body = {"reference": "S/1", "product_id": product["id"], "device_id": device["id"], "origin": "A",
            "destination": "B", "started_at": start.isoformat()}  # fmt: skip
    shipment = client.post(f"{V1}/shipments", json=body, headers=people["operator"])
    assert shipment.status_code == 201
    return shipment.json() | {"start": start, "body": body}


def feed(start, values, step=5):
    process_batch("TT-700", [{"ts": (start + timedelta(minutes=i * step)).isoformat(), "temperature": v, "humidity": 50}
                             for i, v in enumerate(values)])  # fmt: skip


def test_roles(client, people):
    for path in ("devices", "products", "shipments", "alerts", "overview"):
        assert client.get(f"{V1}/{path}", headers=people["pending"]).status_code == 403
        assert client.get(f"{V1}/{path}", headers=people["viewer"]).status_code == 200
    assert client.post(f"{V1}/products", json=VACCINE, headers=people["operator"]).status_code == 403
    assert client.get(f"{V1}/users", headers=people["operator"]).status_code == 403

    users = {u["role"]: u["id"] for u in client.get(f"{V1}/users", headers=people["admin"]).json()}
    assert (
        client.put(
            f"{V1}/users/{users['pending']}/role", json={"role": "viewer"}, headers=people["admin"]
        ).status_code
        == 200
    )
    assert client.get(f"{V1}/devices", headers=people["pending"]).status_code == 200
    assert (
        client.put(
            f"{V1}/users/{users['admin']}/role", json={"role": "viewer"}, headers=people["admin"]
        ).status_code
        == 409
    )


def test_shipment_rules(client, people, running):
    again = client.post(
        f"{V1}/shipments", json=running["body"] | {"reference": "S/2"}, headers=people["operator"]
    )
    assert again.status_code == 409
    bad = client.post(f"{V1}/products", json=VACCINE | {"name": "X", "min_c": 9}, headers=people["admin"])
    assert bad.status_code == 422


def test_device_keys(client, people):
    device = client.post(f"{V1}/devices", json={"serial": "TT-701"}, headers=people["admin"]).json()
    assert device["key"] == device_key("TT-701", 1)
    rotated = client.post(f"{V1}/devices/{device['id']}/rotate-key", headers=people["admin"]).json()
    assert rotated["key"] not in (device["key"], None)
    assert "key" not in client.get(f"{V1}/devices", headers=people["admin"]).json()[0]
    off = client.post(f"{V1}/devices/{device['id']}/deactivate", headers=people["admin"]).json()
    assert off["is_active"] is False
    assert client.post(f"{V1}/devices/{device['id']}/explode", headers=people["admin"]).status_code == 404


def test_report_and_series(client, people, running):
    values = [5.0] * 10 + [9.0] * 3 + [5.1] * 10
    feed(running["start"], values)
    url, auth = f"{V1}/shipments/{running['id']}", people["viewer"]
    report = client.get(f"{url}/report", headers=auth).json()
    assert report["verdict"] == "within_limits"  # 15 minutes outside, 30 are allowed
    assert report["minutes_outside"] == 15 and report["max_c"] == 9
    assert 5.0 < report["mean_kinetic_c"] < 9.0
    assert report["limits"]["source"] == "SOP-12"

    small = client.get(f"{url}/series?points=20", headers=auth).json()
    assert len(small["points"]) <= 21
    assert max(p["max"] for p in small["points"]) == 9  # the peak survives the reduction

    later = running["start"] + timedelta(minutes=5 * len(values) + 40)
    process_batch("TT-700", [{"ts": later.isoformat(), "temperature": 5.0}])
    report = client.get(f"{url}/report", headers=auth).json()
    assert report["verdict"] == "needs_review" and report["gaps"][0]["minutes"] == 45

    csv = client.get(f"{url}/readings.csv", headers=auth)
    assert csv.text.count("\n") == len(values) + 2
    assert 'filename="S_1.csv"' in csv.headers["content-disposition"]


def test_finish_closes_alerts_and_late_data_still_counts(client, people, running):
    feed(running["start"], [5, 9, 9])
    alert = client.get(f"{V1}/alerts", headers=people["viewer"]).json()[0]
    assert client.post(f"{V1}/alerts/{alert['id']}/acknowledge", headers=people["viewer"]).status_code == 403
    assert client.post(f"{V1}/alerts/{alert['id']}/acknowledge", headers=people["operator"]).json()[
        "acknowledged_at"
    ]
    url = f"{V1}/shipments/{running['id']}"
    assert client.post(f"{url}/finish", headers=people["operator"]).json()["ended_at"]
    assert client.post(f"{url}/finish", headers=people["operator"]).status_code == 409
    assert client.get(f"{V1}/alerts", headers=people["viewer"]).json() == []
    process_batch(
        "TT-700", [{"ts": (running["start"] + timedelta(minutes=7)).isoformat(), "temperature": 11}]
    )
    assert client.get(f"{url}/excursions", headers=people["viewer"]).json()[0]["peak_c"] == 11


def test_live_feed_needs_a_session(client, people, running):
    with pytest.raises(WebSocketDisconnect), client.websocket_connect(f"{V1}/ws"):
        pass
    client.cookies.set(COOKIE, people["viewer"]["Authorization"].split()[1])
    with client.websocket_connect(f"{V1}/ws") as ws:
        feed(running["start"], [9.0])
        assert ws.receive_json()["temperature"] == 9.0
        assert ws.receive_json()["type"] == "alert"


def test_alerts_leave_the_dashboard_when_configured(client, people, running, monkeypatch):
    from app import tasks

    sent = []
    monkeypatch.setattr(tasks.settings, "alert_webhook_url", "https://hooks.example/x")
    monkeypatch.setattr(tasks.settings, "smtp_host", "smtp.example")
    monkeypatch.setattr(tasks.settings, "alert_email_to", ["ops@example.com"])
    monkeypatch.setattr(tasks, "send_email", lambda subject, text: sent.append(subject))

    class Ok:
        def raise_for_status(self):
            sent.append("webhook")

    monkeypatch.setattr(tasks.httpx, "post", lambda url, json, timeout: Ok())
    feed(running["start"], [9.0])
    assert sent[0] == "webhook" and sent[1].startswith("[warning] S/1")
    sent.clear()
    deliver_alert.run("does-not-exist")
    assert sent == []


def test_seed(client):
    from app.seed import seed

    seed()
    client.post(f"{V1}/auth/login", json={"email": "operator@example.com", "password": "demo-password"})
    kinds = {a["kind"] for a in client.get(f"{V1}/alerts").json()}
    assert {"excursion", "offline"} <= kinds
    rows = {s["reference"]: s for s in client.get(f"{V1}/shipments").json()}
    assert rows["PX-2406"]["condition"] == "critical"
    assert rows["PX-2405"]["condition"] in ("normal", "warning")
    assert rows["PX-2408"]["condition"] == "unknown"
