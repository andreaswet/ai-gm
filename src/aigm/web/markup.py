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


def _paragraphs(text: str) -> Iterator[tuple[str | None, str | None, str]]:
    """``(speaker, manner, words)`` of each paragraph; prose has no speaker."""
    for paragraph in map(str.strip, _PARAGRAPH_BREAK.split(text.replace("\r\n", "\n"))):
        if not paragraph:
            continue
        dialogue = _DIALOGUE.fullmatch(paragraph)
        if dialogue is None or not _is_speaker_label(dialogue["speaker"]):
            yield None, None, paragraph
        else:
            yield dialogue["speaker"], dialogue["manner"], dialogue["speech"]


def narration_data(text: str) -> list[dict[str, object]]:
    """The narration as data (D-407): paragraphs with who speaks, and runs of plain text
    with whether they are bold or italic."""
    return [
        {"speaker": speaker, "manner": manner, "runs": _runs(words)}
        for speaker, manner, words in _paragraphs(text)
    ]


def _runs(words: str) -> list[dict[str, object]]:
    runs: list[dict[str, object]] = []
    depth = {"em": 0, "strong": 0}
    # ``emphasis`` escapes the text, so the only tags here are the ones it added.
    for part in re.split(r"(</?(?:em|strong)>)", str(emphasis(words))):
        if part.startswith("<"):
            depth[part.strip("</>")] += -1 if part.startswith("</") else 1
        elif part:
            bold, italic = depth["strong"] > 0, depth["em"] > 0
            runs.append({"text": unescape(part), "bold": bold, "italic": italic})
    return runs


def narration_blocks(text: str) -> Markup:
    """Render D-026 dialogue and prose, allowing emphasis in spoken words."""
    blocks: list[Markup] = []
    for speaker, manner, speech in _paragraphs(text):
        if speaker is None:
            blocks.append(Markup('<p class="prose">{}</p>').format(emphasis(speech)))
            continue
        delivery = Markup(" – <em>{}</em>").format(manner) if manner else ""
        blocks.append(
            Markup(
                '<figure class="dialogue"><figcaption><span class="speaker">{}</span>{}'
                "</figcaption><blockquote><p>{}</p></blockquote></figure>"
            ).format(speaker, delivery, emphasis(speech))
        )
    return Markup("\n").join(blocks)
