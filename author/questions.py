from dataclasses import dataclass

from author.hints import Hint, validate_hints
from author.options import Option, validate_correct_option, validate_options
from author.versions import QuestionVersions
from lesson.core import Problem, identifier


@dataclass(frozen=True)
class QuestionDraft:
    draft_key: str
    prompt: str
    options: tuple[Option, ...]
    correct_id: str
    hints: tuple[Hint, ...]


def validate_question(draft):
    key = identifier(draft.draft_key.strip())
    prompt = draft.prompt.strip()
    if not prompt:
        raise Problem('empty-question', '题干不能为空。')
    options = validate_options(draft.options)
    correct_id = validate_correct_option(options, draft.correct_id)
    hints = validate_hints(draft.hints, options, correct_id)
    return QuestionDraft(key, prompt, options, correct_id, hints)


def prepare_question(conn, draft):
    return QuestionVersions(conn).save(draft, validate_question(draft))
