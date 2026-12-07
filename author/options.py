from dataclasses import dataclass

from lesson.core import Problem, identifier


@dataclass(frozen=True)
class Option:
    id: str
    label: str


def validate_options(options):
    normalized = []
    seen = set()
    for option in options:
        key = identifier(option.id.strip())
        label = option.label.strip()
        if not label or key in seen:
            raise Problem('invalid-option', '候选项须有名称，候选标识不可重复。')
        normalized.append(Option(key, label))
        seen.add(key)
    if len(normalized) < 2:
        raise Problem('too-few-options', '题目至少须有两个候选项。')
    return tuple(normalized)


def validate_correct_option(options, correct_id):
    key = correct_id.strip()
    if key not in {option.id for option in options}:
        raise Problem('unknown-correct', '正确项须引用本题候选项。')
    return key


def order_option_ids(options, selected):
    selected_ids = set(selected)
    return tuple(option.id for option in options if option.id in selected_ids)
