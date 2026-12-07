from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass, field
from html.parser import HTMLParser
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen
import unittest
from uuid import uuid4

from issue.exchange import ClassroomExchange
from lesson.http import ClassroomApplication


class Page(HTMLParser):
    def __init__(self, status, body):
        super().__init__(convert_charrefs=True)
        self.status = status
        self.body = body
        self.tags = []
        self.forms = {}
        self.current_form = None
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        self.tags.append(attributes)
        if tag == 'form':
            self.current_form = attributes['id']
            self.forms[self.current_form] = (attributes['action'], attributes['method'], {})
        elif tag == 'input' and self.current_form and attributes.get('type') != 'checkbox':
            self.forms[self.current_form][2][attributes['name']] = attributes.get('value', '')

    def handle_endtag(self, tag):
        if tag == 'form':
            self.current_form = None

    def value(self, name):
        return next((tag[name] for tag in self.tags if name in tag), None)

    def evidence(self):
        return [{key: tag['data-' + key] for key in ('desk', 'hint', 'options', 'display')}
                | {'card': tag['data-evidence']} for tag in self.tags if 'data-evidence' in tag]

    def form(self, name):
        path, method, fields = self.forms[name]
        if method.lower() != 'post':
            raise AssertionError(f'{name} does not submit a POST')
        return path, dict(fields)


@dataclass
class Gate:
    reached: Event = field(default_factory=Event)
    release: Event = field(default_factory=Event)


class Relay:
    def __init__(self):
        self.targets = {}
        self.blocked = set()
        self.plans = {}
        self.lock = Lock()

    def block(self, role, path):
        with self.lock:
            self.blocked.add((role, path))

    def unblock(self, role, path):
        with self.lock:
            self.blocked.discard((role, path))

    def once(self, role, path, mode):
        gate = Gate()
        with self.lock:
            key = role, path
            if key in self.plans:
                raise AssertionError(f'Another relay action is scheduled for {key}')
            self.plans[key] = mode, gate
        return gate

    def server(self, role):
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_GET(self):
                self._relay()

            def do_POST(self):
                self._relay()

            def _relay(self):
                key = role, urlsplit(self.path).path
                with relay.lock:
                    blocked = key in relay.blocked
                    mode, gate = relay.plans.pop(key, (None, None))
                    port = relay.targets[role]
                if blocked:
                    self.send_error(503)
                    return
                if mode == 'drop-request':
                    gate.reached.set()
                    self.close_connection = True
                    return
                size = int(self.headers.get('Content-Length', '0'))
                body = self.rfile.read(size) if size else None
                headers = {'Content-Type': self.headers['Content-Type']} if 'Content-Type' in self.headers else {}
                connection = HTTPConnection('127.0.0.1', port, timeout=8)
                try:
                    connection.request(self.command, self.path, body, headers)
                    response = connection.getresponse()
                    status, mime, payload = response.status, response.getheader('Content-Type'), response.read()
                finally:
                    connection.close()
                if gate is not None:
                    gate.reached.set()
                if mode == 'drop-response':
                    self.close_connection = True
                    return
                if mode == 'hold-response' and not gate.release.wait(6):
                    self.send_error(504)
                    return
                self.send_response(status)
                self.send_header('Content-Type', mime or 'text/plain')
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        return ThreadingHTTPServer(('127.0.0.1', 0), Handler)


class RunningServer:
    def __init__(self, server):
        self.server = server
        self.thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.025}, daemon=True)
        self.thread.start()

    @property
    def port(self):
        return self.server.server_address[1]

    def close(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        if self.thread.is_alive():
            raise RuntimeError('HTTP test server did not stop')


QUESTION = {
    'draft_key': 'evening', 'prompt': '请选择教员读出的字',
    'options': 'a|清\nb|晴\nc|请', 'correct': 'a',
    'hints': 'ab|先听平声|a,b\nac|留意字头|a,c\nabc|再听一遍|a,b,c',
}


class ClassroomTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = directory.name
        self.roles = {}
        self.addCleanup(self.close_roles)
        self.relay = Relay()
        addresses = {}
        for role in ('teacher', 'a', 'b'):
            proxy = RunningServer(self.relay.server(role))
            addresses[role] = f'http://127.0.0.1:{proxy.port}'
            self.addCleanup(proxy.close)
        self.exchange = ClassroomExchange(addresses, timeout=7)
        for role in addresses:
            self.restart(role)

    def close_roles(self):
        for _, server in self.roles.values():
            server.close()

    def restart(self, role):
        previous = self.roles.pop(role, None)
        if previous:
            previous[1].close()
        app = ClassroomApplication(role, self.directory, self.exchange)
        server = RunningServer(app.server(0))
        self.roles[role] = app, server
        with self.relay.lock:
            self.relay.targets[role] = server.port
        return app

    def request(self, role, path, fields=None):
        data = urlencode(fields, doseq=True).encode() if fields is not None else None
        req = Request(self.exchange.addresses[role] + path, data=data)
        try:
            with urlopen(req, timeout=12) as response:
                return Page(response.status, response.read().decode())
        except HTTPError as error:
            with error:
                return Page(error.code, error.read().decode())

    def submit(self, role, form, **changes):
        path, fields = form
        return self.request(role, path, fields | changes)

    def prepare(self, **changes):
        result = self.request('teacher', '/questions', QUESTION | changes)
        self.assertEqual(result.status, 200, result.body)
        version = result.value('data-version')
        self.assertTrue(version)
        return version

    def open(self, version=None):
        if version is None:
            version = self.prepare()
        homepage = self.request('teacher', f'/questions?version={version}')
        response = self.submit('teacher', homepage.form('open-round'))
        self.assertEqual(response.status, 200, response.body)
        round_id = response.value('data-round')
        self.assertTrue(round_id)
        return round_id

    def round_page(self, round_id):
        return self.request('teacher', f'/round?round={round_id}')

    def apply(self, round_id, desk, hints, request_id=None):
        form = self.round_page(round_id).form('issue')
        changes = {'desk': desk, 'hint': list(hints)}
        if request_id is not None:
            changes['request'] = request_id
        return self.submit('teacher', form, **changes)

    def card(self, round_id, desk, hints):
        response = self.apply(round_id, desk, hints)
        self.assertEqual(response.status, 200, response.body)
        card_id = response.value('data-card')
        self.assertTrue(card_id)
        return card_id

    def receive(self, desk, round_id, card_id):
        home = self.request(desk, f'/desk?round={round_id}')
        return self.submit(desk, home.form('receive'), card=card_id)

    def read_card(self, card_id):
        return self.request('teacher', f'/card?card={card_id}')

    def return_form(self, card_id):
        return self.read_card(card_id).form('return')

    def reveal(self, round_id):
        form = self.round_page(round_id).form('reveal')
        return self.submit('teacher', form)

    def seal(self, round_id):
        return self.request('teacher', '/reviews', {'round': round_id})

    def new_request(self):
        return uuid4().hex

    @contextmanager
    def hold(self, role, path):
        gate = self.relay.once(role, path, 'hold-response')
        try:
            yield gate
        finally:
            gate.release.set()

    def pool(self):
        executor = ThreadPoolExecutor(max_workers=2)
        self.addCleanup(executor.shutdown)
        return executor


def scenario(case_id, inputs, expected, actual, downstream_expected, downstream_actual, paths, oracle):
    print('POINTWISE_SCENARIO ' + json.dumps({
        'case_id': case_id, 'input': inputs, 'expected': expected, 'actual': actual,
        'downstream_expected': downstream_expected, 'downstream_actual': downstream_actual,
        'code_paths': paths, 'oracle': oracle,
    }, ensure_ascii=False), flush=True)
