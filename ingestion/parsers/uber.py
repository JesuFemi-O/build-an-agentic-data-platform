"""Parsers for Uber receipt emails (ADR 0030).

The parsers read the visible text in order and key on labels ("Total",
"Trip fare" or "Base fare", "Payments") and on text shapes (money, dates,
times). They never key on personal text. `parse_other` must stay last in `PARSERS`.
"""

import re
from datetime import date, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup, NavigableString, Tag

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
TOTAL_LABEL = re.compile(r"^total\b", re.IGNORECASE)
# The first fare line of a trip receipt. Some layouts say "Base fare".
FARE_LABELS = {"trip fare", "base fare"}
# Address affixes that mark a region, not a city ("Lagos State", "Greater London").
# A part with one of these words, or a house number, is a street or a unit.
STREET_WORDS = re.compile(
    r"\b(?:road|rd|street|avenue|ave|close|crescent|way|lane|drive|flat|block)\b",
    re.IGNORECASE,
)
REGION_AFFIXES = re.compile(r"^Greater\s+|\s+State$")
# Text in one of these tags is one string. Inline tags (`span`, `b`) join up.
BLOCKS = {"td", "th", "tr", "table", "p", "div", "li", "h1", "h2", "h3", "h4", "body"}
# The payments block ends at the first string that starts with one of these.
PAYMENTS_END = ("Want to switch", "Download", "Visit the trip page", "Trip details")


def _strings(html: str) -> list[str]:
    """Return the visible text in order, one string per block or `br` run.

    The text nodes of one block join as written, with their own spaces. This
    keeps a value whole when the HTML splits it, for example
    `<span>NGN</span><span>1.00</span>`. A label and its value must be in
    separate blocks: `<td><span>Total</span><span>NGN 1</span></td>` is one string.
    """
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["style", "script", "head"]):
        tag.decompose()
    out: list[str] = []
    run: list[str] = []
    owner = None
    for node in soup.descendants:
        if isinstance(node, Tag):
            if node.name == "br":
                _flush(run, out)
            continue
        if type(node) is not NavigableString:
            continue
        parent = node.find_parent(BLOCKS)
        if not node.strip() and not (run and parent is owner):
            continue  # keep a space between inline tags, drop it between blocks
        if parent is not owner:
            _flush(run, out)
            owner = parent
        run.append(str(node))
    _flush(run, out)
    return out


def _flush(run: list[str], out: list[str]) -> None:
    if run:
        out.append(re.sub(r"\s+", " ", "".join(run)).strip())
        run.clear()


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
    if not text.endswith("M"):
        return datetime.strptime(text, "%H:%M").time()
    # strptime needs a space before AM or PM: "9:05PM" -> "9:05 PM".
    text = re.sub(r"\s*([AP]M)$", r" \1", text)
    return datetime.strptime(text, "%I:%M %p").time()


def _day(text: str) -> date | None:
    text = text.replace("Sept ", "Sep ")
    for fmt in DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _total(strings: list[str]) -> tuple[Decimal, str]:
    """Return the money string right after the first `Total` label.

    An amount with a currency the parser does not know is `unknown_currency`.
    """
    for i, text in enumerate(strings[:-1]):
        if text != "Total":
            continue
        if money := _money(strings[i + 1]):
            return money
        if re.search(r"\d", strings[i + 1]):
            raise ParseError("unknown_currency")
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
    No sample shows this. A failed attempt plus a retry would count twice.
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
    """Return the last address part that is not a code or a country.

    ADR 0012: never a street. The first part is the street, so a short
    address (street only, or street and country) gives no city.
    """
    parts = address.split(",")
    if len(parts) < 3:
        return None
    for part in reversed(parts[1:]):
        if part.strip()[:1].isdigit() or STREET_WORDS.search(part):
            continue
        name = " ".join(word for word in part.split() if not _is_code(word))
        name = REGION_AFFIXES.sub("", name)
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
    """Parse a trip receipt: the tip, failed-payment and base-fare versions."""
    strings = _strings(html)
    if not any(s.lower() in FARE_LABELS for s in strings):
        return None
    if not any(DISTANCE.match(s) for s in strings):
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
    if any(TOTAL_LABEL.match(text) for text in _strings(html)):
        raise ParseError("unknown_layout")
    raise ParseError(SKIPPED)


PARSERS: list[Parser] = [parse_ride, parse_eats, parse_other]
