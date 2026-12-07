import json
import sqlite3
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


class DomainError(Exception):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = status
        self.code = code


def json_text(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def object_value(value, field):
    if not isinstance(value, dict):
        raise DomainError(400, 'invalid_input', f'{field} must be an object')
    return value


def name(value, field):
    if not isinstance(value, str) or not value.strip():
        raise DomainError(400, 'invalid_input', f'{field} must be a nonempty string')
    return value.strip()


def phrase_text(value):
    name(value, 'text')
    return value


def integer(value, field, minimum=1):
    if type(value) is not int or not minimum <= value <= 2**63 - 1:
        raise DomainError(400, 'invalid_input', f'{field} must be an integer from {minimum} to the SQLite limit')
    return value


def query_name(query, field, optional=False):
    values = query.get(field, [])
    if optional and not values:
        return None
    if len(values) != 1:
        raise DomainError(400, 'invalid_input', f'expected one {field}')
    return name(values[0], field)


def read_seats(path):
    configuration = object_value(json.loads(Path(path).read_text(encoding='utf-8')), 'configuration')
    seats = object_value(configuration.get('seats'), 'seats')
    if not seats:
        raise DomainError(400, 'invalid_input', 'at least one seat is required')
    result = {}
    for seat, language in seats.items():
        key = name(seat, 'seat')
        if key in result:
            raise DomainError(400, 'invalid_input', f'duplicate seat {key}')
        result[key] = name(language, 'language')
    return result


def connect(path):
    connection = sqlite3.connect(path, timeout=5, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute('PRAGMA foreign_keys = ON')
    return connection


@contextmanager
def transaction(connection, *, write=True):
    connection.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
    try:
        yield
        connection.commit()
    except BaseException:
        connection.rollback()
        raise


class JsonHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self._serve('GET')

    def do_POST(self):
        self._serve('POST')

    def log_message(self, format, *args):
        return

    def _body(self):
        try:
            length = int(self.headers.get('Content-Length', '0'))
        except ValueError as exc:
            raise DomainError(400, 'invalid_input', 'invalid Content-Length') from exc
        if not 0 < length <= 1_048_576:
            raise DomainError(400, 'invalid_input', 'expected a JSON body of at most 1 MiB')
        try:
            value = json.loads(self.rfile.read(length).decode('utf-8'))
        except (UnicodeError, ValueError) as exc:
            raise DomainError(400, 'invalid_input', 'invalid UTF-8 JSON') from exc
        return object_value(value, 'body')

    def _serve(self, method):
        location = urlsplit(self.path)
        query = parse_qs(location.query, keep_blank_values=True)
        try:
            body = self._body() if method == 'POST' else {}
            response = self.route(method, location.path, query, body)
            code = 200
        except DomainError as exc:
            code = exc.status
            response = {'error': exc.code, 'message': str(exc)}
        payload = json_text(response).encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)
