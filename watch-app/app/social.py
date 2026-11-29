"""Sign in with Apple, Google or Facebook.

Each provider needs keys from an app registered in that provider's developer console
(see README, "Sign-in keys"). Until a provider's keys are set as environment variables
its button runs in DEMO mode: it signs you in as a clearly named demo account so the
journey can be shown. Set SOCIAL_DEMO=0 to switch demo mode off.

NOT YET TESTED AGAINST THE REAL PROVIDERS - no keys were available when this was written.
Google and Facebook use the Authlib library's standard flow. Apple is written out by
hand because it differs in two ways: the "client secret" is a short-lived token we sign
with a private key, and Apple sends the customer back with a cross-site form POST.
"""
from __future__ import annotations

import os
import secrets
import time
from urllib.parse import quote

import httpx
from authlib.integrations.starlette_client import OAuth, OAuthError
from authlib.jose import JsonWebKey, jwt
from fastapi import APIRouter, Form, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeTimedSerializer

from . import auth

router = APIRouter(prefix="/api/auth")
PROVIDERS = ("apple", "google", "facebook")

oauth = OAuth()
if os.environ.get("GOOGLE_CLIENT_ID"):
    oauth.register(
        "google",
        client_id=os.environ["GOOGLE_CLIENT_ID"], client_secret=os.environ.get("GOOGLE_CLIENT_SECRET"),
        server_metadata_url="https://accounts.google.com/.well-known/openid-configuration",
        client_kwargs={"scope": "openid email profile"},
    )
if os.environ.get("FACEBOOK_CLIENT_ID"):
    oauth.register(
        "facebook",
        client_id=os.environ["FACEBOOK_CLIENT_ID"], client_secret=os.environ.get("FACEBOOK_CLIENT_SECRET"),
        authorize_url="https://www.facebook.com/dialog/oauth",
        access_token_url="https://graph.facebook.com/oauth/access_token",
        api_base_url="https://graph.facebook.com/",
        client_kwargs={"scope": "email public_profile"},
    )

APPLE_KEYS = ("APPLE_CLIENT_ID", "APPLE_TEAM_ID", "APPLE_KEY_ID", "APPLE_PRIVATE_KEY")
APPLE_ISSUER = "https://appleid.apple.com"


def mode(provider: str) -> str:
    """'live' when the provider's keys are set, otherwise 'demo' (or 'off' if demo is disabled)."""
    live = (all(os.environ.get(k) for k in APPLE_KEYS) if provider == "apple"
            else bool(os.environ.get(f"{provider.upper()}_CLIENT_ID")))
    if live:
        return "live"
    return "demo" if os.environ.get("SOCIAL_DEMO", "1") == "1" else "off"


def modes() -> dict:
    return {p: mode(p) for p in PROVIDERS}


def _base_url(request: Request) -> str:
    """Our public address. The providers send people back here, and it must match what is registered with them."""
    return (os.environ.get("PUBLIC_URL") or os.environ.get("RENDER_EXTERNAL_URL")
            or str(request.base_url)).rstrip("/")


def _finish(request: Request, provider: str, subject: str, email: str | None, verified: bool, name: str | None):
    try:
        request.session["uid"] = auth.user_for_social_login(provider, subject, email, verified, name)
    except auth.SocialLoginRefused as refused:
        return _back_with_error(str(refused))
    return RedirectResponse("/#/collection", status_code=303)


def _back_with_error(message: str):
    return RedirectResponse("/#/welcome?error=" + quote(message), status_code=303)


def _signer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(os.environ.get("SECRET_KEY", "dev-only-not-secret"), salt="apple-signin")


@router.get("/{provider}/start")
async def start(provider: str, request: Request):
    if provider not in PROVIDERS or mode(provider) == "off":
        return _back_with_error("That sign-in option is not available.")
    if mode(provider) == "demo":
        # No keys set: sign in as a labelled demo person. Nothing is sent to the provider.
        return _finish(request, provider, "demo", f"demo-{provider}@example.com", True, f"Demo {provider.title()} user")
    callback = f"{_base_url(request)}/api/auth/{provider}/callback"
    if provider != "apple":
        return await oauth.create_client(provider).authorize_redirect(request, callback)
    # Apple: remember a one-time code in a cookie that is allowed to come back on Apple's cross-site POST.
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    params = httpx.QueryParams({
        "client_id": os.environ["APPLE_CLIENT_ID"], "redirect_uri": callback, "response_type": "code",
        "response_mode": "form_post", "scope": "name email", "state": state, "nonce": nonce})
    response = RedirectResponse(f"{APPLE_ISSUER}/auth/authorize?{params}")
    response.set_cookie("apple_signin", _signer().dumps([state, nonce]), max_age=600, httponly=True,
                        secure=True, samesite="none")
    return response


@router.get("/{provider}/callback")
async def callback(provider: str, request: Request):
    """Google and Facebook send the customer back here."""
    if provider not in ("google", "facebook") or mode(provider) != "live":
        return _back_with_error("That sign-in option is not available.")
    client = oauth.create_client(provider)
    try:
        token = await client.authorize_access_token(request)     # checks the one-time code and swaps it for a token
        if provider == "google":
            who = token["userinfo"]                                # already signature-checked by Authlib
            return _finish(request, "google", who["sub"], who.get("email"), bool(who.get("email_verified")), who.get("name"))
        who = (await client.get("me", params={"fields": "id,name,email"}, token=token)).json()
        # Facebook does not say whether the email is verified, so we never use it to join an existing account.
        return _finish(request, "facebook", who["id"], who.get("email"), False, who.get("name"))
    except (OAuthError, KeyError, httpx.HTTPError):
        return _back_with_error("Sign-in did not complete. Please try again.")


@router.post("/apple/callback")
async def apple_callback(request: Request, code: str = Form(""), state: str = Form("")):
    if mode("apple") != "live":
        return _back_with_error("That sign-in option is not available.")
    try:
        expected_state, nonce = _signer().loads(request.cookies.get("apple_signin", ""), max_age=600)
        if not code or not hmac_equal(state, expected_state):
            raise BadSignature("state mismatch")
        callback_url = f"{_base_url(request)}/api/auth/apple/callback"
        async with httpx.AsyncClient(timeout=10) as http:
            token = (await http.post(f"{APPLE_ISSUER}/auth/token", data={
                "client_id": os.environ["APPLE_CLIENT_ID"], "client_secret": _apple_client_secret(),
                "code": code, "grant_type": "authorization_code", "redirect_uri": callback_url})).json()
            keys = JsonWebKey.import_key_set((await http.get(f"{APPLE_ISSUER}/auth/keys")).json())
        # Check Apple really signed this, that it was issued for our app, and that it answers our request.
        claims = jwt.decode(token["id_token"], keys, claims_options={
            "iss": {"essential": True, "value": APPLE_ISSUER},
            "aud": {"essential": True, "value": os.environ["APPLE_CLIENT_ID"]}})
        claims.validate()
        if not hmac_equal(claims.get("nonce", ""), nonce):
            raise BadSignature("nonce mismatch")
    except Exception:      # any failure here means "not signed in"; details stay out of the customer's view
        return _back_with_error("Sign-in did not complete. Please try again.")
    verified = str(claims.get("email_verified", "")).lower() == "true"
    response = _finish(request, "apple", claims["sub"], claims.get("email"), verified, None)
    response.delete_cookie("apple_signin")
    return response


def _apple_client_secret() -> str:
    """Apple's 'client secret' is a token we sign ourselves with the private key from the developer console."""
    now = int(time.time())
    key = os.environ["APPLE_PRIVATE_KEY"].replace("\\n", "\n")     # allow the key to be pasted on one line
    return jwt.encode(
        {"alg": "ES256", "kid": os.environ["APPLE_KEY_ID"]},
        {"iss": os.environ["APPLE_TEAM_ID"], "iat": now, "exp": now + 300, "aud": APPLE_ISSUER,
         "sub": os.environ["APPLE_CLIENT_ID"]}, key).decode()


def hmac_equal(a: str, b: str) -> bool:
    return secrets.compare_digest(a.encode(), b.encode())
