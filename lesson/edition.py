from core import DomainError, transaction
from lesson.assignment import assign_seat_phrases
from lesson.drafts import build_draft
from lesson.sequence import build_practice_sequence
from lesson.snapshots import EditionSnapshot, load_snapshot, save_snapshot


def freeze_edition(connection, directory, body):
    draft = build_draft(directory, body)
    with transaction(connection):
        assignments = assign_seat_phrases(connection, draft)
        practices = build_practice_sequence(assignments)
        snapshot = EditionSnapshot(draft.edition_id, practices)
        save_snapshot(connection, snapshot)
    return snapshot


def get_edition(connection, edition_id):
    snapshot = load_snapshot(connection, edition_id)
    if snapshot is None:
        raise DomainError(404, 'edition_not_found', f'no frozen edition {edition_id}')
    return snapshot


def find_practice(snapshot, seat, phrase_id):
    for practice in snapshot.practices:
        if practice.seat == seat and practice.phrase_id == phrase_id:
            return practice
    raise DomainError(422, 'outside_edition', f'{phrase_id} is outside the frozen edition for {seat}')
