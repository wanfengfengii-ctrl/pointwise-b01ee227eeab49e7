from issue.exchange import ExchangeUnavailable
from issue.register import GrantRegister, OutcomeMismatch


def return_card(conn, exchange, round_id, card_id, request_id):
    grant = GrantRegister(conn).begin_return(round_id, card_id, request_id)
    if grant.outcome is not None:
        return grant
    return resume_return(conn, exchange, request_id)


def resume_return(conn, exchange, request_id):
    register = GrantRegister(conn)
    grant = register.read_return(request_id)
    if grant.outcome is not None:
        return grant
    try:
        outcome = exchange.request_return(grant.offer.identity, request_id)
        return register.apply_return_outcome(request_id, outcome)
    except (ExchangeUnavailable, OutcomeMismatch):
        return register.read_return(request_id)
