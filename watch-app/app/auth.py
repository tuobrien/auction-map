"""Accounts: email + password, and the shared "find or create this person" step
that the Apple / Google / Facebook sign-ins (app/social.py) also use.

Passwords are never stored. We keep a salted scrypt hash (a deliberately slow
one-way scramble), so a stolen database does not reveal anyone's password.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

from . import db

router = APIRouter(prefix="/api/auth")

# scrypt cost settings (work factor, block size, parallelism) - OWASP's suggested minimum.
_N, _R, _P = 2**15, 8, 1


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, maxmem=64 * 1024 * 1024)
    return f"scrypt${salt.hex()}${digest.hex()}"


def password_matches(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt_hex, digest_hex = stored.split("$")
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=_N, r=_R, p=_P,
                            maxmem=64 * 1024 * 1024)
    return hmac.compare_digest(digest.hex(), digest_hex)     # constant-time comparison


class SignUp(BaseModel):
    email: EmailStr
    username: str = Field(min_length=2, max_length=40)
    password: str = Field(min_length=8, max_length=200)


class SignIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


@router.post("/signup")
def sign_up(body: SignUp, request: Request):
    """PROTOTYPE: the email address is not verified. Production must send a confirmation
    link before the account can be used, and limit repeated attempts."""
    email = body.email.lower()
    with db.connect() as con:
        if con.execute("SELECT 1 FROM users WHERE email = ?", (email,)).fetchone():
            raise HTTPException(409, "There is already an account for that email. Try signing in.")
        cur = con.execute("INSERT INTO users (email, username, password_hash) VALUES (?,?,?)",
                          (email, body.username.strip(), hash_password(body.password)))
        request.session["uid"] = cur.lastrowid
    return {"email": email, "username": body.username.strip()}


@router.post("/login")
def log_in(body: SignIn, request: Request):
    with db.connect() as con:
        row = con.execute("SELECT * FROM users WHERE email = ?", (body.email.lower(),)).fetchone()
    # Same message whether the email or the password is wrong, so nobody can test which emails have accounts.
    if not row or not password_matches(body.password, row["password_hash"]):
        raise HTTPException(401, "Email or password is not right.")
    request.session["uid"] = row["id"]
    return {"email": row["email"], "username": row["username"]}


class SocialLoginRefused(Exception):
    """Raised with a message that is safe to show the customer."""


def user_for_social_login(provider: str, subject: str, email: str | None, email_verified: bool,
                          name: str | None) -> int:
    """Return the account for someone who has just signed in with Apple, Google or Facebook.

    `subject` is the provider's own permanent id for the person. We match on that first.
    We only attach a new provider to an existing account by email when the provider
    vouches that the email is verified - otherwise anyone could claim someone else's
    account by registering their email address with a careless provider.
    """
    if not email:
        raise SocialLoginRefused(f"{provider.title()} did not share an email address, which we need for your account.")
    email = email.lower()
    with db.connect() as con:
        known = con.execute("SELECT user_id FROM identities WHERE provider = ? AND subject = ?",
                            (provider, subject)).fetchone()
        if known:
            return known["user_id"]
        user = con.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if user and not email_verified:
            raise SocialLoginRefused("There is already an account for that email. Sign in the way you did before.")
        user_id = user["id"] if user else con.execute(
            "INSERT INTO users (email, username) VALUES (?, ?)",
            (email, (name or email.split("@")[0])[:40])).lastrowid
        con.execute("INSERT INTO identities (provider, subject, user_id) VALUES (?,?,?)", (provider, subject, user_id))
        return user_id
