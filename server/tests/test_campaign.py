"""SUSU email campaign: import, schedule, pacing, skipping bookers/unsubscribes, tracking."""
import io
import os
import sqlite3
from datetime import datetime

import pytest
from openpyxl import Workbook

import app as appmod
import campaign
import outreach

TZ = outreach.TZ
ADMIN = {"X-Team-Key": "secret"}


class FakeMailer:
    sent = []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def send(self, to, subject, html, text, unsub):
        FakeMailer.sent.append((to, subject, html, text, unsub))


@pytest.fixture
def c(monkeypatch):
    with sqlite3.connect(os.environ["OUTREACH_DB"]) as con:
        for t in ("campaign_contacts", "campaign_sends", "campaign_deliveries", "settings"):
            con.execute(f"DELETE FROM {t}")
    campaign.init_db()
    outreach.init_db()
    FakeMailer.sent = []
    monkeypatch.setattr(campaign, "_mailer_factory", FakeMailer)
    for k, v in {"CAMPAIGN_SMTP_USER": "susu@example.com", "CAMPAIGN_SMTP_PASS": "x",
                 "CAMPAIGN_FROM": "SUSU <susu@example.com>"}.items():
        monkeypatch.setenv(k, v)
    bookings = []
    outreach.set_bookings_source(lambda: bookings)
    outreach._match_cache.update(at=0, data=None)
    cl = appmod.app.test_client()
    cl.bookings = bookings
    return cl


def opentable_xlsx(rows):
    wb = Workbook()
    ws = wb.active
    ws.append(["GuestCenter__1359181_2026-11-28"])
    ws.append(["Guest Name", "Email", "Marketing Opt-In", "Guest Tags", "Special Relationship", "Completed Visits"])
    for r in rows:
        ws.append(r)
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def upload(c, data, name="guests.xlsx"):
    return c.post("/api/campaign/import", data={"file": (io.BytesIO(data), name)}, headers=ADMIN,
                  content_type="multipart/form-data")


def test_import_opentable_export_segments_and_optin(c):
    data = opentable_xlsx([["MARIA ROSSI", "Maria@X.com", "True", None, None, 1],
                           ["Tom Becker", "tom@x.com", "True", "VIP", None, 1],
                           ["Ana Diaz", "ana@x.com", "True", None, None, 0],
                           ["No Optin", "no@x.com", "False", None, None, 3],
                           ["Bad", "not-an-email", "True", None, None, 1]])
    r = upload(c, data)
    assert r.json == {"added": 3, "updated": 0, "skipped_not_opted_in": 1, "skipped_bad_email": 1}
    o = c.get("/api/campaign", headers=ADMIN).json
    assert o["segments"] == {"vip_regulars": 1, "visited_once": 1, "never_visited": 1}
    assert [s["key"] for s in o["sends"]] == ["invite", "reminder", "lastcall"]
    assert upload(c, data).json["updated"] == 3  # re-import is safe
    assert c.post("/api/campaign/import", headers=ADMIN).status_code == 400


def test_csv_import_and_preview(c):
    r = upload(c, b"First Name,Last Name,Email,Segment\nLuca,Ferri,luca@x.com,visited_once\n", "list.csv")
    assert r.json["added"] == 1
    sid = c.get("/api/campaign", headers=ADMIN).json["sends"][0]["id"]
    h = c.get(f"/api/campaign/sends/{sid}/preview", headers=ADMIN).data.decode()
    assert "Hi Maria," in h and "Rezdôra" in h and "<b>Chef Gianni Secchi</b>" in h and "652 W. Randolph" in h


def test_schedule_pacing_skips_bookers_and_tracks(c, monkeypatch):
    rows = [[f"Guest {i}", f"g{i}@x.com", "True", None, None, 1] for i in range(30)]
    upload(c, opentable_xlsx(rows))
    c.bookings.append({"email": "g3@x.com", "guests": 2, "seating": "5:00 PM"})
    invite = c.get("/api/campaign", headers=ADMIN).json["sends"][0]
    before = datetime(2026, 11, 30, 17, 0, tzinfo=TZ)
    after = datetime(2026, 11, 30, 17, 31, tzinfo=TZ)
    assert campaign.tick(after)["skipped"] == "Automation is off."
    c.put("/api/campaign/automation", json={"on": True}, headers=ADMIN)
    assert campaign.tick(before)["skipped"] == "Nothing due."
    monkeypatch.setenv("CAMPAIGN_PER_MINUTE", "10")
    assert campaign.tick(after)["sent"] == 10            # paced
    campaign.tick(after); campaign.tick(after)
    st = [s for s in c.get("/api/campaign", headers=ADMIN).json["sends"] if s["id"] == invite["id"]][0]
    assert st["stats"]["sent"] == 29 and st["stats"]["skipped_booked"] == 1 and st["status"] == "done"
    to, subject, html, text, unsub = FakeMailer.sent[0]
    assert subject.startswith("One night only") and "Hi Guest," in html and "/e/u/" in unsub
    token = unsub.rsplit("/", 1)[1]
    r = c.get(f"/e/c/{token}")
    assert r.status_code == 302 and "ref=susu-email" in r.headers["Location"]
    c.get(f"/e/o/{token}.gif")
    st = [s for s in c.get("/api/campaign", headers=ADMIN).json["sends"] if s["id"] == invite["id"]][0]
    assert st["stats"]["clicked"] == 1 and st["stats"]["opened"] == 1
    # unsubscribe (one-click POST) removes them from the next email
    assert c.post(f"/e/u/{token}").status_code == 200
    FakeMailer.sent = []
    monkeypatch.setenv("CAMPAIGN_PER_MINUTE", "100")
    campaign.tick(datetime(2026, 12, 3, 18, 1, tzinfo=TZ))
    recipients = {t for t, *_ in FakeMailer.sent}
    assert to not in recipients and "g3@x.com" not in recipients and len(recipients) == 28


def test_daily_cap(c, monkeypatch):
    upload(c, opentable_xlsx([[f"G {i}", f"c{i}@x.com", "True", None, None, 1] for i in range(12)]))
    c.put("/api/campaign/automation", json={"on": True}, headers=ADMIN)
    monkeypatch.setenv("CAMPAIGN_DAILY_CAP", "5")
    t = datetime(2026, 11, 30, 18, 0, tzinfo=TZ)
    campaign.tick(t); campaign.tick(t)
    assert len(FakeMailer.sent) == 5
    assert "Daily limit" in campaign.tick(t)["skipped"]


def test_edit_pause_test_and_auth(c):
    assert c.get("/api/campaign").status_code == 401
    sid = c.get("/api/campaign", headers=ADMIN).json["sends"][1]["id"]
    assert c.put(f"/api/campaign/sends/{sid}", json={"subject": "New subject", "scheduled_at": "2026-12-03T17:00",
                                                     "audience": ["visited_once"]}, headers=ADMIN).status_code == 200
    s = [x for x in c.get("/api/campaign", headers=ADMIN).json["sends"] if x["id"] == sid][0]
    assert s["subject"] == "New subject" and s["audience"] == ["visited_once"] and s["scheduled_at"] == "2026-12-03T17:00"
    assert c.post(f"/api/campaign/sends/{sid}/action", json={"action": "pause"}, headers=ADMIN).status_code == 200
    assert c.post(f"/api/campaign/sends/{sid}/action", json={"action": "resume"}, headers=ADMIN).status_code == 200
    assert c.post(f"/api/campaign/sends/{sid}/test", json={"email": "me@x.com"}, headers=ADMIN).status_code == 200
    assert FakeMailer.sent[-1][1] == "[TEST] New subject"


def test_send_now_early_keeps_going(c, monkeypatch):
    upload(c, opentable_xlsx([[f"G {i}", f"e{i}@x.com", "True", None, None, 1] for i in range(15)]))
    c.put("/api/campaign/automation", json={"on": True}, headers=ADMIN)
    monkeypatch.setenv("CAMPAIGN_PER_MINUTE", "10")
    sid = c.get("/api/campaign", headers=ADMIN).json["sends"][0]["id"]
    early = datetime(2026, 11, 30, 9, 0, tzinfo=TZ)  # before its 5:30 PM slot
    assert campaign.tick(early, force_send_id=sid)["sent"] == 10
    assert campaign.tick(early)["sent"] == 5  # the regular job finishes it


def test_priority_order_regulars_first(c, monkeypatch):
    upload(c, opentable_xlsx([["Never", "n@x.com", "True", None, None, 0], ["Once", "o@x.com", "True", None, None, 1],
                              ["Vip", "v@x.com", "True", "VIP", None, 1]]))
    c.put("/api/campaign/automation", json={"on": True}, headers=ADMIN)
    monkeypatch.setenv("CAMPAIGN_PER_MINUTE", "1")
    t = datetime(2026, 11, 30, 18, 0, tzinfo=TZ)
    for _ in range(3):
        campaign.tick(t)
    assert [x[0] for x in FakeMailer.sent] == ["v@x.com", "o@x.com", "n@x.com"]


def test_inbox_friendly_defaults(c, monkeypatch):
    upload(c, opentable_xlsx([["Maria Rossi", "m@x.com", "True", None, None, 1]]))
    c.put("/api/campaign/automation", json={"on": True}, headers=ADMIN)
    campaign.tick(datetime(2026, 11, 30, 18, 0, tzinfo=TZ))
    to, subject, html, text, unsub = FakeMailer.sent[0]
    # plain letter: no images, no tracking pixel, link straight to the booking page
    assert "<img" not in html and "/e/o/" not in html and "/e/c/" not in html
    assert "sfidachicago.github.io/Sfida-event-campaign/?ref=susu-email" in html and "Hi Maria," in html
    assert "652 W. Randolph" in html and "/e/u/" in unsub
    assert campaign.per_minute() == 8
    # designed style still available
    sid = c.get("/api/campaign", headers=ADMIN).json["sends"][1]["id"]
    c.put(f"/api/campaign/sends/{sid}", json={"style": "designed"}, headers=ADMIN)
    h = c.get(f"/api/campaign/sends/{sid}/preview", headers=ADMIN).data.decode()
    assert "email-strozzapreti.jpg" in h


def test_no_foreign_message_id(monkeypatch):
    import inspect
    assert "Message-ID" not in inspect.getsource(campaign.Mailer.send)
