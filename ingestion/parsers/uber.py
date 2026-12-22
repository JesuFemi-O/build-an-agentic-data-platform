"""Parsers for Uber receipt emails (ADR 0030).

The parsers read the visible text in order and key on labels ("Total",
"Trip fare", "Payments") and on text shapes (money, dates, times). They never
key on personal text. `parse_other` must stay last in `PARSERS`.
"""

import re
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup

from ingestion.parsers.receipt import SKIPPED, ParseError, Parser, Receipt

RIDE_VERSION = "uber_ride_v1"
EATS_VERSION = "uber_eats_v1"

# Currency prefix on a money string -> ISO code. "CA$" before "$"-like codes.
CURRENCIES = {
    "CA$": "CAD",
    "MX$": "MXN",
    "NGN": "NGN",
    "GBP": "GBP",
    "CAD": "CAD",
    "MXN": "MXN",
    "₦": "NGN",
    "£": "GBP",
}
# Uber receipts show local times with no zone. The fare currency gives the
# country. Canada has more than one zone: we assume Eastern time.
TIME_ZONES = {
    "NGN": "Africa/Lagos",
    "GBP": "Europe/London",
    "CAD": "America/Toronto",
    "MXN": "America/Mexico_City",
}
# Address parts that name a country or a region, never a city.
COUNTRIES = {
    "nigeria",
    "england",
    "scotland",
    "wales",
    "united kingdom",
    "canada",
    "mexico",
    "méxico",
}

_PREFIX = "|".join(re.escape(p) for p in CURRENCIES)
MONEY = re.compile(rf"^(-?)({_PREFIX})\s*(\d[\d,]*(?:\.\d+)?)$")
CLOCK = re.compile(r"^\d{1,2}:\d{2}(?:\s?[AP]M)?$")
DISTANCE = re.compile(r"^[\d.,]+ (?:kilometres|kilometers|km|miles|mi)\b")
EATS_PICKUP = re.compile(r"^(\d{1,2}:\d{2}(?:\s?[AP]M)?) - Pick-up$")
EATS_MERCHANT = re.compile(r"^Here[’']s your receipt for (.+?)\.?$")
DATE_FORMATS = ("%d %B %Y", "%d %b %Y", "%b %d, %Y", "%B %d, %Y")
# The payments block ends at the first string that starts with one of these.
PAYMENTS_END = ("Want to switch", "Download", "Visit the trip page", "Trip details")


def _strings(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["style", "script", "head"]):
        tag.decompose()
    return list(soup.stripped_strings)


def _money(text: str) -> tuple[Decimal, str] | None:
    """Return `(amount, currency)` for a money string such as `NGN 1,234.56`."""
    match = MONEY.match(text)
    if match is None:
        return None
    sign, prefix, digits = match.groups()
    return Decimal(sign + digits.replace(",", "")), CURRENCIES[prefix]


def _clock(text: str) -> time | None:
    if not CLOCK.match(text):
        return None
    fmt = "%I:%M %p" if text.endswith("M") else "%H:%M"
    return datetime.strptime(re.sub(r"\s+", " ", text), fmt).time()


def _day(text: str) -> date | None:
    text = text.replace("Sept ", "Sep ")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _total(strings: list[str]) -> tuple[Decimal, str]:
    """Return the money string right after the first `Total` label."""
    for i, text in enumerate(strings[:-1]):
        if text == "Total" and (money := _money(strings[i + 1])):
            return money
    raise ParseError("no_total")


def _header(strings: list[str]) -> tuple[date, time | None]:
    """Return the first date, and the time right after it if there is one."""
    for i, text in enumerate(strings):
        if (day := _day(text)) is not None:
            after = strings[i + 1] if i + 1 < len(strings) else ""
            return day, _clock(after)
    raise ParseError("no_date")


def _charged(strings: list[str], currency: str) -> tuple[Decimal | None, str | None]:
    """Return the payments sum when the payments use another currency.

    ADR 0014: a foreign trip charged in another currency keeps both amounts.
    """
    if "Payments" not in strings:
        return None, None
    monies = []
    for text in strings[strings.index("Payments") + 1 :]:
        if text.startswith(PAYMENTS_END):
            break
        if (money := _money(text)) is not None:
            monies.append(money)
    currencies = {cur for _, cur in monies}
    if len(currencies) != 1 or currency in currencies:
        return None, None
    return sum(amount for amount, _ in monies), currencies.pop()


def _city(address: str) -> str | None:
    """Return the last address part that is not a code or a country."""
    for part in reversed(address.split(",")):
        name = " ".join(word for word in part.split() if not _is_code(word))
        if name and name.lower() not in COUNTRIES:
            return name
    return None


def _is_code(word: str) -> bool:
    """A postcode, a region code (`ON`) or a country code (`UK`)."""
    if any(char.isdigit() for char in word):
        return True
    return word.isalpha() and word.isupper() and len(word) <= 4


def _ordered_at(day: date, clock: time, currency: str) -> datetime:
    zone = TIME_ZONES.get(currency)
    if zone is None:
        raise ParseError("no_time_zone")
    return datetime.combine(day, clock, tzinfo=ZoneInfo(zone))


def _ride_pickup(strings: list[str]) -> tuple[time, str]:
    """Return the pickup time and address: the first time after the distance."""
    start = next((i for i, s in enumerate(strings) if DISTANCE.match(s)), None)
    if start is None:
        raise ParseError("no_pickup")
    for i in range(start + 1, len(strings) - 1):
        if (clock := _clock(strings[i])) is not None:
            return clock, strings[i + 1]
    raise ParseError("no_pickup")


def _eats_pickup(strings: list[str]) -> tuple[time, str]:
    for i, text in enumerate(strings[:-1]):
        if match := EATS_PICKUP.match(text):
            clock = _clock(match.group(1))
            if clock is not None:
                return clock, strings[i + 1]
    raise ParseError("no_pickup")


def _receipt(
    strings: list[str],
    service: str,
    pickup: tuple[time, str],
    merchant: str | None,
    version: str,
) -> Receipt:
    amount, currency = _total(strings)
    day, header_clock = _header(strings)
    pickup_clock, address = pickup
    charged_amount, charged_currency = _charged(strings, currency)
    return Receipt(
        service=service,
        ordered_at=_ordered_at(day, header_clock or pickup_clock, currency),
        amount=amount,
        currency=currency,
        merchant=merchant,
        city=_city(address),
        parser_version=version,
        charged_amount=charged_amount,
        charged_currency=charged_currency,
    )


def parse_ride(html: str) -> Receipt | None:
    """Parse a trip receipt, including the tip and failed-payment versions."""
    strings = _strings(html)
    if "Trip fare" not in strings or not any(DISTANCE.match(s) for s in strings):
        return None
    return _receipt(strings, "ride", _ride_pickup(strings), None, RIDE_VERSION)


def parse_eats(html: str) -> Receipt | None:
    """Parse an Uber Eats order receipt. The merchant is the restaurant."""
    strings = _strings(html)
    merchant = next(
        (m.group(1) for s in strings if (m := EATS_MERCHANT.match(s))), None
    )
    if merchant is None:
        return None
    return _receipt(strings, "eats", _eats_pickup(strings), merchant, EATS_VERSION)


def parse_other(html: str) -> Receipt | None:
    """Fail every Uber email that no parser above claims.

    A `Total` label means a receipt in an unknown layout. Without one, the
    email is not a receipt, for example a promo.
    """
    if "Total" in _strings(html):
        raise ParseError("unknown_layout")
    raise ParseError(SKIPPED)


PARSERS: list[Parser] = [parse_ride, parse_eats, parse_other]
