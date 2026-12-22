"""Pure masking rules for exported receipt emails (issue #81).

A word stays only if it is a template word of its sender group: it has letters
only, it is in at least 5% (and at least `MIN_EMAILS`) of the group's emails,
and it is not a `--deny` word or a piece of one. Every other word keeps its
shape only. URLs, email addresses, phone numbers and long digit runs are
always masked. Tag and attribute names outside `ingestion.html_names` are
removed. `ingestion.mask_samples` holds the CLI.
"""

import re
import unicodedata
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from bs4 import BeautifulSoup

from ingestion.html_names import ATTRS, TAGS

# A word must be in at least 1/KEEP_DIVISOR (5%) of the group's emails.
KEEP_DIVISOR = 20
# A floor for small groups: in a group of 10 emails, 5% is one email.
MIN_EMAILS = 3
# A kept word this long or longer is masked if it is inside a deny word.
MIN_FRAGMENT = 2
# Soft hyphen and zero-width characters can split a name into kept pieces.
INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))

URL = r"(?:[a-z][a-z0-9+.-]*:)?//[^\s\"'<>()]+|www\.[^\s\"'<>()]+"
SCHEME = r"(?:mailto|tel|sms|callto):[^\s\"'<>()]+"
EMAIL = r"[\w.%+-]+@[\w-]+(?:\.[\w-]+)+"
PHONE = r"\+?\d[\d ().-]{6,}\d"
LONG_DIGITS = r"\d{5,}"
ALWAYS = re.compile(
    "|".join(f"(?:{p})" for p in (URL, SCHEME, EMAIL, PHONE, LONG_DIGITS)),
    re.IGNORECASE,
)
# The contents of `url(...)` and of quoted strings in a `style` value.
STYLE_SECRET = re.compile(r"(url\()([^)]*)(\))|(['\"])(.*?)\4", re.IGNORECASE)
WORD = re.compile(r"\w+")


def normalise(text: str) -> str:
    """Return NFC text without soft hyphens and zero-width characters."""
    return unicodedata.normalize("NFC", text).translate(INVISIBLE)


def shape(text: str) -> str:
    """Replace letters with `x` or `X` and digits with `9`. Keep the rest."""
    out = []
    for char in text:
        if char.isdigit():
            out.append("9")
        elif char.isalpha():
            out.append("X" if char.isupper() else "x")
        else:
            out.append(char)
    return "".join(out)


def _split(text: str) -> Iterator[tuple[str, bool]]:
    """Yield `(part, always)` pieces. `always` marks an always-masked span."""
    start = 0
    for match in ALWAYS.finditer(text):
        yield text[start : match.start()], False
        yield match.group(), True
        start = match.end()
    yield text[start:], False


def words(text: str) -> set[str]:
    """Return the lowercase all-letter words outside the always-masked spans."""
    found: set[str] = set()
    for part, always in _split(normalise(text)):
        if not always:
            found.update(w.lower() for w in WORD.findall(part) if w.isalpha())
    return found


def fold(text: str) -> str:
    """Return a key without accents, compatibility forms or case.

    `José` and `Jose`, `ß` and `ss`, `İ` and `I`, and full-width letters give
    the same key, so a deny word matches however the email spells it.
    """
    decomposed = unicodedata.normalize("NFKD", normalise(text))
    bare = "".join(c for c in decomposed if unicodedata.category(c) != "Mn")
    return unicodedata.normalize("NFKC", bare).casefold()


def deny_words(values: Iterable[str]) -> frozenset[str]:
    """Split each `--deny` value into folded words."""
    return frozenset(
        key for v in values for w in WORD.findall(normalise(v)) if (key := fold(w))
    )


def denied(word: str, deny: frozenset[str]) -> bool:
    """Say if a word is, holds or is a piece of a deny word, on folded keys."""
    key = fold(word)
    return any(d in key or (len(key) >= MIN_FRAGMENT and key in d) for d in deny)


def class_tokens(value: str) -> set[str]:
    """Return the lowercase class names of a `class` value."""
    return {t.lower() for t in normalise(value).split()}


def _soup(html: str) -> BeautifulSoup:
    # Without multi-valued attributes, `class` stays one string, as written.
    return BeautifulSoup(html, "html.parser", multi_valued_attributes=None)


@dataclass(frozen=True)
class Vocabulary:
    """The template words and class names of one sender group."""

    words: frozenset[str] = frozenset()
    classes: frozenset[str] = frozenset()


def email_terms(html: str | None) -> tuple[set[str], set[str]]:
    """Return the words and the class names of one email."""
    found: set[str] = set()
    classes: set[str] = set()
    if not html:
        return found, classes
    soup = _soup(html)
    for node in soup.find_all(string=True):
        found |= words(str(node))
    for tag in soup.find_all(True):
        for name, value in tag.attrs.items():
            found |= words(value or "")
            if name == "class":
                classes |= class_tokens(value or "")
    return found, classes


def _frequent(counts: Counter[str], total: int) -> set[str]:
    return {
        w for w, n in counts.items() if n >= MIN_EMAILS and n * KEEP_DIVISOR >= total
    }


def _safe_class(token: str, deny: frozenset[str]) -> bool:
    if ALWAYS.search(token):
        return False
    return not any(denied(w, deny) for w in WORD.findall(token))


def build_vocabulary(htmls: Iterable[str | None], deny: frozenset[str]) -> Vocabulary:
    """Count the terms of one group's emails. Keep the frequent, safe ones."""
    word_counts: Counter[str] = Counter()
    class_counts: Counter[str] = Counter()
    total = 0
    for html in htmls:
        total += 1
        found, classes = email_terms(html)
        word_counts.update(found)
        class_counts.update(classes)
    kept = _frequent(word_counts, total)
    kept_classes = _frequent(class_counts, total)
    return Vocabulary(
        frozenset(w for w in kept if not denied(w, deny)),
        frozenset(c for c in kept_classes if _safe_class(c, deny)),
    )


class Masker:
    """Mask HTML with one sender group's vocabulary."""

    def __init__(self, vocabulary: Vocabulary) -> None:
        self.vocabulary = vocabulary

    def _word(self, match: re.Match[str]) -> str:
        word = match.group()
        keep = word.isalpha() and word.lower() in self.vocabulary.words
        return word if keep else shape(word)

    def text(self, text: str) -> str:
        """Keep template words. Mask every other word and every always span."""
        return "".join(
            shape(part) if always else WORD.sub(self._word, part)
            for part, always in _split(normalise(text))
        )

    def _class(self, value: str) -> str:
        return " ".join(
            t if t.lower() in self.vocabulary.classes else self.text(t)
            for t in normalise(value).split()
        )

    def attr(self, name: str, value: str) -> str:
        """Mask an attribute value. `class` keeps its frequent class names."""
        if name == "class":
            return self._class(value)
        if name == "style":
            value = STYLE_SECRET.sub(_shape_style, normalise(value))
        # Every other value, `style` included, gets the word rule.
        return self.text(value)

    def html(self, html: str) -> str:
        """Return the HTML with names allowlisted and all text masked."""
        soup = _soup(html)
        for tag in list(soup.find_all(True)):
            if tag.name not in TAGS:
                tag.unwrap()
                continue
            tag.attrs = {
                k: self.attr(k, v or "") for k, v in tag.attrs.items() if k in ATTRS
            }
        for node in list(soup.find_all(string=True)):
            node.replace_with(type(node)(self.text(str(node))))
        return soup.decode()


def _shape_style(match: re.Match[str]) -> str:
    if match.group(1):
        return match.group(1) + shape(match.group(2)) + match.group(3)
    quote = match.group(4)
    return quote + shape(match.group(5)) + quote
