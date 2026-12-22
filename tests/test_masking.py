"""Tests for the masking rules. No database: each test builds a vocabulary.

The data here is synthetic. The sentinel values are invented, not real people.
"""

import pytest

from ingestion import masking

NAME = "Zebulonia"
TEMPLATE = (
    '<p class="note brand" style="color:#333">Thanks for your order on the way</p>'
)
DENY = masking.deny_words(["Zebulonia José"])


def vocabulary(extra: str = "", count: int = 40) -> masking.Vocabulary:
    """Build a vocabulary from `count` copies of the template plus `extra`."""
    htmls = [f"<html><body>{TEMPLATE}{extra}</body></html>"] * count
    return masking.build_vocabulary(htmls, DENY)


def mask(html: str, extra: str = "") -> str:
    """Mask `html` with a group whose every email also holds `extra`."""
    return masking.Masker(vocabulary(extra)).html(html)


def test_shape_keeps_symbols_and_separators():
    assert masking.shape("₦12,345.50") == "₦99,999.99"
    assert masking.shape("Zeb-Q 7a") == "Xxx-X 9x"


def test_words_with_digits_are_never_kept():
    keep = vocabulary("<p>ab12 4917</p>").words
    assert "ab12" not in keep
    assert "4917" not in keep
    assert {"thanks", "order", "way"} <= keep


@pytest.mark.parametrize(
    "html",
    [
        "<p>From: Zebul <zebul.quarr@mail.example></p>",
        "<td Zebul Quarrington>hi</td>",
        "<p><Zebul Quarrington>hi</Zebul></p>",
        '<p data-zebul="1" onclick="Quarrington()">hi</p>',
    ],
)
def test_unknown_tag_and_attribute_names_are_removed(html):
    lowered = mask(html).lower()
    assert "zebul" not in lowered
    assert "quarr" not in lowered
    assert "mail.example" not in lowered


def test_known_names_stay_and_unknown_tags_keep_masked_children():
    html = '<table><tr><td align="left"><zebul>Thanks</zebul></td></tr></table>'
    out = mask(html, '<td align="left">')
    assert out == '<table><tr><td align="left">Thanks</td></tr></table>'


def test_svg_and_outlook_names_stay():
    html = '<svg viewbox="0 0 9 9"><path d="M0 0"></path></svg><o:p></o:p>'
    out = mask(html)
    assert "<svg viewbox=" in out
    assert "<path d=" in out
    assert "<o:p>" in out


SPLIT_NAMES = [
    "Zebu&shy;lonia",
    "<b>Zebu</b>lonia",
    "Zebu\u200blonia",
    "Jose\u0301",
]


@pytest.mark.parametrize("split", SPLIT_NAMES)
def test_split_deny_word_is_masked(split):
    # The split name is in every email, so its pieces are frequent.
    extra = f"<p>Hi {split}</p>"
    out = mask(f"<html><body>{TEMPLATE}{extra}</body></html>", extra)
    lowered = out.lower()
    for piece in ("zebu", "lonia", "jos", "josé"):
        assert piece not in lowered, piece
    assert "Thanks" in out


def test_deny_words_are_normalised():
    assert masking.deny_words(["Jose\u0301", "Ze\u00adbu"]) == {"jose", "zebu"}


def test_fragment_of_a_deny_word_is_not_kept():
    keep = vocabulary("<p>lonia zebu zebulonias</p>").words
    assert not {"lonia", "zebu", "zebulonias"} & keep
    # "on" is inside "zebulonia", so the template word goes too.
    assert "on" not in keep
    assert "thanks" in keep


@pytest.mark.parametrize(
    "style",
    [
        "background:url(/u/zebulonia/map.png)",
        "background:url(data:image/png;base64,WmVidWxvbmlh)",
        "font-family:'Zebulonia Sans'",
        'font-family:"Zebulonia Sans"',
    ],
)
def test_style_urls_and_strings_are_shaped(style):
    out = mask(f'<p style="{style}">x</p>', f'<p style="{style}">x</p>')
    assert "zebulonia" not in out.lower()
    assert "WmVidWxvbmlh" not in out
    assert "background:url(" in out or "font-family:" in out


def test_style_keeps_template_words_and_shapes_digits():
    style = "color:#333;width:600px;font-family:Arial"
    out = mask(f'<p style="{style}">x</p>', f'<p style="{style}">x</p>')
    assert 'style="color:#999;width:999xx;font-family:Arial"' in out


LAYOUT_LEAKS = [
    'style="--who:Zebulonia Quarrington"',
    'style="font-family:Zebulonia,Arial"',
    'style="font-family:\'Zebulonia"',
    'style="background:url(/u/zeb(x)/Quarrington/map.png)"',
    'style="background:u\\72l(/u/Zebulonia.png)"',
    'width="Zebulonia"',
    'align="Quarrington"',
    'height="Zeb Quarr 100"',
    'colspan="Zebulonia"',
]


@pytest.mark.parametrize("attr", LAYOUT_LEAKS)
def test_layout_attributes_get_the_word_rule(attr):
    # The value is in every email, so only --deny can mask its words.
    html = f"<td {attr}>x</td>"
    deny = masking.deny_words(["Zebulonia Quarrington Zeb Quarr"])
    htmls = [f"<html><body>{TEMPLATE}{html}</body></html>"] * 40
    out = masking.Masker(masking.build_vocabulary(htmls, deny)).html(html)
    assert "zeb" not in out.lower()
    assert "quarr" not in out.lower()


FOLDED = [
    ("Jose", "José"),
    ("José", "Jose"),
    ("Strasse", "Hauptstraße"),
    ("Hauptstraße", "HAUPTSTRASSE"),
    ("İlkay", "Ilkay"),
    ("Ilkay", "İlkay"),
    ("Zebulonia", "\uff3aebulonia"),
    ("\uff3aebulonia", "Zebulonia"),
]


@pytest.mark.parametrize(("word", "name"), FOLDED)
def test_deny_matches_on_a_folded_key(word, name):
    # The name is in every email, so only --deny can mask it.
    extra = f"<p>Hi {name}, your order</p>"
    htmls = [f"<html><body>{TEMPLATE}{extra}</body></html>"] * 40
    vocab = masking.build_vocabulary(htmls, masking.deny_words([word]))
    out = masking.Masker(vocab).html(extra)
    assert name not in out
    assert "your order" in out


def test_frequent_class_with_a_folded_deny_word_is_masked():
    extra = '<p class="user-jos\u00e9">x</p>'
    htmls = [f"<html><body>{TEMPLATE}{extra}</body></html>"] * 40
    vocab = masking.build_vocabulary(htmls, masking.deny_words(["Jose"]))
    assert "user-jos\u00e9" not in vocab.classes


def test_class_keeps_only_template_names():
    out = mask('<p class="note user-zebulonia rareclass brand">x</p>')
    assert 'class="note xxxx-xxxxxxxxx xxxxxxxxx brand"' in out


def test_frequent_class_with_a_deny_word_is_masked():
    extra = '<p class="user-zebulonia">x</p>'
    assert "user-zebulonia" not in vocabulary(extra).classes
    assert "zebulonia" not in mask(extra, extra).lower()


def test_frequent_class_with_digits_stays():
    extra = '<td class="mj-column-per-100">x</td>'
    out = mask(extra, extra)
    assert 'class="mj-column-per-100"' in out
