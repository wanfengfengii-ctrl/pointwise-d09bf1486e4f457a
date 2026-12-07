from core import DomainError, name
from playout.execution import next_voice_sequence
from playout.queue import list_queue, set_deferred
from wire import receipt_fields


POLICIES = ('defer', 'spoil')


def initialize_device_dictations(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS dictation_installs (
            dictation_id TEXT PRIMARY KEY,
            edition_id TEXT NOT NULL,
            seat TEXT NOT NULL,
            cue_id TEXT NOT NULL,
            answer_id TEXT NOT NULL,
            cue_text TEXT NOT NULL,
            answer_text TEXT NOT NULL,
            policy TEXT NOT NULL CHECK (policy IN ('defer', 'spoil')),
            cue_sequence INTEGER,
            answer_request_id TEXT,
            answered INTEGER NOT NULL DEFAULT 0,
            answer_value TEXT,
            revealed_request_id TEXT,
            revealed_sequence INTEGER
        )
    ''')
    connection.execute('''
        CREATE INDEX IF NOT EXISTS dictation_install_seat ON dictation_installs (seat)
    ''')


def _row(connection, dictation_id):
    return connection.execute(
        'SELECT * FROM dictation_installs WHERE dictation_id = ?', (dictation_id,)
    ).fetchone()


def get_install(connection, dictation_id):
    row = _row(connection, dictation_id)
    return dict(row) if row is not None else None


def cue_receipt_of(install):
    if install['cue_sequence'] is None:
        return None
    return {
        'dictation_id': install['dictation_id'],
        'seat': install['seat'],
        'sequence': install['cue_sequence'],
        'text': install['cue_text'],
    }


def answer_receipt_of(install):
    if not install['answered']:
        return None
    return {
        'dictation_id': install['dictation_id'],
        'seat': install['seat'],
        'answer_request_id': install['answer_request_id'],
        'answer': install['answer_value'],
    }


def reveal_receipt_of(connection, install):
    request_id = install['revealed_request_id']
    if request_id is None:
        return None
    use = _load_use(connection, request_id)
    return receipt_fields(use, install['revealed_sequence'])


def _load_use(connection, request_id):
    from playout.ingress import load_use
    return load_use(connection, request_id)


def open_windows(connection, seat):
    rows = connection.execute('''
        SELECT * FROM dictation_installs
        WHERE seat = ? AND cue_sequence IS NOT NULL AND answered = 0
            AND revealed_request_id IS NULL
    ''', (seat,)).fetchall()
    return [dict(row) for row in rows]


def refresh_deferral(connection, seat):
    """Recompute which queued ordinary items would reveal an open dictation."""
    windows = open_windows(connection, seat)
    deferral = {
        install['dictation_id']: install['policy'] == 'defer' for install in windows
    }
    if not any(deferral.values()):
        for item in list_queue(connection, seat):
            if item['deferred']:
                set_deferred(connection, item['request_id'], False)
        return
    answers = {install['answer_text'] for install in windows if deferral[install['dictation_id']]}
    for item in list_queue(connection, seat):
        use = _load_use(connection, item['request_id'])
        set_deferred(connection, item['request_id'], use is not None and use.text in answers)


def note_play(connection, use):
    """Called inside the play transaction after an ordinary item actually spoke."""
    for install in open_windows(connection, use.seat):
        if use.text == install['answer_text']:
            connection.execute('''
                UPDATE dictation_installs
                SET revealed_request_id = ?, revealed_sequence = ?
                WHERE dictation_id = ? AND revealed_request_id IS NULL
            ''', (use.request_id, _sequence_of(connection, use.request_id), install['dictation_id']))
    refresh_deferral(connection, use.seat)


def _sequence_of(connection, request_id):
    row = connection.execute(
        'SELECT sequence FROM voice_events WHERE request_id = ?', (request_id,)
    ).fetchone()
    if row is None:
        raise RuntimeError('played item lost its voice event')
    return row['sequence']


def install_dictation(connection, body, seats, policy):
    if policy not in POLICIES:
        raise DomainError(400, 'invalid_input', 'classroom policy must be defer or spoil')
    dictation_id = name(body.get('dictation_id'), 'dictation_id')
    edition_id = name(body.get('edition_id'), 'edition_id')
    seat = name(body.get('seat'), 'seat')
    cue_id = name(body.get('cue_id'), 'cue_id')
    answer_id = name(body.get('answer_id'), 'answer_id')
    cue_text = body.get('cue_text')
    answer_text = body.get('answer_text')
    if not isinstance(cue_text, str) or not cue_text.strip():
        raise DomainError(400, 'invalid_input', 'cue_text must be a nonempty string')
    if not isinstance(answer_text, str) or not answer_text.strip():
        raise DomainError(400, 'invalid_input', 'answer_text must be a nonempty string')
    if seat not in seats:
        raise DomainError(422, 'unknown_seat', f'device does not serve {seat}')
    existing = get_install(connection, dictation_id)
    if existing is not None:
        parameters = (
            existing['edition_id'], existing['seat'], existing['cue_id'],
            existing['answer_id'], existing['cue_text'], existing['answer_text'],
            existing['policy'],
        )
        if parameters != (edition_id, seat, cue_id, answer_id, cue_text, answer_text, policy):
            raise DomainError(409, 'dictation_conflict',
                             f'{dictation_id} already carries different parameters')
        return {'dictation_id': dictation_id, 'policy': existing['policy'], 'installed': True}
    connection.execute('''
        INSERT INTO dictation_installs (
            dictation_id, edition_id, seat, cue_id, answer_id, cue_text,
            answer_text, policy)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    ''', (dictation_id, edition_id, seat, cue_id, answer_id, cue_text, answer_text, policy))
    return {'dictation_id': dictation_id, 'policy': policy, 'installed': True}


def start_dictation(connection, body, seats):
    dictation_id = name(body.get('dictation_id'), 'dictation_id')
    install = get_install(connection, dictation_id)
    if install is None:
        raise DomainError(404, 'dictation_not_found', f'no dictation {dictation_id}')
    seat = body['seat'] if 'seat' in body else install['seat']
    if not isinstance(seat, str) or not seat.strip():
        raise DomainError(400, 'invalid_input', 'seat must be a nonempty string')
    seat = seat.strip()
    if seat not in seats:
        raise DomainError(422, 'unknown_seat', f'device does not serve {seat}')
    if seat != install['seat']:
        raise DomainError(409, 'seat_conflict', 'submitted seat differs from the installed seat')
    if install['cue_sequence'] is None:
        sequence = next_voice_sequence(connection, seat)
        connection.execute('''
            INSERT INTO dictation_cue_events (seat, sequence, dictation_id, text)
            VALUES (?, ?, ?, ?)
        ''', (seat, sequence, dictation_id, install['cue_text']))
        connection.execute(
            'UPDATE dictation_installs SET cue_sequence = ? WHERE dictation_id = ?',
            (sequence, dictation_id),
        )
        install = get_install(connection, dictation_id)
        refresh_deferral(connection, seat)
    return {'cue_receipt': cue_receipt_of(install)}


def submit_answer(connection, body, seats):
    dictation_id = name(body.get('dictation_id'), 'dictation_id')
    answer_request_id = name(body.get('answer_request_id'), 'answer_request_id')
    if 'answer' not in body:
        raise DomainError(400, 'invalid_input', 'answer is required')
    answer = body['answer']
    if answer is not None and (not isinstance(answer, str) or not answer):
        raise DomainError(400, 'invalid_input', 'answer must be a nonempty string or null')
    install = get_install(connection, dictation_id)
    if install is None:
        raise DomainError(404, 'dictation_not_found', f'no dictation {dictation_id}')
    seat = body['seat'] if 'seat' in body else install['seat']
    if not isinstance(seat, str) or not seat.strip():
        raise DomainError(400, 'invalid_input', 'seat must be a nonempty string')
    seat = seat.strip()
    if seat not in seats:
        raise DomainError(422, 'unknown_seat', f'device does not serve {seat}')
    if seat != install['seat']:
        raise DomainError(409, 'seat_conflict', 'submitted seat differs from the installed seat')
    if install['cue_sequence'] is None:
        raise DomainError(409, 'out_of_order', 'listen to the cue before handing in an answer')
    if install['revealed_request_id'] is not None:
        raise DomainError(409, 'dictation_spoiled', 'the dictation was already spoiled')
    if install['answered']:
        if install['answer_request_id'] != answer_request_id:
            raise DomainError(409, 'answer_conflict', 'a first answer was already accepted')
        return {'answer_receipt': answer_receipt_of(install)}
    connection.execute('''
        UPDATE dictation_installs
        SET answer_request_id = ?, answered = 1, answer_value = ?
        WHERE dictation_id = ?
    ''', (answer_request_id, answer, dictation_id))
    install = get_install(connection, dictation_id)
    refresh_deferral(connection, seat)
    return {'answer_receipt': answer_receipt_of(install)}


def read_dictation(connection, dictation_id):
    install = get_install(connection, dictation_id)
    if install is None:
        raise DomainError(404, 'dictation_not_found', f'no dictation {dictation_id}')
    return {
        'dictation_id': dictation_id,
        'seat': install['seat'],
        'policy': install['policy'],
        'cue_receipt': cue_receipt_of(install),
        'answer_receipt': answer_receipt_of(install),
        'reveal_receipt': reveal_receipt_of(connection, install),
    }
