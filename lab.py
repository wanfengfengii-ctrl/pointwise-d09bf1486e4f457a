import json
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import ProxyHandler, Request, build_opener

from dispatch.http_service import create_teacher_server
from lesson.drafts import SeatDirectory
from playout.http_device import create_device_server


def load_example():
    path = Path(__file__).resolve().parent / 'examples' / 'classroom.json'
    return json.loads(path.read_text(encoding='utf-8'))


class ClassroomLab:
    def __init__(self, seats, policy='defer'):
        self.seats = dict(seats)
        self.policy = policy
        self.base = ExitStack()
        self.device_stack = ExitStack()
        self.teacher_stack = ExitStack()

    @staticmethod
    def _run(server, stack):
        stack.callback(server.server_close)
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.02})
        worker.start()
        stack.callback(worker.join)
        stack.callback(server.shutdown)
        return f'http://127.0.0.1:{server.server_port}'

    def __enter__(self):
        self.directory = Path(self.base.enter_context(TemporaryDirectory(prefix='qinghuai-')))
        try:
            self.restart()
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, *exc):
        try:
            self.teacher_stack.close()
        finally:
            try:
                self.device_stack.close()
            finally:
                self.base.close()

    def _start_device(self):
        device = create_device_server(
            self.directory / 'voice.sqlite', self.seats, policy=self.policy
        )
        self.device_url = self._run(device, self.device_stack)

    def _start_teacher(self):
        teacher = create_teacher_server(
            self.directory / 'teacher.sqlite', SeatDirectory(self.seats),
            self.device_url, policy=self.policy,
        )
        self.teacher_url = self._run(teacher, self.teacher_stack)

    def restart(self):
        self.teacher_stack.close()
        self.device_stack.close()
        self.device_stack = ExitStack()
        self.teacher_stack = ExitStack()
        self._start_device()
        self._start_teacher()

    def restart_teacher(self):
        """Stop and recreate only the teacher service; the device keeps serving."""
        self.teacher_stack.close()
        self.teacher_stack = ExitStack()
        self._start_teacher()

    @staticmethod
    def _call(url, path, body=None, query=None, expect=200):
        if query is not None:
            path += '?' + urlencode(query)
        encoded = None if body is None else json.dumps(body, ensure_ascii=False).encode('utf-8')
        request = Request(url + path, data=encoded, headers={'Content-Type': 'application/json'})
        opener = build_opener(ProxyHandler({}))
        try:
            response = opener.open(request, timeout=5)
        except HTTPError as exc:
            response = exc
        with response:
            result = json.load(response)
            if response.code != expect:
                raise AssertionError(f'{path}: expected HTTP {expect}, got {response.code}: {result}')
        return result

    def teacher(self, path, body=None, *, query=None, expect=200):
        return self._call(self.teacher_url, path, body, query, expect)

    def device(self, path, body=None, *, query=None, expect=200):
        return self._call(self.device_url, path, body, query, expect)

    def register(self, phrase):
        return self.teacher('/register', phrase)

    def freeze(self, edition):
        return self.teacher('/freeze', edition)

    def send(self, request_id, phrase_id, *, seat='A', edition_id='R1', expect=200):
        return self.teacher('/send', {
            'request_id': request_id, 'edition_id': edition_id, 'seat': seat, 'phrase_id': phrase_id,
        }, expect=expect)

    def cancel(self, request_id):
        return self.teacher('/cancel', {'request_id': request_id})

    def lookup(self, request_id, *, expect=200):
        return self.teacher('/lookup', query={'request_id': request_id}, expect=expect)

    def seal(self, record_id='close-R1', edition_id='R1'):
        return self.teacher('/seal', {'record_id': record_id, 'edition_id': edition_id})

    def read(self, record_id='close-R1', *, expect=200):
        return self.teacher('/read', query={'record_id': record_id}, expect=expect)

    def control(self, seat, **flags):
        return self.device('/control', {'seat': seat, **flags})

    def step(self, seat, request_id=None):
        body = {'seat': seat}
        if request_id is not None:
            body['request_id'] = request_id
        return self.device('/step', body)

    def events(self, seat=None):
        return self.device('/events', query=None if seat is None else {'seat': seat})['events']

    def install_dictation(self, body, *, expect=200):
        return self.teacher('/dictations', body, expect=expect)

    def start_dictation(self, body, *, expect=200):
        return self.device('/dictations/start', body, expect=expect)

    def answer_dictation(self, body, *, expect=200):
        return self.device('/dictations/answer', body, expect=expect)

    def collect_dictation(self, dictation_id, *, expect=200):
        return self.teacher('/dictations/collect', {'dictation_id': dictation_id}, expect=expect)

    def read_dictation(self, dictation_id, *, expect=200):
        return self.teacher('/dictations', query={'dictation_id': dictation_id}, expect=expect)

    def device_dictation(self, dictation_id, *, expect=200):
        return self.device('/dictations', query={'dictation_id': dictation_id}, expect=expect)
