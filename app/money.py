"""Currencies, rounding, number formats and dates. No rule here converts one currency into another."""
import re
from datetime import date
from decimal import Decimal as D, InvalidOperation, ROUND_HALF_UP

D0 = D(0)
PLACES = {"JPY": 0, "KRW": 0, "VND": 0, "CLP": 0, "ISK": 0, "KWD": 3, "BHD": 3, "OMR": 3, "JOD": 3, "TND": 3}
SYMBOL = {"INR": "₹", "USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}
# Signs that several currencies share. The PO says which one is meant.
SHARED = {"US$": {"USD"}, "C$": {"CAD"}, "CA$": {"CAD"}, "A$": {"AUD"}, "AU$": {"AUD"}, "S$": {"SGD"}, "HK$": {"HKD"}, "NZ$": {"NZD"}, "$": {"USD", "CAD", "AUD", "SGD", "NZD", "HKD", "MXN"}, "¥": {"JPY", "CNY"}, "KR": {"SEK", "NOK", "DKK"},
          "RS": {"INR", "PKR", "LKR", "NPR"}, "₹": {"INR"}, "€": {"EUR"}, "£": {"GBP"}}
MONTH_FIRST = {"US"}

def number(v):
    """A Decimal, or None if this is not a usable number."""
    if v is None or isinstance(v, bool): return None
    try: d = D(str(v).replace(",", "").strip())
    except InvalidOperation: return None
    return d if d.is_finite() and abs(d) < D("1e13") else None

def places(cur): return PLACES.get(cur, 2)
def rounded(x, cur): return D(x).quantize(D(1).scaleb(-places(cur)), ROUND_HALF_UP)

def plain(x): return f"{D(str(x)).normalize():f}"

def same_currency(printed, po_currency):
    """True, False, or None when the invoice prints no currency at all."""
    p = re.sub(r"[.\s]", "", (printed or "").upper())
    if not p: return None
    return p == po_currency or po_currency in SHARED.get(p, ())

def usual(printed, known):
    """The currency to show before an order settles it: the code, or the one a symbol usually means. Rupees when nothing is printed."""
    p = re.sub(r"[.\s]", "", (printed or "").upper()); return p if p in known else next((c for c in ("INR", "USD", "EUR", "GBP", "JPY", "CAD", "AUD", "SGD") if c in SHARED.get(p, ())), "INR")

def read_date(printed, iso, country):
    """03/04/2026 is 3 April in India and Germany but March 4 in the US, so the vendor's country decides."""
    m = re.fullmatch(r"\s*(\d{1,2})\s*[./\- ]\s*(\d{1,2})\s*[./\- ]\s*(\d{4}|\d{2})\s*", printed or "")
    try:
        if m and country:
            a, b, y = int(m[1]), int(m[2]), int(m[3])
            month, day = (a, b) if country in MONTH_FIRST else (b, a)
            if month > 12: month, day = day, month
            return date(y + 2000 if y < 100 else y, month, day).isoformat()
        return date.fromisoformat((iso or "").strip()).isoformat()
    except ValueError: return None
