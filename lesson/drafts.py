from dataclasses import dataclass
from typing import Mapping

from core import DomainError, name, object_value


@dataclass(frozen=True, slots=True)
class SeatDirectory:
    languages: Mapping[str, str]

    def language_for(self, seat):
        return self.languages.get(seat)


@dataclass(frozen=True, slots=True)
class LessonDraft:
    edition_id: str
    directory: SeatDirectory
    selections: tuple[tuple[str, tuple[str, ...]], ...]


def build_draft(directory, body):
    edition_id = name(body.get('edition_id'), 'edition_id')
    selections = object_value(body.get('seats'), 'seats')
    if not selections:
        raise DomainError(400, 'invalid_input', 'choose at least one seat')
    normalized = {}
    for raw_seat, values in selections.items():
        seat = name(raw_seat, 'seat')
        if not isinstance(values, list) or not values:
            raise DomainError(400, 'invalid_input', f'{seat} needs a nonempty phrase list')
        chosen = tuple(name(value, 'phrase_id') for value in values)
        if seat in normalized or len(chosen) != len(set(chosen)):
            raise DomainError(422, 'duplicate_selection', f'duplicate seat or phrase in {seat}')
        normalized[seat] = chosen
    return LessonDraft(edition_id, directory, tuple(sorted(normalized.items())))
