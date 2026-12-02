"""Render narration as escaped prose, emphasis and D-026 dialogue.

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
_PARAGRAPH_BREAK = re.compile(r"\n[^\S\n]*\n")
_DIALOGUE = re.compile(
    r'(?P<speaker>[^\s:()"“”][^\n:()"“”]*?)'
    r"(?:[ \t]+\((?P<manner>[^()\n]+)\))?:[ \t]+"
    r'(?P<speech>"[^"\n]+"|“[^“”\n]+”)'
)


def emphasis(text: object) -> Markup:
    """Escape ``text`` as HTML, then turn ``**x**`` into bold and ``*x*`` into italics."""
    html = str(escape(text))
    html = _BOLD.sub(r"<strong>\1</strong>", html)
    html = _ITALIC.sub(r"<em>\1</em>", html)
    return Markup(html)


def narration_blocks(text: str) -> Markup:
    """Render D-026 dialogue and prose, allowing emphasis in spoken words."""
    paragraphs = _PARAGRAPH_BREAK.split(text.replace("\r\n", "\n"))
    blocks: list[Markup] = []
    for paragraph in map(str.strip, paragraphs):
        if not paragraph:
            continue
        dialogue = _DIALOGUE.fullmatch(paragraph)
        if dialogue is None:
            blocks.append(Markup('<p class="prose">{}</p>').format(emphasis(paragraph)))
            continue
        speaker, manner, speech = dialogue.group("speaker", "manner", "speech")
        delivery = Markup(" – <em>{}</em>").format(manner) if manner else ""
        blocks.append(
            Markup(
                '<figure class="dialogue"><figcaption><span class="speaker">{}</span>{}'
                "</figcaption><blockquote><p>{}</p></blockquote></figure>"
            ).format(speaker, delivery, emphasis(speech))
        )
    return Markup("\n").join(blocks)
