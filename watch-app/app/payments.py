"""Payments through Stripe Checkout (Stripe's own hosted payment page).

One basket, one payment: the registration fee, plus the insurance premium if the
customer chose cover. With no STRIPE_SECRET_KEY set the app runs in "simulated
payment" mode so the whole journey can be shown without a Stripe account.

Use a Stripe TEST key (starts sk_test_) for the prototype. Test card: 4242 4242 4242 4242.
"""
from __future__ import annotations

import os

import stripe

REGISTRATION_PENCE = int(os.environ.get("REGISTRATION_PENCE", "675"))   # £6.75 = one credit on the live site


def stripe_enabled() -> bool:
    return bool(os.environ.get("STRIPE_SECRET_KEY"))


def create_checkout(order_id: int, watch_label: str, registration_pence: int,
                    insurance_pence: int, customer_email: str, base_url: str) -> tuple[str, str]:
    """Create a Stripe Checkout session. Returns (session id, page address to send the customer to)."""
    stripe.api_key = os.environ["STRIPE_SECRET_KEY"]
    items = [_line("Watch registration", watch_label, registration_pence)]
    if insurance_pence:
        items.append(_line("Watch insurance - 12 months", watch_label, insurance_pence))
    session = stripe.checkout.Session.create(
        mode="payment",
        line_items=items,
        customer_email=customer_email,
        # The order number travels with the payment so the two can always be matched up.
        client_reference_id=str(order_id),
        metadata={"order_id": str(order_id)},
        success_url=f"{base_url}/api/checkout/return?session_id={{CHECKOUT_SESSION_ID}}",
        cancel_url=f"{base_url}/#/collection",
    )
    return session.id, session.url


def checkout_is_paid(session_id: str) -> tuple[bool, int | None]:
    """Ask Stripe directly whether a session was paid. Returns (paid, order id)."""
    stripe.api_key = os.environ["STRIPE_SECRET_KEY"]
    session = stripe.checkout.Session.retrieve(session_id)
    order_id = int(session.client_reference_id) if session.client_reference_id else None
    return session.payment_status == "paid", order_id


def _line(name: str, description: str, pence: int) -> dict:
    return {
        "quantity": 1,
        "price_data": {
            "currency": "gbp",
            "unit_amount": pence,
            "product_data": {"name": name, "description": description},
        },
    }
