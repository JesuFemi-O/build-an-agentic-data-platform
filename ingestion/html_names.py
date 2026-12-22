"""Allowlists of HTML, SVG and Outlook tag and attribute names (issue #81).

The masker keeps a tag or attribute name only if it is in these lists.
html.parser turns unescaped text such as `Name <addr@example.com>` into a tag,
so an unknown name can hold personal data. Names are lowercase, as html.parser
writes them.
"""

HTML_TAGS = frozenset(
    """
    a abbr address area article aside audio b base bdi bdo big blockquote body
    br button caption center cite code col colgroup data dd del details dfn
    dialog div dl dt em embed fieldset figcaption figure font footer form h1 h2
    h3 h4 h5 h6 head header hgroup hr html i iframe img input ins kbd label
    legend li link main map mark menu meta meter nav noscript object ol
    optgroup option output p param picture pre progress q rp rt ruby s samp
    script section select small source span strike strong style sub summary
    sup table tbody td template textarea tfoot th thead time title tr track tt
    u ul var video wbr
    """.split()
)
SVG_TAGS = frozenset(
    """
    svg g path rect circle ellipse line polyline polygon text tspan defs use
    symbol lineargradient radialgradient stop clippath mask pattern image desc
    """.split()
)
OUTLOOK_TAGS = frozenset(
    "o:p v:roundrect v:rect v:fill v:textbox v:stroke v:image w:anchorlock".split()
)
TAGS = HTML_TAGS | SVG_TAGS | OUTLOOK_TAGS

HTML_ATTRS = frozenset(
    """
    abbr accept action align alt aria-hidden aria-label aria-labelledby
    background bgcolor border cellpadding cellspacing charset class color cols
    colspan content datetime dir face for frame frameborder headers height
    hidden href hspace http-equiv id label lang leftmargin link marginheight
    marginwidth media name nowrap rel rev role rows rowspan rules scope size
    span src srcset start style summary tabindex target text title topmargin
    type valign value vlink alink vspace width xml:lang xmlns
    """.split()
)
SVG_ATTRS = frozenset(
    """
    viewbox d fill fill-rule clip-rule stroke stroke-width x y x1 y1 x2 y2 cx
    cy r rx ry points transform offset stop-color opacity preserveaspectratio
    version xmlns:xlink xlink:href
    """.split()
)
OUTLOOK_ATTRS = frozenset(
    """
    xmlns:v xmlns:o xmlns:w arcsize strokecolor fillcolor stroked filled inset
    fitshape
    """.split()
)
ATTRS = HTML_ATTRS | SVG_ATTRS | OUTLOOK_ATTRS
