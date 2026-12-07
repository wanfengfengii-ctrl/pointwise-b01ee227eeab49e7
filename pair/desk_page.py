from html import escape

from lesson.core import Problem, field, identifier, new_id
from pair.desk_ledger import PairDeskLedger
from pair.exchange import PairExchangeUnavailable
from pair.protocol import resolve_request, submit_pair_show


_STATE_LABELS = {'pending': '待查', 'shown': '已实显', 'refused': '拒办'}


def render_pair_display_page(ledger, record):
    menu = ledger.require_menu(record['round_id'])
    hint = next(item for item in menu.hints if item.id == record['hint_id'])
    round_id = escape(record['round_id'])
    back = f'<p><a href="/desk?round={round_id}">返回本桌双桌轮</a></p>'
    if record['state'] == 'shown':
        display_id = escape(record['display_id'])
        codes = escape(','.join(record['option_ids']))
        return f'''<h1 data-status="shown">{escape(hint.label)}</h1>
<p data-hint="{escape(hint.id)}" data-options="{codes}">保留候选项：{escape('、'.join(record['option_ids']))}</p>
<p>原出示号 <a href="/display?number={display_id}" data-display="{display_id}">{display_id}</a></p>{back}'''
    if record['state'] == 'refused':
        return f'''<h1 data-status="refused" data-error="simultaneous-conflict">本操作号已拒办</h1>
<p data-request="{escape(record['request_id'])}">{escape(record['reason'] or '冲突裁决未取得实显。')}</p>{back}'''
    return f'''<h1 data-status="pending">待查</h1>
<p data-request="{escape(record['request_id'])}" data-hint="{escape(hint.id)}">操作号 {escape(record['request_id'])} 仍在待查。</p>
<form id="pair-resume" method="post" action="/pair/show">
<input type="hidden" name="round" value="{round_id}">
<input type="hidden" name="hint" value="{escape(hint.id)}">
<input type="hidden" name="request" value="{escape(record['request_id'])}">
<button>按原操作号续办</button></form>{back}'''


def _render_request(ledger, record):
    state = record['state']
    label = _STATE_LABELS[state]
    head = (f'<p data-request="{escape(record["request_id"])}" data-state="{state}">'
            f'操作号 <code>{escape(record["request_id"])}</code> · 提示 {escape(record["hint_id"])} · {label}</p>')
    if state == 'shown':
        number = escape(record['display_id'])
        detail = (f'<p data-hint="{escape(record["hint_id"])}" data-options="{escape(",".join(record["option_ids"]))}">'
                  f'原出示号 <a href="/display?number={number}" data-display="{number}">{number}</a></p>')
    elif state == 'refused':
        detail = f'<p data-error="simultaneous-conflict">{escape(record["reason"] or "已拒办。")}</p>'
    else:
        detail = f'''<form id="resume-{escape(record["request_id"])}" method="post" action="/pair/show">
<input type="hidden" name="round" value="{escape(record["round_id"])}">
<input type="hidden" name="hint" value="{escape(record["hint_id"])}">
<input type="hidden" name="request" value="{escape(record["request_id"])}">
<button>按原操作号续办</button></form>'''
    return f'<section data-pair-request="{escape(record["request_id"])}">{head}{detail}</section>'


def render_pair_round(ledger, round_id):
    menu = ledger.get_menu(round_id)
    if menu is None:
        return ''
    title = '甲桌' if ledger.desk == 'a' else '乙桌'
    options = ''.join(f'<option value="{escape(hint.id)}">{escape(hint.id)} · {escape(hint.label)}'
                      f'（保留 {escape("、".join(hint.option_ids))}）</option>' for hint in menu.hints)
    requests_html = ''.join(_render_request(ledger, record)
                            for record in ledger.list_round_requests(round_id))
    return f'''<section data-pair-round="{escape(round_id)}"><h2>{title}双桌选号轮 {escape(round_id)}</h2>
<h3>本桌菜单（待领/待查/实显）</h3>
<ul>{''.join(f'<li data-menu-hint="{escape(hint.id)}">{escape(hint.id)} · {escape(hint.label)}</li>'
             for hint in menu.hints)}</ul>
<form id="pair-show-{escape(round_id)}" method="post" action="/pair/show">
<input type="hidden" name="round" value="{escape(round_id)}">
<input type="hidden" name="request" value="{new_id()}">
<label>选择提示编号 <select name="hint" required>{options}</select></label>
<button>正式出示（每轮每桌一次）</button></form>
{requests_html or '<p>本桌本轮尚无办理记录。</p>'}</section>'''


def render_pair_desk_page(ledger, round_id=None):
    title = '甲提示桌' if ledger.desk == 'a' else '乙提示桌'
    rounds = (round_id,) if round_id else ledger.known_rounds()
    sections = ''.join(render_pair_round(ledger, rid) for rid in rounds if ledger.get_menu(rid))
    receive = f'''<form id="pair-receive" method="post" action="/pair/receive">
<label>双桌轮次号 <input name="round" value="{escape(round_id or '')}" required></label>
<button>领回或复领本桌完整菜单</button></form>'''
    return f'<h1>{title} · 双桌选号轮</h1>{receive}{sections or "<p>本桌尚未领存双桌轮菜单。</p>"}'


def submit_pair_receive_form(ledger, exchange, fields):
    round_id = identifier(field(fields, 'round'))
    menu = ledger.get_menu(round_id)
    peer_menu = ledger.get_peer_menu(round_id)
    if menu is None:
        try:
            fetched = exchange.fetch_menu(round_id, ledger.desk)
        except PairExchangeUnavailable as error:
            raise Problem('menu-unavailable', '暂时无法向教员台领取双桌菜单。', 503) from error
        if fetched is None:
            raise Problem('unknown-pair-round', '本桌本轮没有可领的双桌菜单。', 404)
        if peer_menu is None:
            peer_menu = exchange.fetch_peer_menu(round_id, ledger.desk)
        ledger.store_menu(fetched, peer_menu)
    elif peer_menu is None:
        refreshed = exchange.fetch_peer_menu(round_id, ledger.desk)
        if refreshed is not None:
            ledger.store_menu(menu, refreshed)
    return render_pair_desk_page(ledger, round_id)


def submit_pair_show_form(ledger, exchange, fields):
    round_id = identifier(field(fields, 'round'))
    hint_id = identifier(field(fields, 'hint'))
    request_id = identifier(field(fields, 'request'))
    menu = ledger.require_menu(round_id)
    if not any(hint.id == hint_id for hint in menu.hints):
        raise Problem('outside-menu', '所选提示不在本桌双桌菜单内。', 409)
    status, record = submit_pair_show(ledger, exchange, round_id, hint_id, request_id)
    if status == 202:
        # 待查页面不得出现本次提示正文或原执。
        return 202, render_pair_pending_page(ledger, record)
    return status, render_pair_display_page(ledger, record)


def render_pair_pending_page(ledger, record):
    round_id = escape(record['round_id'])
    return f'''<h1 data-status="pending">待查</h1>
<p data-request="{escape(record['request_id'])}">操作号 <code>{escape(record['request_id'])}</code> 已登记，等待桌间核办。</p>
<form id="pair-resume" method="post" action="/pair/show">
<input type="hidden" name="round" value="{round_id}">
<input type="hidden" name="hint" value="{escape(record['hint_id'])}">
<input type="hidden" name="request" value="{escape(record['request_id'])}">
<button>按原操作号续办</button></form>
<p><a href="/desk?round={round_id}">返回本桌双桌轮</a></p>'''


def submit_pair_resolve_form(ledger, exchange, fields):
    round_id = identifier(field(fields, 'round'))
    request_id = identifier(field(fields, 'request'))
    record = resolve_request(ledger, exchange, round_id, request_id)
    if record['state'] == 'pending':
        return 202, render_pair_pending_page(ledger, record)
    if record['state'] == 'shown':
        return 200, render_pair_display_page(ledger, record)
    return 409, render_pair_display_page(ledger, record)


def render_pair_display_lookup(ledger, display_id):
    record = ledger.find_display(display_id)
    if record is None:
        raise Problem('unknown-display', '找不到指定的原出示号。', 404)
    return render_pair_display_page(ledger, record)
