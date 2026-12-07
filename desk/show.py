from desk.choose import resolve_card_hint
from issue.exchange import DeskOutcome
from lesson.core import Problem, identifier, new_id


def show_hint(ledger, round_id, card_id, hint_id, request_id):
    identifier(request_id)
    parameters = round_id, card_id, hint_id
    with ledger.transaction():
        previous = ledger.get_show_request(request_id)
        if previous is not None and previous != parameters:
            raise Problem('changed-request', '出示原号已绑定不同参数。', 409)
        card = ledger.get_card(round_id, card_id)
        if card is None:
            raise Problem('not-received', '请先在本桌领取原牌。', 404)
        outcome = card.outcome
        if outcome is None:
            hint = resolve_card_hint(card, hint_id)
            outcome = DeskOutcome(round_id, ledger.desk, card_id, 'shown', hint.id,
                                  hint.option_ids, new_id())
            ledger.store_outcome(outcome)
        elif outcome.kind == 'shown':
            resolve_card_hint(card, hint_id)
        if previous is None:
            ledger.store_show_request(request_id, *parameters)
    if outcome.kind == 'shown' and outcome.hint_id != hint_id:
        raise Problem('already-shown', '这张牌已经正式出示另一条提示。', 409)
    return outcome


def read_display(ledger, display_id):
    card = ledger.find_display(display_id)
    if card is None:
        raise Problem('unknown-display', '找不到指定的原出示号。', 404)
    return card.outcome
