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
    connection.execute('''
        CREATE TABLE IF NOT EXISTS dictation_cue_events (
            seat TEXT NOT NULL,
            sequence INTEGER NOT NULL CHECK (sequence > 0),
            dictation_id TEXT NOT NULL UNIQUE,
            text TEXT NOT NULL,
            PRIMARY KEY (seat, sequence)
        )
    ''')


def next_voice_sequence(connection, seat):
    row = connection.execute('''
        SELECT COALESCE(MAX(sequence) + 1, 1) AS sequence FROM (
            SELECT sequence FROM voice_events WHERE seat = ?
            UNION ALL
            SELECT sequence FROM dictation_cue_events WHERE seat = ?
        )
    ''', (seat, seat)).fetchone()
    return row['sequence']


class TextVoice:
    def __init__(self, connection):
        self.connection = connection

    def emit(self, use):
        sequence = next_voice_sequence(self.connection, use.seat)
        self.connection.execute('''
            INSERT INTO voice_events (seat, sequence, request_id, text) VALUES (?, ?, ?, ?)
        ''', (use.seat, sequence, use.request_id, use.text))
        return sequence

    def read_events(self, seat=None):
        parameters = []
        where = ''
        if seat is not None:
            where = ' WHERE seat = ?'
            parameters = [seat]
        rows = self.connection.execute('''
            SELECT seat, sequence, request_id, text, kind, dictation_id FROM (
                SELECT seat, sequence, request_id, text, 'play' AS kind,
                    NULL AS dictation_id FROM voice_events
                UNION ALL
                SELECT seat, sequence, NULL AS request_id, text, 'cue' AS kind,
                    dictation_id FROM dictation_cue_events
            )
        ''' + where + ' ORDER BY seat, sequence', parameters).fetchall()
        events = []
        for row in rows:
            if row['kind'] == 'cue':
                events.append({
                    'seat': row['seat'], 'sequence': row['sequence'],
                    'dictation_id': row['dictation_id'], 'text': row['text'],
                })
            else:
                events.append({
                    'seat': row['seat'], 'sequence': row['sequence'],
                    'request_id': row['request_id'], 'text': row['text'],
                })
        return events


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
        from playout.dictations import note_play
        note_play(connection, use)
    close_pending_play(connection, use.request_id)
    return terminal
