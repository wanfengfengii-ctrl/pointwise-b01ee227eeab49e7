from dataclasses import dataclass

from author.options import order_option_ids
from lesson.core import Problem, identifier


@dataclass(frozen=True)
class Hint:
    id: str
    label: str
    option_ids: tuple[str, ...]


def validate_hints(hints, options, correct_id):
    known_options = {option.id for option in options}
    normalized = []
    seen = set()
    for hint in hints:
        key = identifier(hint.id.strip())
        label = hint.label.strip()
        members = tuple(item.strip() for item in hint.option_ids)
        if not label or key in seen:
            raise Problem('invalid-hint', '提示须有名称，提示标识不可重复。')
        if not members or len(members) != len(set(members)):
            raise Problem('invalid-hint-options', '提示须包含互不重复的候选项。')
        unknown = set(members) - known_options
        if unknown:
            raise Problem('foreign-option', f'提示引用未知候选项 {", ".join(sorted(unknown))}。')
        if correct_id not in members:
            raise Problem('hint-excludes-correct', '提示须保留本题正确项。')
        normalized.append(Hint(key, label, order_option_ids(options, members)))
        seen.add(key)
    return tuple(normalized)


def resolve_hints(hints, selected_ids):
    selected = set(selected_ids)
    if not selected:
        raise Problem('empty-selection', '一张牌至少须许可一条提示。')
    if selected - {hint.id for hint in hints}:
        raise Problem('unknown-hint', '申请包含本题版没有的提示。')
    return tuple(hint for hint in hints if hint.id in selected)
