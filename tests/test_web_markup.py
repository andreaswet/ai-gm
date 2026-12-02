"""Narrator *italics* and **bold** on web pages, with HTML escaped (issue #53)."""

import pytest
from markupsafe import Markup

from aigm.web.markup import emphasis, narration_blocks


@pytest.mark.parametrize(
    ("text", "html"),
    [
        ("She *whispers* the name", "She <em>whispers</em> the name"),
        ("**Stop!**", "<strong>Stop!</strong>"),
        ("**a *b* c**", "<strong>a <em>b</em> c</strong>"),
        ("*She said **no***", "<em>She said <strong>no</strong></em>"),
        ("*a* and *b*", "<em>a</em> and <em>b</em>"),
        # Left as is: lone, spaced, in-word and unmatched asterisks.
        ("5 * 3", "5 * 3"),
        ("5 * 3 * 2", "5 * 3 * 2"),
        ("2*3*4", "2*3*4"),
        ("an *unmatched one", "an *unmatched one"),
        ("* spaced *", "* spaced *"),
        ("**", "**"),
        ("*two\nlines*", "*two\nlines*"),
        # Everything else is plain text.
        ("# Heading [link](x)", "# Heading [link](x)"),
    ],
)
def test_emphasis(text: str, html: str) -> None:
    assert emphasis(text) == Markup(html)


def test_html_in_narration_is_escaped_before_emphasis() -> None:
    out = emphasis('<script>alert("x")</script> *<b>hi</b>* & **<i onclick=x>**')
    assert "<script>" not in out and "<b>" not in out and "<i " not in out
    assert out == Markup(
        "&lt;script&gt;alert(&#34;x&#34;)&lt;/script&gt; <em>&lt;b&gt;hi&lt;/b&gt;</em>"
        " &amp; <strong>&lt;i onclick=x&gt;</strong>"
    )


def test_dialogue_with_manner_escapes_all_fields() -> None:
    html = narration_blocks('The <smith> (with <care>): "Keep the **light** & wait."')
    assert html == Markup(
        '<figure class="dialogue"><figcaption><span class="speaker">The &lt;smith&gt;</span>'
        " – <em>with &lt;care&gt;</em></figcaption>"
        "<blockquote><p>&#34;Keep the <strong>light</strong> &amp; wait.&#34;</p>"
        "</blockquote></figure>"
    )


@pytest.mark.parametrize("speech", ['"Mind the step."', "“Mind the step.”"])
def test_dialogue_without_manner(speech: str) -> None:
    html = narration_blocks(f"Mara: {speech}")
    assert '<span class="speaker">Mara</span></figcaption>' in html
    assert "<blockquote><p>" in html
    assert "<em>" not in html


def test_narration_keeps_nonmatching_paragraphs_as_prose() -> None:
    html = narration_blocks('You hear a *knock*.\r\n\r\nMara: "Wait," she says.\nYou stop.')
    assert html == Markup(
        '<p class="prose">You hear a <em>knock</em>.</p>\n'
        '<p class="prose">Mara: &#34;Wait,&#34; she says.\nYou stop.</p>'
    )


@pytest.mark.parametrize(
    ("paragraph", "escaped"),
    [
        ('At last he answers: "Fine."', "At last he answers: &#34;Fine.&#34;"),
        ('She says only one thing: "Leave."', "She says only one thing: &#34;Leave.&#34;"),
        ('the smith: "Leave."', "the smith: &#34;Leave.&#34;"),
    ],
)
def test_quoted_prose_stays_prose(paragraph: str, escaped: str) -> None:
    assert narration_blocks(paragraph) == Markup(f'<p class="prose">{escaped}</p>')


def test_dialogue_accepts_a_four_word_label() -> None:
    html = narration_blocks('Émile of the Watch: "Come in."')
    assert '<span class="speaker">Émile of the Watch</span>' in html
