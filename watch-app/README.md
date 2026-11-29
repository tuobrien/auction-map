# Global Watch Database — iPhone web app prototype

A prototype of a mobile-first rebuild of globalwatchdatabase.com: register a watch, prove you hold it,
optionally buy insurance, and pay once. **Not the live service. Insurance prices and policies are simulated.**

## What is real and what is simulated
| Part | State |
|---|---|
| Sign-in, watch records, photos, service history, lost/stolen flag, public serial check | Working |
| Add to Home Screen on iPhone (full-screen, own icon) | Working |
| Payment | Stripe Checkout when `STRIPE_SECRET_KEY` is set (use a **test** key); otherwise a "Pay (simulated)" button |
| Insurance quote and policy | **Simulated** (`SimulatedProvider` in `app/insurance.py`): invented rate, invented insurer |
| iTrade | **Not connected.** `ITradeProvider` is an empty skeleton with three marked to-dos; the interface specification was not available |
| Sign-in security | Prototype only: no password, no email check |

## Run it
```bash
cd watch-app
pip install -r requirements.txt
uvicorn app.main:app --reload      # then open http://localhost:8000
python -m pytest -q                # 7 checks
```

## Put it on Render
`render.yaml` at the top of the repository is a Render blueprint.
1. In Render: **New > Blueprint**, connect the GitHub repository, pick the branch holding `watch-app/`.
2. Optional: paste a Stripe **test** secret key (`sk_test_…`) into `STRIPE_SECRET_KEY`. Test card `4242 4242 4242 4242`.
3. Open the address Render gives you on an iPhone in Safari, then Share > Add to Home Screen.

Free-plan limits: the service sleeps when idle (first load takes up to a minute) and its disk is wiped on
every restart, so registered watches and photos disappear. Two demo serials are re-created each time:
`DEMO-STOLEN-1` and `DEMO-CLEAR-1`.

## Where things are
- `app/main.py` — every screen's data and the checkout flow
- `app/insurance.py` — the one place that talks to an insurer; swap `simulated` for `itrade` here
- `app/payments.py` — Stripe Checkout
- `app/db.py` — tables (SQLite)
- `static/app.js`, `static/index.html` — the phone screens
- `styles/input.css` — Tailwind source; `npm install && npm run css` rebuilds `static/app.css`

## Before any real customer uses this
- Email verification and proper sign-in; Postgres and file storage instead of the local disk.
- Stripe webhook (`checkout.session.completed`) as well as the return page.
- Regulatory sign-off on who sells the insurance and who holds the premium (see handover notes).
- Real quote, bind and document delivery through iTrade.
