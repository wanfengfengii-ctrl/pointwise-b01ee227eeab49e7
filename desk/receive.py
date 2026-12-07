from lesson.core import Problem


def receive_card(ledger, exchange, round_id, card_id):
    previous = ledger.get_card(round_id, card_id)
    if previous is not None:
        return previous
    offer = exchange.fetch_offer(round_id, ledger.desk, card_id)
    if offer is None:
        raise Problem('unknown-card', '本桌本轮没有这张牌。', 404)
    if offer.identity != (round_id, ledger.desk, card_id):
        raise Problem('offer-mismatch', '领牌资料与本桌原牌不符。', 409)
    with ledger.transaction():
        return ledger.store_received(offer)
