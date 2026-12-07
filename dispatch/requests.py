import json
from dataclasses import dataclass

from core import DomainError, json_text, name, transaction
from dispatch.allocation import list_seat_reservations, reserve_code
from dispatch.device_client import DeviceUnavailable
from dispatch.results import get_outcome, lookup_exercise, record_outcome, settle_reply
from lesson.edition import find_practice, get_edition
from wire import Use


@dataclass(frozen=True, slots=True)
class ExerciseRequest:
    use: Use

    @property
    def selection(self):
        return self.use.edition_id, self.use.seat, self.use.phrase_id


def initialize_requests(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS exercises (
            request_id TEXT PRIMARY KEY,
            edition_id TEXT NOT NULL REFERENCES editions (edition_id),
            seat TEXT NOT NULL,
            code INTEGER NOT NULL CHECK (code >= 0),
            payload TEXT NOT NULL,
            UNIQUE (edition_id, seat, code)
        )
    ''')


def get_request(connection, request_id):
    row = connection.execute('SELECT payload FROM exercises WHERE request_id = ?', (request_id,)).fetchone()
    if row is None:
        return None
    return ExerciseRequest(Use.parse(json.loads(row['payload'])))


def list_edition_requests(connection, edition_id):
    rows = connection.execute(
        'SELECT payload FROM exercises WHERE edition_id = ? ORDER BY seat, code', (edition_id,)
    )
    return tuple(ExerciseRequest(Use.parse(json.loads(row['payload']))) for row in rows)


def _open_request(connection, request_id, edition_id, seat, phrase_id):
    request = get_request(connection, request_id)
    if request is not None:
        if request.selection != (edition_id, seat, phrase_id):
            raise DomainError(409, 'request_conflict', f'{request_id} already has different parameters')
        return request.use
    practice = find_practice(get_edition(connection, edition_id), seat, phrase_id)
    use = Use(
        request_id, edition_id, seat, reserve_code(connection, edition_id, seat),
        phrase_id, practice.language, practice.segment, practice.position, practice.text,
    )
    connection.execute('''
        INSERT INTO exercises (request_id, edition_id, seat, code, payload) VALUES (?, ?, ?, ?, ?)
    ''', (request_id, edition_id, seat, use.code, json_text(use.to_dict())))
    return use


def send_exercise(connection, client, body):
    request_id = name(body.get('request_id'), 'request_id')
    edition_id = name(body.get('edition_id'), 'edition_id')
    seat = name(body.get('seat'), 'seat')
    phrase_id = name(body.get('phrase_id'), 'phrase_id')
    with transaction(connection):
        use = _open_request(connection, request_id, edition_id, seat, phrase_id)
        known = get_outcome(connection, request_id)
        if known is not None:
            return known.to_dict()
        other_uses = [
            other for other in list_seat_reservations(connection, seat, use.code)
            if other.request_id != request_id and get_outcome(connection, other.request_id) is None
        ]
    for other in other_uses:
        try:
            report = client.inspect(other)
        except DeviceUnavailable:
            break
        settle_reply(connection, other, report)
    try:
        reply = client.send(use)
    except DeviceUnavailable:
        return lookup_exercise(connection, request_id)
    return settle_reply(connection, use, reply)


def collect_reports(connection, client):
    try:
        reports = client.reports()
    except DeviceUnavailable:
        return {'status': 'pending', 'accepted': []}
    accepted = []
    with transaction(connection):
        for report in reports:
            identity = report.get('use') if isinstance(report, dict) else None
            original_id = identity.get('request_id') if isinstance(identity, dict) else None
            if not isinstance(original_id, str):
                continue
            request = get_request(connection, original_id)
            if request is not None and record_outcome(connection, request.use, report) is not None:
                accepted.append(original_id)
    if accepted:
        try:
            client.acknowledge(accepted)
        except DeviceUnavailable:
            return {'status': 'pending', 'accepted': accepted}
    return {'status': 'collected', 'accepted': accepted}
