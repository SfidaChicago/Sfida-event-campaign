"""Tests for the booking backend, with Stripe replaced by an in-memory fake."""
import os
import sys
import time

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.update(ADMIN_KEY="secret", CAPACITY_1700="5", TAKEN_1700="1", CAPACITY_1930="50")

import app as appmod  # noqa: E402


class Obj(dict):
    __getattr__ = dict.get


class FakeList:
    def __init__(self, items):
        self.items = items

    def auto_paging_iter(self):
        return iter(self.items)


class FakeSessions:
    def __init__(self):
        self.store = {}
        self.n = 0

    def list(self, **kw):
        return FakeList(list(self.store.values()))

    def create(self, **kw):
        self.n += 1
        sid = f"cs_test_{self.n}"
        amount = sum(li["price_data"]["unit_amount"] * li["quantity"] for li in kw["line_items"])
        s = Obj(id=sid, client_secret=sid + "_secret", status="open", expires_at=kw["expires_at"],
                metadata=kw["metadata"], created=int(time.time()), amount_total=amount,
                customer_details=None, custom_fields=[], payment_status="unpaid", _kw=kw)
        self.store[sid] = s
        return s

    def retrieve(self, sid):
        return self.store[sid]

    def expire(self, sid):
        self.store[sid]["status"] = "expired"

    def pay(self, sid, email="guest@example.com"):
        s = self.store[sid]
        s.update(status="complete", payment_status="paid",
                 customer_details={"email": email, "name": "Card Name", "phone": "+15555550100"},
                 custom_fields=[{"key": "guestname", "text": {"value": "Rossi"}},
                                {"key": "dietary", "text": {"value": "no nuts"}}])


@pytest.fixture
def client(monkeypatch):
    fake = FakeSessions()
    monkeypatch.setattr(appmod.stripe.checkout, "Session", fake)
    appmod._cache.update(at=0, used=None)
    monkeypatch.setattr(appmod, "SALES_CLOSE", int(time.time()) + 3600)
    c = appmod.app.test_client()
    c.fake = fake
    return c


def remaining(client, sid="1700"):
    appmod._cache.update(at=0, used=None)
    return {s["id"]: s["remaining"] for s in client.get("/api/config").json["seatings"]}[sid]


def test_config_counts_offset(client):
    assert remaining(client) == 4  # capacity 5, 1 taken on OpenTable


def test_config_reports_mode(client, monkeypatch):
    monkeypatch.setattr(appmod.stripe, "api_key", "sk_test_x")
    assert client.get("/api/config").json["mode"] == "test"
    monkeypatch.setattr(appmod.stripe, "api_key", "sk_live_x")
    assert client.get("/api/config").json["mode"] == "live"


def test_checkout_creates_embedded_session_and_holds_seats(client):
    r = client.post("/api/checkout", json={"seating": "1700", "tasting": 1, "pairing": 2})
    assert r.status_code == 200
    s = client.fake.store[r.json["sessionId"]]
    assert s._kw["ui_mode"] == "embedded"
    assert s.amount_total == 12000  # deposit only: $40 x 3 guests
    li = s._kw["line_items"]
    assert len(li) == 1 and li[0]["quantity"] == 3 and li[0]["price_data"]["unit_amount"] == 4000
    assert s.metadata["guests"] == "3" and s.metadata["menu_total"] == str(12000 + 2 * 17000)
    assert remaining(client) == 1


def test_oversell_blocked(client):
    assert client.post("/api/checkout", json={"seating": "1700", "tasting": 3}).status_code == 200
    r = client.post("/api/checkout", json={"seating": "1700", "pairing": 2})
    assert r.status_code == 409 and r.json["remaining"] == 1


def test_cancel_releases_hold_and_expired_holds_free_seats(client):
    sid = client.post("/api/checkout", json={"seating": "1700", "tasting": 4}).json["sessionId"]
    assert remaining(client) == 0
    client.post("/api/cancel", json={"sessionId": sid})
    assert remaining(client) == 4
    sid2 = client.post("/api/checkout", json={"seating": "1700", "tasting": 2}).json["sessionId"]
    client.fake.store[sid2]["expires_at"] = time.time() - 1
    assert remaining(client) == 4


def test_paid_sessions_count_and_admin_export(client):
    sid = client.post("/api/checkout", json={"seating": "1700", "tasting": 1, "pairing": 1}).json["sessionId"]
    client.fake.pay(sid)
    assert remaining(client) == 2
    assert client.get("/api/admin/bookings?key=wrong").status_code == 401
    data = client.get("/api/admin/bookings?key=secret").json
    assert data["summary"]["5:00 PM"] == {"guests": 2, "tasting": 1, "pairing": 1, "taken_elsewhere": 1,
                                          "capacity": 5, "held": 0, "remaining": 2}
    assert data["bookings"][0]["name"] == "Rossi" and data["bookings"][0]["dietary"] == "no nuts"
    csv = client.get("/api/admin/bookings?key=secret&format=csv").data.decode()
    assert "Rossi" in csv and csv.startswith("booked_at,")
    assert data["bookings"][0]["deposit_paid"] == 80 and data["bookings"][0]["balance_due"] == 210
    assert data["deposits_collected"] == 80 and data["balance_due_on_the_night"] == 210
    st = client.get(f"/api/session?id={sid}").json
    assert st["status"] == "complete" and st["guests"] == 2 and st["seating"] == "5:00 PM"
    assert st["deposit"] == 80 and st["menuTotal"] == 290 and st["balance"] == 210


def test_validation(client):
    assert client.post("/api/checkout", json={"seating": "9999", "tasting": 1}).status_code == 400
    assert client.post("/api/checkout", json={"seating": "1700"}).status_code == 400
    assert client.post("/api/checkout", json={"seating": "1930", "tasting": 13}).status_code == 400
    assert client.get("/api/session?id=nope").status_code == 404


def test_sales_close(client, monkeypatch):
    monkeypatch.setattr(appmod, "SALES_CLOSE", int(time.time()) - 1)
    assert client.post("/api/checkout", json={"seating": "1930", "tasting": 1}).status_code == 410


def test_admin_key_header_and_holds(client):
    client.post("/api/checkout", json={"seating": "1700", "tasting": 2})  # open hold, not paid
    assert client.get("/api/admin/bookings", headers={"X-Admin-Key": "wrong"}).status_code == 401
    r = client.get("/api/admin/bookings", headers={"X-Admin-Key": "secret"})
    assert r.status_code == 200 and r.headers["Cache-Control"] == "no-store"
    s = r.json["summary"]["5:00 PM"]
    assert s["held"] == 2 and s["guests"] == 0 and s["remaining"] == 2 and r.json["bookings"] == []


def test_admin_page_served(client):
    r = client.get("/admin")
    assert r.status_code == 200 and b"Guest list" in r.data and r.headers["Cache-Control"] == "no-store"


def test_cancelled_bookings_free_seats(client, monkeypatch):
    sid = client.post("/api/checkout", json={"seating": "1700", "tasting": 2}).json["sessionId"]
    client.fake.pay(sid)
    assert remaining(client) == 2
    monkeypatch.setattr(appmod, "CANCELLED", {sid})
    assert remaining(client) == 4
    assert client.get("/api/admin/bookings?key=secret").json["bookings"] == []


def test_config_reports_recent_bookings_and_deadline(client):
    sid = client.post("/api/checkout", json={"seating": "1930", "pairing": 3}).json["sessionId"]
    appmod._cache.update(at=0, used=None)
    assert client.get("/api/config").json["bookedLast24h"] == 0  # unpaid holds don't count
    client.fake.pay(sid)
    appmod._cache.update(at=0, used=None)
    c = client.get("/api/config").json
    assert c["bookedLast24h"] == 3 and c["salesClose"] == appmod.SALES_CLOSE


def test_seats_booked_elsewhere_set_from_dashboard(client):
    H = {"X-Team-Key": "secret"}
    assert client.get("/api/team/seats").status_code == 401
    r = client.put("/api/team/seats", json={"1700": 3, "1930": 2}, headers=H)
    assert r.status_code == 200
    seats = {x["id"]: x for x in r.json["seatings"]}
    assert seats["1700"]["taken"] == 3 and seats["1700"]["remaining"] == 2  # capacity 5 in tests
    assert seats["1930"]["remaining"] == 48
    assert remaining(client) == 2 and remaining(client, "1930") == 48
    assert client.put("/api/team/seats", json={"1700": 99}, headers=H).status_code == 400
    client.put("/api/team/seats", json={"1700": 1, "1930": 0}, headers=H)  # back to the test defaults


def test_booking_link_credit(client):
    r = client.post("/api/checkout", json={"seating": "1930", "pairing": 2, "ref": "Chi-Food Guide!"})
    sid = r.json["sessionId"]
    assert client.fake.store[sid].metadata["ref"] == "chi-foodguide"
    client.fake.pay(sid)
    data = client.get("/api/admin/bookings?key=secret").json
    assert data["by_ref"]["chi-foodguide"] == {"bookings": 1, "guests": 2, "deposits": 80}
    sid2 = client.post("/api/checkout", json={"seating": "1930", "tasting": 1}).json["sessionId"]
    assert "ref" not in client.fake.store[sid2].metadata


def test_admin_explains_stripe_errors(client, monkeypatch):
    def boom():
        raise appmod.stripe.error.AuthenticationError("Invalid API Key provided")
        yield
    monkeypatch.setattr(appmod, "_event_sessions", boom)
    r = client.get("/api/admin/bookings", headers={"X-Admin-Key": "secret"})
    assert r.status_code == 503
    assert "Invalid API Key" in r.json["error"] and "STRIPE_SECRET_KEY" in r.json["hint"]
