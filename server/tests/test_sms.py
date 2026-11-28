"""Texting: opt-in with consent, schedule, never text bookers, STOP/START, signed webhook."""
import base64
import hashlib
import hmac
import os
import sqlite3
from datetime import datetime

import pytest

import app as appmod
import outreach
import sms

TZ = outreach.TZ
ADMIN = {"X-Team-Key": "secret"}


@pytest.fixture
def c(monkeypatch):
    with sqlite3.connect(os.environ["OUTREACH_DB"]) as con:
        for t in ("sms_subscribers", "sms_log", "settings", "contacts"):
            con.execute(f"DELETE FROM {t}")
    outreach.init_db()
    monkeypatch.setenv("TWILIO_ACCOUNT_SID", "AC1")
    monkeypatch.setenv("TWILIO_AUTH_TOKEN", "tok")
    monkeypatch.setenv("TWILIO_FROM", "+18335550100")
    sms._recent_optins.clear()
    monkeypatch.setattr(appmod, "seats_used", lambda fresh=False: {"1700": 0, "1930": 0})  # no Stripe in these tests
    sent = []
    monkeypatch.setattr(sms, "_send", lambda to, body: sent.append((to, body)) or "SM1")
    bookings = []
    outreach.set_bookings_source(lambda: bookings)
    cl = appmod.app.test_client()
    cl.sent, cl.bookings = sent, bookings
    return cl


def at(month, day, hour):
    return datetime(2026, month, day, hour, 0, tzinfo=TZ)


def test_optin_requires_consent_and_valid_number(c):
    assert c.post("/api/sms/optin", json={"phone": "312-555-0100"}).status_code == 400
    assert c.post("/api/sms/optin", json={"phone": "555-0100", "consent": True}).status_code == 400
    assert c.post("/api/sms/optin", json={"phone": "(312) 555-0100", "consent": True}).status_code == 200
    with sqlite3.connect(os.environ["OUTREACH_DB"]) as con:
        row = con.execute("SELECT consent_text, status FROM sms_subscribers").fetchone()
    assert "STOP" in row[0] and row[1] == "active"


def test_nothing_sends_until_automation_on_then_schedule(c):
    c.post("/api/sms/optin", json={"phone": "3125550100", "consent": True})
    c.post("/api/sms/optin", json={"phone": "3125550111", "consent": True})
    assert sms.tick(at(11, 29, 12))["skipped"] == "Automatic texts are off." and not c.sent
    c.put("/api/sms/automation", json={"on": True}, headers=ADMIN)
    assert sms.tick(at(11, 29, 22))["skipped"] == "Outside 9 AM-8 PM."
    assert sms.tick(at(11, 29, 12))["sent"] == 2 and all("STOP" in b for _, b in c.sent)  # confirmations
    c.sent.clear()
    # one of them books (matched by phone): no more marketing, but a reminder on Saturday
    c.bookings.append({"phone": "+1 312 555 0111", "guests": 2, "seating": "7:30 PM"})
    with sqlite3.connect(os.environ["OUTREACH_DB"]) as con:
        con.execute("UPDATE sms_subscribers SET consent_at='2026-11-28T10:00:00-06:00'")
    sms.tick(at(12, 2, 12))
    assert [t for t, _ in c.sent] == ["+13125550100"] and "seats" in c.sent[0][1]
    sms.tick(at(12, 2, 15))
    assert len(c.sent) == 1  # follow-up goes once
    sms.tick(at(12, 4, 13))
    assert "last call" in c.sent[-1][1]
    c.sent.clear()
    sms.tick(at(12, 5, 13))
    assert c.sent == [("+13125550111", c.sent[0][1])] and "7:30 PM" in c.sent[0][1] and "2 guests" in c.sent[0][1]
    sms.tick(at(12, 6, 11))
    assert "3 PM" in c.sent[-1][1] and c.sent[-1][0] == "+13125550100"


def sign(params):
    url = outreach.SERVER_URL.rstrip("/") + "/sms/inbound"
    payload = url + "".join(k + v for k, v in sorted(params.items()))
    return base64.b64encode(hmac.new(b"tok", payload.encode(), hashlib.sha1).digest()).decode()


def test_inbound_keyword_stop_and_signature(c):
    p = {"From": "+13125550122", "Body": "Sfida!", "MessageSid": "SM9"}
    assert c.post("/sms/inbound", data=p, headers={"X-Twilio-Signature": "bad"}).status_code == 403
    r = c.post("/sms/inbound", data=p, headers={"X-Twilio-Signature": sign(p)})
    assert r.status_code == 200 and b"you're in" in r.data
    assert "3125550122" in sms.active_phones()
    p2 = {"From": "+13125550122", "Body": "STOP", "MessageSid": "SM10"}
    c.post("/sms/inbound", data=p2, headers={"X-Twilio-Signature": sign(p2)})
    assert "3125550122" not in sms.active_phones()
    c.put("/api/sms/automation", json={"on": True}, headers=ADMIN)
    sms.tick(at(12, 4, 13))
    assert not c.sent  # stopped numbers get nothing


def test_admin_status_and_throttle(c):
    assert c.get("/api/sms/status").status_code == 401
    assert c.get("/api/sms/status", headers=ADMIN).json["configured"]
    for i in range(5):
        assert c.post("/api/sms/optin", json={"phone": f"31255501{i:02d}", "consent": True}).status_code == 200
    assert c.post("/api/sms/optin", json={"phone": "3125550199", "consent": True}).status_code == 429


def test_telnyx_provider_and_signed_webhook(c, monkeypatch):
    import json, time
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    priv = Ed25519PrivateKey.generate()
    pub = base64.b64encode(priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()
    monkeypatch.setenv("TELNYX_API_KEY", "KEY")
    monkeypatch.setenv("TELNYX_FROM", "+18885550142")
    monkeypatch.setenv("TELNYX_PUBLIC_KEY", pub)
    assert sms.provider() == "telnyx" and sms.configured() and sms.from_number() == "+18885550142"
    assert c.get("/api/config").json["smsNumber"] == "(888) 555-0142"

    def post(body, good=True):
        raw = json.dumps(body).encode()
        ts = str(int(time.time()))
        sig = base64.b64encode(priv.sign(ts.encode() + b"|" + raw)).decode()
        return c.post("/sms/telnyx", data=raw, content_type="application/json",
                      headers={"telnyx-timestamp": ts, "telnyx-signature-ed25519": sig if good else "AAAA"})

    msg = {"data": {"event_type": "message.received", "payload": {"id": "m1", "text": "sfida",
                                                                  "from": {"phone_number": "+13125550177"}}}}
    assert post(msg, good=False).status_code == 403
    tampered = json.dumps(msg).encode()
    assert c.post("/sms/telnyx", data=tampered, content_type="application/json",
                  headers={"telnyx-timestamp": "1", "telnyx-signature-ed25519": "AAAA"}).status_code == 403
    assert post(msg).status_code == 200
    time.sleep(0.2)
    assert "3125550177" in sms.active_phones()
    assert c.sent and c.sent[-1][0] == "+13125550177" and "you're in" in c.sent[-1][1]
    assert post({"data": {"event_type": "message.finalized", "payload": {}}}).status_code == 200
    stop = {"data": {"event_type": "message.received", "payload": {"id": "m2", "text": "STOP",
                                                                   "from": {"phone_number": "+13125550177"}}}}
    post(stop)
    assert "3125550177" not in sms.active_phones()
