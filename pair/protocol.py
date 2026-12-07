from threading import Lock
import time

from pair.compatibility import compatible, compatible_choice
from pair.exchange import PairExchangeUnavailable
from pair.messages import PairCheckStatus, PairDisplay
from lesson.core import Problem, identifier


_CONFLICT = '两桌同时选择了不相容提示，合看后候选不足两个。'
# 临界并发里对桌的预订可能尚未提交，空闲查询前做一次有界等待。
_IDLE_WAIT_SECONDS = 0.4
_IDLE_POLL_SECONDS = 0.02
# 同进程同轮的选号裁决串行化，配合有界等待消除本进程内的竞态窗口。
_ROUND_LOCKS = {}
_LOCK_GUARD = Lock()


def round_lock(round_id):
    with _LOCK_GUARD:
        lock = _ROUND_LOCKS.get(round_id)
        if lock is None:
            lock = Lock()
            _ROUND_LOCKS[round_id] = lock
        return lock


def _menu_hint(menu, hint_id):
    for hint in menu.hints:
        if hint.id == hint_id:
            return hint
    raise Problem('outside-menu', '所选提示不在本桌双桌菜单内。', 409)


def _check_status(record, desk):
    return PairCheckStatus(record['round_id'], desk, record['request_id'], record['state'],
                           record['hint_id'] or None, tuple(record['option_ids']),
                           record['display_id'], record['reason'])


def _idle_status(round_id, desk):
    return PairCheckStatus(round_id, desk, None, 'idle')


def read_check(ledger, round_id, desk, request_id):
    """对桌只读查询本桌某操作号状态；外来操作号回报本桌在办申请，否则空闲。"""
    if desk != ledger.desk:
        raise Problem('wrong-desk', '查询不属于本桌的状态。', 409)
    record = ledger.get_request(request_id)
    if record is not None and record['round_id'] == round_id:
        return _check_status(record, ledger.desk)
    active = ledger.active_request(round_id)
    if active is None:
        deadline = time.monotonic() + _IDLE_WAIT_SECONDS
        while time.monotonic() < deadline:
            time.sleep(_IDLE_POLL_SECONDS)
            active = ledger.active_request(round_id)
            if active is not None:
                break
    if active is not None:
        return _check_status(active, ledger.desk)
    return _idle_status(round_id, desk)


def apply_finalize(ledger, round_id, desk, request_id, winner_id, compatible):
    """对桌把已计算好的裁决套用到本桌对应操作号（单向终局，不发起反向调用）。"""
    if desk != ledger.desk:
        raise Problem('wrong-desk', '裁决不属于本桌。', 409)
    record = ledger.get_request(request_id)
    if record is None or record['round_id'] != round_id:
        raise Problem('unknown-pair-request', '本桌没有该待查操作号。', 404)
    if record['state'] != 'pending':
        return _check_status(record, ledger.desk)
    menu = ledger.require_menu(round_id)
    hint = _menu_hint(menu, record['hint_id'])
    with ledger.transaction():
        current = ledger.get_request(request_id)
        if current['state'] != 'pending':
            return _check_status(current, ledger.desk)
        if winner_id == request_id and compatible:
            display_id = ledger.new_display_id()
            ledger.mark_shown(request_id, display_id, hint.option_ids)
        else:
            ledger.mark_refused(request_id, _CONFLICT)
        return _check_status(ledger.get_request(request_id), ledger.desk)


def _peer_menu(ledger, exchange, round_id):
    """从对桌读取其已领存菜单；不可达返回 None。"""
    peer = 'b' if ledger.desk == 'a' else 'a'
    try:
        payload = exchange._call(peer, f'/pair/wire/menu?round={round_id}')
    except PairExchangeUnavailable:
        return None
    from pair.messages import PairMenu, decode
    try:
        return decode(payload, PairMenu)
    except Problem:
        return None


def _finalize_peer(exchange, round_id, desk, peer_request_id, winner_id, compatible):
    """把裁决推给对桌；对桌尚未落账（查得 idle）时跳过，由其重投时自行收敛。"""
    if peer_request_id is None:
        return None
    try:
        return exchange.finalize_peer(round_id, desk, peer_request_id, winner_id, compatible)
    except PairExchangeUnavailable:
        return None


def _offline_universal_show(ledger, exchange, round_id, hint, request_id, stored_peer_menu):
    """完全断联且选择与对桌全菜单相容、本桌空闲时，直接实显。"""
    if stored_peer_menu is None or not compatible_choice(hint, stored_peer_menu.hints):
        return None
    with ledger.transaction():
        current = ledger.get_request(request_id)
        if current is None or current['state'] != 'pending':
            return None
        display_id = ledger.new_display_id()
        ledger.mark_shown(request_id, display_id, hint.option_ids)
        record = ledger.get_request(request_id)
        display = PairDisplay(round_id, ledger.desk, request_id, hint.id,
                              hint.option_ids, record['display_id'])
        try:
            exchange.report_display(display)
        except PairExchangeUnavailable:
            pass  # 本桌已落账；教员核收时可再向本桌拉取。
        return record


def submit_pair_show(ledger, exchange, round_id, hint_id, request_id):
    """双桌选号轮正式出示，返回 (HTTP 状态, 本桌记录)。"""
    identifier(request_id)
    identifier(round_id)
    identifier(hint_id)
    menu = ledger.require_menu(round_id)
    _menu_hint(menu, hint_id)

    with ledger.transaction():
        existing = ledger.get_request(request_id)
        if existing is not None:
            if (existing['round_id'], existing['hint_id']) != (round_id, hint_id):
                raise Problem('changed-request', '操作号已绑定不同的轮次或提示参数。', 409)
            if existing['state'] != 'pending':
                return 200 if existing['state'] == 'shown' else 409, existing
        else:
            if ledger.shown_request(round_id) is not None:
                raise Problem('already-shown', '本桌本轮已经正式出示，不能再另号首办。', 409)
            if ledger.active_request(round_id) is not None:
                raise Problem('pending-switch', '有待查操作号未结，不能另号改选。', 409)
            ledger.insert_pending(request_id, round_id, hint_id)

    record = ledger.get_request(request_id)
    if record['state'] != 'pending':
        return 200 if record['state'] == 'shown' else 409, record

    hint = _menu_hint(menu, hint_id)
    stored_peer_menu = ledger.get_peer_menu(round_id)
    with round_lock(round_id):
        return _adjudicate(ledger, exchange, round_id, hint, request_id, stored_peer_menu, menu)


def _adjudicate(ledger, exchange, round_id, hint, request_id, stored_peer_menu, menu):
    try:
        peer_status = exchange.check_peer(round_id, ledger.desk, request_id)
    except PairExchangeUnavailable:
        offline = _offline_universal_show(ledger, exchange, round_id, hint, request_id,
                                          stored_peer_menu)
        if offline is not None:
            return 200, offline
        return 202, ledger.get_request(request_id)
    if peer_status.round_id != round_id:
        raise Problem('cross-round', '对桌回报属于其他轮次。', 409)
    peer_menu = _peer_menu(ledger, exchange, round_id) or stored_peer_menu
    if peer_menu is None:
        return 202, ledger.get_request(request_id)

    peer_request_id = peer_status.request_id
    if peer_status.state == 'shown':
        peer_hint = next((item for item in peer_menu.hints if item.id == peer_status.hint_id), None)
        if peer_hint is None:
            raise Problem('invalid-peer-hint', '对桌实显提示不在其菜单内。', 409)
        ok = compatible(hint, peer_hint)
        return _finish_local(ledger, exchange, round_id, hint, request_id, ok)
    if peer_status.state == 'refused':
        return _finish_local(ledger, exchange, round_id, hint, request_id, True)
    if peer_status.state == 'pending':
        # 两桌都在办：用两个操作号做确定性裁决，较小者胜，胜方实显、负方拒办，
        # 保证同报冲突项时一成一拒；负方可用新操作号改选相容提示。
        winner_id = min(request_id, peer_request_id)
        local_wins = winner_id == request_id
        if not local_wins:
            _finalize_peer(exchange, round_id, ledger.desk, peer_request_id, winner_id, True)
            return _finish_local(ledger, exchange, round_id, hint, request_id, False)
        result = _finish_local(ledger, exchange, round_id, hint, request_id, True)
        _finalize_peer(exchange, round_id, ledger.desk, peer_request_id, winner_id, True)
        return result
    # 对桌空闲：本桌选择若与对桌全菜单相容则直接实显，否则留待查，等对桌选择后续办。
    if compatible_choice(hint, peer_menu.hints):
        return _finish_local(ledger, exchange, round_id, hint, request_id, True)
    return 202, ledger.get_request(request_id)


def _finish_local(ledger, exchange, round_id, hint, request_id, should_show):
    with ledger.transaction():
        current = ledger.get_request(request_id)
        if current is None or current['state'] != 'pending':
            record = current
        elif should_show:
            display_id = ledger.new_display_id()
            ledger.mark_shown(request_id, display_id, hint.option_ids)
            record = ledger.get_request(request_id)
        else:
            ledger.mark_refused(request_id, _CONFLICT)
            record = ledger.get_request(request_id)
    if record is None:
        raise Problem('unknown-pair-request', '待查操作号已不存在。', 404)
    if record['state'] == 'shown':
        display = PairDisplay(round_id, ledger.desk, request_id, hint.id,
                              hint.option_ids, record['display_id'])
        try:
            exchange.report_display(display)
        except PairExchangeUnavailable:
            pass
        return 200, record
    if record['state'] == 'refused':
        return 409, record
    return 202, record


def resolve_request(ledger, exchange, round_id, request_id):
    """续办入口：重跑裁决流程，推进本桌待查操作号。"""
    identifier(request_id)
    record = ledger.get_request(request_id)
    if record is None or record['round_id'] != round_id:
        raise Problem('unknown-pair-request', '找不到指定待查操作号。', 404)
    if record['state'] != 'pending':
        return record
    menu = ledger.require_menu(round_id)
    hint = _menu_hint(menu, record['hint_id'])
    stored_peer_menu = ledger.get_peer_menu(round_id)
    with round_lock(round_id):
        _, updated = _adjudicate(ledger, exchange, round_id, hint, request_id, stored_peer_menu, menu)
    return updated
