import json
from dataclasses import dataclass

from core import DomainError, json_text, name
from playout.execution import play_next
from playout.queue import close_pending_play, enqueue_play
from playout.receipts import get_terminal, record_cancellation, report_is_held
from wire import Use, pending


CONTROL_FIELDS = ('hold_ingress', 'hold_play', 'hold_reply')


@dataclass(frozen=True, slots=True)
class DeviceRequest:
    action: str
    seat: str
    use: Use

    @classmethod
    def parse(cls, body):
        action = name(body.get('action'), 'action')
        if action not in ('send', 'cancel', 'inspect'):
            raise DomainError(400, 'invalid_action', action)
        return cls(action, name(body.get('seat'), 'seat'), Use.parse(body.get('use')))


def initialize_ingress(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS device_uses (
            request_id TEXT PRIMARY KEY,
            edition_id TEXT NOT NULL,
            seat TEXT NOT NULL,
            code INTEGER NOT NULL,
            payload TEXT NOT NULL,
            UNIQUE (edition_id, seat, code)
        )
    ''')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS incoming_deliveries (
            delivery_id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id TEXT NOT NULL UNIQUE REFERENCES device_uses (request_id),
            seat TEXT NOT NULL
        )
    ''')
    connection.execute('CREATE INDEX IF NOT EXISTS delivery_order ON incoming_deliveries (seat, delivery_id)')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS device_controls (
            seat TEXT PRIMARY KEY,
            hold_ingress INTEGER NOT NULL DEFAULT 0,
            hold_play INTEGER NOT NULL DEFAULT 0,
            hold_reply INTEGER NOT NULL DEFAULT 0
        )
    ''')


def load_use(connection, request_id):
    row = connection.execute('SELECT payload FROM device_uses WHERE request_id = ?', (request_id,)).fetchone()
    return Use.parse(json.loads(row['payload'])) if row is not None else None


def ensure_seat(seat, seats):
    if seat not in seats:
        raise DomainError(422, 'unknown_seat', f'device does not serve {seat}')


def check_initial_eligibility(connection, request, seats):
    use = request.use
    ensure_seat(request.seat, seats)
    if request.seat != use.seat:
        raise DomainError(422, 'wrong_seat', 'target seat differs from the use')
    existing = load_use(connection, use.request_id)
    if existing is not None:
        if existing != use:
            raise DomainError(409, 'use_conflict', 'original use carries different parameters')
        return True
    slot = connection.execute('''
        SELECT request_id FROM device_uses WHERE edition_id = ? AND seat = ? AND code = ?
    ''', (use.edition_id, use.seat, use.code)).fetchone()
    if slot is not None:
        raise DomainError(409, 'stale_use', 'this edition and seat code already belongs to another use')
    return False


def controls(connection, seat):
    row = connection.execute('SELECT * FROM device_controls WHERE seat = ?', (seat,)).fetchone()
    return {field: bool(row[field]) if row is not None else False for field in CONTROL_FIELDS}


def change_controls(connection, seat, body):
    current = controls(connection, seat)
    for field in CONTROL_FIELDS:
        if field in body:
            if type(body[field]) is not bool:
                raise DomainError(400, 'invalid_input', f'{field} must be boolean')
            current[field] = body[field]
    connection.execute('''
        INSERT INTO device_controls (seat, hold_ingress, hold_play, hold_reply) VALUES (?, ?, ?, ?)
        ON CONFLICT (seat) DO UPDATE SET hold_ingress = excluded.hold_ingress,
            hold_play = excluded.hold_play, hold_reply = excluded.hold_reply
    ''', (seat, *(int(current[field]) for field in CONTROL_FIELDS)))
    return {'seat': seat, **current}


def _deliver(connection, seat, selected_request):
    statement = 'SELECT delivery_id, request_id FROM incoming_deliveries WHERE seat = ?'
    parameters = [seat]
    if selected_request is not None:
        statement += ' AND request_id = ?'
        parameters.append(selected_request)
    rows = connection.execute(statement + ' ORDER BY delivery_id', parameters).fetchall()
    for row in rows:
        use = load_use(connection, row['request_id'])
        if use is None or use.seat != seat:
            raise RuntimeError('incoming delivery lost its original use')
        if get_terminal(connection, use) is None:
            enqueue_play(connection, use)
        connection.execute('DELETE FROM incoming_deliveries WHERE delivery_id = ?', (row['delivery_id'],))
    return [row['request_id'] for row in rows]


def advance_queue(connection, seat, selected_request=None):
    options = controls(connection, seat)
    delivered = []
    if selected_request is not None or not options['hold_ingress']:
        delivered = _deliver(connection, seat, selected_request)
        if delivered:
            from playout.dictations import refresh_deferral
            refresh_deferral(connection, seat)
    played = []
    if not options['hold_play']:
        while True:
            outcome = play_next(connection, seat, load_use, options['hold_reply'])
            if outcome is None:
                break
            if outcome['status'] == 'played':
                played.append(outcome['receipt'])
    return {'delivered': delivered, 'played': played}


def handle_device_request(connection, request, seats):
    use = request.use
    existing = check_initial_eligibility(connection, request, seats)
    if existing:
        terminal = get_terminal(connection, use)
        if terminal is not None:
            return terminal
    if request.action == 'inspect':
        return pending()
    if not existing:
        connection.execute('''
            INSERT INTO device_uses (request_id, edition_id, seat, code, payload) VALUES (?, ?, ?, ?, ?)
        ''', (use.request_id, use.edition_id, use.seat, use.code, json_text(use.to_dict())))
    if request.action == 'cancel':
        outcome = record_cancellation(connection, use)
        close_pending_play(connection, use.request_id)
        return outcome
    connection.execute('''
        INSERT INTO incoming_deliveries (request_id, seat) VALUES (?, ?)
        ON CONFLICT (request_id) DO NOTHING
    ''', (use.request_id, use.seat))
    from playout.dictations import refresh_deferral
    refresh_deferral(connection, use.seat)
    advance_queue(connection, use.seat)
    terminal = get_terminal(connection, use)
    if terminal is None or report_is_held(connection, use.request_id):
        return pending()
    return terminal
