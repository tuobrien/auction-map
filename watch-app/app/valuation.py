"""Indicative valuation - a rough pre-owned price range for a watch.

IMPORTANT: the figures in valuation_data.json are PLACEHOLDERS typed in by hand to
demonstrate the feature. They are not sourced from a market feed, have not been
checked, and will go stale. Every range the app shows is labelled "illustrative".

The real source should be a market-data service. WatchCharts publishes a paid API
(watch lookup and current market prices) and a separate licence is needed to show its
data inside an app - see README. To switch, replace the body of `indicative_value()`
with a call to that service; the rest of the app only reads the dictionary it returns.

A watch we have no figure for returns None. We never guess a value from the brand alone.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path


@lru_cache
def _table() -> list[dict]:
    return json.loads((Path(__file__).parent / "valuation_data.json").read_text())["watches"]


def _plain(text: str | None) -> str:
    """Lower case, letters and digits only - so '126610 LN' and '126610ln' match."""
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def indicative_value(brand: str, model: str, reference: str | None) -> dict | None:
    """Match on the maker's model number first (precise), then on the model name (loose)."""
    brand_key, ref_key, model_key = _plain(brand), _plain(reference), _plain(model)
    candidates = [w for w in _table() if _plain(w["brand"]) == brand_key]
    match = next((w for w in candidates if ref_key and _plain(w["reference"]) == ref_key), None)
    matched_on = "model number"
    if not match:
        match = next((w for w in candidates if _plain(w["model"]) in model_key and model_key), None)
        matched_on = "model name"
    if not match:
        return None
    return {"low_gbp": match["low_gbp"], "high_gbp": match["high_gbp"], "matched_on": matched_on,
            "matched_to": f'{match["brand"]} {match["model"]} ({match["reference"]})',
            "basis": "illustrative", "as_at": json.loads((Path(__file__).parent / "valuation_data.json").read_text())["as_at"]}
