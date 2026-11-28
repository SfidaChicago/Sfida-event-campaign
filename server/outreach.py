"""Team outreach list for the Dec 6 dinner: shared contacts, follow-ups and reminders.

Gianni (ADMIN_KEY) and partners (each with their own access code) add the people they'll invite.
Every contact is matched against paid Stripe bookings, so anyone who books drops off the
follow-up list on their own. Texts and WhatsApp messages are one tap from the partner's own
phone (pre-written, personalised). Email can run on its own when SMTP is configured: follow-ups
to contacts who opted in and haven't booked, and a 9 AM digest to each partner of who's due.

Storage is SQLite on Render's persistent disk (OUTREACH_DB, default /var/data/outreach.db).
"""
import hmac
import json
import os
import re
import secrets
import smtplib
import sqlite3
import threading
import time
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from zoneinfo import ZoneInfo

from flask import Blueprint, Response, jsonify, request, send_file

TZ = ZoneInfo("America/Chicago")
bp = Blueprint("outreach", __name__)
_db_lock = threading.Lock()
_match_cache = {"at": 0.0, "data": None}

SITE = "https://sfidachicago.github.io/Sfida-event-campaign/"
SERVER_URL = os.environ.get("SERVER_URL", "https://sfida-booking.onrender.com")
EVENT_DAY = date(2026, 12, 6)
LAST_CALL_FROM = date(2026, 12, 4)
ADMIN_NAME = os.environ.get("ADMIN_NAME", "Gianni")
STATUSES = ("new", "contacted", "maybe", "yes", "declined")
TIERS = ("captain", "vip", "regular")
FOLLOW_UP_DAYS = 2
MAX_AUTO_EMAILS = 2

DEFAULT_TEMPLATES = {
    "invite_gianni": (
        "Hey {first}! I'm finally doing my first dinner in Chicago, Sunday Dec 6. Seven courses from Sardinia "
        "(my dad's side), cooked the way I learned at Stefano's restaurant in New York. It's at SUSU on Randolph, "
        "in the old Grace space (its kitchen was in The Bear). Only 100 seats, 5:00 or 7:30. It would mean a lot "
        "to have you there 🙏 {link}"),
    "invite_partner": (
        "Hey {first}! My friend Chef Gianni Secchi (trained at Rezdôra in New York with his brother Stefano) is "
        "cooking a one-night Sardinian dinner at SUSU on Randolph, Sunday Dec 6. Seven courses, 100 seats, 5:00 or "
        "7:30. I think you'd love it. Want to come? {link}"),
    "captain": (
        "{first}, I need a favor. My first Chicago dinner is Dec 6 at SUSU, 100 seats, and I want the room full of "
        "people I love. Would you put a table together, 4 to 8 of your people? Booking takes two minutes: {link}"),
    "follow_up": (
        "Hey {first}, quick heads up: seats for Sunday the 6th at SUSU are going. Here's the link if you want in: "
        "{link} (Seats are transferable if anything comes up.)"),
    "last_call": (
        "{first}, last call for Sunday's Sardinian dinner at SUSU. Booking closes Sunday at 3 PM, or sooner if the "
        "seats go. {link}"),
    "email_subject": "Sunday, Dec 6: Chef Gianni Secchi's Sardinian dinner at SUSU",
    "email_follow_up": (
        "Hi {first},\n\n{intro}On Sunday, December 6, I'm cooking my first Chicago dinner at SUSU (652 W. Randolph): "
        "seven courses from Sardinia, where my family is from, made with what I learned in my brother Stefano's "
        "kitchen at Rezdôra in New York. There's an optional pairing of seven Italian wines.\n\n"
        "Two seatings, 5:00 and 7:30 PM. 100 seats in total. $120, or $170 with the wines; $40 a guest holds your "
        "seat, and seats are transferable.\n\nMenu and booking: {link}\n\nHope to cook for you,\nGianni"),
    "email_last_call": (
        "Hi {first},\n\n{intro}Last call for Sunday: my Sardinian dinner at SUSU closes for booking on Sunday at "
        "3 PM, or sooner if the seats go.\n\n{link}\n\nGianni"),
}


# ---------- storage ----------

def db_path():
    return os.environ.get("OUTREACH_DB", "/var/data/outreach.db")


def storage_persistent():
    if not os.environ.get("RENDER"):
        return True  # local / tests
    return os.path.ismount(os.path.dirname(db_path()))


def _connect():
    path = db_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with _db_lock, _connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS partners(
          id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT, code TEXT UNIQUE NOT NULL, created_at TEXT);
        CREATE TABLE IF NOT EXISTS contacts(
          id INTEGER PRIMARY KEY, owner_id INTEGER, name TEXT NOT NULL, phone TEXT, email TEXT, instagram TEXT,
          tier TEXT DEFAULT 'regular', notes TEXT DEFAULT '', status TEXT DEFAULT 'new', next_follow_up TEXT,
          last_contacted_at TEXT, touches INTEGER DEFAULT 0, auto_email INTEGER DEFAULT 0,
          auto_sent INTEGER DEFAULT 0, last_auto_at TEXT, optout_token TEXT, opted_out INTEGER DEFAULT 0,
          created_at TEXT, updated_at TEXT);
        CREATE TABLE IF NOT EXISTS activity(
          id INTEGER PRIMARY KEY, contact_id INTEGER, at TEXT, who TEXT, kind TEXT, detail TEXT);
        CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY, value TEXT);
        """)


def _get_setting(con, key, default=None):
    row = con.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else default


def _set_setting(con, key, value):
    con.execute("INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value)))


def templates(con):
    t = dict(DEFAULT_TEMPLATES)
    t.update(_get_setting(con, "templates", {}) or {})
    return t


def now_iso():
    return datetime.now(TZ).isoformat(timespec="seconds")


def today():
    return datetime.now(TZ).date()


# ---------- helpers ----------

def digits(phone):
    d = re.sub(r"\D", "", phone or "")
    return d[-10:] if len(d) >= 10 else d


def norm_email(e):
    return (e or "").strip().lower()


def first_name(name):
    return (name or "").strip().split(" ")[0] or "there"


def link_for(owner_name):
    slug = re.sub(r"[^a-z0-9]+", "-", (owner_name or "team").lower()).strip("-") or "team"
    return f"{SITE}?utm_source=team&utm_medium={slug}"


def render(tpl, contact, owner_name):
    intro = "" if owner_name == ADMIN_NAME else f"{owner_name} passed me your name and thought you'd enjoy this. "
    return (tpl.replace("{first}", first_name(contact["name"]))
               .replace("{link}", link_for(owner_name))
               .replace("{sender}", owner_name)
               .replace("{intro}", intro))


def _auth():
    """Returns ('admin', None) or ('partner', row), or None."""
    key = request.headers.get("X-Team-Key") or ""
    admin = os.environ.get("ADMIN_KEY", "")
    if admin and key and hmac.compare_digest(key.encode(), admin.encode()):
        return ("admin", None)
    if not key:
        return None
    with _connect() as con:
        row = con.execute("SELECT * FROM partners WHERE code=?", (key,)).fetchone()
    return ("partner", row) if row else None


def _owner_names(con):
    names = {None: ADMIN_NAME}
    for p in con.execute("SELECT id, name FROM partners"):
        names[p["id"]] = p["name"]
    return names


def _log(con, cid, who, kind, detail=""):
    con.execute("INSERT INTO activity(contact_id,at,who,kind,detail) VALUES(?,?,?,?,?)",
                (cid, now_iso(), who, kind, detail))


# ---------- booking match (injected by app.py) ----------

_bookings_source = None  # callable -> list of dicts {email, phone, name, guests, seating}


def set_bookings_source(fn):
    global _bookings_source
    _bookings_source = fn


_sms_source = None  # callable -> set of 10-digit phones opted in to texts (set by sms.py)


def set_sms_source(fn):
    global _sms_source
    _sms_source = fn


def booking_index(fresh=False):
    if fresh or _match_cache["data"] is None or time.time() - _match_cache["at"] > 60:
        idx = {"email": {}, "phone": {}, "name": {}}
        for b in (_bookings_source() if _bookings_source else []):
            if b.get("email"):
                idx["email"][norm_email(b["email"])] = b
            if digits(b.get("phone")):
                idx["phone"][digits(b["phone"])] = b
            if b.get("name"):
                idx["name"][b["name"].strip().lower()] = b
        _match_cache.update(at=time.time(), data=idx)
    return _match_cache["data"]


def match(contact, idx):
    e, p = norm_email(contact["email"]), digits(contact["phone"])
    if e and e in idx["email"]:
        return "booked", idx["email"][e]
    if p and len(p) == 10 and p in idx["phone"]:
        return "booked", idx["phone"][p]
    n = (contact["name"] or "").strip().lower()
    if n and n in idx["name"]:
        return "possible", idx["name"][n]
    return None, None


def _contact_json(c, names, idx, tpls, texts=frozenset()):
    owner = names.get(c["owner_id"], "?")
    booked, b = match(c, idx)
    due = (not booked and not c["opted_out"] and c["status"] not in ("declined",)
           and (c["status"] == "new" or (c["next_follow_up"] or "9999") <= today().isoformat()))
    if c["status"] == "new":
        key = "captain" if c["tier"] == "captain" else ("invite_gianni" if c["owner_id"] is None else "invite_partner")
    else:
        key = "last_call" if today() >= LAST_CALL_FROM else "follow_up"
    return {
        "id": c["id"], "name": c["name"], "phone": c["phone"] or "", "email": c["email"] or "",
        "instagram": c["instagram"] or "", "tier": c["tier"], "notes": c["notes"] or "", "status": c["status"],
        "next_follow_up": c["next_follow_up"], "last_contacted_at": c["last_contacted_at"], "touches": c["touches"],
        "auto_email": bool(c["auto_email"]), "auto_sent": c["auto_sent"], "opted_out": bool(c["opted_out"]),
        "texts_on": digits(c["phone"]) in texts,
        "owner": owner, "owner_id": c["owner_id"],
        "booked": booked, "booking": {"guests": b.get("guests"), "seating": b.get("seating")} if b else None,
        "due": due, "message_key": key, "message": render(tpls[key], c, owner),
        "email_subject": tpls["email_subject"],
    }


# ---------- pages ----------

@bp.get("/team")
@bp.get("/team/<code>")
def team_page(code=None):
    resp = send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)), "team.html"))
    resp.headers.update({"Cache-Control": "no-store", "X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer"})
    return resp


@bp.get("/optout/<token>")
def optout(token):
    with _db_lock, _connect() as con:
        c = con.execute("SELECT id FROM contacts WHERE optout_token=?", (token,)).fetchone()
        if c:
            con.execute("UPDATE contacts SET opted_out=1, auto_email=0, updated_at=? WHERE id=?", (now_iso(), c["id"]))
            _log(con, c["id"], "guest", "opted_out")
    html = ("<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>Unsubscribed</title><body style='font:18px/1.5 Georgia,serif;max-width:32em;margin:15vh auto;"
            "padding:0 16px;background:#f6f1e7;color:#1a1714'><h1 style='font-weight:500'>You're unsubscribed</h1>"
            "<p>You won't get any more emails about this dinner. Sorry for the bother.</p></body>")
    return Response(html, mimetype="text/html")


# ---------- API ----------

def _deny():
    return jsonify(error="Unauthorized"), 401


@bp.get("/api/team/me")
def me():
    a = _auth()
    if not a:
        return _deny()
    role, p = a
    return jsonify(role=role, name=ADMIN_NAME if role == "admin" else p["name"],
                   storage_persistent=storage_persistent(), email_enabled=smtp_configured(),
                   automation=_automation_on(), event_day=EVENT_DAY.isoformat(), today=today().isoformat())


@bp.get("/api/team/contacts")
def list_contacts():
    a = _auth()
    if not a:
        return _deny()
    role, p = a
    try:
        idx = booking_index(fresh=request.args.get("fresh") == "1")
    except Exception:
        idx = {"email": {}, "phone": {}, "name": {}}
    with _connect() as con:
        names, tpls = _owner_names(con), templates(con)
        q = "SELECT * FROM contacts" + ("" if role == "admin" else " WHERE owner_id=?") + " ORDER BY name COLLATE NOCASE"
        rows = con.execute(q, () if role == "admin" else (p["id"],)).fetchall()
    texts = _sms_source() if _sms_source else set()
    out = [_contact_json(c, names, idx, tpls, texts) for c in rows]
    resp = jsonify(contacts=out, partners=[{"id": k, "name": v} for k, v in names.items()] if role == "admin" else [])
    resp.headers["Cache-Control"] = "no-store"
    return resp


def _clean(body):
    name = (body.get("name") or "").strip()[:120]
    tier = body.get("tier") if body.get("tier") in TIERS else "regular"
    return {
        "name": name, "phone": (body.get("phone") or "").strip()[:40], "email": norm_email(body.get("email"))[:160],
        "instagram": (body.get("instagram") or "").strip().lstrip("@")[:60], "tier": tier,
        "notes": (body.get("notes") or "").strip()[:500], "auto_email": 1 if body.get("auto_email") else 0,
    }


def _find_dup(con, f):
    if f["email"]:
        r = con.execute("SELECT * FROM contacts WHERE email=?", (f["email"],)).fetchone()
        if r:
            return r
    d = digits(f["phone"])
    if len(d) == 10:
        for r in con.execute("SELECT * FROM contacts WHERE phone IS NOT NULL AND phone != ''"):
            if digits(r["phone"]) == d:
                return r
    return None


def _insert(con, f, owner_id, who):
    cur = con.execute(
        "INSERT INTO contacts(owner_id,name,phone,email,instagram,tier,notes,auto_email,optout_token,created_at,"
        "updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (owner_id, f["name"], f["phone"], f["email"], f["instagram"], f["tier"], f["notes"], f["auto_email"],
         secrets.token_urlsafe(16), now_iso(), now_iso()))
    _log(con, cur.lastrowid, who, "added")
    return cur.lastrowid


@bp.post("/api/team/contacts")
def add_contact():
    a = _auth()
    if not a:
        return _deny()
    role, p = a
    body = request.get_json(silent=True) or {}
    f = _clean(body)
    if not f["name"]:
        return jsonify(error="Add a name."), 400
    if not (f["phone"] or f["email"] or f["instagram"]):
        return jsonify(error="Add a phone number, email or Instagram handle so you can reach them."), 400
    owner_id = None if role == "admin" else p["id"]
    who = ADMIN_NAME if role == "admin" else p["name"]
    with _db_lock, _connect() as con:
        dup = _find_dup(con, f)
        if dup and not body.get("force"):
            return jsonify(error=f"{dup['name']} is already on the list (added by "
                                 f"{_owner_names(con).get(dup['owner_id'], '?')}).", duplicate=True), 409
        cid = _insert(con, f, owner_id, who)
    return jsonify(id=cid), 201


@bp.post("/api/team/contacts/bulk")
def bulk_add():
    """Paste a list: one person per line, 'Name, phone, email' in any order after the name."""
    a = _auth()
    if not a:
        return _deny()
    role, p = a
    body = request.get_json(silent=True) or {}
    owner_id = None if role == "admin" else p["id"]
    who = ADMIN_NAME if role == "admin" else p["name"]
    added, skipped = 0, []
    with _db_lock, _connect() as con:
        for line in (body.get("text") or "").splitlines()[:500]:
            parts = [x.strip() for x in re.split(r"[,\t;]", line) if x.strip()]
            if not parts:
                continue
            f = {"name": parts[0], "tier": body.get("tier"), "auto_email": body.get("auto_email")}
            for x in parts[1:]:
                if "@" in x and "." in x.split("@")[-1] and not x.startswith("@"):
                    f["email"] = x
                elif len(digits(x)) >= 10:
                    f["phone"] = x
                elif x.startswith("@"):
                    f["instagram"] = x
            f = _clean(f)
            if not (f["phone"] or f["email"] or f["instagram"]):
                skipped.append(f"{f['name']} (no phone, email or Instagram)")
                continue
            if _find_dup(con, f):
                skipped.append(f"{f['name']} (already on the list)")
                continue
            _insert(con, f, owner_id, who)
            added += 1
    return jsonify(added=added, skipped=skipped)


def _own_contact(con, cid, role, p):
    c = con.execute("SELECT * FROM contacts WHERE id=?", (cid,)).fetchone()
    if not c or (role != "admin" and c["owner_id"] != p["id"]):
        return None
    return c


@bp.patch("/api/team/contacts/<int:cid>")
def update_contact(cid):
    a = _auth()
    if not a:
        return _deny()
    role, p = a
    body = request.get_json(silent=True) or {}
    who = ADMIN_NAME if role == "admin" else p["name"]
    with _db_lock, _connect() as con:
        c = _own_contact(con, cid, role, p)
        if not c:
            return jsonify(error="Not found"), 404
        sets, vals = [], []
        if body.get("status") in STATUSES:
            sets.append("status=?"); vals.append(body["status"])
            _log(con, cid, who, "status", body["status"])
        if "next_follow_up" in body:
            v = body["next_follow_up"]
            if v and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", v):
                return jsonify(error="Bad date"), 400
            sets.append("next_follow_up=?"); vals.append(v or None)
        for k in ("name", "phone", "email", "instagram", "notes", "tier"):
            if k in body:
                f = _clean({**dict(c), k: body[k], "auto_email": c["auto_email"]})
                sets.append(f"{k}=?"); vals.append(f[k])
        if "auto_email" in body and not c["opted_out"]:
            sets.append("auto_email=?"); vals.append(1 if body["auto_email"] else 0)
        if role == "admin" and "owner_id" in body:
            sets.append("owner_id=?"); vals.append(body["owner_id"])
        if sets:
            sets.append("updated_at=?"); vals.append(now_iso())
            con.execute(f"UPDATE contacts SET {', '.join(sets)} WHERE id=?", (*vals, cid))
    return jsonify(ok=True)


@bp.post("/api/team/contacts/<int:cid>/touch")
def touch(cid):
    """Record that someone messaged this contact; schedule the next follow-up."""
    a = _auth()
    if not a:
        return _deny()
    role, p = a
    channel = (request.get_json(silent=True) or {}).get("channel", "message")[:20]
    who = ADMIN_NAME if role == "admin" else p["name"]
    nxt = min(today() + timedelta(days=FOLLOW_UP_DAYS), EVENT_DAY - timedelta(days=1)).isoformat()
    with _db_lock, _connect() as con:
        c = _own_contact(con, cid, role, p)
        if not c:
            return jsonify(error="Not found"), 404
        status = "contacted" if c["status"] == "new" else c["status"]
        con.execute("UPDATE contacts SET status=?, touches=touches+1, last_contacted_at=?, next_follow_up=?, "
                    "updated_at=? WHERE id=?", (status, now_iso(), nxt, now_iso(), cid))
        _log(con, cid, who, "messaged", channel)
    return jsonify(ok=True, next_follow_up=nxt, status=status)


@bp.delete("/api/team/contacts/<int:cid>")
def delete_contact(cid):
    a = _auth()
    if not a:
        return _deny()
    role, p = a
    with _db_lock, _connect() as con:
        if not _own_contact(con, cid, role, p):
            return jsonify(error="Not found"), 404
        con.execute("DELETE FROM contacts WHERE id=?", (cid,))
        con.execute("DELETE FROM activity WHERE contact_id=?", (cid,))
    return jsonify(ok=True)


@bp.get("/api/team/contacts/<int:cid>/activity")
def contact_activity(cid):
    a = _auth()
    if not a:
        return _deny()
    role, p = a
    with _connect() as con:
        if not _own_contact(con, cid, role, p):
            return jsonify(error="Not found"), 404
        rows = con.execute("SELECT at, who, kind, detail FROM activity WHERE contact_id=? ORDER BY id DESC LIMIT 30",
                           (cid,)).fetchall()
    return jsonify(activity=[dict(r) for r in rows])


# admin: partners, templates, automation

def _admin_only():
    a = _auth()
    return a if a and a[0] == "admin" else None


@bp.get("/api/team/partners")
def partners():
    if not _admin_only():
        return _deny()
    with _connect() as con:
        rows = con.execute(
            "SELECT p.*, (SELECT COUNT(*) FROM contacts c WHERE c.owner_id=p.id) AS contacts FROM partners p "
            "ORDER BY name COLLATE NOCASE").fetchall()
    return jsonify(partners=[{"id": r["id"], "name": r["name"], "email": r["email"] or "", "code": r["code"],
                              "contacts": r["contacts"]} for r in rows])


@bp.post("/api/team/partners")
def add_partner():
    if not _admin_only():
        return _deny()
    body = request.get_json(silent=True) or {}
    name = (body.get("name") or "").strip()[:60]
    if not name:
        return jsonify(error="Add the partner's name."), 400
    code = secrets.token_urlsafe(9)
    with _db_lock, _connect() as con:
        cur = con.execute("INSERT INTO partners(name,email,code,created_at) VALUES(?,?,?,?)",
                          (name, norm_email(body.get("email")), code, now_iso()))
    return jsonify(id=cur.lastrowid, code=code), 201


@bp.delete("/api/team/partners/<int:pid>")
def delete_partner(pid):
    if not _admin_only():
        return _deny()
    with _db_lock, _connect() as con:
        con.execute("UPDATE contacts SET owner_id=NULL WHERE owner_id=?", (pid,))  # keep their contacts, give to admin
        con.execute("DELETE FROM partners WHERE id=?", (pid,))
    return jsonify(ok=True)


@bp.get("/api/team/templates")
def get_templates():
    if not _auth():
        return _deny()
    with _connect() as con:
        return jsonify(templates=templates(con))


@bp.put("/api/team/templates")
def put_templates():
    if not _admin_only():
        return _deny()
    body = request.get_json(silent=True) or {}
    clean = {k: str(v)[:2000] for k, v in body.items() if k in DEFAULT_TEMPLATES and str(v).strip()}
    with _db_lock, _connect() as con:
        _set_setting(con, "templates", clean)
    return jsonify(ok=True)


@bp.put("/api/team/automation")
def put_automation():
    if not _admin_only():
        return _deny()
    on = bool((request.get_json(silent=True) or {}).get("on"))
    with _db_lock, _connect() as con:
        _set_setting(con, "automation", on)
    return jsonify(ok=True, automation=on)


@bp.post("/api/team/run-now")
def run_now():
    """Admin: send due automatic emails and digests now (normally runs at 9 AM Chicago)."""
    if not _admin_only():
        return _deny()
    return jsonify(run_daily(force=True))


# ---------- email automation ----------

def smtp_configured():
    return bool(os.environ.get("SMTP_USER") and os.environ.get("SMTP_PASS"))


def _automation_on():
    with _connect() as con:
        return bool(_get_setting(con, "automation", False))


def send_email(to, subject, body):
    msg = EmailMessage()
    sender = os.environ.get("SMTP_FROM") or os.environ["SMTP_USER"]
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg.set_content(body)
    host, port = os.environ.get("SMTP_HOST", "smtp.gmail.com"), int(os.environ.get("SMTP_PORT", "587"))
    with smtplib.SMTP(host, port, timeout=20) as s:
        s.starttls()
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASS"])
        s.send_message(msg)


_sender = send_email  # tests replace this


def _footer(c):
    return (f"\n\n--\nOsteria Sfida at SUSU, 652 W. Randolph St., Chicago, IL 60661\n"
            f"Don't want these emails? {SERVER_URL}/optout/{c['optout_token']}")


def run_daily(force=False):
    """Automatic follow-up emails + partner digests. Safe to call often; sends at most once a day."""
    out = {"followups": 0, "digests": 0, "skipped": None}
    if not smtp_configured():
        out["skipped"] = "Email isn't set up (SMTP_USER / SMTP_PASS)."
        return out
    t = today()
    if t > EVENT_DAY:
        out["skipped"] = "The dinner is over."
        return out
    with _db_lock, _connect() as con:
        if not force and _get_setting(con, "last_run") == t.isoformat():
            out["skipped"] = "Already ran today."
            return out
        _set_setting(con, "last_run", t.isoformat())
        automation = bool(_get_setting(con, "automation", False))
        tpls, names = templates(con), _owner_names(con)
        rows = con.execute("SELECT * FROM contacts").fetchall()
        partners = con.execute("SELECT * FROM partners").fetchall()
    try:
        idx = booking_index(fresh=True)
    except Exception:
        out["skipped"] = "Couldn't read bookings from Stripe; nothing sent."
        return out

    sent_ids = []
    if automation:
        for c in rows:
            if (c["auto_email"] and c["email"] and not c["opted_out"] and c["status"] in ("contacted", "maybe", "yes")
                    and c["auto_sent"] < MAX_AUTO_EMAILS and (c["next_follow_up"] or "9999") <= t.isoformat()
                    and (c["last_auto_at"] or "") < t.isoformat() and not match(c, idx)[0]):
                key = "email_last_call" if t >= LAST_CALL_FROM else "email_follow_up"
                owner = names.get(c["owner_id"], ADMIN_NAME)
                try:
                    _sender(c["email"], tpls["email_subject"], render(tpls[key], c, owner) + _footer(c))
                    sent_ids.append((c["id"], key))
                except Exception as e:  # keep going; log it
                    sent_ids.append((c["id"], "error: " + str(e)[:80]))
    nxt = min(t + timedelta(days=FOLLOW_UP_DAYS), EVENT_DAY - timedelta(days=1)).isoformat()
    with _db_lock, _connect() as con:
        for cid, key in sent_ids:
            if key.startswith("error"):
                _log(con, cid, "automation", "email_failed", key)
                continue
            con.execute("UPDATE contacts SET auto_sent=auto_sent+1, last_auto_at=?, next_follow_up=?, "
                        "last_contacted_at=? WHERE id=?", (t.isoformat(), nxt, now_iso(), cid))
            _log(con, cid, "automation", "emailed", key)
            out["followups"] += 1

    # digests: who's due today, per owner (partners with an email, and Gianni at DIGEST_TO / SMTP_FROM)
    due_by_owner = {}
    for c in rows:
        if c["opted_out"] or c["status"] == "declined" or match(c, idx)[0]:
            continue
        if c["status"] == "new" or (c["next_follow_up"] or "9999") <= t.isoformat():
            due_by_owner.setdefault(c["owner_id"], []).append(c)
    recipients = [(p["id"], p["name"], p["email"]) for p in partners if p["email"]]
    admin_to = os.environ.get("DIGEST_TO") or os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER")
    if admin_to:
        recipients.append((None, ADMIN_NAME, admin_to))
    for oid, name, to in recipients:
        due = due_by_owner.get(oid, [])
        if not due:
            continue
        lines = [f"- {c['name']}" + (" (new: first message)" if c["status"] == "new" else " (follow up)") for c in due]
        body = (f"Ciao {name},\n\n{len(due)} {'person is' if len(due) == 1 else 'people are'} due a message today "
                f"for the Dec 6 dinner (anyone who has booked is already off the list):\n\n" + "\n".join(lines[:40]) +
                f"\n\nOpen your list and tap Text, WhatsApp or Email next to each name:\n{SERVER_URL}/team\n\nGrazie!")
        try:
            _sender(to, f"Sfida: {len(due)} to message today", body)
            out["digests"] += 1
        except Exception:
            pass
    return out


def _scheduler():
    while True:
        try:
            if datetime.now(TZ).hour >= 9:
                run_daily()
        except Exception:
            pass
        time.sleep(600)


def init(app, bookings_source):
    try:
        init_db()
    except OSError:
        # Disk not attached (or not writable): never take the booking server down over this.
        # Fall back to a local file; the team page shows a warning that it isn't persistent.
        os.environ["OUTREACH_DB"] = os.path.join(os.path.dirname(os.path.abspath(__file__)), "outreach.db")
        init_db()
    set_bookings_source(bookings_source)
    app.register_blueprint(bp)
    if os.environ.get("OUTREACH_SCHEDULER", "1") != "0":
        threading.Thread(target=_scheduler, daemon=True).start()
