from issue.exchange import DeskOutcome
from lesson.core import Problem, identifier


def settle_card_return(ledger, round_id, desk, card_id):
    identifier(round_id)
    identifier(card_id)
    if desk != ledger.desk:
        raise Problem('wrong-desk', '收牌请求不属于本桌。', 409)
    with ledger.transaction():
        card = ledger.get_card(round_id, card_id)
        if card is not None and card.outcome is not None:
            return card.outcome
        return ledger.store_outcome(DeskOutcome(round_id, desk, card_id, 'unused'))
