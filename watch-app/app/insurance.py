"""Insurance quote-and-buy, behind one small interface.

The app only ever talks to `InsuranceProvider`. Two implementations:

* `SimulatedProvider` - invented prices so the customer journey can be demonstrated.
  NOT real rates, NOT a real insurer. Every quote is labelled "simulated".
* `ITradeProvider`    - the place to plug in iTrade. It is deliberately a skeleton:
  the iTrade interface specification was not available when this was written, so
  nothing here guesses at endpoint names or field names. An engineer fills in the
  three marked methods from the iTrade documentation; nothing else in the app changes.

Choose with the INSURANCE_PROVIDER environment variable: "simulated" (default) or "itrade".
"""
from __future__ import annotations

import os
import secrets
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta


@dataclass
class QuoteRequest:
    """Everything the app knows that an insurer is likely to ask for."""
    brand: str
    model: str
    reference: str | None
    serial: str
    year: int | None
    value_gbp: int
    excess_gbp: int            # amount the customer pays towards any claim
    uk_resident: bool
    claims_last_3_years: int
    customer_email: str


@dataclass
class Quote:
    quote_id: str
    provider: str              # shown to the customer
    status: str                # "quoted" | "referred" (needs a person) | "declined"
    annual_pence: int = 0
    excess_gbp: int = 0
    cover: list[str] = field(default_factory=list)
    exclusions: list[str] = field(default_factory=list)
    message: str = ""
    simulated: bool = False

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Policy:
    policy_number: str
    provider: str
    start_date: str
    end_date: str


class InsuranceProvider:
    name = "base"

    def quote(self, req: QuoteRequest) -> Quote:
        raise NotImplementedError

    def bind(self, quote: Quote, payment_reference: str) -> Policy:
        """Turn an accepted, paid quote into a live policy."""
        raise NotImplementedError


class SimulatedProvider(InsuranceProvider):
    """Illustrative numbers only - replace before any customer sees a price."""
    name = "Simulated insurer (prototype only)"

    BASE_RATE = 0.015                       # 1.5% of value a year - an assumption, not a market rate
    MINIMUM_PENCE = 6000                    # £60 minimum premium - assumption
    EXCESS_DISCOUNT = {100: 1.00, 250: 0.92, 500: 0.85}
    MIN_VALUE, MAX_VALUE = 1000, 50000      # outside this range a person reviews it

    def quote(self, req: QuoteRequest) -> Quote:
        qid = "SIM-" + secrets.token_hex(4).upper()
        if not req.uk_resident:
            return Quote(qid, self.name, "declined", simulated=True,
                         message="This cover is only available to United Kingdom residents.")
        if req.claims_last_3_years > 1 or not (self.MIN_VALUE <= req.value_gbp <= self.MAX_VALUE):
            return Quote(qid, self.name, "referred", simulated=True,
                         message="We need a person to look at this one. A broker will contact you by email.")
        pence = req.value_gbp * 100 * self.BASE_RATE * self.EXCESS_DISCOUNT.get(req.excess_gbp, 1.0)
        if req.claims_last_3_years == 1:
            pence *= 1.25
        pence = max(self.MINIMUM_PENCE, int(round(pence / 100.0)) * 100)   # round to whole pounds
        return Quote(
            qid, self.name, "quoted", annual_pence=pence, excess_gbp=req.excess_gbp, simulated=True,
            cover=["Theft, including theft away from home", "Accidental loss", "Accidental damage",
                   "Worldwide cover", f"Insured for your stated value of £{req.value_gbp:,}"],
            exclusions=["Wear and tear", "Theft from an unattended vehicle",
                        "Watches used for business or hire"],
        )

    def bind(self, quote: Quote, payment_reference: str) -> Policy:
        start = date.today()
        return Policy("SIM-POL-" + secrets.token_hex(4).upper(), self.name,
                      start.isoformat(), (start + timedelta(days=365)).isoformat())


class ITradeProvider(InsuranceProvider):
    """Skeleton for the real iTrade connection.

    TO DO for the engineer, from the iTrade interface documentation:
      1. Authentication - how a request proves who it is (key, token, certificate).
      2. quote()        - map QuoteRequest to the iTrade risk questions, call the quote
                          endpoint, map the reply to Quote. Keep iTrade's own quote
                          reference as quote_id so it can be bound later.
      3. bind()         - call the bind/issue endpoint with the quote reference and the
                          payment reference, return the policy number and dates.
    Keys belong in environment variables on Render, never in the code.
    """
    name = "iTrade"

    def __init__(self) -> None:
        self.base_url = os.environ.get("ITRADE_BASE_URL", "")
        self.api_key = os.environ.get("ITRADE_API_KEY", "")
        self.scheme_code = os.environ.get("ITRADE_SCHEME_CODE", "")   # which product to quote

    def quote(self, req: QuoteRequest) -> Quote:
        raise NotImplementedError("iTrade quote call not yet written - see class notes.")

    def bind(self, quote: Quote, payment_reference: str) -> Policy:
        raise NotImplementedError("iTrade bind call not yet written - see class notes.")


def get_provider() -> InsuranceProvider:
    if os.environ.get("INSURANCE_PROVIDER", "simulated").lower() == "itrade":
        return ITradeProvider()
    return SimulatedProvider()
