"""Measure narrator style within a single play-test run."""

import re
from collections import defaultdict
from dataclasses import dataclass

from aigm.session import SceneSnapshot

from .playtest_scenario import CheckResult, whole_phrase_pattern

WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")
PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
SENTENCE_BREAK = re.compile(r"""[.!?]+["”’')\]]*(?:\s+|$)""")
QUOTED_TEXT = re.compile(
    r""""[^"]*"|“[^”]*”|(?<!\w)'(?:[^']|'(?=\w))*'(?!\w)|‘(?:[^’]|’(?=\w))*’(?!\w)"""
)
DIALOGUE = re.compile(
    r"""(?P<speaker>[^:"“”()\n]+?)(?:[ \t]+\([^()\n]+\))?:[ \t]+"""
    r"""(?:"(?P<straight>.+)"|“(?P<curly>.+)”)"""
)
STYLE_KINDS = (
    "point of view",
    "ending",
    "repetition",
    "speaker",
    "banned words",
    "ominous ending",
    "spent in scene",
)
BANNED = re.compile(
    r"[\u2014\u2013]|\b(?:delve|delves|delving|tapestry|testament|vibrant|intricate|palpable"
    r"|pivotal|suddenly|somehow)\b",
    re.IGNORECASE,
)
"""Dashes and overused words a turn must not contain (D-071)."""
OMINOUS = re.compile(
    r"\b(?:something|someone|somewhere|watching|watched|waiting|unseen|shadows?|darkness"
    r"|lurk\w*|ominous|foreboding|not alone|yet to come|little do|unaware|stirs?)\b",
    re.IGNORECASE,
)
"""Words that make a last sentence an ominous hint (D-071); a simple list, tuned in play."""
STOP = frozenset(
    "a an the and or but of to in on at by for with from as is are was were be it its"
    " you your he she they them his her their this that these those i we our".split()
)


@dataclass(frozen=True)
class TurnStyle:
    words: int
    in_range: bool
    over_limit: bool
    checks: tuple[CheckResult, ...]


def evaluate_style(
    narration: str,
    player: str,
    scene: SceneSnapshot,
    earlier_sentences: set[str],
    spent: dict[str | None, set[str]] | None = None,
) -> TurnStyle:
    """Check narration and record its sentences for subsequent turns in this run. ``spent``
    keeps the three-word phrases already used at each place, for D-071's "spent for the
    scene" check."""
    player_name = player.strip()
    player_name = player_name[:1].upper() + player_name[1:]
    player_pattern = r"(?<!\w)" + r"\s+".join(map(re.escape, player_name.split())) + r"(?!\w)"
    player_speaker = _speaker_name(player)
    present_names = {
        _speaker_name(value)
        for entity in scene.present
        if entity.id != "player"
        for value in (entity.name, entity.label)
        if value
    }
    prose = []
    spoken = []
    invalid_speakers = []
    for paragraph in PARAGRAPH_BREAK.split(narration.replace("\r\n", "\n").strip()):
        paragraph = paragraph.strip()
        dialogue = DIALOGUE.fullmatch(paragraph)
        speaker = dialogue["speaker"].strip() if dialogue else ""
        speaker_key = _speaker_name(speaker)
        quotes_player = speaker_key in ("you", player_speaker)
        if (
            dialogue is None
            or len(speaker.split()) > 4
            or (not quotes_player and not speaker[:1].isupper())
        ):
            prose.append(paragraph)
            continue
        pattern = whole_phrase_pattern(speaker_key)
        if quotes_player or not any(pattern.search(name) for name in present_names):
            invalid_speakers.append(speaker)
        spoken.append(dialogue["straight"] or dialogue["curly"])

    mentions_player = bool(re.search(player_pattern, QUOTED_TEXT.sub(" ", narration)))
    ends_in_question = bool(prose and prose[-1].endswith("?"))
    sentences = set()
    for paragraph in (*prose, *spoken):
        for sentence in SENTENCE_BREAK.split(paragraph.casefold()):
            words = WORD.findall(sentence)
            if len(words) >= 6:
                sentences.add(" ".join(re.sub(r"['’\-]", "", word) for word in words))
    repeated = sentences & earlier_sentences
    earlier_sentences.update(sentences)

    banned = sorted({m.group(0).casefold() for m in BANNED.finditer(narration)})
    last = SENTENCE_BREAK.split(prose[-1].strip()) if prose else []
    last_sentence = next((s for s in reversed(last) if s.strip()), "")
    ominous = sorted({m.group(0).casefold() for m in OMINOUS.finditer(last_sentence)})
    place = scene.location.id if scene.location else None
    used = spent.setdefault(place, set()) if spent is not None else set()
    phrases = _phrases(prose)
    again = sorted(phrases & used)
    used.update(phrases)

    word_count = len(WORD.findall(narration))
    return TurnStyle(
        word_count,
        80 <= word_count <= 200,
        word_count > 350,
        (
            CheckResult("point of view", player if mentions_player else "", not mentions_player),
            CheckResult("ending", "", not ends_in_question),
            CheckResult("repetition", "; ".join(sorted(repeated)), not repeated),
            CheckResult(
                "speaker", ", ".join(dict.fromkeys(invalid_speakers)), not invalid_speakers
            ),
            CheckResult("banned words", ", ".join(banned), not banned),
            CheckResult("ominous ending", ", ".join(ominous), not ominous),
            CheckResult("spent in scene", "; ".join(again), not again),
        ),
    )


def repeated_phrases(narrations: tuple[str, ...]) -> dict[str, int]:
    """Report maximal phrases of at least four words found in three or more turns."""
    words_by_turn = [
        tuple(re.sub(r"['’\-]", "", word) for word in WORD.findall(narration.casefold()))
        for narration in narrations
    ]
    occurrences: dict[tuple[str, ...], list[tuple[int, int]]] = defaultdict(list)
    minimum_words = 4
    for turn, words in enumerate(words_by_turn):
        for end in range(minimum_words, len(words) + 1):
            occurrences[words[end - minimum_words : end]].append((turn, end))

    counts: dict[tuple[str, ...], int] = {}
    while occurrences:
        extensions: dict[tuple[str, ...], list[tuple[int, int]]] = defaultdict(list)
        for phrase, positions in occurrences.items():
            count = len({turn for turn, _ in positions})
            if count < 3:
                continue
            # Drop a shorter phrase if extending it did not reduce its turn count.
            for shorter in (phrase[:-1], phrase[1:]):
                if counts.get(shorter) == count:
                    del counts[shorter]
            counts[phrase] = count
            # A longer phrase can only qualify if its prefix already qualifies.
            for turn, end in positions:
                words = words_by_turn[turn]
                if end < len(words):
                    extensions[(*phrase, words[end])].append((turn, end + 1))
        occurrences = extensions
    return {
        " ".join(phrase): count
        for phrase, count in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    }


def _speaker_name(text: str) -> str:
    return " ".join(text.casefold().split()).removeprefix("the ")


def _phrases(prose: list[str]) -> set[str]:
    """Three-word phrases in the narration (not dialogue) with at least two content words:
    props, habits and comparisons a later turn in the same place shouldn't reuse (D-071)."""
    found = set()
    for paragraph in prose:
        words = [w.casefold() for w in WORD.findall(QUOTED_TEXT.sub(" ", paragraph))]
        for i in range(len(words) - 2):
            three = words[i : i + 3]
            if sum(w not in STOP for w in three) >= 2:
                found.add(" ".join(three))
    return found
