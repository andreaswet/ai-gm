"""Render narration as escaped prose, emphasis and D-026 dialogue.

Narration comes from a model, so it is escaped first; only then are
``<em>`` and ``<strong>`` added around matched asterisks. Nothing else is
treated as markup. A ``*`` with a space on its inner side (``5 * 3``), inside
a word (``2*3*4``) or without a partner stays as it is.
"""

import re
from collections.abc import Iterator
from html import unescape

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
_SUBJECT_PRONOUNS = frozenset({"he", "she", "they", "it", "we", "you"})


def emphasis(text: object) -> Markup:
    """Escape ``text`` as HTML, then turn ``**x**`` into bold and ``*x*`` into italics."""
    html = str(escape(text))
    html = _BOLD.sub(r"<strong>\1</strong>", html)
    html = _ITALIC.sub(r"<em>\1</em>", html)
    return Markup(html)


def _is_speaker_label(speaker: str) -> bool:
    words = speaker.split()
    # Short narration tags like "At last he answers" also have four words.
    return speaker[0].isupper() and len(words) <= 4 and _SUBJECT_PRONOUNS.isdisjoint(words[1:])


def _said(text: str) -> Iterator[tuple[str, str, str]]:
    """Each paragraph as D-026 has it: the speaker, how it is said and the words. In prose the
    first two are empty."""
    for paragraph in map(str.strip, _PARAGRAPH_BREAK.split(text.replace("\r\n", "\n"))):
        dialogue = _DIALOGUE.fullmatch(paragraph)
        if dialogue is not None and _is_speaker_label(dialogue["speaker"]):
            yield dialogue["speaker"], dialogue["manner"] or "", dialogue["speech"]
        elif paragraph:
            yield "", "", paragraph


def narration_blocks(text: str) -> Markup:
    """Render D-026 dialogue and prose, allowing emphasis in spoken words."""
    blocks: list[Markup] = []
    for speaker, manner, words in _said(text):
        if not speaker:
            blocks.append(Markup('<p class="prose">{}</p>').format(emphasis(words)))
            continue
        delivery = Markup(" – <em>{}</em>").format(manner) if manner else ""
        blocks.append(
            Markup(
                '<figure class="dialogue"><figcaption><span class="speaker">{}</span>{}'
                "</figcaption><blockquote><p>{}</p></blockquote></figure>"
            ).format(speaker, delivery, emphasis(words))
        )
    return Markup("\n").join(blocks)


def runs(text: str) -> list[tuple[str, str]]:
    """``text`` in pieces for the desktop program, each with "em", "strong" or "" (D-394)."""
    pieces, style = [], ""
    for piece in re.split(r"(</?(?:em|strong)>)", str(emphasis(text))):
        if piece in ("<em>", "<strong>"):
            style = piece[1:-1]
        elif piece.startswith("</"):
            style = ""
        elif piece:
            pieces.append((unescape(piece), style))
    return pieces


def narration_runs(text: str) -> list[dict[str, object]]:
    """The same paragraphs as :func:`narration_blocks`, for the desktop program."""
    return [
        {"speaker": who, "manner": how, "words": runs(words)} for who, how, words in _said(text)
    ]
