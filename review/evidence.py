from dataclasses import dataclass

from issue.register import GrantRegister
from lesson.core import Problem
from pair.teacher_store import PairRoundStore


@dataclass(frozen=True)
class EvidenceItem:
    card_id: str
    desk: str
    hint_id: str
    hint_label: str
    option_ids: tuple[str, ...]
    display_id: str


def collect_display_evidence(conn, round_id):
    seen = {}
    for grant in GrantRegister(conn).confirmed_displays(round_id):
        offer, outcome = grant.offer, grant.outcome
        if outcome is None or outcome.identity != offer.identity or outcome.kind != 'shown':
            raise Problem('invalid-evidence', '已核回的证据缺少可信原牌来源。', 409)
        hint = next((hint for hint in offer.hints if hint.id == outcome.hint_id), None)
        if not outcome.display_id or hint is None or hint.option_ids != outcome.option_ids:
            raise Problem('invalid-evidence', '实际提示与原牌许可不符。', 409)
        item = EvidenceItem(offer.card_id, offer.desk, hint.id, hint.label, hint.option_ids,
                            outcome.display_id)
        previous = seen.get(item.display_id)
        if previous is not None and previous != item:
            raise Problem('conflicting-evidence', '同一出示号对应不同的实显证据。', 409)
        seen.setdefault(item.display_id, item)
    return tuple(seen.values())


def collect_pair_evidence(conn, round_id, version):
    store = PairRoundStore(conn)
    displays = store.list_displays(round_id)
    if set(displays) != {'a', 'b'}:
        raise Problem('pair-not-collected', '两桌相容原执尚未核齐，不能封存。', 409)
    index = {hint.id: hint for hint in version.hints}
    items = []
    seen = set()
    for desk in ('a', 'b'):
        display = displays[desk]
        hint = index.get(display.hint_id)
        if hint is None or hint.option_ids != display.option_ids:
            raise Problem('invalid-pair-evidence', '双桌实显与固定题版不符。', 409)
        if display.display_id in seen:
            raise Problem('conflicting-evidence', '同一出示号对应不同的实显证据。', 409)
        seen.add(display.display_id)
        items.append(EvidenceItem(display.request_id, desk, hint.id, hint.label,
                                  hint.option_ids, display.display_id))
    return tuple(items)
