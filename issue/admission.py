from collections.abc import Iterable


def possible_intersections(options: Iterable[str], actual, allowed_by_card):
    remaining = frozenset(options)
    for selection in actual:
        remaining = remaining.intersection(selection)
    possibilities = {remaining}
    for choices in allowed_by_card:
        # Keep the old possibilities for the choice to display nothing.
        # Expand each alternative from the same prior set of possibilities.
        possibilities = possibilities | {
            previous.intersection(choice)
            for previous in possibilities
            for choice in choices
        }
    return frozenset(possibilities)


def can_issue(options, actual, allowed_by_card):
    return all(len(result) >= 2 for result in possible_intersections(options, actual, allowed_by_card))
