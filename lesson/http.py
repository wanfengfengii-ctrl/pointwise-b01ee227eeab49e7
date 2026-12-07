import argparse
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from author.forms import question_form_values, render_question_form, submit_question_form
from author.versions import QuestionVersions
from desk.ledger import DeskLedger
from desk.page import render_desk_page, render_display_result, submit_receive_form, submit_show_form
from desk.returns import settle_card_return
from desk.show import read_display
from issue.exchange import ClassroomExchange, DeskOutcome, decode_exchange_message, encode_exchange_message
from issue.forms import render_card_status, submit_issue_form, submit_return_form
from issue.register import GrantRegister
from lesson.bootstrap import initialize_desk, initialize_teacher, install_sample_question
from lesson.core import Problem, database, field, identifier
from lesson.student_page import render_student_page
from lesson.teacher_page import render_open_form, render_teacher_round, submit_open_round, submit_reveal
from pair.desk_ledger import PairDeskLedger
from pair.desk_page import (render_pair_desk_page, render_pair_display_lookup, submit_pair_receive_form,
                            submit_pair_resolve_form, submit_pair_show_form)
from pair.exchange import PairExchange
from pair.messages import PairCheckRequest, PairDisplay, PairFinalize, decode as decode_pair, encode as encode_pair
from pair.teacher_page import render_pair_open_form, render_pair_round_page, submit_pair_collect_form, submit_pair_round_form
from pair.teacher_store import PairRoundStore
from pair.protocol import apply_finalize, read_check
from review.archive import ReviewArchives
from review.page import render_review_lookup, render_review_page, submit_review_form


_HTML = 'text/html; charset=utf-8'
_JSON = 'application/json; charset=utf-8'
_CSS = '''
body{font:1rem/1.55 system-ui,sans-serif;background:#f4f1ea;color:#202c28;margin:0}
main{max-width:56rem;margin:auto;padding:2rem 1rem 4rem}
nav,section,form{margin-block:1rem} nav a{margin-inline-end:.8rem}
form{background:#fffdf8;border:1px solid #c6d1c6;border-radius:.5rem;padding:1rem}
label{display:block;margin:.6rem 0} input,textarea,select,button{font:inherit}
input:not([type=checkbox]),textarea,select{box-sizing:border-box;max-width:100%}
textarea{display:block;width:100%;min-height:4rem}
button{background:#205747;color:white;border:0;border-radius:.25rem;padding:.4rem .8rem}
a{color:#174e46} code,td{overflow-wrap:anywhere}
[role=alert]{color:#8b271c} table{width:100%;border-collapse:collapse}
th,td{text-align:left;vertical-align:top;border-bottom:1px solid #c6d1c6;padding:.4rem}
'''


def _page(fragment, home):
    navigation = f'<nav><a href="{home}">返回首页</a></nav>'
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>青禾听辨晚课</title><style>{_CSS}</style></head>'
            f'<body><main>{navigation}{fragment}</main></body></html>')


def _fields(payload):
    try:
        return parse_qs(payload, keep_blank_values=True, encoding='utf-8', errors='strict', max_num_fields=1024)
    except (ValueError, UnicodeError) as error:
        raise Problem('invalid-form', '无法读取表单内容。') from error


def _exchange_fields(body):
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError('Expected object')
    keys = ('round', 'desk', 'card', 'request')
    return tuple(identifier(data[key]) for key in keys)


class ClassroomApplication:
    def __init__(self, role, data_dir, exchange):
        if role not in ('teacher', 'a', 'b'):
            raise ValueError('Unknown classroom role')
        self.role = role
        self.exchange = exchange
        self.pair_exchange = PairExchange(exchange.addresses)
        target = Path(data_dir)
        target.mkdir(parents=True, exist_ok=True)
        name = 'teacher' if role == 'teacher' else f'desk-{role}'
        self.db_path = target / (name + '.sqlite3')
        with database(self.db_path) as conn:
            if role == 'teacher':
                initialize_teacher(conn)
            else:
                initialize_desk(conn, role)

    def install_sample(self):
        if self.role != 'teacher':
            raise ValueError('Samples belong to the teacher console')
        with database(self.db_path) as conn:
            return install_sample_question(conn)

    def _teacher(self, conn, method, path, fields):
        urls = self.exchange.addresses
        if method == 'GET' and path in ('/', '/questions'):
            version_id = fields.get('version', [''])[0]
            values = None
            pair_form = ''
            if version_id:
                version = QuestionVersions(conn).get(version_id)
                values = question_form_values(version)
                pair_form = render_pair_open_form(version)
            return 200, render_question_form(values) + render_open_form(version_id) + pair_form + render_review_lookup()
        if method == 'POST' and path == '/questions':
            status, body = submit_question_form(conn, fields)
            version_id = ''
            if status == 200:
                return status, body + '<p>在备课首页填写题版号开轮，或在题版预填页直接开轮。</p>'
            return status, body + render_open_form(version_id)
        if method == 'POST' and path == '/rounds':
            return 200, submit_open_round(conn, fields, urls)
        if method == 'GET' and path == '/round':
            return 200, render_teacher_round(conn, field(fields, 'round'), urls)
        if method == 'GET' and path == '/student':
            return 200, render_student_page(conn, field(fields, 'round'))
        if method == 'POST' and path == '/issue':
            return submit_issue_form(conn, fields)
        if method == 'GET' and path == '/card':
            grant = GrantRegister(conn).get_grant(field(fields, 'card'))
            return 200, render_card_status(grant)
        if method == 'POST' and path == '/return':
            return submit_return_form(conn, self.exchange, fields)
        if method == 'POST' and path == '/reveal':
            return 200, submit_reveal(conn, fields, urls)
        if method == 'POST' and path == '/reviews':
            return 200, submit_review_form(conn, fields)
        if method == 'GET' and path == '/review':
            return 200, render_review_page(ReviewArchives(conn).get(field(fields, 'number')))
        if method == 'POST' and path == '/pair/rounds':
            return 200, submit_pair_round_form(conn, fields, urls)
        if method == 'POST' and path == '/pair/collect':
            return submit_pair_collect_form(conn, self.pair_exchange, fields)
        if method == 'GET' and path == '/pair/round':
            round_id = field(fields, 'round')
            return 200, render_pair_round_page(conn, round_id, urls)
        raise Problem('unknown-page', '找不到该页面。', 404)

    def _desk(self, conn, method, path, fields):
        ledger = DeskLedger(conn, self.role)
        pair_ledger = PairDeskLedger(conn, self.role)
        if method == 'GET' and path in ('/', '/desk'):
            round_id = fields.get('round', [None])[0]
            pair_section = render_pair_desk_page(pair_ledger, round_id)
            return 200, render_desk_page(ledger, round_id) + pair_section
        if method == 'POST' and path == '/receive':
            return 200, submit_receive_form(ledger, self.exchange, fields)
        if method == 'POST' and path == '/show':
            return submit_show_form(ledger, self.exchange, fields)
        if method == 'GET' and path == '/display':
            number = field(fields, 'number')
            try:
                return 200, render_display_result(ledger, read_display(ledger, number))
            except Problem as error:
                if error.code != 'unknown-display':
                    raise
                return 200, render_pair_display_lookup(pair_ledger, number)
        if method == 'POST' and path == '/pair/receive':
            return 200, submit_pair_receive_form(pair_ledger, self.pair_exchange, fields)
        if method == 'POST' and path == '/pair/show':
            return submit_pair_show_form(pair_ledger, self.pair_exchange, fields)
        if method == 'POST' and path == '/pair/resolve':
            return submit_pair_resolve_form(pair_ledger, self.pair_exchange, fields)
        raise Problem('unknown-page', '找不到该页面。', 404)

    def _pair_wire(self, conn, method, path, query, body):
        if self.role == 'teacher' and method == 'GET' and path == '/pair/wire/menu':
            fields = _fields(query)
            menu = PairRoundStore(conn).get_menu(field(fields, 'round'), field(fields, 'desk'))
            return encode_pair(menu)
        if self.role == 'teacher' and method == 'GET' and path == '/pair/wire/display':
            fields = _fields(query)
            round_id, desk = field(fields, 'round'), field(fields, 'desk')
            display = PairRoundStore(conn).list_displays(round_id).get(desk)
            return 'null' if display is None else encode_pair(display)
        if self.role == 'teacher' and method == 'POST' and path == '/pair/wire/display':
            display = decode_pair(body, PairDisplay)
            PairRoundStore(conn).record_display(display)
            return encode_pair(display)
        if self.role in ('a', 'b') and method == 'GET' and path == '/pair/wire/menu':
            fields = _fields(query)
            menu = PairDeskLedger(conn, self.role).get_menu(field(fields, 'round'))
            if menu is None:
                raise Problem('unknown-pair-round', '本桌尚未领存该双桌轮次。', 404)
            return encode_pair(menu)
        if self.role in ('a', 'b') and method == 'POST' and path in ('/pair/wire/check', '/pair/wire/finalize'):
            ledger = PairDeskLedger(conn, self.role)
            from pair.messages import PairCheckStatus
            if path == '/pair/wire/finalize':
                finalize = decode_pair(body, PairFinalize)
                if finalize.desk != self.role:
                    raise Problem('wrong-desk', '裁决不属于本桌。', 409)
                record = apply_finalize(ledger, finalize.round_id, self.role, finalize.request_id,
                                        finalize.winner_id, finalize.compatible)
                status = PairCheckStatus(record['round_id'], self.role, record['request_id'],
                                         record['state'], record['hint_id'] or None,
                                         tuple(record['option_ids']), record['display_id'],
                                         record['reason'])
            else:
                request = decode_pair(body, PairCheckRequest)
                if request.desk != self.role:
                    raise Problem('wrong-desk', '查询不属于本桌的状态。', 409)
                status = read_check(ledger, request.round_id, request.desk, request.request_id)
            return encode_pair(status)
        raise Problem('unknown-exchange', '找不到该交换入口。', 404)

    def _wire(self, conn, method, path, query, body, content_type):
        if path.startswith('/pair/wire/'):
            if method == 'POST' and content_type != 'application/json':
                raise Problem('content-type', '交换请求须使用 JSON。', 415)
            try:
                return self._pair_wire(conn, method, path, query, body)
            except (ValueError, TypeError, KeyError) as error:
                raise Problem('invalid-message', '交换资料格式无效。') from error
        if self.role == 'teacher' and method == 'GET' and path == '/wire/offer':
            fields = _fields(query)
            offer = GrantRegister(conn).get_offer(field(fields, 'round'), field(fields, 'desk'), field(fields, 'card'))
            return encode_exchange_message(offer)
        if method == 'POST' and content_type != 'application/json':
            raise Problem('content-type', '交换请求须使用 JSON。', 415)
        try:
            if self.role == 'teacher' and method == 'POST' and path == '/wire/display':
                outcome = decode_exchange_message(body, DeskOutcome)
                GrantRegister(conn).record_display(outcome)
                return encode_exchange_message(outcome)
            if self.role in ('a', 'b') and method == 'POST' and path == '/wire/return':
                round_id, desk, card_id, request_id = _exchange_fields(body)
                outcome = settle_card_return(DeskLedger(conn, self.role), round_id, desk, card_id)
                return json.dumps({'request': request_id, 'outcome': json.loads(encode_exchange_message(outcome))},
                                  ensure_ascii=False)
        except (ValueError, TypeError, KeyError) as error:
            raise Problem('invalid-message', '交换资料格式无效。') from error
        raise Problem('unknown-exchange', '找不到该交换入口。', 404)

    def dispatch(self, method, target, body=b'', content_type=''):
        url = urlsplit(target)
        wire = url.path.startswith('/wire/') or url.path.startswith('/pair/wire/')
        home = '/' if self.role == 'teacher' else '/desk'
        try:
            with database(self.db_path) as conn:
                if wire:
                    payload = self._wire(conn, method, url.path, url.query, body, content_type)
                    return 200, _JSON, payload
                if method == 'POST':
                    if content_type != 'application/x-www-form-urlencoded':
                        raise Problem('content-type', '请使用网页表单提交。', 415)
                    try:
                        fields = _fields(body.decode('utf-8'))
                    except UnicodeError as error:
                        raise Problem('invalid-form', '表单须使用 UTF-8。') from error
                else:
                    fields = _fields(url.query)
                route = self._teacher if self.role == 'teacher' else self._desk
                status, fragment = route(conn, method, url.path, fields)
                # The discussion screen only projects the learner-facing question.
                page_home = '' if url.path == '/student' else home
                return status, _HTML, _page(fragment, page_home) if page_home else _student_document(fragment)
        except Problem as error:
            if wire:
                return error.status, _JSON, json.dumps({'error': error.code}, ensure_ascii=False)
            fragment = f'<h1>无法办理</h1><p role="alert" data-error="{escape(error.code)}">{escape(str(error))}</p>'
            return error.status, _HTML, _page(fragment, home)

    def server(self, port):
        application = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self._serve()

            def do_POST(self):
                self._serve()

            def _serve(self):
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                except ValueError:
                    self.send_error(400)
                    return
                if not 0 <= length <= 262144:
                    self.send_error(413)
                    return
                body = self.rfile.read(length) if length else b''
                status, mime, text = application.dispatch(self.command, self.path, body,
                                                          self.headers.get_content_type())
                payload = text.encode('utf-8')
                self.send_response(status)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(payload)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(payload)

        return ThreadingHTTPServer(('127.0.0.1', port), Handler)


def _student_document(fragment):
    return (f'<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>听辨题</title><style>{_CSS}</style></head><body><main>{fragment}</main></body></html>')


def main(argv=None):
    parser = argparse.ArgumentParser(description='启动本机听辨课堂的一个席位')
    parser.add_argument('role', choices=('teacher', 'a', 'b'))
    parser.add_argument('--data-dir', type=Path, required=True)
    parser.add_argument('--sample', action='store_true')
    for role, port in (('teacher', 8760), ('a', 8761), ('b', 8762)):
        parser.add_argument(f'--{role}-port', type=int, default=port)
    args = parser.parse_args(argv)
    if args.sample and args.role != 'teacher':
        parser.error('--sample 仅用于教员台')
    ports = {role: getattr(args, f'{role}_port') for role in ('teacher', 'a', 'b')}
    if len(set(ports.values())) != 3 or any(not 1 <= port <= 65535 for port in ports.values()):
        parser.error('三个角色须使用不同的有效端口')
    addresses = {role: f'http://127.0.0.1:{port}' for role, port in ports.items()}
    app = ClassroomApplication(args.role, args.data_dir, ClassroomExchange(addresses))
    if args.sample:
        print(f'样例题版：{app.install_sample()}', flush=True)
    with app.server(ports[args.role]) as server:
        print(addresses[args.role], flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            return 0
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
