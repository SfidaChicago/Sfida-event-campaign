"""Text messages for the Dec 6 dinner, via Telnyx (or Twilio), to people who opted in.

Opt-in paths (consent is recorded with its exact wording, time and source):
  - the form on the landing page (/api/sms/optin), or
  - texting the keyword (SFIDA) to the Twilio number (/sms/inbound).
Automatic sends (only when automation is switched on, 9 AM-8 PM Chicago, and never to anyone who has booked,
matched by phone against paid Stripe bookings):
  confirm    right after opting in
  follow_up  once, 2+ days after opting in, Dec 1-3
  last_call  Friday Dec 4 from noon
  closing    Sunday Dec 6, 10 AM-1 PM ("booking closes at 3 PM")
  reminder   Saturday Dec 5 from noon, to everyone who booked and gave a phone (informational, not marketing)
STOP / START / HELP are honoured (Twilio also handles them on the number).
"""
import base64
import hashlib
import hmac
import json
import os
import re
import threading
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta

from flask import Blueprint, Response, jsonify, request

import outreach
from outreach import TZ, _connect, _db_lock, digits, now_iso

bp = Blueprint("sms", __name__)
SITE = outreach.SITE
KEYWORD = os.environ.get("SMS_KEYWORD", "SFIDA").upper()
JOIN_WORDS = {KEYWORD, "JOIN", "DINNER"}
STOP_WORDS = {"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT", "REVOKE", "OPTOUT"}
START_WORDS = {"START", "UNSTOP", "YES"}
HELP_WORDS = {"HELP", "INFO"}
FIRST_HOUR, LAST_HOUR = 9, 20  # sends only between 9:00 AM and 8:00 PM Chicago

CONSENT_TEXT = ("Yes, text me about Chef Gianni Secchi's Dec 6 dinner at SUSU: up to 4 messages. Msg & data rates "
                "may apply. Reply STOP to opt out, HELP for help. Consent isn't a condition of purchase.")
LINK = SITE + "?utm_source=sms"
MESSAGES = {
    "confirm": ("Osteria Sfida: you're in for texts about Chef Gianni Secchi's Dec 6 dinner at SUSU. Up to 4 msgs. "
                "Msg & data rates may apply. Reply HELP for help, STOP to opt out. Menu & booking: " + LINK),
    "follow_up": ("Osteria Sfida: seats for Sunday Dec 6 at SUSU are going. Seven Sardinian courses by Chef Gianni "
                  "Secchi, 5:00 or 7:30 PM. $40 a guest holds your seat: " + LINK + " Reply STOP to opt out"),
    "last_call": ("Osteria Sfida: last call for Sunday's dinner at SUSU. Booking closes Sunday at 3 PM, or sooner if "
                  "the seats go. " + LINK + " Reply STOP to opt out"),
    "closing": ("Osteria Sfida: tonight's dinner at SUSU closes for booking at 3 PM today. " + LINK +
                " Reply STOP to opt out"),
    "reminder": ("Osteria Sfida: see you tomorrow, Sunday Dec 6, at SUSU, 652 W. Randolph St. Your {seating} seating "
                 "is booked for {guests}. Can't make it? Your seats are transferable: reply with the new name."),
    "help": ("Osteria Sfida: texts about Chef Gianni Secchi's Dec 6 dinner at SUSU. Questions? DM @giannisecchi1 on "
             "Instagram. Reply STOP to opt out. " + LINK),
}
SCHEDULE = {  # kind: (first day, last day, start hour, end hour)
    "follow_up": (date(2026, 12, 1), date(2026, 12, 3), 11, 19),
    "last_call": (date(2026, 12, 4), date(2026, 12, 4), 12, 19),
    "closing": (date(2026, 12, 6), date(2026, 12, 6), 10, 13),
    "reminder": (date(2026, 12, 5), date(2026, 12, 5), 12, 19),
}


def init_db():
    with _db_lock, _connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS sms_subscribers(
          phone TEXT PRIMARY KEY, name TEXT, source TEXT, consent_text TEXT, consent_at TEXT, ip TEXT,
          status TEXT DEFAULT 'active', stopped_at TEXT);
        CREATE TABLE IF NOT EXISTS sms_log(
          id INTEGER PRIMARY KEY, phone TEXT, at TEXT, direction TEXT, kind TEXT, body TEXT, sid TEXT, error TEXT);
        """)


def provider():
    """Telnyx if its key is set, otherwise Twilio."""
    return "telnyx" if os.environ.get("TELNYX_API_KEY") else "twilio"


def from_number():
    return os.environ.get("TELNYX_FROM" if provider() == "telnyx" else "TWILIO_FROM", "")


def configured():
    if provider() == "telnyx":
        return all(os.environ.get(k) for k in ("TELNYX_API_KEY", "TELNYX_FROM"))
    return all(os.environ.get(k) for k in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM"))


def e164(d):
    return "+1" + d


def pretty(num):
    d = digits(num)
    return f"({d[:3]}) {d[3:6]}-{d[6:]}" if len(d) == 10 else num or ""


def twilio_send(to, body):
    sid = os.environ["TWILIO_ACCOUNT_SID"]
    data = urllib.parse.urlencode({"To": to, "From": os.environ["TWILIO_FROM"], "Body": body}).encode()
    req = urllib.request.Request(f"https://api.twilio.com/2010-04-01/Accounts/{sid}/Messages.json", data=data)
    auth = base64.b64encode(f"{sid}:{os.environ['TWILIO_AUTH_TOKEN']}".encode()).decode()
    req.add_header("Authorization", "Basic " + auth)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())["sid"]


def telnyx_send(to, body):
    data = json.dumps({"from": os.environ["TELNYX_FROM"], "to": to, "text": body}).encode()
    req = urllib.request.Request("https://api.telnyx.com/v2/messages", data=data, method="POST")
    req.add_header("Authorization", "Bearer " + os.environ["TELNYX_API_KEY"])
    req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())["data"]["id"]


def provider_send(to, body):
    return telnyx_send(to, body) if provider() == "telnyx" else twilio_send(to, body)


_send = provider_send  # tests replace this


def _automation(con):
    return bool(outreach._get_setting(con, "sms_automation", False))


def _already(con, phone, kind):
    return con.execute("SELECT 1 FROM sms_log WHERE phone=? AND kind=? AND direction='out' AND error IS NULL",
                       (phone, kind)).fetchone() is not None


def send(phone, kind, body):
    """Send one text and log it. Returns True on success."""
    sid, err = None, None
    try:
        sid = _send(e164(phone), body)
    except Exception as e:
        err = str(e)[:200]
    with _db_lock, _connect() as con:
        con.execute("INSERT INTO sms_log(phone,at,direction,kind,body,sid,error) VALUES(?,?,?,?,?,?,?)",
                    (phone, now_iso(), "out", kind, body, sid, err))
    return err is None


def subscribe(phone, name, source, ip=""):
    with _db_lock, _connect() as con:
        row = con.execute("SELECT status FROM sms_subscribers WHERE phone=?", (phone,)).fetchone()
        if row and row["status"] == "active":
            return False
        con.execute("INSERT INTO sms_subscribers(phone,name,source,consent_text,consent_at,ip,status) "
                    "VALUES(?,?,?,?,?,?,'active') ON CONFLICT(phone) DO UPDATE SET status='active', stopped_at=NULL, "
                    "source=excluded.source, consent_text=excluded.consent_text, consent_at=excluded.consent_at, "
                    "ip=excluded.ip, name=COALESCE(NULLIF(excluded.name,''), sms_subscribers.name)",
                    (phone, name, source, CONSENT_TEXT if source == "page" else f"Texted '{KEYWORD}' to join",
                     now_iso(), ip))
    return True


def stop(phone):
    with _db_lock, _connect() as con:
        con.execute("UPDATE sms_subscribers SET status='stopped', stopped_at=? WHERE phone=?", (now_iso(), phone))


def active_phones():
    with _connect() as con:
        return {r["phone"] for r in con.execute("SELECT phone FROM sms_subscribers WHERE status='active'")}


def _in_hours(now, start=FIRST_HOUR, end=LAST_HOUR):
    return start <= now.hour < end


def tick(now=None):
    """Send whatever is due. Called every few minutes; each message goes at most once per person."""
    now = now or datetime.now(TZ)
    out = {"sent": 0, "skipped": None}
    if not configured():
        out["skipped"] = "Texting isn't set up (keys missing in Render)."
        return out
    with _connect() as con:
        if not _automation(con):
            out["skipped"] = "Automatic texts are off."
            return out
        subs = [dict(r) for r in con.execute("SELECT * FROM sms_subscribers WHERE status='active'")]
    if not _in_hours(now):
        out["skipped"] = "Outside 9 AM-8 PM."
        return out
    try:
        bookings = outreach._bookings_source() if outreach._bookings_source else []
    except Exception:
        out["skipped"] = "Couldn't read bookings; nothing sent."
        return out
    booked = {digits(b.get("phone")): b for b in bookings if len(digits(b.get("phone"))) == 10}
    today = now.date()

    def due(kind):
        first, last, h1, h2 = SCHEDULE[kind]
        return first <= today <= last and h1 <= now.hour < h2

    todo = []
    with _connect() as con:
        for s in subs:
            p = s["phone"]
            if not _already(con, p, "confirm"):
                todo.append((p, "confirm", MESSAGES["confirm"]))
                continue
            if p in booked:
                continue
            for kind in ("follow_up", "last_call", "closing"):
                if not due(kind) or _already(con, p, kind):
                    continue
                if kind == "follow_up" and s["consent_at"] > (now - timedelta(days=2)).isoformat():
                    continue
                todo.append((p, kind, MESSAGES[kind]))
                break  # one marketing text per person per run
        if due("reminder"):
            for p, b in booked.items():
                if not _already(con, p, "reminder"):
                    g = int(b.get("guests") or 0)
                    todo.append((p, "reminder", MESSAGES["reminder"].format(
                        seating=b.get("seating") or "", guests=f"{g} guest{'s' if g != 1 else ''}")))
    for p, kind, body in todo:
        out["sent"] += 1 if send(p, kind, body) else 0
    return out


# ---------- public endpoints ----------

_recent_optins = {}


def _throttled(ip):
    """At most 5 sign-ups per IP per hour, so nobody can enrol a list of other people's numbers."""
    import time
    now = time.time()
    hits = [t for t in _recent_optins.get(ip, []) if now - t < 3600]
    _recent_optins[ip] = hits + [now]
    return len(hits) >= 5


@bp.post("/api/sms/optin")
def optin():
    body = request.get_json(silent=True) or {}
    d = digits(body.get("phone"))
    if len(d) != 10 or d[0] in "01":
        return jsonify(error="Enter a 10-digit US mobile number."), 400
    if body.get("consent") is not True:
        return jsonify(error="Tick the box to agree to the texts."), 400
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "").split(",")[0].strip()
    if _throttled(ip):
        return jsonify(error="Too many sign-ups from this connection. Try again later."), 429
    new = subscribe(d, (body.get("name") or "").strip()[:80], "page", ip)
    if new and configured() and _in_hours(datetime.now(TZ), 8, 21):
        with _connect() as con:
            if _automation(con):
                send(d, "confirm", MESSAGES["confirm"])
    return jsonify(ok=True, new=new)


def _valid_signature():
    token = os.environ.get("TWILIO_AUTH_TOKEN")
    if not token:
        return False
    url = outreach.SERVER_URL.rstrip("/") + "/sms/inbound"
    payload = url + "".join(k + v for k, v in sorted(request.form.items()))
    expected = base64.b64encode(hmac.new(token.encode(), payload.encode(), hashlib.sha1).digest()).decode()
    return hmac.compare_digest(expected, request.headers.get("X-Twilio-Signature", ""))


def _twiml(text=None):
    body = f"<Message>{_xml(text)}</Message>" if text else ""
    return Response(f'<?xml version="1.0" encoding="UTF-8"?><Response>{body}</Response>', mimetype="text/xml")


def _xml(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def handle_inbound(d, text, msg_id):
    """Shared by both providers. Returns the confirmation text to send back, or None."""
    word = re.sub(r"[^A-Z]", "", text.upper())
    with _db_lock, _connect() as con:
        con.execute("INSERT INTO sms_log(phone,at,direction,kind,body,sid) VALUES(?,?,?,?,?,?)",
                    (d, now_iso(), "in", "reply", text[:1000], msg_id))
    if word in STOP_WORDS:
        stop(d)  # the provider sends the opt-out confirmation itself
        return None
    if word in START_WORDS:
        subscribe(d, "", "keyword")
        return None
    if word in HELP_WORDS:
        return None  # the provider's HELP auto-reply covers this
    if word in JOIN_WORDS:
        subscribe(d, "", "keyword")
        return MESSAGES["confirm"]
    _notify_admin(d, text)
    return None


@bp.post("/sms/inbound")
def inbound():
    """Twilio webhook (form-encoded, replies with TwiML)."""
    if not _valid_signature():
        return Response("Forbidden", status=403)
    d = digits(request.form.get("From"))
    reply = handle_inbound(d, (request.form.get("Body") or "").strip(), request.form.get("MessageSid"))
    if reply:
        with _db_lock, _connect() as con:
            con.execute("INSERT INTO sms_log(phone,at,direction,kind,body) VALUES(?,?,?,?,?)",
                        (d, now_iso(), "out", "confirm", reply))
    return _twiml(reply)


def _telnyx_signature_ok(raw):
    """Telnyx signs webhooks with Ed25519 over '<timestamp>|<raw body>' (public key from the portal)."""
    key, sig, ts = (os.environ.get("TELNYX_PUBLIC_KEY"), request.headers.get("telnyx-signature-ed25519"),
                    request.headers.get("telnyx-timestamp"))
    if not (key and sig and ts):
        return False
    try:
        import time
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        if abs(time.time() - int(ts)) > 300:
            return False
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key)).verify(
            base64.b64decode(sig), ts.encode() + b"|" + raw)
        return True
    except Exception:
        return False


@bp.post("/sms/telnyx")
def inbound_telnyx():
    """Telnyx webhook (JSON). Replies go out through the API."""
    raw = request.get_data()
    if not _telnyx_signature_ok(raw):
        return Response("Forbidden", status=403)
    data = (json.loads(raw or b"{}").get("data") or {})
    if data.get("event_type") != "message.received":
        return jsonify(ok=True)  # delivery reports etc.
    p = data.get("payload") or {}
    d = digits((p.get("from") or {}).get("phone_number"))
    reply = handle_inbound(d, (p.get("text") or "").strip(), p.get("id"))
    if reply and configured():
        threading.Thread(target=send, args=(d, "confirm", reply), daemon=True).start()
    return jsonify(ok=True)


def _notify_admin(phone, text):
    to = os.environ.get("DIGEST_TO") or os.environ.get("SMTP_FROM") or os.environ.get("SMTP_USER")
    if not (to and outreach.smtp_configured()):
        return
    threading.Thread(target=lambda: _safe(outreach._sender, to, f"Sfida: text from {pretty(phone)}",
                                          f"{pretty(phone)} replied:\n\n{text}\n\nReply from your phone, or see "
                                          f"{outreach.SERVER_URL}/team"), daemon=True).start()


def _safe(fn, *a):
    try:
        fn(*a)
    except Exception:
        pass


# ---------- admin endpoints (team dashboard) ----------

def _admin():
    a = outreach._auth()
    return a and a[0] == "admin"


@bp.get("/api/sms/status")
def status():
    if not _admin():
        return jsonify(error="Unauthorized"), 401
    with _connect() as con:
        counts = {r["status"]: r["n"] for r in con.execute(
            "SELECT status, COUNT(*) n FROM sms_subscribers GROUP BY status")}
        sent = {r["kind"]: r["n"] for r in con.execute(
            "SELECT kind, COUNT(*) n FROM sms_log WHERE direction='out' AND error IS NULL GROUP BY kind")}
        errors = con.execute("SELECT COUNT(*) FROM sms_log WHERE error IS NOT NULL").fetchone()[0]
        replies = [dict(r) for r in con.execute(
            "SELECT phone, at, body FROM sms_log WHERE direction='in' ORDER BY id DESC LIMIT 25")]
        subs = [dict(r) for r in con.execute(
            "SELECT phone, name, source, consent_at, status FROM sms_subscribers ORDER BY consent_at DESC LIMIT 200")]
        automation = _automation(con)
    for r in replies + subs:
        r["phone"] = pretty(r["phone"])
    return jsonify(configured=configured(), provider=provider().title(), number=pretty(from_number()[-10:]),
                   keyword=KEYWORD, automation=automation, active=counts.get("active", 0),
                   stopped=counts.get("stopped", 0), sent=sent, errors=errors, replies=replies, subscribers=subs,
                   schedule="Confirmation right away · follow-up Dec 1-3 (2+ days after joining) · last call Fri Dec 4 "
                            "from noon · Sun Dec 6 10 AM-1 PM 'closes at 3 PM' · reminder to everyone booked Sat Dec 5 "
                            "from noon. Never after 8 PM, never to anyone who has booked.")


@bp.put("/api/sms/automation")
def set_automation():
    if not _admin():
        return jsonify(error="Unauthorized"), 401
    on = bool((request.get_json(silent=True) or {}).get("on"))
    with _db_lock, _connect() as con:
        outreach._set_setting(con, "sms_automation", on)
    return jsonify(ok=True, automation=on)


@bp.post("/api/sms/test")
def test_send():
    if not _admin():
        return jsonify(error="Unauthorized"), 401
    if not configured():
        return jsonify(error="Add the texting keys in Render first (campaign/sms-setup.md)."), 400
    d = digits((request.get_json(silent=True) or {}).get("phone"))
    if len(d) != 10:
        return jsonify(error="Enter a 10-digit number."), 400
    ok = send(d, "test", "Osteria Sfida: test text from the team dashboard. It works!")
    with _connect() as con:
        err = con.execute("SELECT error FROM sms_log ORDER BY id DESC LIMIT 1").fetchone()["error"]
    return (jsonify(ok=True) if ok else (jsonify(error=f"{provider().title()} refused the message ({err}). Check the "
                                                       "number is approved and the keys are right."), 502))


@bp.post("/api/sms/run-now")
def run_now():
    if not _admin():
        return jsonify(error="Unauthorized"), 401
    return jsonify(tick())


def _scheduler():
    import time
    while True:
        try:
            tick()
        except Exception:
            pass
        time.sleep(300)


def init(app):
    init_db()
    app.register_blueprint(bp)
    outreach.set_sms_source(active_phones)
    if os.environ.get("OUTREACH_SCHEDULER", "1") != "0":
        threading.Thread(target=_scheduler, daemon=True).start()
