from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class PendingPlay:
    queue_id: int
    request_id: str
    seat: str


def initialize_queue(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS play_queue (
            queue_id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_id TEXT NOT NULL UNIQUE REFERENCES device_uses (request_id),
            seat TEXT NOT NULL
        )
    ''')
    connection.execute('CREATE INDEX IF NOT EXISTS queue_seat_order ON play_queue (seat, queue_id)')


def enqueue_play(connection, use):
    connection.execute('''
        INSERT INTO play_queue (request_id, seat) VALUES (?, ?)
        ON CONFLICT (request_id) DO NOTHING
    ''', (use.request_id, use.seat))


def claim_next_play(connection, seat):
    row = connection.execute('''
        SELECT queue_id, request_id, seat FROM play_queue
        WHERE seat = ? ORDER BY queue_id LIMIT 1
    ''', (seat,)).fetchone()
    return PendingPlay(**dict(row)) if row is not None else None


def close_pending_play(connection, request_id):
    connection.execute('DELETE FROM play_queue WHERE request_id = ?', (request_id,))
