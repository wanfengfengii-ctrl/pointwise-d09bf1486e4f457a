from core import DomainError, json_text, transaction
from dispatch.requests import list_edition_requests
from dispatch.results import list_edition_outcomes
from lesson.edition import get_edition
from review.attribution import UnverifiedPlayback, attribute_plays
from review.coverage import calculate_coverage
from review.readback import read_record


def initialize_reviews(connection):
    connection.execute('''
        CREATE TABLE IF NOT EXISTS sealed_records (
            record_id TEXT PRIMARY KEY,
            edition_id TEXT NOT NULL REFERENCES editions (edition_id),
            document TEXT NOT NULL
        )
    ''')


def store_sealed_record(connection, document):
    connection.execute('''
        INSERT INTO sealed_records (record_id, edition_id, document) VALUES (?, ?, ?)
    ''', (document['record_id'], document['edition_id'], json_text(document)))


def seal_record(connection, record_id, edition_id):
    base = {'record_id': record_id, 'edition_id': edition_id}
    with transaction(connection):
        current = read_record(connection, record_id)
        if current is not None:
            if current['edition_id'] != edition_id:
                raise DomainError(409, 'record_conflict', 'record number already belongs to another edition')
            return current
        snapshot = get_edition(connection, edition_id)
        requests = list_edition_requests(connection, edition_id)
        outcomes = list_edition_outcomes(connection, edition_id)
        unsettled = [request.use.request_id for request in requests if request.use.request_id not in outcomes]
        if unsettled:
            return {**base, 'status': 'pending', 'unsettled': unsettled}
        try:
            plays = attribute_plays(snapshot, requests, outcomes)
        except UnverifiedPlayback as exc:
            return {**base, 'status': 'pending', 'unsettled': [exc.request_id]}
        coverage = calculate_coverage(snapshot, plays)
        document = {
            **base,
            'status': 'sealed',
            'seats': {seat: summary.to_dict() for seat, summary in coverage.items()},
        }
        store_sealed_record(connection, document)
        return document
