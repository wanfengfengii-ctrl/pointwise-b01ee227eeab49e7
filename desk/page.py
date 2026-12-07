from html import escape

from desk.choose import available_hints, resolve_card_hint
from desk.receive import receive_card
from desk.show import show_hint
from issue.exchange import ExchangeUnavailable
from lesson.core import Problem, field, new_id


def render_display_result(ledger, outcome):
    back = f'<p><a href="/desk?round={escape(outcome.round_id)}">返回本轮提示桌</a></p>'
    if outcome.kind == 'unused':
        return f'<h1 data-status="unused" data-error="card-returned">原牌已未用收回</h1>{back}'
    card = ledger.get_card(outcome.round_id, outcome.card_id)
    hint = resolve_card_hint(card, outcome.hint_id)
    display_id = escape(outcome.display_id)
    codes = escape(','.join(outcome.option_ids))
    return f'''<h1 data-status="shown">{escape(hint.label)}</h1>
<p data-hint="{escape(hint.id)}" data-options="{codes}">保留候选项：{escape('、'.join(outcome.option_ids))}</p>
<p>出示号 <a href="/display?number={display_id}" data-display="{display_id}">{display_id}</a></p>{back}'''


def _render_card(card):
    card_id, round_id = escape(card.card_id), escape(card.round_id)
    if card.outcome is not None:
        if card.outcome.kind == 'unused':
            detail = '<p data-status="unused">未用收回</p>'
        else:
            number = escape(card.outcome.display_id)
            detail = f'<p data-status="shown"><a href="/display?number={number}">复领已出示原件</a></p>'
    else:
        choices = ''.join(f'<option value="{escape(hint.id)}">{escape(hint.label)}</option>'
                          for hint in available_hints(card))
        detail = f'''<form id="show-{card_id}" method="post" action="/show">
<input type="hidden" name="round" value="{round_id}">
<input type="hidden" name="card" value="{card_id}">
<input type="hidden" name="request" value="{new_id()}">
<label>选一条提示 <select name="hint" required>{choices}</select></label><button>正式出示</button></form>'''
    return f'<section data-card="{card_id}"><h2>牌 {card_id}</h2>{detail}</section>'


def render_desk_page(ledger, round_id=None):
    title = '甲提示桌' if ledger.desk == 'a' else '乙提示桌'
    cards = ''.join(_render_card(card) for card in ledger.list_cards(round_id))
    return f'''<h1>{title}</h1>
<form id="receive" method="post" action="/receive">
<label>轮次号 <input name="round" value="{escape(round_id or '')}" required></label>
<label>原牌号 <input name="card" required></label><button>领牌或复领</button></form>
{cards or '<p>本桌尚无领存。</p>'}'''


def submit_receive_form(ledger, exchange, fields):
    round_id = field(fields, 'round')
    try:
        receive_card(ledger, exchange, round_id, field(fields, 'card'))
    except ExchangeUnavailable as error:
        raise Problem('offer-unavailable', '暂时无法向教员台领取，已领牌仍可办理。', 503) from error
    return render_desk_page(ledger, round_id)


def submit_show_form(ledger, exchange, fields):
    outcome = show_hint(ledger, field(fields, 'round'), field(fields, 'card'),
                        field(fields, 'hint'), field(fields, 'request'))
    if outcome.kind == 'unused':
        return 409, render_display_result(ledger, outcome)
    try:
        exchange.report_display(outcome)
    except ExchangeUnavailable:
        pass  # The table already committed. A replay or a return can convey the same display.
    return 200, render_display_result(ledger, outcome)
