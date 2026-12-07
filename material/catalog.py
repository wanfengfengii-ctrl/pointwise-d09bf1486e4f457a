from dataclasses import asdict, dataclass
from sqlite3 import IntegrityError

from core import DomainError


@dataclass(frozen=True, slots=True)
class Phrase:
    phrase_id: str
    language: str
    segment: int
    text: str

    def to_dict(self):
        return asdict(self)


def initialize_catalog(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS phrases (
            phrase_id TEXT PRIMARY KEY,
            language TEXT NOT NULL,
            segment INTEGER NOT NULL CHECK (segment > 0),
            text TEXT NOT NULL,
            UNIQUE (language, segment)
        )
    ''')


def insert_phrase(connection, phrase):
    try:
        connection.execute(
            'INSERT INTO phrases (phrase_id, language, segment, text) VALUES (?, ?, ?, ?)',
            (phrase.phrase_id, phrase.language, phrase.segment, phrase.text),
        )
    except IntegrityError as exc:
        raise DomainError(409, 'phrase_conflict', 'phrase number or language segment already exists') from exc
    return phrase


def get_phrase(connection, phrase_id):
    row = connection.execute(
        'SELECT phrase_id, language, segment, text FROM phrases WHERE phrase_id = ?', (phrase_id,)
    ).fetchone()
    return Phrase(**dict(row)) if row is not None else None


def list_language_phrases(connection, language):
    rows = connection.execute(
        'SELECT phrase_id, language, segment, text FROM phrases WHERE language = ? ORDER BY segment',
        (language,),
    )
    return tuple(Phrase(**dict(row)) for row in rows)
