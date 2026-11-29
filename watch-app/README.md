# Global Watch Database — iPhone web app prototype

A prototype of a mobile-first rebuild of globalwatchdatabase.com: register a watch, prove you hold it,
optionally buy insurance, and pay once. **Not the live service. Insurance prices and policies are simulated.**

## What is real and what is simulated
| Part | State |
|---|---|
| Email and password accounts (passwords stored only as a scrypt hash), watch records, photos, service history, lost/stolen flag, public serial check | Working |
| Sign in with Apple, Google, Facebook | Written but **not tested against the real providers** (no keys were available). Without keys each button signs in a labelled demo account |
| Indicative valuation | **Placeholder figures** for 14 models in `app/valuation_data.json`, typed by hand, unsourced. Labelled "Illustrative" wherever shown. Unknown models show no figure |
| Scan a serial number with the camera | Working, on the phone itself (the photo is not uploaded). Reliable on printed text; engraved metal can be misread, so the app asks the person to confirm |
| Add to Home Screen on iPhone (full-screen, own icon) | Working |
| Payment | Stripe Checkout when `STRIPE_SECRET_KEY` is set (use a **test** key); otherwise a "Pay (simulated)" button |
| Insurance quote and policy | **Simulated** (`SimulatedProvider` in `app/insurance.py`): invented rate, invented insurer |
| iTrade | **Not connected.** `ITradeProvider` is an empty skeleton with three marked to-dos; the interface specification was not available |
| Sign-in security | Email addresses are not verified and repeated attempts are not limited |

## Run it
```bash
cd watch-app
pip install -r requirements.txt
uvicorn app.main:app --reload      # then open http://localhost:8000
python -m pytest -q                # 12 checks
```

## Put it on Render
`render.yaml` at the top of the repository is a Render blueprint.
1. In Render: **New > Blueprint**, connect the GitHub repository, pick the branch holding `watch-app/`.
2. Optional: paste a Stripe **test** secret key (`sk_test_…`) into `STRIPE_SECRET_KEY`. Test card `4242 4242 4242 4242`.
3. Open the address Render gives you on an iPhone in Safari, then Share > Add to Home Screen.

Free-plan limits: the service sleeps when idle (first load takes up to a minute) and its disk is wiped on
every restart, so registered watches and photos disappear. Two demo serials are re-created each time:
`DEMO-STOLEN-1` and `DEMO-CLEAR-1`.

## Sign-in keys
Each provider needs an app registered in its developer console, with this return address:
`https://<your-render-address>/api/auth/<google|facebook|apple>/callback`

| Provider | Where | Environment variables |
|---|---|---|
| Google | Google Cloud console > Credentials > OAuth client (Web) | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` |
| Facebook | Meta for Developers > app > Facebook Login | `FACEBOOK_CLIENT_ID`, `FACEBOOK_CLIENT_SECRET` |
| Apple | Apple Developer > Identifiers > Services ID, plus a Sign in with Apple key (paid developer account) | `APPLE_CLIENT_ID`, `APPLE_TEAM_ID`, `APPLE_KEY_ID`, `APPLE_PRIVATE_KEY` |

Set `SOCIAL_DEMO=0` to hide the demo behaviour once real keys are in.

## Valuation data
`app/valuation.py` is the single place a market-data service plugs in. WatchCharts publishes a paid API
for current market prices and requires a separate distribution licence to show its data inside an app
(https://watchcharts.com/api, https://watchcharts.com/api/license) — check current terms and price before committing.

## Camera scan
`static/ocr/` holds Tesseract.js 5 (Apache 2.0 licence) and its English data, about 11 MB, fetched only
when someone first taps Scan. A vision model would read engraved numbers better but means sending the photo to a server.

## Where things are
- `app/main.py` — every screen's data and the checkout flow
- `app/insurance.py` — the one place that talks to an insurer; swap `simulated` for `itrade` here
- `app/payments.py` — Stripe Checkout
- `app/auth.py`, `app/social.py` — accounts; Apple, Google and Facebook sign-in
- `app/valuation.py`, `app/valuation_data.json` — indicative value
- `app/db.py` — tables (SQLite)
- `static/app.js`, `static/index.html` — the phone screens
- `styles/input.css` — Tailwind source; `npm install && npm run css` rebuilds `static/app.css`

## Before any real customer uses this
- Email verification, password reset, limits on repeated sign-in attempts; Postgres and file storage instead of the local disk.
- Stripe webhook (`checkout.session.completed`) as well as the return page.
- Regulatory sign-off on who sells the insurance and who holds the premium (see handover notes).
- Real quote, bind and document delivery through iTrade.
