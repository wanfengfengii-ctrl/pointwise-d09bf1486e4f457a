import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer

from core import DomainError, JsonHandler, connect, name, query_name, read_seats, transaction
from dispatch.allocation import initialize_allocations
from dispatch.cancellation import cancel_exercise
from dispatch.device_client import DeviceClient
from dispatch.requests import collect_reports, initialize_requests, send_exercise
from dispatch.results import initialize_outcomes, lookup_exercise
from lesson.drafts import SeatDirectory
from lesson.edition import freeze_edition, get_edition
from lesson.snapshots import initialize_snapshots
from material.catalog import initialize_catalog
from material.intake import register_phrase
from material.proof import build_proof
from review.readback import read_record
from review.seal import initialize_reviews, seal_record


class TeacherRequestHandler(JsonHandler):
    def route(self, method, path, query, body):
        with closing(connect(self.server.db_path)) as connection:
            if method == 'POST':
                return self._post(connection, path, body)
            return self._get(connection, path, query)

    def _post(self, connection, path, body):
        if path == '/register':
            return register_phrase(connection, body)
        if path == '/freeze':
            return freeze_edition(connection, self.server.directory, body).to_dict()
        if path == '/send':
            return send_exercise(connection, self.server.device, body)
        if path == '/cancel':
            request_id = name(body.get('request_id'), 'request_id')
            return cancel_exercise(connection, self.server.device, request_id)
        if path == '/collect':
            return collect_reports(connection, self.server.device)
        if path == '/seal':
            record_id = name(body.get('record_id'), 'record_id')
            edition_id = name(body.get('edition_id'), 'edition_id')
            return seal_record(connection, record_id, edition_id)
        raise DomainError(404, 'route_not_found', path)

    def _get(self, connection, path, query):
        if path == '/proof':
            return build_proof(connection, query_name(query, 'language')).to_dict()
        if path == '/edition':
            return get_edition(connection, query_name(query, 'edition_id')).to_dict()
        if path == '/lookup':
            return lookup_exercise(connection, query_name(query, 'request_id'))
        if path == '/read':
            record_id = query_name(query, 'record_id')
            record = read_record(connection, record_id)
            if record is None:
                raise DomainError(404, 'record_not_found', f'no sealed record {record_id}')
            return record
        raise DomainError(404, 'route_not_found', path)


def create_teacher_server(db_path, directory, device_url, port=0):
    device = DeviceClient(device_url)
    with closing(connect(db_path)) as connection, transaction(connection):
        initialize_catalog(connection)
        initialize_snapshots(connection)
        initialize_requests(connection)
        initialize_allocations(connection)
        initialize_outcomes(connection)
        initialize_reviews(connection)
    server = ThreadingHTTPServer(('127.0.0.1', port), TeacherRequestHandler)
    server.db_path = db_path
    server.directory = directory
    server.device = device
    return server


def main():
    parser = argparse.ArgumentParser(description='青槐语言教室老师端')
    parser.add_argument('--db', required=True)
    parser.add_argument('--config', required=True)
    parser.add_argument('--device', required=True)
    parser.add_argument('--port', type=int, default=8120)
    options = parser.parse_args()
    directory = SeatDirectory(read_seats(options.config))
    with create_teacher_server(options.db, directory, options.device, options.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
