"""Team outreach list: partners, contacts, booking match, one-tap messages and email automation."""
import os
import sqlite3
from datetime import date, timedelta

import pytest

import app as appmod
import outreach

ADMIN = {"X-Team-Key": "secret"}


@pytest.fixture
def c(monkeypatch):
    with sqlite3.connect(os.environ["OUTREACH_DB"]) as con:
        for t in ("contacts", "partners", "activity", "settings"):
            con.execute(f"DELETE FROM {t}")
    outreach.init_db()  # recreates SUSU
    bookings = []
    outreach.set_bookings_source(lambda: bookings)
    outreach._match_cache.update(at=0, data=None)
    sent = []
    monkeypatch.setattr(outreach, "_sender", lambda to, subj, body: sent.append((to, subj, body)))
    cl = appmod.app.test_client()
    cl.bookings, cl.sent = bookings, sent
    return cl


def partner(c, name="SUSU", email="susu@example.com"):
    if name == "SUSU":  # created automatically; give it an email and return its code
        r = c.get("/api/team/partners", headers=ADMIN).json["partners"]
        p = [x for x in r if x["name"] == "SUSU"][0]
        c.patch(f"/api/team/partners/{p['id']}", json={"email": email}, headers=ADMIN)
        return {"X-Team-Key": p["code"]}, p["id"]
    r = c.post("/api/team/partners", json={"name": name, "email": email}, headers=ADMIN)
    return {"X-Team-Key": r.json["code"]}, r.json["id"]


def test_auth_and_pages(c):
    assert c.get("/api/team/me").status_code == 401
    assert c.get("/api/team/me", headers={"X-Team-Key": "nope"}).status_code == 401
    assert c.get("/api/team/me", headers=ADMIN).json["role"] == "admin"
    assert c.get("/team").status_code == 200


def test_partner_sees_only_own_and_duplicates_flagged(c):
    ph, pid = partner(c)
    assert c.get("/api/team/me", headers=ph).json == {**c.get("/api/team/me", headers=ph).json, "role": "partner", "name": "SUSU"}
    assert c.post("/api/team/contacts", json={"name": "Maria Rossi", "phone": "312-555-0100"}, headers=ph).status_code == 201
    assert c.post("/api/team/contacts", json={"name": "Tom", "email": "tom@x.com"}, headers=ADMIN).status_code == 201
    r = c.post("/api/team/contacts", json={"name": "M. Rossi", "phone": "(312) 555 0100"}, headers=ADMIN)
    assert r.status_code == 409 and "SUSU" in r.json["error"]
    assert c.post("/api/team/contacts", json={"name": "No Way"}, headers=ph).status_code == 400
    mine = c.get("/api/team/contacts", headers=ph).json["contacts"]
    assert [x["name"] for x in mine] == ["Maria Rossi"]
    assert "utm_medium=susu" in mine[0]["message"] and mine[0]["message"].startswith("Hey Maria! My friend Chef Gianni")
    assert len(c.get("/api/team/contacts", headers=ADMIN).json["contacts"]) == 2
    # partners can't touch others' contacts or admin endpoints
    tom = [x for x in c.get("/api/team/contacts", headers=ADMIN).json["contacts"] if x["name"] == "Tom"][0]
    assert c.patch(f"/api/team/contacts/{tom['id']}", json={"status": "maybe"}, headers=ph).status_code == 404
    assert c.get("/api/team/partners", headers=ph).status_code == 401


def test_bulk_paste(c):
    r = c.post("/api/team/contacts/bulk", json={"text": "Ana Diaz, 3125550111, ana@x.com\nBen, @benbites\nNo Contact\nAna Again, ana@x.com"},
               headers=ADMIN)
    assert r.json["added"] == 2 and len(r.json["skipped"]) == 2


def test_touch_schedules_follow_up_and_booking_removes_from_due(c):
    c.post("/api/team/contacts", json={"name": "Maria Rossi", "email": "maria@x.com", "tier": "captain"}, headers=ADMIN)
    m = c.get("/api/team/contacts", headers=ADMIN).json["contacts"][0]
    assert m["due"] and m["message_key"] == "captain"
    r = c.post(f"/api/team/contacts/{m['id']}/touch", json={"channel": "text"}, headers=ADMIN)
    assert r.json["status"] == "contacted"
    m = c.get("/api/team/contacts", headers=ADMIN).json["contacts"][0]
    assert not m["due"] and m["touches"] == 1 and m["next_follow_up"] > date.today().isoformat()
    c.bookings.append({"email": "MARIA@x.com", "phone": "", "name": "Maria R", "guests": 4, "seating": "7:30 PM"})
    outreach._match_cache.update(at=0, data=None)
    m = c.get("/api/team/contacts", headers=ADMIN).json["contacts"][0]
    assert m["booked"] == "booked" and m["booking"] == {"guests": 4, "seating": "7:30 PM"} and not m["due"]


def test_automation_emails_only_unbooked_opted_in_and_digests(c, monkeypatch):
    monkeypatch.setenv("SMTP_USER", "gianni@example.com")
    monkeypatch.setenv("SMTP_PASS", "x")
    ph, pid = partner(c)
    for name, email, auto, who in [("Ann", "ann@x.com", True, ph), ("Bob", "bob@x.com", False, ph),
                                   ("Cat", "cat@x.com", True, ADMIN), ("Dan", "dan@x.com", True, ADMIN)]:
        c.post("/api/team/contacts", json={"name": name, "email": email, "auto_email": auto}, headers=who)
    rows = {x["name"]: x for x in c.get("/api/team/contacts", headers=ADMIN).json["contacts"]}
    past = (date.today() - timedelta(days=1)).isoformat()
    for n in ("Ann", "Bob", "Cat", "Dan"):
        c.patch(f"/api/team/contacts/{rows[n]['id']}", json={"status": "contacted", "next_follow_up": past}, headers=ADMIN)
    c.bookings.append({"email": "dan@x.com", "guests": 2, "seating": "5:00 PM"})  # Dan booked: skip
    # automation off: only digests
    out = outreach.run_daily(force=True)
    assert out["followups"] == 0 and out["digests"] == 2
    c.put("/api/team/automation", json={"on": True}, headers=ADMIN)
    c.sent.clear()
    out = outreach.run_daily(force=True)
    to = sorted(s[0] for s in c.sent)
    assert out["followups"] == 2 and "ann@x.com" in to and "cat@x.com" in to and "bob@x.com" not in to and "dan@x.com" not in to
    ann = [s for s in c.sent if s[0] == "ann@x.com"][0][2]
    assert "SUSU passed me your name" in ann and "/optout/" in ann and "652 W. Randolph" in ann
    # same day again: nothing new
    c.sent.clear()
    assert outreach.run_daily()["skipped"] == "Already ran today." and not c.sent


def test_optout(c):
    c.post("/api/team/contacts", json={"name": "Eve", "email": "eve@x.com", "auto_email": True}, headers=ADMIN)
    with sqlite3.connect(os.environ["OUTREACH_DB"]) as con:
        token = con.execute("SELECT optout_token FROM contacts").fetchone()[0]
    assert c.get(f"/optout/{token}").status_code == 200
    e = c.get("/api/team/contacts", headers=ADMIN).json["contacts"][0]
    assert e["opted_out"] and not e["auto_email"] and not e["due"]


def test_partner_link_path_serves_page(c):
    ph, pid = partner(c)
    assert c.get("/team/" + ph["X-Team-Key"]).status_code == 200


def test_message_from_sets_list_and_wording(c):
    ph, pid = partner(c)
    # Gianni adds a contact straight onto SUSU's list
    c.post("/api/team/contacts", json={"name": "Nina Park", "phone": "3125550160", "owner_id": str(pid)}, headers=ADMIN)
    c.post("/api/team/contacts", json={"name": "Omar Haddad", "phone": "3125550161"}, headers=ADMIN)
    rows = {x["name"]: x for x in c.get("/api/team/contacts", headers=ADMIN).json["contacts"]}
    assert rows["Nina Park"]["owner"] == "SUSU" and "My friend Chef Gianni" in rows["Nina Park"]["message"]
    assert rows["Omar Haddad"]["owner"] == "Gianni" and "my first dinner in Chicago" in rows["Omar Haddad"]["message"]
    assert [x["name"] for x in c.get("/api/team/contacts", headers=ph).json["contacts"]] == ["Nina Park"]
    # a partner asking to change Gianni's wording only ever changes their own
    c.put("/api/team/templates", json={"sender": "gianni", "messages": {"invite": "HACK {link}"}}, headers=ph)
    assert "my first dinner" in c.get("/api/team/templates", headers=ADMIN).json["messages"]["invite"]
    # SUSU writes its own first message; Gianni's stays as it was
    assert c.put("/api/team/templates", json={"messages": {"invite": "Ciao {first}, from all of us at {sender}: {link}"}},
                 headers=ph).status_code == 200
    rows = {x["name"]: x for x in c.get("/api/team/contacts", headers=ADMIN).json["contacts"]}
    assert rows["Nina Park"]["message"].startswith("Ciao Nina, from all of us at SUSU: https://")
    assert "my first dinner in Chicago" in rows["Omar Haddad"]["message"]
    # Gianni can see SUSU's wording and edit his own
    assert c.get("/api/team/templates?sender=" + str(pid), headers=ADMIN).json["messages"]["invite"].startswith("Ciao")
    c.put("/api/team/templates", json={"sender": "gianni", "messages": {"invite": "Hey {first}, it's Gianni: {link}"}}, headers=ADMIN)
    assert c.get("/api/team/contacts", headers=ADMIN).json["contacts"][1]["message"].startswith("Hey Omar, it's Gianni")
    # moving a contact moves its wording
    c.patch(f"/api/team/contacts/{rows['Omar Haddad']['id']}", json={"owner_id": str(pid)}, headers=ADMIN)
    omar = [x for x in c.get("/api/team/contacts", headers=ph).json["contacts"] if x["name"] == "Omar Haddad"][0]
    assert omar["message"].startswith("Ciao Omar, from all of us at SUSU")
    # partners can't assign to someone else
    c.post("/api/team/contacts", json={"name": "Pia", "phone": "3125550162", "owner_id": "gianni"}, headers=ph)
    assert "Pia" in [x["name"] for x in c.get("/api/team/contacts", headers=ph).json["contacts"]]


def test_export_csv_and_vcf(c):
    ph, pid = partner(c)
    c.post("/api/team/contacts", json={"name": "Maria Rossi", "phone": "312-555-0100", "email": "maria@x.com",
                                       "tier": "captain", "notes": "brings 6, likes wine"}, headers=ADMIN)
    c.post("/api/team/contacts", json={"name": "Sam Ortiz", "phone": "7735550190"}, headers=ph)
    c.bookings.append({"email": "maria@x.com", "guests": 6, "seating": "7:30 PM"})
    outreach._match_cache.update(at=0, data=None)
    assert c.get("/api/team/export").status_code == 401
    r = c.get("/api/team/export", headers=ADMIN)
    text = r.data.decode("utf-8-sig")
    assert "attachment" in r.headers["Content-Disposition"] and text.startswith("Name,Phone,Email")
    assert "Maria Rossi,312-555-0100,maria@x.com,,Gianni,Table captain,Not messaged yet,Yes,6,7:30 PM" in text
    assert "Sam Ortiz" in text and "SUSU" in text
    only_susu = c.get(f"/api/team/export?owner={pid}", headers=ADMIN).data.decode("utf-8-sig")
    assert "Sam Ortiz" in only_susu and "Maria" not in only_susu
    mine = c.get("/api/team/export", headers=ph).data.decode("utf-8-sig")
    assert "Sam Ortiz" in mine and "Maria" not in mine
    v = c.get("/api/team/export?format=vcf", headers=ADMIN)
    vcf = v.data.decode()
    assert v.mimetype == "text/vcard" and vcf.count("BEGIN:VCARD") == 2
    assert "N:Rossi;Maria;;;" in vcf and "TEL;TYPE=CELL:312-555-0100" in vcf and "brings 6\\, likes wine" in vcf


def test_susu_is_always_a_sender(c):
    names = [x["name"] for x in c.get("/api/team/partners", headers=ADMIN).json["partners"]]
    assert names == ["SUSU"]
    outreach.init_db()
    assert len(c.get("/api/team/partners", headers=ADMIN).json["partners"]) == 1  # never duplicated


def test_refuses_to_save_off_the_disk(c, monkeypatch):
    monkeypatch.setattr(outreach, "storage_persistent", lambda: False)
    r = c.post("/api/team/contacts", json={"name": "Zed", "phone": "3125550111"}, headers=ADMIN)
    assert r.status_code == 503 and "disk" in r.json["error"]
    assert c.post("/api/team/contacts/bulk", json={"text": "Zed, 3125550111"}, headers=ADMIN).status_code == 503


def test_partner_link_credit_and_creator_messages(c):
    ph, pid = partner(c)
    c.bookings.append({"email": "x@x.com", "guests": 3, "seating": "5:00 PM", "ref": "susu"})
    me = c.get("/api/team/me", headers=ph).json
    assert me["my_link"].endswith("?ref=susu") and me["my_guests"] == 3
    p = [x for x in c.get("/api/team/partners", headers=ADMIN).json["partners"] if x["name"] == "SUSU"][0]
    assert p["guests"] == 3 and p["public_link"].endswith("?ref=susu")
    c.post("/api/team/contacts", json={"name": "Ken Lee", "instagram": "@kenlee", "tier": "creator"}, headers=ADMIN)
    k = c.get("/api/team/contacts", headers=ADMIN).json["contacts"][0]
    assert k["message_key"] == "creator" and "5:00 seating, on me" in k["message"] and "ref=gianni" in k["message"]
    c.post(f"/api/team/contacts/{k['id']}/touch", json={"channel": "instagram"}, headers=ADMIN)
    k = c.get("/api/team/contacts", headers=ADMIN).json["contacts"][0]
    assert k["message_key"] == "creator_follow_up"
