"""Booking backend for the Osteria Sfida December 6 dinner.

Takes a $40 deposit per guest through Stripe Embedded Checkout (the rest of the
bill is paid at the restaurant after the meal) and enforces a seat cap per seating.
Each booking records the seating and how many guests chose each menu, so the
kitchen knows exactly what to order.
Stripe is the only data store: every Checkout Session carries metadata (event,
seating, guests, tasting, pairing), and seats in use are counted from:
  - completed sessions (paid), and
  - open sessions that have not expired yet (a 30-minute hold while paying).

Run a single instance (one gunicorn worker) so the in-process lock serializes
seat checks and session creation.
"""
import csv
import hmac
import io
import os
import re
import threading
import time
from datetime import datetime, timezone

import requests  # noqa: F401  import before any thread starts; see below
import stripe
from flask import Flask, Response, jsonify, request, send_file
from flask_cors import CORS

import campaign
import outreach
import sms


def env_int(name, default):
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


stripe.api_key = os.environ.get("STRIPE_SECRET_KEY", "")
# Stripe imports its HTTP library lazily on the first API call. Under gunicorn's threads (and the
# campaign's background thread) two first calls can race and leave Stripe holding a half-imported
# `requests` until the next restart ("partially initialized module 'requests'"). Build the client
# once, here, while only one thread exists.
stripe.default_http_client = stripe.RequestsClient(timeout=20)  # fail in 20 s instead of hanging 80 s
stripe.max_network_retries = 1
import stripe.checkout  # noqa: E402,F401  resolve Stripe's lazy imports now, not inside a request thread
PUBLISHABLE_KEY = os.environ.get("STRIPE_PUBLISHABLE_KEY", "")
SITE_URL = os.environ.get("SITE_URL", "https://sfidachicago.github.io/Sfida-event-campaign/")
ALLOWED_ORIGINS = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "https://sfidachicago.github.io").split(",") if o.strip()]
ADMIN_KEY = os.environ.get("ADMIN_KEY", "")
EVENT_ID = os.environ.get("EVENT_ID", "sfida-2026-12-06")
EVENT_LABEL = os.environ.get("EVENT_LABEL", "Sun, Dec 6")
# Sessions created before this Unix time are ignored when counting (default: Nov 1, 2026 UTC).
LIST_SINCE = env_int("LIST_SINCE", 1793491200)
# Sales stop at this Unix time (default: Dec 6, 2026 3:00 PM Chicago = 21:00 UTC).
SALES_CLOSE = env_int("SALES_CLOSE", 1796590800)
MAX_PARTY = env_int("MAX_PARTY", 12)
# Bookings cancelled by hand (e.g. refunded in Stripe): comma-separated Checkout Session IDs (cs_...).
# They stop counting toward seats and drop off the guest list.
CANCELLED = {x.strip() for x in os.environ.get("CANCELLED_BOOKINGS", "").split(",") if x.strip()}
HOLD_SECONDS = 31 * 60  # Stripe requires at least 30 minutes
CACHE_SECONDS = 10
DEPOSIT_CENTS = env_int("DEPOSIT_CENTS", 4000)  # per guest
POLICY_TEXT = os.environ.get(
    "POLICY_TEXT",
    "The $40 per guest is part of your dinner, not an extra charge: it comes off your bill on the night. "
    "It isn't refundable, but your seat is transferable: if you can't make it, send someone in your place. "
    "The rest of your menu total, plus gratuity, is paid after the meal.",
)

SEATINGS = {
    "1700": {
        "label": "5:00 PM",
        "capacity": env_int("CAPACITY_1700", 50),
        "taken": env_int("TAKEN_1700", 0),  # seats already sold elsewhere (e.g. OpenTable)
    },
    "1930": {
        "label": "7:30 PM",
        "capacity": env_int("CAPACITY_1930", 50),
        "taken": env_int("TAKEN_1930", 0),
    },
}
MENUS = {
    "tasting": {"name": "Tasting menu", "amount": env_int("PRICE_TASTING_CENTS", 12000)},
    "pairing": {"name": "Tasting menu with wine pairing", "amount": env_int("PRICE_PAIRING_CENTS", 17000)},
}

app = Flask(__name__)
CORS(app, resources={r"/api/*": {"origins": ALLOWED_ORIGINS}})

_lock = threading.Lock()
_cache = {"at": 0.0, "used": None, "recent": 0}


def _event_sessions():
    sessions = stripe.checkout.Session.list(limit=100, created={"gte": LIST_SINCE})
    for s in sessions.auto_paging_iter():
        md = s.get("metadata") or {}
        if md.get("event") == EVENT_ID and s.get("id") not in CANCELLED:
            yield s


def _count_used():
    used = {k: 0 for k in SEATINGS}
    now = time.time()
    recent = 0
    for s in _event_sessions():
        md = s.get("metadata") or {}
        seating = md.get("seating")
        if seating not in used:
            continue
        guests = int(md.get("guests") or 0)
        status = s.get("status")
        if status == "complete":
            used[seating] += guests
            if (s.get("created") or 0) > now - 86400:
                recent += guests
        elif status == "open" and (s.get("expires_at") or 0) > now:
            used[seating] += guests
    _cache["recent"] = recent
    return used


def seats_used(fresh=False):
    if fresh or _cache["used"] is None or time.time() - _cache["at"] > CACHE_SECONDS:
        _cache["used"] = _count_used()
        _cache["at"] = time.time()
    return dict(_cache["used"])


def taken(k):
    """Seats booked outside this page (OpenTable, phone, in person). Set from the team dashboard;
    the TAKEN_1700 / TAKEN_1930 settings in Render are only the starting value."""
    v = outreach.get_taken(k)
    return SEATINGS[k]["taken"] if v is None else v


def remaining(used):
    return {k: max(0, v["capacity"] - taken(k) - used.get(k, 0)) for k, v in SEATINGS.items()}


def sales_open():
    return time.time() < SALES_CLOSE


@app.get("/healthz")
def healthz():
    return {"ok": True}


@app.get("/api/config")
def config():
    try:
        left = remaining(seats_used())
    except stripe.error.StripeError:
        return jsonify(error="Booking is temporarily unavailable."), 503
    return jsonify(
        publishableKey=PUBLISHABLE_KEY,
        mode="live" if stripe.api_key.startswith(("sk_live_", "rk_live_")) else "test",
        salesOpen=sales_open(),
        salesClose=SALES_CLOSE,
        smsNumber=sms.pretty(sms.from_number()[-10:]) if sms.configured() else "",
        smsKeyword=sms.KEYWORD,
        bookedLast24h=_cache["recent"],
        maxParty=MAX_PARTY,
        deposit=DEPOSIT_CENTS,
        policy=POLICY_TEXT,
        seatings=[{"id": k, "label": v["label"], "remaining": left[k]} for k, v in SEATINGS.items()],
        menus=[{"id": k, "name": v["name"], "amount": v["amount"]} for k, v in MENUS.items()],
    )


def _qty(body, key):
    try:
        n = int(body.get(key, 0))
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= MAX_PARTY else None


@app.post("/api/checkout")
def checkout():
    body = request.get_json(silent=True) or {}
    seating = body.get("seating")
    ref = re.sub(r"[^a-z0-9-]", "", str(body.get("ref") or "").lower())[:40]  # whose link brought them
    tasting, pairing = _qty(body, "tasting"), _qty(body, "pairing")
    if seating not in SEATINGS or tasting is None or pairing is None:
        return jsonify(error="Please choose a seating and at least one guest."), 400
    guests = tasting + pairing
    if guests < 1 or guests > MAX_PARTY:
        return jsonify(error=f"Bookings are for 1 to {MAX_PARTY} guests."), 400
    if not sales_open():
        return jsonify(error="Booking for this dinner has closed."), 410

    label = SEATINGS[seating]["label"]
    menu_total = tasting * MENUS["tasting"]["amount"] + pairing * MENUS["pairing"]["amount"]
    choices = ", ".join(
        f"{n} × {MENUS[k]['name'].lower()}" for k, n in (("tasting", tasting), ("pairing", pairing)) if n
    )
    line_items = [{
        "price_data": {
            "currency": "usd",
            "unit_amount": DEPOSIT_CENTS,
            "product_data": {
                "name": f"Seat reservation ($40 per guest, off your bill) · {EVENT_LABEL}, {label} · {guests} guest{'s' if guests != 1 else ''}",
                "description": (f"$40 per guest · {choices}. Menu total ${menu_total / 100:,.0f}; "
                                f"the deposit (${DEPOSIT_CENTS * guests / 100:,.0f}) comes off your bill "
                                f"and the rest, plus gratuity, is paid after the meal."),
            },
        },
        "quantity": guests,
    }]
    metadata = {
        "event": EVENT_ID,
        "seating": seating,
        "seating_label": label,
        "guests": str(guests),
        "tasting": str(tasting),
        "pairing": str(pairing),
        "menu_total": str(menu_total),
        **({"ref": ref} if ref else {}),
    }

    with _lock:
        try:
            left = remaining(seats_used(fresh=True))[seating]
            if guests > left:
                msg = (f"Only {left} seat{'s' if left != 1 else ''} left at {label}."
                       if left else f"The {label} seating is sold out.")
                return jsonify(error=msg, remaining=left), 409
            session = stripe.checkout.Session.create(
                ui_mode="embedded",
                mode="payment",
                line_items=line_items,
                return_url=SITE_URL + "?booking={CHECKOUT_SESSION_ID}#booking",
                expires_at=int(time.time()) + HOLD_SECONDS,
                phone_number_collection={"enabled": True},
                custom_fields=[
                    {"key": "guestname", "label": {"type": "custom", "custom": "Name for the reservation"}, "type": "text"},
                    {"key": "dietary", "label": {"type": "custom", "custom": "Allergies or dietary needs"}, "type": "text", "optional": True},
                ],
                custom_text={"submit": {"message": POLICY_TEXT}},
                submit_type="book",
                metadata=metadata,
                payment_intent_data={
                    "metadata": metadata,
                    "description": f"Osteria Sfida dinner · {EVENT_LABEL}, {label} · {guests} guest{'s' if guests != 1 else ''}",
                },
            )
        except stripe.error.StripeError:
            app.logger.exception("Stripe error creating checkout session")
            return jsonify(error="Payment is temporarily unavailable. Please try again in a minute."), 502
        _cache["used"] = None  # the new hold counts on the next read
    return jsonify(clientSecret=session.client_secret, sessionId=session.id)


def _own_session(session_id):
    if not session_id or not str(session_id).startswith("cs_"):
        return None
    try:
        s = stripe.checkout.Session.retrieve(session_id)
    except stripe.error.StripeError:
        return None
    return s if (s.get("metadata") or {}).get("event") == EVENT_ID else None


@app.post("/api/cancel")
def cancel():
    """Release a seat hold when the guest closes checkout without paying."""
    body = request.get_json(silent=True, force=True) or {}
    s = _own_session(body.get("sessionId"))
    if s and s.get("status") == "open":
        try:
            stripe.checkout.Session.expire(s.id)
            _cache["used"] = None
        except stripe.error.StripeError:
            pass
    return jsonify(ok=True)


@app.get("/api/session")
def session_status():
    s = _own_session(request.args.get("id"))
    if not s:
        return jsonify(error="Booking not found."), 404
    md = s.get("metadata") or {}
    details = s.get("customer_details") or {}
    return jsonify(
        status=s.get("status"),
        paymentStatus=s.get("payment_status"),
        email=details.get("email"),
        seating=md.get("seating_label"),
        guests=int(md.get("guests") or 0),
        tasting=int(md.get("tasting") or 0),
        pairing=int(md.get("pairing") or 0),
        deposit=(s.get("amount_total") or 0) / 100,
        menuTotal=int(md.get("menu_total") or 0) / 100,
        balance=max(0, int(md.get("menu_total") or 0) - (s.get("amount_total") or 0)) / 100,
    )


def _field(s, key):
    for f in s.get("custom_fields") or []:
        if f.get("key") == key:
            return (f.get("text") or {}).get("value") or ""
    return ""


def _admin_ok():
    key = request.headers.get("X-Admin-Key") or request.args.get("key") or ""
    return bool(ADMIN_KEY) and hmac.compare_digest(key.encode(), ADMIN_KEY.encode())


@app.get("/admin")
def admin_page():
    """Guest list dashboard. The page itself holds no data; it asks for ADMIN_KEY and calls the API."""
    resp = send_file(os.path.join(os.path.dirname(os.path.abspath(__file__)), "admin.html"))
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["X-Robots-Tag"] = "noindex"
    resp.headers["Referrer-Policy"] = "no-referrer"
    return resp


@app.get("/api/admin/threads")
def admin_threads():
    """Diagnostics: what every thread is doing right now (to find a stuck request)."""
    if not _admin_ok():
        return jsonify(error="Unauthorized"), 401
    import sys
    import traceback
    names = {t.ident: t.name for t in threading.enumerate()}
    out = []
    for ident, frame in sys._current_frames().items():
        out.append(f"--- {names.get(ident, ident)}\n" + "".join(traceback.format_stack(frame)[-8:]))
    return Response("\n".join(out), mimetype="text/plain", headers={"Cache-Control": "no-store"})


@app.get("/api/admin/bookings")
def admin_bookings():
    if not _admin_ok():
        return jsonify(error="Unauthorized"), 401
    try:
        return _admin_bookings()
    except stripe.error.StripeError as e:
        app.logger.exception("admin bookings: Stripe error")
        kind = type(e).__name__
        msg = getattr(e, "user_message", None) or str(e) or kind
        hint = {
            "AuthenticationError": "Stripe rejected the secret key. Check STRIPE_SECRET_KEY in Render.",
            "PermissionError": "The Stripe key isn't allowed to read Checkout Sessions. Use the standard secret key, or give the restricted key read access to Checkout Sessions.",
            "RateLimitError": "Stripe is rate-limiting for a moment. Try Refresh in a minute.",
            "APIConnectionError": "The server couldn't reach Stripe. Try Refresh in a minute.",
        }.get(kind, "")
        return jsonify(error=f"Stripe: {msg}", hint=hint, kind=kind), 503
    except Exception as e:
        app.logger.exception("admin bookings failed")
        return jsonify(error=f"{type(e).__name__}: {e}"), 500


def _admin_bookings():
    rows = []
    held = {k: 0 for k in SEATINGS}
    now = time.time()
    for s in _event_sessions():
        if s.get("status") == "open" and (s.get("expires_at") or 0) > now:
            md = s.get("metadata") or {}
            if md.get("seating") in held:
                held[md["seating"]] += int(md.get("guests") or 0)
            continue
        if s.get("status") != "complete":
            continue
        md = s.get("metadata") or {}
        d = s.get("customer_details") or {}
        rows.append({
            "booked_at": datetime.fromtimestamp(s.get("created") or 0, tz=timezone.utc).isoformat(),
            "seating": md.get("seating_label"),
            "name": _field(s, "guestname") or d.get("name") or "",
            "email": d.get("email") or "",
            "phone": d.get("phone") or "",
            "guests": int(md.get("guests") or 0),
            "tasting": int(md.get("tasting") or 0),
            "pairing": int(md.get("pairing") or 0),
            "deposit_paid": (s.get("amount_total") or 0) / 100,
            "menu_total": int(md.get("menu_total") or 0) / 100,
            "balance_due": max(0, int(md.get("menu_total") or 0) - (s.get("amount_total") or 0)) / 100,
            "dietary": _field(s, "dietary"),
            "payment_status": s.get("payment_status"),
            "session_id": s.get("id"),
            "ref": md.get("ref") or "",
        })
    rows.sort(key=lambda r: (r["seating"] or "", r["booked_at"]))

    if request.args.get("format") == "csv":
        buf = io.StringIO()
        fields = ["booked_at", "seating", "name", "email", "phone", "guests", "tasting", "pairing",
                  "deposit_paid", "menu_total", "balance_due", "dietary", "payment_status", "session_id", "ref"]
        w = csv.DictWriter(buf, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
        return Response(buf.getvalue(), mimetype="text/csv",
                        headers={"Content-Disposition": "attachment; filename=sfida-bookings.csv",
                                 "Cache-Control": "no-store"})

    summary = {}
    for k, v in SEATINGS.items():
        rs = [r for r in rows if r["seating"] == v["label"]]
        summary[v["label"]] = {
            "guests": sum(r["guests"] for r in rs),
            "tasting": sum(r["tasting"] for r in rs),
            "pairing": sum(r["pairing"] for r in rs),
            "taken_elsewhere": taken(k),
            "capacity": v["capacity"],
            "held": held[k],
            "remaining": max(0, v["capacity"] - taken(k) - sum(r["guests"] for r in rs) - held[k]),
        }
    by_ref = {}
    for r in rows:
        b = by_ref.setdefault(r["ref"] or "direct", {"bookings": 0, "guests": 0, "deposits": 0})
        b["bookings"] += 1; b["guests"] += r["guests"]; b["deposits"] += r["deposit_paid"]
    resp = jsonify(summary=summary, by_ref=by_ref,
                   deposits_collected=sum(r["deposit_paid"] for r in rows),
                   balance_due_on_the_night=sum(r["balance_due"] for r in rows),
                   menu_total=sum(r["menu_total"] for r in rows),
                   mode="live" if stripe.api_key.startswith(("sk_live_", "rk_live_")) else "test",
                   generated_at=datetime.now(timezone.utc).isoformat(),
                   bookings=rows)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.get("/api/team/seats")
def team_seats():
    a = outreach._auth()
    if not (a and a[0] == "admin"):
        return jsonify(error="Unauthorized"), 401
    try:
        used = seats_used(fresh=True)
    except stripe.error.StripeError:
        return jsonify(error="Couldn't read bookings from Stripe."), 503
    return jsonify(seatings=[{"id": k, "label": v["label"], "capacity": v["capacity"], "taken": taken(k),
                              "online": used.get(k, 0), "remaining": remaining(used)[k]} for k, v in SEATINGS.items()])


@app.put("/api/team/seats")
def set_team_seats():
    a = outreach._auth()
    if not (a and a[0] == "admin"):
        return jsonify(error="Unauthorized"), 401
    body = request.get_json(silent=True) or {}
    for k, v in SEATINGS.items():
        if k in body:
            try:
                n = int(body[k])
            except (TypeError, ValueError):
                return jsonify(error="Enter whole numbers."), 400
            if not 0 <= n <= v["capacity"]:
                return jsonify(error=f"{v['label']}: between 0 and {v['capacity']}."), 400
            outreach.set_taken(k, n)
    _cache["used"] = None
    return team_seats()


def _bookings_for_outreach():
    out = []
    for s in _event_sessions():
        if s.get("status") != "complete":
            continue
        md, d = s.get("metadata") or {}, s.get("customer_details") or {}
        out.append({"email": d.get("email"), "phone": d.get("phone"), "name": _field(s, "guestname") or d.get("name"),
                    "guests": int(md.get("guests") or 0), "seating": md.get("seating_label"),
                    "ref": md.get("ref") or ""})
    return out


outreach.init(app, _bookings_for_outreach)
sms.init(app)
campaign.init(app)


if __name__ == "__main__":
    app.run(port=env_int("PORT", 5000), debug=True)
