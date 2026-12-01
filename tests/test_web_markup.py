"""Narrator *italics* and **bold** on web pages, with HTML escaped (issue #53)."""

import pytest
from markupsafe import Markup

from aigm.web.markup import emphasis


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
