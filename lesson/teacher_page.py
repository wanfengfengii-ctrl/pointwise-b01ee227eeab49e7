from html import escape

from author.versions import QuestionVersions
from issue.forms import render_issue_forms
from lesson.core import field
from lesson.reveal import reveal
from lesson.rounds import RoundStore, open_round
from pair.teacher_store import PairRoundStore


def render_open_form(version_id=''):
    return f'''<form id="open-round" method="post" action="/rounds">
<label>题版号 <input name="version" value="{escape(version_id)}" required></label>
<button>开轮</button></form>'''


def render_teacher_round(conn, round_id, desk_urls):
    round_ = RoundStore(conn).get(round_id)
    version = QuestionVersions(conn).get(round_.version_id)
    links = ' '.join(f'<a href="{escape(desk_urls[desk])}/desk?round={round_id}">{name}</a>'
                     for desk, name in (('a', '甲桌'), ('b', '乙桌')))
    pair_store = PairRoundStore(conn)
    pair_banner = ''
    if pair_store.is_pair_round(round_id):
        pair_banner = (f'<p data-pair-round="1">本轮为双桌选号轮，'
                       f'<a href="/pair/round?round={round_id}">前往双桌核收页</a></p>')
    if round_.phase == 'discussion':
        finish = f'''<form id="reveal" method="post" action="/reveal">
<input type="hidden" name="round" value="{round_id}"><button>揭晓</button></form>'''
        phase = '讨论中'
    else:
        finish = f'''<p>揭晓号 <code data-reveal="{round_.reveal_id}">{round_.reveal_id}</code></p>
<form id="seal-review" method="post" action="/reviews">
<input type="hidden" name="round" value="{round_id}"><button>封存复盘</button></form>'''
        phase = '已揭晓'
    issue_section = '' if pair_banner else render_issue_forms(conn, round_, version)
    return f'''<h1>{escape(version.prompt)}</h1>
<p>轮次号 <code data-round="{round_id}">{round_id}</code> · {phase}</p>
<nav><a href="/student?round={round_id}">学员页</a> {links}</nav>
{pair_banner}{issue_section}{finish}'''


def submit_open_round(conn, fields, desk_urls):
    round_ = open_round(conn, field(fields, 'version'))
    return render_teacher_round(conn, round_.round_id, desk_urls)


def submit_reveal(conn, fields, desk_urls):
    result = reveal(conn, field(fields, 'round'))
    return render_teacher_round(conn, result.round_id, desk_urls)
