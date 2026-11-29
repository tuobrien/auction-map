"""End-to-end checks of the customer journey. Run from watch-app/:  python -m pytest -q"""
import os
import tempfile

os.environ["DATA_DIR"] = tempfile.mkdtemp()
for key in ("STRIPE_SECRET_KEY", "GOOGLE_CLIENT_ID", "FACEBOOK_CLIENT_ID", "APPLE_CLIENT_ID"):
    os.environ.pop(key, None)

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def signed_in(email="owner@example.com"):
    c = TestClient(app)
    r = c.post("/api/auth/signup", json={"email": email, "username": "owner", "password": "correct horse"})
    assert r.status_code == 200, r.text
    return c


def new_watch(c, serial="ab 123 cd"):
    r = c.post("/api/watches", json={"brand": "Rolex", "model": "Explorer", "serial": serial})
    assert r.status_code == 200, r.text
    return r.json()


def test_must_sign_in():
    assert TestClient(app).get("/api/watches").status_code == 401


def test_full_journey_with_insurance():
    c = signed_in()
    w = new_watch(c)
    assert w["serial"] == "AB123CD" and w["registration"] == "draft"
    # cannot pay before the proof photo
    assert c.post("/api/checkout", json={"watch_id": w["id"]}).status_code == 400
    assert c.post(f"/api/watches/{w['id']}/photos", data={"kind": "timecheck"},
                  files={"file": ("a.png", PNG, "image/png")}).status_code == 200
    q = c.post("/api/quotes", json={"watch_id": w["id"], "value_gbp": 8000, "excess_gbp": 250,
                                    "uk_resident": True, "claims_last_3_years": 0}).json()
    assert q["status"] == "quoted" and q["simulated"] and q["annual_pence"] == 11000   # 8000 x 1.5% x 0.92
    order = c.post("/api/checkout", json={"watch_id": w["id"], "quote_id": q["quote_id"]}).json()
    assert order["total_pence"] == 675 + 11000 and order["stripe"] is False
    assert c.post(f"/api/checkout/{order['order_id']}/simulate").status_code == 200
    w = c.get(f"/api/watches/{w['id']}").json()
    assert w["registration"] == "registered" and w["policy"]["policy_number"].startswith("SIM-POL-")
    # paying twice must not issue a second policy
    c.post(f"/api/checkout/{order['order_id']}/simulate")
    assert c.get(f"/api/watches/{w['id']}").json()["policy"]["id"] == w["policy"]["id"]


def test_register_without_insurance_then_report_stolen_and_search():
    c = signed_in("second@example.com")
    w = new_watch(c, "ZZ9000")
    c.post(f"/api/watches/{w['id']}/photos", data={"kind": "timecheck"}, files={"file": ("a.png", PNG, "image/png")})
    order = c.post("/api/checkout", json={"watch_id": w["id"]}).json()
    assert order["total_pence"] == 675
    c.post(f"/api/checkout/{order['order_id']}/simulate")
    public = TestClient(app)
    assert public.get("/api/search", params={"serial": "zz 9000"}).json()["matches"][0]["status"] == "normal"
    assert c.post(f"/api/watches/{w['id']}/status", json={"status": "stolen"}).status_code == 200
    found = public.get("/api/search", params={"serial": "ZZ9000"}).json()["matches"][0]
    assert found == {"brand": "Rolex", "model": "Explorer", "status": "stolen"}   # no owner details leak


def test_privacy_between_accounts():
    a, b = signed_in("a@example.com"), signed_in("b@example.com")
    w = new_watch(a, "PRIV1")
    p = a.post(f"/api/watches/{w['id']}/photos", data={"kind": "photo"}, files={"file": ("a.png", PNG, "image/png")}).json()
    assert b.get(f"/api/watches/{w['id']}").status_code == 404
    assert b.get(f"/api/photos/{p['id']}").status_code == 404
    assert a.get(f"/api/photos/{p['id']}").status_code == 200
    # a quote for someone else's watch cannot be used
    assert b.post("/api/checkout", json={"watch_id": w["id"]}).status_code == 404


def test_same_serial_cannot_be_registered_twice():
    c = signed_in("dupe@example.com")
    r = c.post("/api/watches", json={"brand": "Rolex", "model": "Submariner", "serial": "demo-stolen-1"})
    assert r.status_code == 409


def test_quote_referred_and_declined():
    c = signed_in("refer@example.com")
    w = new_watch(c, "REF1")
    base = {"watch_id": w["id"], "excess_gbp": 250, "claims_last_3_years": 0}
    assert c.post("/api/quotes", json={**base, "value_gbp": 90000, "uk_resident": True}).json()["status"] == "referred"
    assert c.post("/api/quotes", json={**base, "value_gbp": 5000, "uk_resident": False}).json()["status"] == "declined"


def test_rejects_wrong_file_type():
    c = signed_in("file@example.com")
    w = new_watch(c, "FILE1")
    r = c.post(f"/api/watches/{w['id']}/photos", data={"kind": "photo"}, files={"file": ("x.exe", b"MZ", "application/octet-stream")})
    assert r.status_code == 400


def test_password_sign_in():
    signed_in("pw@example.com")
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"email": "pw@example.com", "password": "wrong"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "nobody@example.com", "password": "x"}).status_code == 401
    assert c.post("/api/auth/login", json={"email": "PW@example.com", "password": "correct horse"}).status_code == 200
    assert c.get("/api/me").json()["email"] == "pw@example.com"
    # the same email cannot sign up twice, and short passwords are refused
    assert c.post("/api/auth/signup", json={"email": "pw@example.com", "username": "x2", "password": "another one"}).status_code == 409
    assert c.post("/api/auth/signup", json={"email": "s@example.com", "username": "x2", "password": "short"}).status_code == 422


def test_password_is_stored_only_as_a_hash():
    from app import db
    signed_in("hash@example.com")
    with db.connect() as con:
        stored = con.execute("SELECT password_hash FROM users WHERE email = 'hash@example.com'").fetchone()[0]
    assert stored.startswith("scrypt$") and "correct horse" not in stored


def test_social_buttons_run_in_demo_mode_without_keys():
    c = TestClient(app)
    assert c.get("/api/config").json()["sign_in"] == {"apple": "demo", "google": "demo", "facebook": "demo"}
    r = c.get("/api/auth/google/start", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/#/collection"
    assert c.get("/api/me").json()["email"] == "demo-google@example.com"
    assert TestClient(app).get("/api/auth/myspace/start", follow_redirects=False).headers["location"].startswith("/#/welcome?error=")


def test_social_account_linking_rules():
    from app import auth
    signed_in("link@example.com")
    # a provider that vouches for the email joins the existing account; coming back later finds it again
    uid = auth.user_for_social_login("google", "g-1", "Link@example.com", True, "Link")
    assert auth.user_for_social_login("google", "g-1", "link@example.com", True, None) == uid
    # one that does not vouch for it is refused rather than handed someone else's account
    import pytest
    with pytest.raises(auth.SocialLoginRefused):
        auth.user_for_social_login("facebook", "f-1", "link@example.com", False, "Mallory")
    with pytest.raises(auth.SocialLoginRefused):
        auth.user_for_social_login("facebook", "f-2", None, False, "No Email")


def test_indicative_valuation():
    c = signed_in("value@example.com")
    r = c.post("/api/watches", json={"brand": "Rolex", "model": "GMT-Master II", "serial": "VAL1", "reference": "126710 blro"})
    v = r.json()["valuation"]
    assert v["basis"] == "illustrative" and v["low_gbp"] < v["high_gbp"] and v["matched_on"] == "model number"
    # an unknown model gets no figure rather than a guess
    r = c.post("/api/watches", json={"brand": "Rolex", "model": "Something Rare", "serial": "VAL2"})
    assert r.json()["valuation"] is None
