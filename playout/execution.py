from playout.queue import claim_next_play, close_pending_play
from playout.receipts import get_terminal, record_play


def initialize_voice(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS voice_events (
            seat TEXT NOT NULL,
            sequence INTEGER NOT NULL CHECK (sequence > 0),
            request_id TEXT NOT NULL UNIQUE REFERENCES device_uses (request_id),
            text TEXT NOT NULL,
            PRIMARY KEY (seat, sequence)
        )
    ''')


class TextVoice:
    def __init__(self, connection):
        self.connection = connection

    def emit(self, use):
        row = self.connection.execute('''
            SELECT COALESCE(MAX(sequence) + 1, 1) AS sequence FROM voice_events WHERE seat = ?
        ''', (use.seat,)).fetchone()
        sequence = row['sequence']
        self.connection.execute('''
            INSERT INTO voice_events (seat, sequence, request_id, text) VALUES (?, ?, ?, ?)
        ''', (use.seat, sequence, use.request_id, use.text))
        return sequence

    def read_events(self, seat=None):
        if seat is None:
            rows = self.connection.execute('SELECT * FROM voice_events ORDER BY seat, sequence')
        else:
            rows = self.connection.execute('SELECT * FROM voice_events WHERE seat = ? ORDER BY sequence', (seat,))
        return [dict(row) for row in rows]


def play_next(connection, seat, load_use, hold_reply):
    action = claim_next_play(connection, seat)
    if action is None:
        return None
    use = load_use(connection, action.request_id)
    if use is None or use.seat != action.seat:
        raise RuntimeError('device queue lost its original use')
    terminal = get_terminal(connection, use)
    if terminal is None:
        sequence = TextVoice(connection).emit(use)
        record_play(connection, use, sequence, hold_reply)
        terminal = get_terminal(connection, use)
    close_pending_play(connection, use.request_id)
    return terminal
