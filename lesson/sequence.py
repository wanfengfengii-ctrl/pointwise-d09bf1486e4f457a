from dataclasses import asdict, dataclass


@dataclass(frozen=True, slots=True)
class FrozenPractice:
    seat: str
    language: str
    phrase_id: str
    segment: int
    position: int
    text: str

    def to_dict(self):
        return asdict(self)


def build_practice_sequence(assignments):
    return tuple(
        FrozenPractice(
            seat=assignment.seat,
            language=assignment.language,
            phrase_id=phrase.phrase_id,
            segment=phrase.segment,
            position=position,
            text=phrase.text,
        )
        for assignment in assignments
        for position, phrase in enumerate(assignment.phrases, start=1)
    )
