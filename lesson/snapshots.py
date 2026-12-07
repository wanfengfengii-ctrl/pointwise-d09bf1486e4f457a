from dataclasses import dataclass

from core import DomainError
from lesson.sequence import FrozenPractice


@dataclass(frozen=True, slots=True)
class EditionSnapshot:
    edition_id: str
    practices: tuple[FrozenPractice, ...]

    def by_seat(self):
        seats = {}
        for practice in self.practices:
            seats.setdefault(practice.seat, []).append(practice)
        return seats

    def to_dict(self):
        return {
            'edition_id': self.edition_id,
            'seats': {
                seat: [practice.to_dict() for practice in practices]
                for seat, practices in self.by_seat().items()
            },
        }


def initialize_snapshots(connection):
    connection.execute('CREATE TABLE IF NOT EXISTS editions (edition_id TEXT PRIMARY KEY)')
    connection.execute('''
        CREATE TABLE IF NOT EXISTS frozen_practices (
            edition_id TEXT NOT NULL REFERENCES editions (edition_id),
            seat TEXT NOT NULL,
            language TEXT NOT NULL,
            phrase_id TEXT NOT NULL,
            segment INTEGER NOT NULL,
            position INTEGER NOT NULL,
            text TEXT NOT NULL,
            PRIMARY KEY (edition_id, seat, position),
            UNIQUE (edition_id, seat, phrase_id)
        )
    ''')


def save_snapshot(connection, snapshot):
    inserted = connection.execute(
        'INSERT INTO editions (edition_id) VALUES (?) ON CONFLICT DO NOTHING', (snapshot.edition_id,)
    )
    if inserted.rowcount == 0:
        raise DomainError(409, 'edition_exists', f'{snapshot.edition_id} is already frozen')
    connection.executemany('''
        INSERT INTO frozen_practices (edition_id, seat, language, phrase_id, segment, position, text)
        VALUES (?, ?, ?, ?, ?, ?, ?)
    ''', [
        (snapshot.edition_id, item.seat, item.language, item.phrase_id, item.segment, item.position, item.text)
        for item in snapshot.practices
    ])


def load_snapshot(connection, edition_id):
    rows = connection.execute('''
        SELECT seat, language, phrase_id, segment, position, text
        FROM frozen_practices WHERE edition_id = ? ORDER BY seat, position
    ''', (edition_id,)).fetchall()
    if not rows:
        return None
    return EditionSnapshot(edition_id, tuple(FrozenPractice(**dict(row)) for row in rows))
