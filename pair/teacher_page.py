from html import escape

from author.versions import QuestionVersions
from lesson.core import Problem, field, identifier
from lesson.rounds import RoundStore
from pair.compatibility import compatible
from pair.exchange import PairExchange, PairExchangeUnavailable
from pair.teacher_store import PairRoundStore


def render_pair_open_form(version):
    checks = ''.join(f'<label><input type="checkbox" name="a_hint" value="{escape(hint.id)}"> '
                     f'{escape(hint.id)} · {escape(hint.label)}</label>' for hint in version.hints)
    checks_b = ''.join(f'<label><input type="checkbox" name="b_hint" value="{escape(hint.id)}"> '
                       f'{escape(hint.id)} · {escape(hint.label)}</label>' for hint in version.hints)
    return f'''<form id="pair-open" method="post" action="/pair/rounds">
<input type="hidden" name="version" value="{escape(version.version_id)}">
<fieldset><legend>甲桌菜单（可重复勾选提示编号）</legend>{checks}</fieldset>
<fieldset><legend>乙桌菜单（可重复勾选提示编号）</legend>{checks_b}</fieldset>
<button>开双桌选号轮</button></form>'''


def submit_pair_round_form(conn, fields, desk_urls):
    version_id = identifier(field(fields, 'version'))
    a_hints = [identifier(value) for value in fields.get('a_hint', [])]
    b_hints = [identifier(value) for value in fields.get('b_hint', [])]
    round_, menu_a, menu_b = PairRoundStore(conn).open_pair_round(version_id, a_hints, b_hints)
    return render_pair_round_page(conn, round_.round_id, desk_urls)


def _display_line(displays, desk, name):
    display = displays.get(desk)
    if display is None:
        return f'<li data-pair-desk="{desk}" data-state="missing">{name}：实显未核回</li>'
    codes = escape(','.join(display.option_ids))
    return (f'<li data-pair-desk="{desk}" data-state="shown" data-hint="{escape(display.hint_id)}" '
            f'data-options="{codes}" data-display="{escape(display.display_id)}">'
            f'{name}：提示 {escape(display.hint_id)}，保留 {codes}，原出示号 '
            f'<code>{escape(display.display_id)}</code></li>')


def render_pair_round_page(conn, round_id, desk_urls):
    store = PairRoundStore(conn)
    round_ = RoundStore(conn).get(round_id)
    store.require_pair_round(round_id)
    version = QuestionVersions(conn).get(round_.version_id)
    index = {hint.id: hint for hint in version.hints}
    menu_a = store.get_menu(round_id, 'a')
    menu_b = store.get_menu(round_id, 'b')
    displays = store.list_displays(round_id)
    collected = store.is_collected(round_id)
    links = ' '.join(f'<a href="{escape(desk_urls[desk])}/desk?round={escape(round_id)}">{name}领存页</a>'
                     for desk, name in (('a', '甲桌'), ('b', '乙桌')))
    menu_html = ''.join(
        f'<h3>{name}完整菜单</h3><ul>' + ''.join(
            f'<li data-menu="{escape(desk)}:{escape(hint.id)}">{escape(hint.id)} · '
            f'{escape(hint.label)}（{escape("、".join(hint.option_ids))}）</li>'
            for hint in menu.hints) + '</ul>'
        for desk, name, menu in (('a', '甲桌', menu_a), ('b', '乙桌', menu_b)))
    status_html = '<ul>' + _display_line(displays, 'a', '甲桌') + _display_line(displays, 'b', '乙桌') + '</ul>'
    if collected:
        verdict = '<p data-pair-collected="1" data-status="collected">两桌相容原执已核齐。</p>'
    else:
        verdict = '<p data-pair-collected="0" data-status="open">尚未核齐两桌相容原执。</p>'
    collect = f'''<form id="pair-collect" method="post" action="/pair/collect">
<input type="hidden" name="round" value="{escape(round_id)}"><button>按轮核回两桌原执</button></form>'''
    return f'''<h1>双桌选号轮</h1>
<p>轮次号 <code data-round="{escape(round_id)}" data-pair-round="1">{escape(round_id)}</code></p>
<nav>{links}</nav>{menu_html}{verdict}{status_html}{collect}'''


def _pull_display(store, exchange, round_id, desk):
    try:
        display = exchange.fetch_display(round_id, desk)
    except PairExchangeUnavailable:
        return None
    if display is None:
        return None
    store.record_display(display)
    return display


def _compatible_displays(version, displays):
    if set(displays) != {'a', 'b'}:
        return False
    index = {hint.id: hint for hint in version.hints}
    hint_a = index.get(displays['a'].hint_id)
    hint_b = index.get(displays['b'].hint_id)
    if hint_a is None or hint_b is None:
        raise Problem('invalid-pair-evidence', '核回的提示不属于该固定题版。', 409)
    return compatible(hint_a, hint_b)


def submit_pair_collect_form(conn, exchange, fields):
    round_id = identifier(field(fields, 'round'))
    store = PairRoundStore(conn)
    store.require_pair_round(round_id)
    round_ = RoundStore(conn).get(round_id)
    version = QuestionVersions(conn).get(round_.version_id)

    # 先拉取两桌实显；桌端不可达时保留待查。
    for desk in ('a', 'b'):
        if desk not in store.list_displays(round_id):
            _pull_display(store, exchange, round_id, desk)
    displays = store.list_displays(round_id)
    if set(displays) != {'a', 'b'}:
        return 202, render_pair_round_page(conn, round_id, exchange.addresses)
    if not _compatible_displays(version, displays):
        raise Problem('incompatible-pair-displays', '两桌实际提示不相容，合看候选不足两个。', 409)
    store.mark_collected(round_id)
    return 200, render_pair_round_page(conn, round_id, exchange.addresses)
