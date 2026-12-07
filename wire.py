from dataclasses import asdict, dataclass

from core import integer, name, object_value, phrase_text


@dataclass(frozen=True, slots=True)
class Use:
    request_id: str
    edition_id: str
    seat: str
    code: int
    phrase_id: str
    language: str
    segment: int
    position: int
    text: str

    @classmethod
    def parse(cls, value):
        body = object_value(value, 'use')
        return cls(
            request_id=name(body.get('request_id'), 'request_id'),
            edition_id=name(body.get('edition_id'), 'edition_id'),
            seat=name(body.get('seat'), 'seat'),
            code=integer(body.get('code'), 'code', 0),
            phrase_id=name(body.get('phrase_id'), 'phrase_id'),
            language=name(body.get('language'), 'language'),
            segment=integer(body.get('segment'), 'segment'),
            position=integer(body.get('position'), 'position'),
            text=phrase_text(body.get('text')),
        )

    def to_dict(self):
        return asdict(self)


def receipt_fields(use, sequence):
    return {**use.to_dict(), 'sequence': sequence, 'receipt_id': f'{use.seat}:{sequence}'}


def pending():
    return {'status': 'pending', 'receipt': None}
