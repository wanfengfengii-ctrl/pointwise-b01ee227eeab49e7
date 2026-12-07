from html import escape

from issue.register import GrantRegister, issue_card
from issue.returns import return_card
from lesson.core import field, new_id


_LABELS = {'open': '可兑现', 'pending': '待核', 'shown': '已出示', 'unused': '未用收回'}
_DESKS = {'a': '甲桌', 'b': '乙桌'}


def render_issue_forms(conn, round_, question):
    round_id = round_.round_id
    controls = ''
    if round_.phase == 'discussion':
        hints = ''.join(f'<label><input type="checkbox" name="hint" value="{escape(hint.id)}"> '
                        f'{escape(hint.id)} · {escape(hint.label)}</label>' for hint in question.hints)
        controls = f'''<form id="issue" method="post" action="/issue">
<input type="hidden" name="round" value="{round_id}">
<input type="hidden" name="request" value="{new_id()}">
<label>提示桌 <select name="desk"><option value="a">甲桌</option><option value="b">乙桌</option></select></label>
<fieldset><legend>许可提示</legend>{hints}</fieldset><button>核定并发牌</button></form>'''
    grants = GrantRegister(conn).list_round_grants(round_id)
    items = ''.join(f'<li><a href="/card?card={grant.offer.card_id}">{grant.offer.card_id}</a> '
                    f'{_DESKS[grant.offer.desk]} · {_LABELS[grant.state]}</li>' for grant in grants)
    listing = f'<ul>{items}</ul>' if items else '<p>本轮尚无提示牌。</p>'
    return f'<section><h2>本轮提示牌</h2>{controls}{listing}</section>'


def render_card_status(grant, return_request=None):
    offer = grant.offer
    outcome = grant.outcome
    hints = '、'.join(escape(hint.label) for hint in offer.hints)
    detail = ''
    if outcome is not None and outcome.kind == 'shown':
        detail = (f'<p data-hint="{escape(outcome.hint_id)}">实际选项 '
                  f'<span data-options="{escape(",".join(outcome.option_ids))}">'
                  f'{escape("、".join(outcome.option_ids))}</span>，出示号 '
                  f'<code data-display="{escape(outcome.display_id)}">{escape(outcome.display_id)}</code></p>')
    request_id = escape(return_request) if return_request else new_id()
    button = '按原号续办' if return_request and grant.state == 'pending' else '收牌或查回结局'
    return f'''<h1>{_DESKS[offer.desk]}提示牌</h1>
<p>原牌号 <code data-card="{offer.card_id}">{offer.card_id}</code> ·
<span data-status="{grant.state}">{_LABELS[grant.state]}</span></p>
<p>许可提示：{hints}</p>{detail}
<p><a href="/round?round={offer.round_id}">返回轮次 {offer.round_id}</a></p>
<form id="return" method="post" action="/return">
<input type="hidden" name="round" value="{offer.round_id}">
<input type="hidden" name="card" value="{offer.card_id}">
<input type="hidden" name="request" value="{request_id}"><button>{button}</button></form>'''


def submit_issue_form(conn, fields):
    round_id = field(fields, 'round')
    offer = issue_card(conn, round_id, field(fields, 'desk'), field(fields, 'request'), fields.get('hint', []))
    if offer is None:
        return 409, (f'<h1 data-error="unsafe-issue">拒发</h1><p>有共同结局只剩一个候选项。</p>'
                     f'<a href="/round?round={escape(round_id)}">返回轮次</a>')
    return 200, render_card_status(GrantRegister(conn).get_grant(offer.card_id))


def submit_return_form(conn, exchange, fields):
    request_id = field(fields, 'request')
    grant = return_card(conn, exchange, field(fields, 'round'), field(fields, 'card'), request_id)
    return (202 if grant.state == 'pending' else 200), render_card_status(grant, request_id)
