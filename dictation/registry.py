import json

from core import DomainError, name, transaction
from dispatch.device_client import DeviceUnavailable
from lesson.edition import get_edition


POLICIES = ('defer', 'spoil')


def initialize_dictations(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS dictations (
            dictation_id TEXT PRIMARY KEY,
            edition_id TEXT NOT NULL REFERENCES editions (edition_id),
            seat TEXT NOT NULL,
            cue_id TEXT NOT NULL,
            answer_id TEXT NOT NULL,
            policy TEXT NOT NULL CHECK (policy IN ('defer', 'spoil')),
            cue_text TEXT NOT NULL,
            answer_text TEXT NOT NULL,
            installed INTEGER NOT NULL DEFAULT 0,
            result TEXT,
            cue_receipt TEXT,
            answer_receipt TEXT,
            reveal_receipt TEXT,
            UNIQUE (edition_id, seat)
        )
    ''')


def get_dictation_row(connection, dictation_id):
    return connection.execute(
        'SELECT * FROM dictations WHERE dictation_id = ?', (dictation_id,)
    ).fetchone()


def get_dictation(connection, dictation_id):
    row = get_dictation_row(connection, dictation_id)
    if row is None:
        return None
    return {
        'dictation_id': row['dictation_id'],
        'edition_id': row['edition_id'],
        'seat': row['seat'],
        'cue_id': row['cue_id'],
        'answer_id': row['answer_id'],
        'policy': row['policy'],
        'cue_text': row['cue_text'],
        'answer_text': row['answer_text'],
        'installed': bool(row['installed']),
        'result': row['result'],
        'cue_receipt': json.loads(row['cue_receipt']) if row['cue_receipt'] is not None else None,
        'answer_receipt': json.loads(row['answer_receipt']) if row['answer_receipt'] is not None else None,
        'reveal_receipt': json.loads(row['reveal_receipt']) if row['reveal_receipt'] is not None else None,
    }


def _frozen_card(connection, edition_id, seat, phrase_id):
    row = connection.execute('''
        SELECT phrase_id, text FROM frozen_practices
        WHERE edition_id = ? AND seat = ? AND phrase_id = ?
    ''', (edition_id, seat, phrase_id)).fetchone()
    if row is None:
        raise DomainError(404, 'card_not_found',
                          f'no card {phrase_id} for seat {seat} in edition {edition_id}')
    return row['phrase_id'], row['text']


def register_dictation(connection, client, body, policy):
    dictation_id = name(body.get('dictation_id'), 'dictation_id')
    edition_id = name(body.get('edition_id'), 'edition_id')
    seat = name(body.get('seat'), 'seat')
    cue_id = name(body.get('cue_id'), 'cue_id')
    answer_id = name(body.get('answer_id'), 'answer_id')
    if policy not in POLICIES:
        raise DomainError(400, 'invalid_input', 'classroom policy must be defer or spoil')
    # Unknown edition / seat surface as 404 before card lookup.
    get_edition(connection, edition_id)
    seat_row = connection.execute(
        'SELECT 1 FROM frozen_practices WHERE edition_id = ? AND seat = ? LIMIT 1',
        (edition_id, seat),
    ).fetchone()
    if seat_row is None:
        raise DomainError(404, 'seat_not_found', f'seat {seat} has no frozen edition {edition_id}')
    stored_cue_id, cue_text = _frozen_card(connection, edition_id, seat, cue_id)
    stored_answer_id, answer_text = _frozen_card(connection, edition_id, seat, answer_id)
    if cue_text == answer_text:
        raise DomainError(409, 'identical_text', 'cue and answer cards must carry different text')

    with transaction(connection):
        existing = get_dictation(connection, dictation_id)
        if existing is None:
            sibling = connection.execute(
                'SELECT dictation_id FROM dictations WHERE edition_id = ? AND seat = ?',
                (edition_id, seat),
            ).fetchone()
            if sibling is not None:
                raise DomainError(
                    409, 'dictation_seat_taken',
                    f'edition {edition_id} seat {seat} already has dictation {sibling["dictation_id"]}',
                )
            connection.execute('''
                INSERT INTO dictations (
                    dictation_id, edition_id, seat, cue_id, answer_id, policy,
                    cue_text, answer_text, installed)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
            ''', (dictation_id, edition_id, seat, stored_cue_id, stored_answer_id,
                  policy, cue_text, answer_text))
        else:
            expected = (
                existing['edition_id'], existing['seat'], existing['cue_id'],
                existing['answer_id'], existing['policy'],
            )
            if expected != (edition_id, seat, stored_cue_id, stored_answer_id, policy):
                raise DomainError(409, 'dictation_conflict',
                                 f'{dictation_id} already carries different parameters')

        payload = {
            'dictation_id': dictation_id,
            'edition_id': edition_id,
            'seat': seat,
            'cue_id': stored_cue_id,
            'answer_id': stored_answer_id,
            'cue_text': cue_text,
            'answer_text': answer_text,
        }
        try:
            client.install_dictation(payload)
        except DeviceUnavailable:
            installed = False
        else:
            installed = True
        if installed:
            connection.execute(
                'UPDATE dictations SET installed = 1 WHERE dictation_id = ?', (dictation_id,)
            )
    return {'dictation_id': dictation_id, 'policy': policy, 'installed': installed}
