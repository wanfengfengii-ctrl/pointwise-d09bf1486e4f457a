from dataclasses import dataclass

from wire import Use, receipt_fields


@dataclass(frozen=True, slots=True)
class PlaybackReceipt:
    use: Use
    sequence: int

    def to_dict(self):
        return receipt_fields(self.use, self.sequence)


def initialize_receipts(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS device_terminals (
            request_id TEXT PRIMARY KEY REFERENCES device_uses (request_id),
            status TEXT NOT NULL,
            sequence INTEGER,
            CHECK ((status = 'played' AND sequence IS NOT NULL AND sequence > 0)
                OR (status = 'cancelled' AND sequence IS NULL))
        )
    ''')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS playback_reports (
            ordinal INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id TEXT NOT NULL UNIQUE REFERENCES device_terminals (request_id),
            held INTEGER NOT NULL CHECK (held IN (0, 1))
        )
    ''')


def get_terminal(connection, use):
    row = connection.execute('''
        SELECT status, sequence FROM device_terminals WHERE request_id = ?
    ''', (use.request_id,)).fetchone()
    if row is None:
        return None
    receipt = PlaybackReceipt(use, row['sequence']).to_dict() if row['status'] == 'played' else None
    return {'status': row['status'], 'use': use.to_dict(), 'receipt': receipt}


def record_play(connection, use, sequence, hold_reply):
    connection.execute('''
        INSERT INTO device_terminals (request_id, status, sequence) VALUES (?, 'played', ?)
    ''', (use.request_id, sequence))
    connection.execute(
        'INSERT INTO playback_reports (request_id, held) VALUES (?, ?)', (use.request_id, int(hold_reply))
    )
    return PlaybackReceipt(use, sequence)


def record_cancellation(connection, use):
    connection.execute('''
        INSERT INTO device_terminals (request_id, status, sequence) VALUES (?, 'cancelled', NULL)
    ''', (use.request_id,))
    connection.execute('INSERT INTO playback_reports (request_id, held) VALUES (?, 0)', (use.request_id,))
    return get_terminal(connection, use)


def report_is_held(connection, request_id):
    row = connection.execute('SELECT held FROM playback_reports WHERE request_id = ?', (request_id,)).fetchone()
    return row is not None and bool(row['held'])


def release_report(connection, request_id):
    row = connection.execute('UPDATE playback_reports SET held = 0 WHERE request_id = ?', (request_id,))
    return row.rowcount == 1


def available_report_ids(connection):
    return tuple(row['request_id'] for row in connection.execute('''
        SELECT request_id FROM playback_reports WHERE held = 0 ORDER BY ordinal
    '''))


def acknowledge_reports(connection, request_ids):
    connection.executemany('DELETE FROM playback_reports WHERE request_id = ? AND held = 0', (
        (request_id,) for request_id in request_ids
    ))
