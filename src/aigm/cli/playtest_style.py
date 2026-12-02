"""Measure narrator style within a single play-test run."""

import re
from dataclasses import dataclass

from aigm.session import SceneSnapshot

from .playtest_scenario import CheckResult, whole_phrase_pattern

WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*")
PARAGRAPH_BREAK = re.compile(r"\n\s*\n")
SENTENCE_BREAK = re.compile(r"""[.!?]+["”’')\]]*(?:\s+|$)""")
DIALOGUE = re.compile(
    r"""(?P<speaker>[^:"“”()\n]+?)(?:[ \t]+\([^()\n]+\))?:[ \t]+"""
    r"""(?:"(?P<straight>.+)"|“(?P<curly>.+)”)"""
)
STYLE_KINDS = ("point of view", "ending", "repetition", "speaker")


@dataclass(frozen=True)
class TurnStyle:
    words: int
    in_range: bool
    over_limit: bool
    checks: tuple[CheckResult, ...]


def evaluate_style(
    narration: str, player: str, scene: SceneSnapshot, earlier_sentences: set[str]
) -> TurnStyle:
    """Check narration and record its sentences for subsequent turns in this run."""
    player_name = " ".join(player.casefold().split())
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

    mentions_player = any(re.search(player_pattern, paragraph.casefold()) for paragraph in prose)
    ends_in_question = bool(prose and prose[-1].endswith("?"))
    sentences = set()
    for paragraph in (*prose, *spoken):
        for sentence in SENTENCE_BREAK.split(paragraph.casefold()):
            words = WORD.findall(sentence)
            if len(words) >= 6:
                sentences.add(" ".join(re.sub(r"['’\-]", "", word) for word in words))
    repeated = sentences & earlier_sentences
    earlier_sentences.update(sentences)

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
        ),
    )


def _speaker_name(text: str) -> str:
    return " ".join(text.casefold().split()).removeprefix("the ")
