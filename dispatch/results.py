import json
from dataclasses import dataclass

from core import DomainError, json_text, transaction
from wire import Use, pending, receipt_fields


@dataclass(frozen=True, slots=True)
class ExerciseOutcome:
    status: str
    use: Use
    receipt: dict | None

    def to_dict(self):
        return {'status': self.status, 'use': self.use.to_dict(), 'receipt': self.receipt}


def initialize_outcomes(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS exercise_outcomes (
            request_id TEXT PRIMARY KEY REFERENCES exercises (request_id),
            outcome TEXT NOT NULL
        )
    ''')


def verified_outcome(use, report):
    if not isinstance(report, dict) or json_text(report.get('use')) != json_text(use.to_dict()):
        return None
    status = report.get('status')
    receipt = report.get('receipt')
    if status == 'cancelled' and 'receipt' in report and receipt is None:
        return ExerciseOutcome(status, use, None)
    if status != 'played' or not isinstance(receipt, dict):
        return None
    sequence = receipt.get('sequence')
    if type(sequence) is not int or sequence < 1:
        return None
    if json_text(receipt) != json_text(receipt_fields(use, sequence)):
        return None
    return ExerciseOutcome(status, use, receipt)


def get_outcome(connection, request_id):
    row = connection.execute('SELECT outcome FROM exercise_outcomes WHERE request_id = ?', (request_id,)).fetchone()
    if row is None:
        return None
    value = json.loads(row['outcome'])
    return ExerciseOutcome(value['status'], Use.parse(value['use']), value['receipt'])


def record_outcome(connection, use, report):
    candidate = verified_outcome(use, report)
    if candidate is None:
        return None
    previous = get_outcome(connection, use.request_id)
    if previous is not None:
        return previous if previous == candidate else None
    connection.execute(
        'INSERT INTO exercise_outcomes (request_id, outcome) VALUES (?, ?)',
        (use.request_id, json_text(candidate.to_dict())),
    )
    return candidate


def lookup_exercise(connection, request_id):
    row = connection.execute('''
        SELECT e.payload, o.outcome FROM exercises AS e
        LEFT JOIN exercise_outcomes AS o USING (request_id)
        WHERE e.request_id = ?
    ''', (request_id,)).fetchone()
    if row is None:
        raise DomainError(404, 'exercise_not_found', f'no exercise {request_id}')
    if row['outcome'] is None:
        return {**pending(), 'use': json.loads(row['payload'])}
    return json.loads(row['outcome'])


def settle_reply(connection, use, report):
    with transaction(connection):
        record_outcome(connection, use, report)
        return lookup_exercise(connection, use.request_id)


def list_edition_outcomes(connection, edition_id):
    rows = connection.execute('''
        SELECT e.request_id, o.outcome FROM exercises AS e
        JOIN exercise_outcomes AS o USING (request_id) WHERE e.edition_id = ?
    ''', (edition_id,))
    return {row['request_id']: json.loads(row['outcome']) for row in rows}
