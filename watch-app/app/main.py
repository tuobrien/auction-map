"""Global Watch Database - mobile web app prototype (FastAPI).

Journey: sign in -> add watch details -> proof photo -> optional insurance quote
-> one payment (registration + premium) -> watch profile with policy.

Run locally:  uvicorn app.main:app --reload
"""
from __future__ import annotations

import json
import os
import random
import secrets
from pathlib import Path

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from starlette.middleware.sessions import SessionMiddleware

from . import db, payments
from .insurance import Quote, QuoteRequest, get_provider

STATIC = Path(__file__).resolve().parent.parent / "static"
MAX_UPLOAD_BYTES = 8 * 1024 * 1024
ALLOWED_UPLOADS = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp", "application/pdf": ".pdf"}
BRANDS = ["A. Lange & Söhne", "Audemars Piguet", "Breitling", "Cartier", "Grand Seiko", "Hublot", "IWC",
          "Jaeger-LeCoultre", "Longines", "Omega", "Panerai", "Patek Philippe", "Rolex", "TAG Heuer",
          "Tudor", "Vacheron Constantin", "Zenith", "Other"]

app = FastAPI(title="Global Watch Database prototype")
app.add_middleware(
    SessionMiddleware,
    secret_key=os.environ.get("SECRET_KEY", "dev-only-not-secret"),
    same_site="lax",
    https_only=bool(os.environ.get("RENDER")),   # Render sets RENDER=true and always serves over https
)
db.init()


# ---------- helpers ----------

def current_user(request: Request) -> dict:
    uid = request.session.get("uid")
    if uid:
        with db.connect() as con:
            row = con.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
            if row:
                return dict(row)
    raise HTTPException(401, "Please sign in.")


def own_watch(con, watch_id: int, user: dict) -> dict:
    row = con.execute("SELECT * FROM watches WHERE id = ? AND user_id = ?", (watch_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Watch not found.")
    return dict(row)


def clean_serial(serial: str) -> str:
    """Serial numbers are compared in capitals with spaces removed."""
    return "".join(serial.split()).upper()


def watch_view(con, w: dict) -> dict:
    """A watch with everything the owner's screen needs."""
    wid = w["id"]
    w["photos"] = [dict(r) for r in con.execute(
        "SELECT id, kind FROM photos WHERE watch_id = ? ORDER BY id", (wid,))]
    w["services"] = [dict(r) for r in con.execute(
        "SELECT id, service_date, note FROM services WHERE watch_id = ? ORDER BY service_date DESC", (wid,))]
    pol = con.execute("SELECT * FROM policies WHERE watch_id = ? ORDER BY id DESC LIMIT 1", (wid,)).fetchone()
    w["policy"] = {**dict(pol), "payload": json.loads(pol["payload"])} if pol else None
    return w


def complete_order(con, order_id: int, payment_reference: str) -> int:
    """Mark an order paid, register the watch and issue the policy. Safe to call twice."""
    order = con.execute("SELECT * FROM orders WHERE id = ?", (order_id,)).fetchone()
    if not order:
        raise HTTPException(404, "Order not found.")
    if order["status"] == "paid":
        return order["watch_id"]
    con.execute("UPDATE orders SET status = 'paid' WHERE id = ?", (order_id,))
    con.execute("UPDATE watches SET registration = 'registered' WHERE id = ?", (order["watch_id"],))
    if order["quote_id"]:
        q = con.execute("SELECT * FROM quotes WHERE id = ?", (order["quote_id"],)).fetchone()
        quote = Quote(**json.loads(q["payload"]))
        policy = get_provider().bind(quote, payment_reference)
        con.execute(
            "INSERT INTO policies (watch_id, order_id, provider, policy_number, annual_pence, excess_gbp,"
            " start_date, end_date, payload) VALUES (?,?,?,?,?,?,?,?,?)",
            (order["watch_id"], order_id, policy.provider, policy.policy_number, q["annual_pence"],
             q["excess_gbp"], policy.start_date, policy.end_date, q["payload"]))
    return order["watch_id"]


# ---------- account ----------

class SignIn(BaseModel):
    email: EmailStr
    username: str = Field(min_length=2, max_length=40)


@app.post("/api/session")
def sign_in(body: SignIn, request: Request):
    """PROTOTYPE sign-in: email + username, no password and no email check.
    Production must verify the email (one-time code or link) before opening an account."""
    email = body.email.lower()
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        if not row:
            con.execute("INSERT INTO users (email, username) VALUES (?, ?)", (email, body.username.strip()))
            row = con.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
    request.session["uid"] = row["id"]
    return {"email": row["email"], "username": row["username"]}


@app.get("/api/me")
def me(user: dict = Depends(current_user)):
    return {"email": user["email"], "username": user["username"]}


@app.post("/api/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}


@app.get("/api/config")
def config():
    return {"brands": BRANDS, "registration_pence": payments.REGISTRATION_PENCE,
            "stripe": payments.stripe_enabled(), "insurer": get_provider().name}


# ---------- watches ----------

class WatchIn(BaseModel):
    brand: str = Field(min_length=1, max_length=60)
    model: str = Field(min_length=1, max_length=80)
    reference: str | None = Field(default=None, max_length=60)
    serial: str = Field(min_length=3, max_length=40)
    year: int | None = Field(default=None, ge=1850, le=2100)
    value_gbp: int | None = Field(default=None, ge=0, le=5_000_000)


@app.get("/api/watches")
def list_watches(user: dict = Depends(current_user)):
    with db.connect() as con:
        rows = con.execute("SELECT * FROM watches WHERE user_id = ? ORDER BY id DESC", (user["id"],)).fetchall()
        return [watch_view(con, dict(r)) for r in rows]


@app.post("/api/watches")
def add_watch(body: WatchIn, user: dict = Depends(current_user)):
    serial = clean_serial(body.serial)
    with db.connect() as con:
        clash = con.execute(
            "SELECT 1 FROM watches WHERE serial = ? AND brand = ? AND registration = 'registered' AND user_id != ?",
            (serial, body.brand, user["id"])).fetchone()
        if clash:
            raise HTTPException(409, "This serial number is already registered to another account. "
                                     "If the watch is yours, contact support so we can look into it.")
        # A random time for the proof photo: a picture taken earlier cannot already show it.
        challenge = f"{random.randint(1, 12)}:{random.choice(range(0, 60, 5)):02d}"
        cur = con.execute(
            "INSERT INTO watches (user_id, brand, model, reference, serial, year, value_gbp, challenge_time)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (user["id"], body.brand, body.model.strip(), (body.reference or "").strip() or None, serial,
             body.year, body.value_gbp, challenge))
        return watch_view(con, own_watch(con, cur.lastrowid, user))


@app.get("/api/watches/{watch_id}")
def get_watch(watch_id: int, user: dict = Depends(current_user)):
    with db.connect() as con:
        return watch_view(con, own_watch(con, watch_id, user))


@app.post("/api/watches/{watch_id}/photos")
async def add_photo(watch_id: int, kind: str = Form(...), file: UploadFile = File(...),
                    user: dict = Depends(current_user)):
    if kind not in {"timecheck", "photo", "document"}:
        raise HTTPException(400, "Unknown photo type.")
    ext = ALLOWED_UPLOADS.get(file.content_type or "")
    if not ext:
        raise HTTPException(400, "Please upload a photo (JPEG, PNG, WebP) or a PDF.")
    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "That file is too large (8 MB limit).")
    with db.connect() as con:
        own_watch(con, watch_id, user)
        name = secrets.token_hex(16) + ext        # never trust the name the phone sends
        (db.UPLOAD_DIR / name).write_bytes(data)
        cur = con.execute("INSERT INTO photos (watch_id, kind, filename) VALUES (?,?,?)", (watch_id, kind, name))
        return {"id": cur.lastrowid, "kind": kind}


@app.get("/api/photos/{photo_id}")
def get_photo(photo_id: int, user: dict = Depends(current_user)):
    """Photos are private: only the owner's signed-in session can fetch them."""
    with db.connect() as con:
        row = con.execute(
            "SELECT p.filename FROM photos p JOIN watches w ON w.id = p.watch_id WHERE p.id = ? AND w.user_id = ?",
            (photo_id, user["id"])).fetchone()
    if not row:
        raise HTTPException(404, "Not found.")
    return FileResponse(db.UPLOAD_DIR / row["filename"], headers={"Cache-Control": "private, max-age=3600"})


class StatusIn(BaseModel):
    status: str = Field(pattern="^(normal|lost|stolen)$")


@app.post("/api/watches/{watch_id}/status")
def set_status(watch_id: int, body: StatusIn, user: dict = Depends(current_user)):
    with db.connect() as con:
        own_watch(con, watch_id, user)
        con.execute("UPDATE watches SET status = ? WHERE id = ?", (body.status, watch_id))
        return watch_view(con, own_watch(con, watch_id, user))


class ServiceIn(BaseModel):
    service_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    note: str = Field(min_length=1, max_length=300)


@app.post("/api/watches/{watch_id}/services")
def add_service(watch_id: int, body: ServiceIn, user: dict = Depends(current_user)):
    with db.connect() as con:
        own_watch(con, watch_id, user)
        con.execute("INSERT INTO services (watch_id, service_date, note) VALUES (?,?,?)",
                    (watch_id, body.service_date, body.note.strip()))
        return watch_view(con, own_watch(con, watch_id, user))


# ---------- public serial check ----------

@app.get("/api/search")
def search(serial: str):
    """Anyone can check a serial number. Only the watch and its status come back - never the owner."""
    s = clean_serial(serial)
    if len(s) < 3:
        raise HTTPException(400, "Enter at least three characters of the serial number.")
    with db.connect() as con:
        rows = con.execute(
            "SELECT brand, model, status FROM watches WHERE serial = ? AND registration = 'registered'", (s,)).fetchall()
    return {"serial": s, "matches": [dict(r) for r in rows]}


# ---------- insurance ----------

class QuoteIn(BaseModel):
    watch_id: int
    value_gbp: int = Field(ge=1, le=5_000_000)
    excess_gbp: int = Field(default=250)
    uk_resident: bool
    claims_last_3_years: int = Field(ge=0, le=20)


@app.post("/api/quotes")
def get_quote(body: QuoteIn, user: dict = Depends(current_user)):
    with db.connect() as con:
        w = own_watch(con, body.watch_id, user)
        con.execute("UPDATE watches SET value_gbp = ? WHERE id = ?", (body.value_gbp, w["id"]))
        quote = get_provider().quote(QuoteRequest(
            brand=w["brand"], model=w["model"], reference=w["reference"], serial=w["serial"], year=w["year"],
            value_gbp=body.value_gbp, excess_gbp=body.excess_gbp, uk_resident=body.uk_resident,
            claims_last_3_years=body.claims_last_3_years, customer_email=user["email"]))
        if quote.status == "quoted":
            con.execute("INSERT INTO quotes (id, watch_id, provider, annual_pence, excess_gbp, payload) VALUES (?,?,?,?,?,?)",
                        (quote.quote_id, w["id"], quote.provider, quote.annual_pence, quote.excess_gbp,
                         json.dumps(quote.as_dict())))
        return quote.as_dict()


# ---------- checkout ----------

class CheckoutIn(BaseModel):
    watch_id: int
    quote_id: str | None = None      # leave empty to register without insurance


@app.post("/api/checkout")
def checkout(body: CheckoutIn, request: Request, user: dict = Depends(current_user)):
    with db.connect() as con:
        w = own_watch(con, body.watch_id, user)
        if not con.execute("SELECT 1 FROM photos WHERE watch_id = ? AND kind = 'timecheck'", (w["id"],)).fetchone():
            raise HTTPException(400, "Please add the proof photo first.")
        insurance = 0
        if body.quote_id:
            q = con.execute("SELECT * FROM quotes WHERE id = ? AND watch_id = ?", (body.quote_id, w["id"])).fetchone()
            if not q:
                raise HTTPException(400, "That quote is no longer available. Please get a new one.")
            insurance = q["annual_pence"]      # price always comes from our record, never from the phone
        registration = 0 if w["registration"] == "registered" else payments.REGISTRATION_PENCE
        if registration + insurance == 0:
            raise HTTPException(400, "There is nothing to pay for.")
        cur = con.execute(
            "INSERT INTO orders (user_id, watch_id, quote_id, registration_pence, insurance_pence) VALUES (?,?,?,?,?)",
            (user["id"], w["id"], body.quote_id, registration, insurance))
        order_id = cur.lastrowid
        result = {"order_id": order_id, "registration_pence": registration, "insurance_pence": insurance,
                  "total_pence": registration + insurance, "stripe": payments.stripe_enabled()}
        if payments.stripe_enabled():
            base = os.environ.get("PUBLIC_URL") or str(request.base_url).rstrip("/")
            sid, url = payments.create_checkout(order_id, f'{w["brand"]} {w["model"]} - serial {w["serial"]}',
                                                registration, insurance, user["email"], base)
            con.execute("UPDATE orders SET stripe_session_id = ? WHERE id = ?", (sid, order_id))
            result["url"] = url
        return result


@app.post("/api/checkout/{order_id}/simulate")
def simulate_payment(order_id: int, user: dict = Depends(current_user)):
    """Stand-in for Stripe when no key is configured. Switched off as soon as a Stripe key is set."""
    if payments.stripe_enabled():
        raise HTTPException(403, "Simulated payment is off because Stripe is configured.")
    with db.connect() as con:
        if not con.execute("SELECT 1 FROM orders WHERE id = ? AND user_id = ?", (order_id, user["id"])).fetchone():
            raise HTTPException(404, "Order not found.")
        return {"watch_id": complete_order(con, order_id, f"SIMULATED-{order_id}")}


@app.get("/api/checkout/return")
def checkout_return(session_id: str):
    """Stripe sends the customer back here. We ask Stripe itself whether the money arrived.
    Production should also listen for Stripe's 'checkout.session.completed' webhook, in case
    the customer closes the page before returning."""
    paid, order_id = payments.checkout_is_paid(session_id)
    if not paid or order_id is None:
        return RedirectResponse("/#/collection")
    with db.connect() as con:
        watch_id = complete_order(con, order_id, session_id)
    return RedirectResponse(f"/#/done/{watch_id}")


# ---------- the app itself ----------

@app.get("/sw.js")
def service_worker():
    # Served from the top level so it can control the whole app.
    return FileResponse(STATIC / "sw.js", media_type="application/javascript", headers={"Cache-Control": "no-cache"})


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC), name="static")
