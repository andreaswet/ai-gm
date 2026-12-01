"""Show the narrator's ``*italics*`` and ``**bold**`` on web pages, safely.

Narration comes from a model, so it is escaped first; only then are
``<em>`` and ``<strong>`` added around matched asterisks. Nothing else is
treated as markup. A ``*`` with a space on its inner side (``5 * 3``), inside
a word (``2*3*4``) or without a partner stays as it is.
"""

import re

from markupsafe import Markup, escape

# Text inside the markers must not start or end with a space and stays on one line.
_BOLD = re.compile(r"\*\*(?=[^\s*])([^\n]*?[^\s*])\*\*")
_ITALIC = re.compile(r"(?<![*\w])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![*\w])")


def emphasis(text: object) -> Markup:
    """Escape ``text`` as HTML, then turn ``**x**`` into bold and ``*x*`` into italics."""
    html = str(escape(text))
    html = _BOLD.sub(r"<strong>\1</strong>", html)
    html = _ITALIC.sub(r"<em>\1</em>", html)
    return Markup(html)
