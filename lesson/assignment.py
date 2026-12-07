from dataclasses import dataclass

from core import DomainError
from material.catalog import Phrase
from material.proof import build_proof
from material.variants import resolve_phrase


class SeatAssignmentError(DomainError):
    def __init__(self, code, message):
        super().__init__(422, code, message)


@dataclass(frozen=True, slots=True)
class AssignedSeat:
    seat: str
    language: str
    phrases: tuple[Phrase, ...]


def assign_seat_phrases(connection, draft):
    assignments = []
    checked = set()
    for seat, phrase_ids in draft.selections:
        language = draft.directory.language_for(seat)
        if language is None:
            raise SeatAssignmentError('unknown_seat', f'no configured seat {seat}')
        phrases = tuple(resolve_phrase(connection, phrase_id, language) for phrase_id in phrase_ids)
        if language not in checked:
            if not build_proof(connection, language).ready:
                raise SeatAssignmentError('proof_incomplete', f'complete the {language} proof first')
            checked.add(language)
        assignments.append(AssignedSeat(seat, language, phrases))
    return tuple(assignments)
