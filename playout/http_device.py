import argparse
import json
from contextlib import closing
from http.server import ThreadingHTTPServer
from pathlib import Path

from core import DomainError, JsonHandler, connect, name, object_value, query_name, read_seats, transaction
from playout.dictations import (
    initialize_device_dictations, install_dictation, read_dictation, start_dictation, submit_answer,
)
from playout.execution import TextVoice, initialize_voice
from playout.ingress import (
    DeviceRequest, advance_queue, change_controls, ensure_seat, handle_device_request,
    initialize_ingress, load_use,
)
from playout.queue import initialize_queue
from playout.receipts import (
    acknowledge_reports, available_report_ids, get_terminal, initialize_receipts, release_report,
)


class DeviceRequestHandler(JsonHandler):
    def route(self, method, path, query, body):
        with closing(connect(self.server.db_path)) as connection:
            with transaction(connection, write=method == 'POST'):
                if method == 'GET':
                    return self._get(connection, path, query)
                return self._post(connection, path, body)

    def _get(self, connection, path, query):
        if path == '/events':
            seat = query_name(query, 'seat', optional=True)
            if seat is not None:
                ensure_seat(seat, self.server.seats)
            return {'events': TextVoice(connection).read_events(seat)}
        if path == '/reports':
            reports = [
                get_terminal(connection, load_use(connection, request_id))
                for request_id in available_report_ids(connection)
            ]
            return {'reports': reports}
        if path == '/dictations':
            return read_dictation(connection, query_name(query, 'dictation_id'))
        raise DomainError(404, 'route_not_found', path)

    def _post(self, connection, path, body):
        if path == '/device':
            return handle_device_request(connection, DeviceRequest.parse(body), self.server.seats)
        if path in ('/control', '/step'):
            seat = name(body.get('seat'), 'seat')
            ensure_seat(seat, self.server.seats)
            if path == '/control':
                return change_controls(connection, seat, body)
            request_id = name(body['request_id'], 'request_id') if 'request_id' in body else None
            return advance_queue(connection, seat, request_id)
        if path == '/release-report':
            request_id = name(body.get('request_id'), 'request_id')
            if not release_report(connection, request_id):
                raise DomainError(404, 'report_not_found', f'no waiting report for {request_id}')
            return {'request_id': request_id, 'released': True}
        if path == '/ack':
            values = body.get('request_ids')
            if not isinstance(values, list):
                raise DomainError(400, 'invalid_input', 'request_ids must be a list')
            request_ids = [name(value, 'request_id') for value in values]
            acknowledge_reports(connection, request_ids)
            return {'request_ids': request_ids}
        if path == '/dictations':
            return install_dictation(connection, body, self.server.seats, self.server.policy)
        if path == '/dictations/start':
            return start_dictation(connection, body, self.server.seats)
        if path == '/dictations/answer':
            return submit_answer(connection, body, self.server.seats)
        raise DomainError(404, 'route_not_found', path)


def create_device_server(db_path, seats, port=0, policy='defer'):
    if policy not in ('defer', 'spoil'):
        raise ValueError('policy must be defer or spoil')
    with closing(connect(db_path)) as connection, transaction(connection):
        initialize_ingress(connection)
        initialize_queue(connection)
        initialize_voice(connection)
        initialize_receipts(connection)
        initialize_device_dictations(connection)
    server = ThreadingHTTPServer(('127.0.0.1', port), DeviceRequestHandler)
    server.db_path = db_path
    server.seats = frozenset(seats)
    server.policy = policy
    return server


def main():
    parser = argparse.ArgumentParser(description='青槐语言教室发声端')
    parser.add_argument('--db', required=True)
    parser.add_argument('--config', required=True)
    parser.add_argument('--port', type=int, default=8121)
    options = parser.parse_args()
    configuration = object_value(
        json.loads(Path(options.config).read_text(encoding='utf-8')), 'configuration'
    )
    policy = configuration.get('dictation_policy', 'defer')
    if policy not in ('defer', 'spoil'):
        raise DomainError(400, 'invalid_input', 'dictation_policy must be defer or spoil')
    with create_device_server(options.db, read_seats(options.config), options.port, policy) as server:
        server.serve_forever()

if __name__ == '__main__':
    main()
