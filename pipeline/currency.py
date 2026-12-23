from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Optional

import httpx2

from .models import Extraction

ECB_RATES_URL = "https://api.frankfurter.dev/v1"
CENT = Decimal("0.01")
# ECB does not publish a reference rate for RSD.
RSD_PER_EUR = Decimal("117.2")


class RateUnavailable(Exception):
    pass


@dataclass(frozen=True)
class EurAmount:
    value: Decimal
    # False when converted with a reference rate
    exact: bool
    note: str = ""


def to_cents(value) -> Decimal:
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def ecb_rate(currency: str, date: Optional[str]) -> Decimal:
    last_error: Optional[Exception] = None
    for _ in range(3):
        try:
            response = httpx2.get(f"{ECB_RATES_URL}/{date or 'latest'}",
                                 params={"base": currency, "symbols": "EUR"},
                                 timeout=15, follow_redirects=True)
            response.raise_for_status()
            return Decimal(str(response.json()["rates"]["EUR"]))
        except (httpx2.HTTPError, KeyError, ValueError) as e:
            last_error = e
    raise RateUnavailable(f"no exchange rate for {currency}") from last_error


def convert(e: Extraction, rate: Callable[[str, Optional[str]], Decimal] = ecb_rate) -> EurAmount:
    currency = e.currency.strip().upper()
    if currency in ("EUR", "€"):
        return EurAmount(to_cents(e.total_amount), exact=True)
    original = f"{to_cents(e.total_amount)} {currency}"
    if e.stated_eur_total is not None:
        return EurAmount(to_cents(e.stated_eur_total), exact=True,
                         note=f"{original}, EUR amount printed on the document")
    eur_per_unit = 1 / RSD_PER_EUR if currency == "RSD" else rate(currency, e.issue_date)
    return EurAmount(to_cents(Decimal(str(e.total_amount)) * eur_per_unit), exact=False,
                     note=f"converted from {original}")
