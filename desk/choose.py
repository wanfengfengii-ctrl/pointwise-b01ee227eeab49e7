from lesson.core import Problem


def available_hints(card):
    if card.offer is None or card.outcome is not None:
        return ()
    return card.offer.hints


def resolve_card_hint(card, hint_id):
    if card.offer is not None:
        for hint in card.offer.hints:
            if hint.id == hint_id:
                return hint
    raise Problem('ungranted-hint', '所选提示不在这张牌的许可内。')
