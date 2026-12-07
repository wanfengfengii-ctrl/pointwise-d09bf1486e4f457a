import json

from wire import Use


def initialize_allocations(connection):
    connection.execute('''
        CREATE INDEX IF NOT EXISTS exercise_seat_code ON exercises (seat, code, edition_id)
    ''')


def reserve_code(connection, edition_id, seat):
    row = connection.execute('''
        SELECT COALESCE(MAX(code) + 1, 0) AS next_code
        FROM exercises WHERE edition_id = ? AND seat = ?
    ''', (edition_id, seat)).fetchone()
    return row['next_code']


def list_seat_reservations(connection, seat, code=None):
    statement = 'SELECT payload FROM exercises WHERE seat = ?'
    parameters = [seat]
    if code is not None:
        statement += ' AND code = ?'
        parameters.append(code)
    rows = connection.execute(statement + ' ORDER BY edition_id, code', parameters)
    return tuple(Use.parse(json.loads(row['payload'])) for row in rows)
