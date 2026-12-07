import argparse
from contextlib import closing
from http.server import ThreadingHTTPServer

from core import DomainError, JsonHandler, connect, name, query_name, read_seats, transaction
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
        raise DomainError(404, 'route_not_found', path)


def create_device_server(db_path, seats, port=0):
    with closing(connect(db_path)) as connection, transaction(connection):
        initialize_ingress(connection)
        initialize_queue(connection)
        initialize_voice(connection)
        initialize_receipts(connection)
    server = ThreadingHTTPServer(('127.0.0.1', port), DeviceRequestHandler)
    server.db_path = db_path
    server.seats = frozenset(seats)
    return server


def main():
    parser = argparse.ArgumentParser(description='青槐语言教室发声端')
    parser.add_argument('--db', required=True)
    parser.add_argument('--config', required=True)
    parser.add_argument('--port', type=int, default=8121)
    options = parser.parse_args()
    with create_device_server(options.db, read_seats(options.config), options.port) as server:
        server.serve_forever()


if __name__ == '__main__':
    main()
