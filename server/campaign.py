"""SUSU guest-list email campaign for the Dec 6 dinner, run from the team dashboard.

- Import SUSU's guest list (OpenTable Guest Center .xlsx export, or CSV). Only guests opted in to marketing are kept.
- Three planned emails (invitation, reminder, last call), each with its own audience, wording and send time.
- When automation is on, a background job sends whatever is due through SUSU's own mailbox (SMTP), at a steady
  pace and under a daily cap, skipping anyone who has booked (matched by email against paid Stripe bookings) or
  unsubscribed. Every email has SUSU's address, an unsubscribe link and a one-click List-Unsubscribe header.
- Clicks go through /e/c/<token> (so the dashboard counts them) to the booking page with ?ref=susu-email.
"""
import csv
import html
import io
import os
import re
import secrets
import smtplib
import threading
import time
from datetime import datetime, timedelta
from email.message import EmailMessage

from flask import Blueprint, Response, jsonify, redirect, request

import outreach
from outreach import TZ, _connect, _db_lock, norm_email, now_iso

bp = Blueprint("campaign", __name__)
SITE = outreach.SITE
REF = "susu-email"
SEGMENTS = ("vip_regulars", "visited_once", "never_visited")
SEGMENT_LABELS = {"vip_regulars": "Regulars & VIPs", "visited_once": "Dined once", "never_visited": "Not dined yet"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[a-zA-Z]{2,}$")
_TEMPLATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "email_template.html")
_tick_lock = threading.Lock()

INVITE_BODY = (
    "On Sunday, December 6, we're handing our kitchen to our friend **Chef Gianni Secchi** for one night.\n\n"
    "Gianni trained under his brother Stefano Secchi at **Rezdôra** in New York: a Michelin star, three stars from "
    "The New York Times, and No. 4 on 50 Top Italy's 2026 list of the best Italian restaurants outside Italy. His "
    "family is from Sardinia, and this is his first dinner in Chicago: seven courses from the island, made with the "
    "Emilia-Romagna cooking he learned at Rezdôra.\n\n"
    "We'd love to see you at the table.")
REMINDER_BODY = (
    "A quick note about Sunday's dinner with Chef Gianni Secchi.\n\n"
    "One of his pastas carries another chef's name. Years ago in Sardinia, Gianni cooked under Chef Simone Brunelli, "
    "whose lobster flavor he chased for more than ten years before finding it again in his brother's kitchen at "
    "Rezdôra. So the **Strozzapreti Brunelli** is on the menu, with his name on it.\n\n"
    "The other is closer to home: **Cassuli ai Funghi**, porcini and pecorino sardo, with orange zest the way his "
    "Zia Anna made it.\n\n"
    "Booking closes Sunday at 3 PM, or sooner if the seats go.")
LASTCALL_BODY = (
    "It's tomorrow: seven courses from Sardinia by Chef Gianni Secchi, here in our kitchen, at 5:00 or 7:30 PM.\n\n"
    "Booking closes Sunday at 3 PM. If you've been meaning to book, this is the moment.")
DEFAULT_SENDS = [
    {"key": "invite", "name": "1 · Invitation", "scheduled_at": "2026-11-30T17:30",
     "subject": "One night only: Chef Gianni Secchi takes over our kitchen",
     "preheader": "Sunday, Dec 6. Seven courses from Sardinia. Two seatings, 100 seats.",
     "eyebrow": "SUSU presents · one night only", "headline": "Chef Gianni Secchi<br>in our kitchen",
     "subhead": "Sunday, December 6 · 5:00 or 7:30 PM", "body": INVITE_BODY, "cta": "Reserve your seat",
     "show_pastas": 1},
    {"key": "reminder", "name": "2 · Reminder", "scheduled_at": "2026-12-03T18:00",
     "subject": "The chef's name on the menu (and why it's there)",
     "preheader": "Two pastas, two memories. Sunday at SUSU.",
     "eyebrow": "This Sunday at SUSU", "headline": "Two pastas,<br>two memories",
     "subhead": "Sunday, December 6 · 5:00 or 7:30 PM", "body": REMINDER_BODY, "cta": "Reserve your seat",
     "show_pastas": 1},
    {"key": "lastcall", "name": "3 · Last call", "scheduled_at": "2026-12-05T10:00",
     "subject": "Tomorrow night at SUSU",
     "preheader": "Chef Gianni Secchi's seven-course dinner. Booking closes Sunday at 3 PM.",
     "eyebrow": "Tomorrow at SUSU", "headline": "Tomorrow night",
     "subhead": "Sunday, December 6 · 5:00 or 7:30 PM", "body": LASTCALL_BODY, "cta": "Book your seat",
     "show_pastas": 0},
]
EDITABLE = ("style", "name", "subject", "preheader", "eyebrow", "headline", "subhead", "body", "cta", "show_pastas",
            "scheduled_at", "audience", "exclude_booked")


# ---------- storage ----------

def init_db():
    with _db_lock, _connect() as con:
        con.executescript("""
        CREATE TABLE IF NOT EXISTS campaign_contacts(
          id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL, first TEXT, last TEXT, segment TEXT,
          source TEXT, unsubscribed INTEGER DEFAULT 0, unsubscribed_at TEXT, added_at TEXT);
        CREATE TABLE IF NOT EXISTS campaign_sends(
          id INTEGER PRIMARY KEY, key TEXT UNIQUE, name TEXT, subject TEXT, preheader TEXT, eyebrow TEXT,
          headline TEXT, subhead TEXT, body TEXT, cta TEXT, show_pastas INTEGER DEFAULT 1, scheduled_at TEXT,
          audience TEXT, exclude_booked INTEGER DEFAULT 1, status TEXT DEFAULT 'scheduled', started_at TEXT,
          finished_at TEXT);
        CREATE TABLE IF NOT EXISTS campaign_deliveries(
          id INTEGER PRIMARY KEY, send_id INTEGER, contact_id INTEGER, token TEXT UNIQUE, status TEXT,
          at TEXT, error TEXT, opened_at TEXT, clicked_at TEXT, UNIQUE(send_id, contact_id));
        """)
        cols = [c["name"] for c in con.execute("PRAGMA table_info(campaign_sends)")]
        if "style" not in cols:  # plain personal letter is the default: it reaches the inbox from a Gmail account
            con.execute("ALTER TABLE campaign_sends ADD COLUMN style TEXT DEFAULT 'plain'")
        if not con.execute("SELECT 1 FROM campaign_sends").fetchone():
            for d in DEFAULT_SENDS:
                con.execute("INSERT INTO campaign_sends(key,name,subject,preheader,eyebrow,headline,subhead,body,cta,"
                            "show_pastas,scheduled_at,audience,exclude_booked,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,1,"
                            "'scheduled')",
                            (d["key"], d["name"], d["subject"], d["preheader"], d["eyebrow"], d["headline"],
                             d["subhead"], d["body"], d["cta"], d["show_pastas"], d["scheduled_at"],
                             ",".join(SEGMENTS)))


def _setting(key, default=None):
    with _connect() as con:
        return outreach._get_setting(con, key, default)


def _set(key, value):
    with _db_lock, _connect() as con:
        outreach._set_setting(con, key, value)


def automation_on():
    return bool(_setting("campaign_automation", False))


def configured():
    return bool(os.environ.get("CAMPAIGN_SMTP_USER") and os.environ.get("CAMPAIGN_SMTP_PASS")
                and os.environ.get("CAMPAIGN_FROM"))


def daily_cap():
    return outreach_int("CAMPAIGN_DAILY_CAP", 450)


def per_minute():
    return outreach_int("CAMPAIGN_PER_MINUTE", 8)


def outreach_int(name, default):
    try:
        return max(1, int(os.environ.get(name, default)))
    except ValueError:
        return default


# ---------- import ----------

def _rows_from_upload(filename, data):
    if filename.lower().endswith((".xlsx", ".xlsm")):
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        return [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]
    text = data.decode("utf-8-sig", errors="replace")
    return list(csv.reader(io.StringIO(text)))


def _truthy(v):
    return str(v).strip().lower() in ("true", "yes", "y", "1", "opted in", "subscribed")


def parse_guests(filename, data):
    rows = _rows_from_upload(filename, data)
    header_i = next((i for i, r in enumerate(rows[:15]) if any(re.fullmatch(r"\s*e-?mail( address)?\s*", c, re.I)
                                                                for c in r)), None)
    if header_i is None:
        raise ValueError("Couldn't find an Email column in the file.")
    head = [c.strip().lower() for c in rows[header_i]]

    def col(*pats):
        for p in pats:
            for i, h in enumerate(head):
                if re.fullmatch(p, h):
                    return i
        return None
    c_email, c_first, c_last = col(r"e-?mail( address)?"), col(r"first( name)?"), col(r"last( name)?")
    c_name, c_opt = col(r"guest name", r"name", r"full name"), col(r"marketing opt-?in", r".*opt-?in.*")
    c_visits, c_seg = col(r"completed visits", r"visits"), col(r"segment")
    c_tags, c_rel = col(r"guest tags", r"tags"), col(r"special relationship")
    out, skipped_optout, skipped_bad = [], 0, 0
    for r in rows[header_i + 1:]:
        get = lambda i: (r[i].strip() if i is not None and i < len(r) and r[i] is not None else "")  # noqa: E731
        email = norm_email(get(c_email))
        if not EMAIL_RE.match(email):
            skipped_bad += 1 if any(x.strip() for x in r) else 0
            continue
        if c_opt is not None and not _truthy(get(c_opt)):
            skipped_optout += 1
            continue
        first, last = get(c_first), get(c_last)
        if not first and get(c_name):
            parts = " ".join(get(c_name).split()).split(" ")
            first, last = parts[0], " ".join(parts[1:])
        first = first.title() if first.isupper() or first.islower() else first
        seg = get(c_seg)
        if seg not in SEGMENTS:
            try:
                visits = float(get(c_visits) or 0)
            except ValueError:
                visits = 0
            tagged = bool(get(c_tags) or get(c_rel))
            seg = "vip_regulars" if visits >= 2 or tagged else ("visited_once" if visits >= 1 else "never_visited")
        out.append({"email": email, "first": first[:60], "last": last[:80], "segment": seg})
    return out, skipped_optout, skipped_bad


def import_guests(filename, data):
    guests, skipped_optout, skipped_bad = parse_guests(filename, data)
    added = updated = 0
    with _db_lock, _connect() as con:
        for g in guests:
            row = con.execute("SELECT id FROM campaign_contacts WHERE email=?", (g["email"],)).fetchone()
            if row:
                con.execute("UPDATE campaign_contacts SET first=?, last=?, segment=? WHERE id=?",
                            (g["first"], g["last"], g["segment"], row["id"]))
                updated += 1
            else:
                con.execute("INSERT INTO campaign_contacts(email,first,last,segment,source,added_at) "
                            "VALUES(?,?,?,?,?,?)", (g["email"], g["first"], g["last"], g["segment"], filename[:80],
                                                    now_iso()))
                added += 1
    return {"added": added, "updated": updated, "skipped_not_opted_in": skipped_optout, "skipped_bad_email": skipped_bad}


# ---------- rendering ----------

def booking_link(send_key):
    return f"{SITE}?ref={REF}&utm_source=susu&utm_medium=email&utm_campaign=dec6&utm_content={send_key}"


def _body_html(text, first):
    out = []
    for para in [p.strip() for p in (text or "").split("\n\n") if p.strip()]:
        p = html.escape(para.replace("{first}", first)).replace("\n", "<br>")
        p = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", p)
        out.append(f'<p style="margin:0 0 16px;">{p}</p>')
    return "\n    ".join(out)


PASTAS = """<tr><td class="pad" style="padding:22px 44px 6px;">
    <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"><tr>
      <td class="stack" width="220" valign="top" style="width:220px;"><img src="[[ASSETS]]email-cassuli.jpg" width="220" alt="Cassuli ai Funghi with porcini, pecorino sardo and orange zest" style="display:block;width:220px;height:auto;border:0;"></td>
      <td class="stack stacktext" valign="top" style="padding:4px 0 0 24px;font-family:Georgia,serif;font-size:16px;line-height:1.6;color:#3a322b;">
        <div style="font-size:11px;letter-spacing:2px;text-transform:uppercase;color:#7a1f2b;padding-bottom:8px;">Two of the three pastas</div>
        <p style="margin:0 0 12px;"><i>Cassuli ai Funghi</i>: porcini and pecorino sardo, with orange zest the way his Zia Anna made it.</p>
        <p style="margin:0;"><i>Strozzapreti Brunelli</i>: named for the chef he cooked under in Sardinia, whose lobster flavor Gianni chased for ten years before finding it again in his brother's kitchen.</p>
      </td>
    </tr></table>
  </td></tr>"""


def tracking_on():
    """Click redirect + open pixel. Off by default: both are spam signals for mail sent from a Gmail account."""
    return os.environ.get("CAMPAIGN_TRACKING", "0") == "1"


def render(send, contact=None, token=None):
    server = outreach.SERVER_URL.rstrip("/")
    first = (contact or {}).get("first") or "there"
    track = bool(token) and tracking_on()
    link = f"{server}/e/c/{token}" if track else booking_link(send["key"])
    unsub = f"{server}/e/u/{token}" if token else "#"
    pixel = (f'<img src="{server}/e/o/{token}.gif" width="1" height="1" alt="" style="display:block;border:0;">'
             if track else "")
    if (send.get("style") or "plain") == "plain":
        return _render_plain(send, first, link, unsub)
    with open(_TEMPLATE, encoding="utf-8") as f:
        tpl = f.read()
    rep = {
        "[[SUBJECT]]": html.escape(send["subject"]), "[[PREHEADER]]": html.escape(send["preheader"] or ""),
        "[[EYEBROW]]": html.escape(send["eyebrow"] or ""),
        "[[HEADLINE]]": html.escape(send["headline"] or "").replace("&lt;br&gt;", "<br>"),
        "[[SUBHEAD]]": html.escape(send["subhead"] or ""), "[[FIRST_NAME]]": html.escape(first),
        "[[BODY]]": _body_html(send["body"], first), "[[PASTAS]]": PASTAS if send["show_pastas"] else "",
        "[[CTA]]": html.escape(send["cta"] or "Reserve your seat"), "[[LINK]]": html.escape(link),
        "[[UNSUB]]": html.escape(unsub), "[[PIXEL]]": pixel, "[[ASSETS]]": SITE + "assets/",
    }
    out = tpl
    for k, v in rep.items():
        out = out.replace(k, v)
    out = out.replace("[[ASSETS]]", SITE + "assets/")
    text = (f"Hi {first},\n\n" + re.sub(r"\*\*(.+?)\*\*", r"\1", (send["body"] or "").replace("{first}", first)) +
            "\n\nSunday, December 6 · seatings at 5:00 and 7:30 PM\nSeven courses · $120, or $170 with seven paired "
            "Italian wines\n$40 holds your seat. It's part of your bill, not extra, and if plans change you can send a friend in your place.\n\n"
            f"{send['cta'] or 'Reserve your seat'}: {link}\n\nSee you at SUSU,\nThe SUSU team\n\n--\nSUSU · 652 W. "
            f"Randolph St., Chicago, IL 60661\nYou're receiving this because you dined with or reserved at SUSU and "
            f"opted in to hear from us. Unsubscribe: {unsub}\n")
    return send["subject"], out, text, unsub


def _render_plain(send, first, link, unsub):
    """A short personal letter: no images, no layout, one link. What Gmail expects from a person."""
    body = (send["body"] or "").replace("{first}", first)
    plain_body = re.sub(r"\*\*(.+?)\*\*", r"\1", body)
    cta = send["cta"] or "Reserve your seat"
    details = ("Sunday, December 6, seatings at 5:00 and 7:30 PM. Seven courses, $120, or $170 with seven paired "
               "Italian wines. $40 holds your seat: it's part of your bill, not an extra charge, and if plans change you "
               "can send a friend in your place.")
    text = (f"Hi {first},\n\n{plain_body}\n\n{details}\n\n{cta}: {link}\n\nSee you at SUSU,\nThe SUSU team\n\n"
            f"--\nSUSU, 652 W. Randolph St., Chicago, IL 60661. You're getting this because you dined with or reserved "
            f"at SUSU and opted in to hear from us. Unsubscribe: {unsub}\n")
    paras = _body_html(body, first).replace('style="margin:0 0 16px;"', 'style="margin:0 0 14px"')
    h = (f'<div style="font-family:Arial,Helvetica,sans-serif;font-size:15px;line-height:1.55;color:#222;'
         f'max-width:560px">'
         f'<p style="margin:0 0 14px">Hi {html.escape(first)},</p>{paras}'
         f'<p style="margin:0 0 14px">{html.escape(details)}</p>'
         f'<p style="margin:0 0 14px"><a href="{html.escape(link)}">{html.escape(cta)}</a></p>'
         f'<p style="margin:0 0 22px">See you at SUSU,<br>The SUSU team</p>'
         f'<p style="margin:0;font-size:12px;color:#777">SUSU, 652 W. Randolph St., Chicago, IL 60661. You\'re getting '
         f'this because you dined with or reserved at SUSU and opted in to hear from us. '
         f'<a href="{html.escape(unsub)}" style="color:#777">Unsubscribe</a></p></div>')
    return send["subject"], h, text, unsub


# ---------- sending ----------

class Mailer:
    """One SMTP connection reused for a batch."""

    def __init__(self):
        self.s = None

    def __enter__(self):
        host = os.environ.get("CAMPAIGN_SMTP_HOST", "smtp.gmail.com")
        port = int(os.environ.get("CAMPAIGN_SMTP_PORT", "587"))
        self.s = smtplib.SMTP(host, port, timeout=30)
        self.s.starttls()
        self.s.login(os.environ["CAMPAIGN_SMTP_USER"], os.environ["CAMPAIGN_SMTP_PASS"])
        return self

    def send(self, to, subject, html_body, text_body, unsub_url):
        msg = EmailMessage()
        msg["From"] = os.environ["CAMPAIGN_FROM"]
        msg["To"] = to
        msg["Subject"] = subject
        if os.environ.get("CAMPAIGN_REPLY_TO"):
            msg["Reply-To"] = os.environ["CAMPAIGN_REPLY_TO"]
        if unsub_url.startswith("http"):
            msg["List-Unsubscribe"] = f"<{unsub_url}>"
            msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")
        self.s.send_message(msg)

    def __exit__(self, *a):
        try:
            self.s.quit()
        except Exception:
            pass


_mailer_factory = Mailer  # tests replace this


def _now():
    return datetime.now(TZ)


def _parse_local(s):
    return datetime.fromisoformat(s).replace(tzinfo=TZ) if s and "+" not in s[10:] and "-" not in s[10:] \
        else datetime.fromisoformat(s)


def sent_today(con, now):
    start = now.replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    return con.execute("SELECT COUNT(*) FROM campaign_deliveries WHERE status='sent' AND at>=?", (start,)).fetchone()[0]


def _queue(con, send):
    segs = [s for s in (send["audience"] or "").split(",") if s in SEGMENTS]
    if not segs:
        return 0
    # most likely to book first, so a daily cap only ever delays the least likely
    rows = con.execute(f"SELECT id FROM campaign_contacts WHERE unsubscribed=0 AND segment IN "
                       f"({','.join('?' * len(segs))}) ORDER BY CASE segment WHEN 'vip_regulars' THEN 0 "
                       f"WHEN 'visited_once' THEN 1 ELSE 2 END, id", segs).fetchall()
    n = 0
    for r in rows:
        cur = con.execute("INSERT OR IGNORE INTO campaign_deliveries(send_id,contact_id,token,status) "
                          "VALUES(?,?,?,'queued')", (send["id"], r["id"], secrets.token_urlsafe(18)))
        n += cur.rowcount
    return n


def tick(now=None, force_send_id=None):
    """Send what's due. Safe to call every minute; respects the per-minute pace and the daily cap."""
    now = now or _now()
    if not _tick_lock.acquire(blocking=False):
        return {"sent": 0, "skipped": "Already sending."}
    try:
        if not configured():
            return {"sent": 0, "skipped": "Sending account not connected."}
        if not automation_on() and force_send_id is None:
            return {"sent": 0, "skipped": "Automation is off."}
        with _db_lock, _connect() as con:
            budget = min(per_minute(), daily_cap() - sent_today(con, now))
            if budget <= 0:
                return {"sent": 0, "skipped": "Daily limit reached; continuing tomorrow."}
            sends = [dict(r) for r in con.execute(
                "SELECT * FROM campaign_sends WHERE status IN ('scheduled','sending') ORDER BY scheduled_at")]
            # due = its time has come, or it has already started (e.g. "Send now" before its scheduled time)
            due = [s for s in sends if (force_send_id is not None and s["id"] == force_send_id) or
                   (force_send_id is None and (s["status"] == "sending" or _parse_local(s["scheduled_at"]) <= now))]
            for s in due:
                if s["status"] == "scheduled":
                    _queue(con, s)
                    con.execute("UPDATE campaign_sends SET status='sending', started_at=? WHERE id=?",
                                (now_iso(), s["id"]))
                    s["status"] = "sending"
        if not due:
            return {"sent": 0, "skipped": "Nothing due."}
        try:
            idx = outreach.booking_index()
        except Exception:
            return {"sent": 0, "skipped": "Couldn't read bookings; will retry."}
        booked = set(idx["email"].keys())
        sent = 0
        try:
            with _mailer_factory() as m:
                for s in due:
                    if budget <= 0:
                        break
                    with _connect() as con:
                        batch = [dict(r) for r in con.execute(
                            "SELECT d.id, d.token, c.email, c.first, c.unsubscribed FROM campaign_deliveries d "
                            "JOIN campaign_contacts c ON c.id=d.contact_id WHERE d.send_id=? AND d.status='queued' "
                            "ORDER BY d.id LIMIT ?", (s["id"], budget + 500))]  # skipped guests don't use the pace
                    for d in batch:
                        if budget <= 0:
                            break
                        status, err = "sent", None
                        if d["unsubscribed"]:
                            status = "skipped_unsubscribed"
                        elif s["exclude_booked"] and d["email"] in booked:
                            status = "skipped_booked"
                        else:
                            try:
                                subj, h, t, unsub = render(s, d, d["token"])
                                m.send(d["email"], subj, h, t, unsub)
                                sent += 1
                                budget -= 1
                            except smtplib.SMTPRecipientsRefused as e:
                                status, err = "failed", str(e)[:200]
                        with _db_lock, _connect() as con:
                            con.execute("UPDATE campaign_deliveries SET status=?, at=?, error=? WHERE id=?",
                                        (status, now.isoformat(timespec="seconds"), err, d["id"]))
                    with _db_lock, _connect() as con:
                        left = con.execute("SELECT COUNT(*) FROM campaign_deliveries WHERE send_id=? AND "
                                           "status='queued'", (s["id"],)).fetchone()[0]
                        if not left:
                            con.execute("UPDATE campaign_sends SET status='done', finished_at=? WHERE id=?",
                                        (now_iso(), s["id"]))
            _set("campaign_last_error", None)
        except (smtplib.SMTPException, OSError) as e:
            _set("campaign_last_error", f"{type(e).__name__}: {str(e)[:200]}")
            return {"sent": sent, "skipped": "Sending account error: " + str(e)[:120]}
        return {"sent": sent, "skipped": None}
    finally:
        _tick_lock.release()


def _scheduler():
    time.sleep(30)  # let the app finish starting before the first run (avoids import races)
    while True:
        try:
            tick()
        except Exception:
            pass
        time.sleep(60)


# ---------- public endpoints: click, open, unsubscribe ----------

GIF = (b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00"
       b"\x01\x00\x01\x00\x00\x02\x02D\x01\x00;")


def _delivery(token):
    with _connect() as con:
        return con.execute("SELECT d.*, s.key FROM campaign_deliveries d JOIN campaign_sends s ON s.id=d.send_id "
                           "WHERE d.token=?", (token,)).fetchone()


@bp.get("/e/c/<token>")
def click(token):
    d = _delivery(token)
    if d:
        with _db_lock, _connect() as con:
            con.execute("UPDATE campaign_deliveries SET clicked_at=COALESCE(clicked_at, ?), "
                        "opened_at=COALESCE(opened_at, ?) WHERE id=?", (now_iso(), now_iso(), d["id"]))
    return redirect(booking_link(d["key"] if d else "email"), 302)


@bp.get("/e/o/<token>.gif")
def opened(token):
    d = _delivery(token)
    if d:
        with _db_lock, _connect() as con:
            con.execute("UPDATE campaign_deliveries SET opened_at=COALESCE(opened_at, ?) WHERE id=?",
                        (now_iso(), d["id"]))
    return Response(GIF, mimetype="image/gif", headers={"Cache-Control": "no-store"})


def _page(title, body):
    return Response("<!doctype html><meta name=viewport content='width=device-width,initial-scale=1'>"
                    f"<title>{title}</title><body style='font:18px/1.5 Georgia,serif;max-width:32em;margin:15vh auto;"
                    f"padding:0 16px;background:#f6f1e7;color:#1a1714'>{body}</body>", mimetype="text/html")


@bp.route("/e/u/<token>", methods=["GET", "POST"])
def unsubscribe(token):
    d = _delivery(token)
    if not d:
        return _page("Unsubscribe", "<h1 style='font-weight:500'>Link not recognised</h1>"
                                    "<p>Reply to the email and we'll take you off the list.</p>")
    if request.method == "POST":
        with _db_lock, _connect() as con:
            con.execute("UPDATE campaign_contacts SET unsubscribed=1, unsubscribed_at=? WHERE id=?",
                        (now_iso(), d["contact_id"]))
        return _page("Unsubscribed", "<h1 style='font-weight:500'>You're unsubscribed</h1>"
                                     "<p>You won't get any more emails about this dinner from SUSU.</p>")
    return _page("Unsubscribe", "<h1 style='font-weight:500'>Unsubscribe?</h1><p>Stop emails from SUSU about the "
                                "Dec 6 dinner.</p><form method=post><button style='font:inherit;padding:10px 22px;"
                                "background:#7a1f2b;color:#fff;border:0;border-radius:2px;cursor:pointer'>"
                                "Unsubscribe</button></form>")


# ---------- admin API (team dashboard) ----------

def _admin():
    a = outreach._auth()
    return bool(a and a[0] == "admin")


def _deny():
    return jsonify(error="Unauthorized"), 401


def _send_stats(con, sid, booked):
    rows = con.execute("SELECT d.status, d.opened_at, d.clicked_at, c.email FROM campaign_deliveries d JOIN "
                       "campaign_contacts c ON c.id=d.contact_id WHERE d.send_id=?", (sid,)).fetchall()
    st = {"queued": 0, "sent": 0, "failed": 0, "skipped_booked": 0, "skipped_unsubscribed": 0, "opened": 0,
          "clicked": 0, "booked": 0}
    for r in rows:
        st[r["status"]] = st.get(r["status"], 0) + 1
        if r["status"] == "sent":
            st["opened"] += 1 if r["opened_at"] else 0
            st["clicked"] += 1 if r["clicked_at"] else 0
            st["booked"] += 1 if r["email"] in booked else 0
    return st


@bp.get("/api/campaign")
def overview():
    if not _admin():
        return _deny()
    try:
        idx = outreach.booking_index()
        booked = set(idx["email"].keys())
    except Exception:
        booked = set()
    now = _now()
    with _connect() as con:
        seg = {s: 0 for s in SEGMENTS}
        for r in con.execute("SELECT segment, COUNT(*) n FROM campaign_contacts WHERE unsubscribed=0 GROUP BY segment"):
            seg[r["segment"]] = r["n"]
        unsub = con.execute("SELECT COUNT(*) FROM campaign_contacts WHERE unsubscribed=1").fetchone()[0]
        emails = [r["email"] for r in con.execute("SELECT email FROM campaign_contacts")]
        sends = []
        for s in con.execute("SELECT * FROM campaign_sends ORDER BY scheduled_at"):
            s = dict(s)
            s["audience"] = [x for x in (s["audience"] or "").split(",") if x]
            s["stats"] = _send_stats(con, s["id"], booked)
            s["audience_size"] = sum(seg[x] for x in s["audience"] if x in seg)
            s["due"] = _parse_local(s["scheduled_at"]) <= now
            sends.append(s)
        today = sent_today(con, now)
    ref = outreach.ref_stats().get(REF, {"bookings": 0, "guests": 0})
    return jsonify(configured=configured(), automation=automation_on(), sender=os.environ.get("CAMPAIGN_FROM", ""),
                   daily_cap=daily_cap(), per_minute=per_minute(), sent_today=today,
                   last_error=_setting("campaign_last_error"), segments=seg, segment_labels=SEGMENT_LABELS,
                   unsubscribed=unsub, total=len(emails), booked_from_list=sum(1 for e in emails if e in booked),
                   ref_guests=ref["guests"], ref_bookings=ref["bookings"], sends=sends,
                   now=now.isoformat(timespec="minutes"))


@bp.post("/api/campaign/import")
def upload():
    if not _admin():
        return _deny()
    f = request.files.get("file")
    if not f:
        return jsonify(error="Choose a file."), 400
    data = f.read(6 * 1024 * 1024 + 1)
    if len(data) > 6 * 1024 * 1024:
        return jsonify(error="File too large (max 6 MB)."), 400
    try:
        return jsonify(import_guests(f.filename or "upload.csv", data))
    except ValueError as e:
        return jsonify(error=str(e)), 400
    except Exception:
        return jsonify(error="Couldn't read that file. Upload the OpenTable .xlsx export or a CSV."), 400


@bp.put("/api/campaign/sends/<int:sid>")
def update_send(sid):
    if not _admin():
        return _deny()
    body = request.get_json(silent=True) or {}
    sets, vals = [], []
    for k in EDITABLE:
        if k not in body:
            continue
        v = body[k]
        if k == "audience":
            v = ",".join(x for x in v if x in SEGMENTS)
        elif k == "style":
            v = "designed" if v == "designed" else "plain"
        elif k in ("show_pastas", "exclude_booked"):
            v = 1 if v else 0
        elif k == "scheduled_at":
            if not re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}", str(v)):
                return jsonify(error="Bad date/time."), 400
        else:
            v = str(v)[:5000]
        sets.append(f"{k}=?")
        vals.append(v)
    with _db_lock, _connect() as con:
        s = con.execute("SELECT status FROM campaign_sends WHERE id=?", (sid,)).fetchone()
        if not s:
            return jsonify(error="Not found"), 404
        if s["status"] in ("sending", "done") and any(k in body for k in ("audience", "scheduled_at")):
            return jsonify(error="This email has started sending; its audience and time can't change."), 409
        if sets:
            con.execute(f"UPDATE campaign_sends SET {', '.join(sets)} WHERE id=?", (*vals, sid))
    return jsonify(ok=True)


@bp.post("/api/campaign/sends/<int:sid>/action")
def send_action(sid):
    if not _admin():
        return _deny()
    action = (request.get_json(silent=True) or {}).get("action")
    with _db_lock, _connect() as con:
        s = con.execute("SELECT status FROM campaign_sends WHERE id=?", (sid,)).fetchone()
        if not s:
            return jsonify(error="Not found"), 404
        if action == "pause" and s["status"] in ("scheduled", "sending"):
            con.execute("UPDATE campaign_sends SET status='paused_' || status WHERE id=?", (sid,))
        elif action == "resume" and s["status"].startswith("paused_"):
            con.execute("UPDATE campaign_sends SET status=substr(status, 8) WHERE id=?", (sid,))
        elif action == "send_now" and s["status"] in ("scheduled", "sending"):
            pass
        else:
            return jsonify(error="That isn't possible right now."), 409
    if action == "send_now":
        if not configured():
            return jsonify(error="Connect SUSU's sending account first."), 409
        threading.Thread(target=tick, kwargs={"force_send_id": sid}, daemon=True).start()
    return jsonify(ok=True)


@bp.post("/api/campaign/sends/<int:sid>/test")
def test_email(sid):
    if not _admin():
        return _deny()
    to = norm_email((request.get_json(silent=True) or {}).get("email"))
    if not EMAIL_RE.match(to):
        return jsonify(error="Enter an email address."), 400
    if not configured():
        return jsonify(error="Connect SUSU's sending account first."), 409
    with _connect() as con:
        s = con.execute("SELECT * FROM campaign_sends WHERE id=?", (sid,)).fetchone()
    if not s:
        return jsonify(error="Not found"), 404
    subj, h, t, unsub = render(dict(s), {"first": "Gianni"})
    try:
        with _mailer_factory() as m:
            m.send(to, "[TEST] " + subj, h, t, unsub)
    except (smtplib.SMTPException, OSError) as e:
        return jsonify(error="The sending account refused: " + str(e)[:160]), 502
    return jsonify(ok=True)


@bp.get("/api/campaign/sends/<int:sid>/preview")
def preview(sid):
    if not _admin():
        return _deny()
    with _connect() as con:
        s = con.execute("SELECT * FROM campaign_sends WHERE id=?", (sid,)).fetchone()
    if not s:
        return jsonify(error="Not found"), 404
    return Response(render(dict(s), {"first": "Maria"})[1], mimetype="text/html",
                    headers={"Cache-Control": "no-store"})


@bp.put("/api/campaign/automation")
def set_automation():
    if not _admin():
        return _deny()
    on = bool((request.get_json(silent=True) or {}).get("on"))
    _set("campaign_automation", on)
    return jsonify(ok=True, automation=on)


def init(app):
    init_db()
    app.register_blueprint(bp)
    if os.environ.get("OUTREACH_SCHEDULER", "1") != "0":
        threading.Thread(target=_scheduler, daemon=True).start()
