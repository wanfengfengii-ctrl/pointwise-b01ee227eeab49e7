from html import escape

from author.hints import Hint
from author.options import Option
from author.questions import QuestionDraft, prepare_question
from lesson.core import Problem


_FIELDS = ('draft_key', 'prompt', 'options', 'correct', 'hints')


def render_question_form(values=None, error=None):
    raw = values or {}
    escaped = {name: escape(raw.get(name, '')) for name in _FIELDS}
    notice = ''
    if error:
        notice = f'<p role="alert" data-error="{escape(error.code)}">{escape(str(error))}</p>'
    return f'''<h1>听辨课备课</h1>{notice}
<form id="question" action="/questions" method="post">
  <label>题稿键 <input name="draft_key" value="{escaped['draft_key']}" required></label>
  <label>题干 <textarea name="prompt" required>{escaped['prompt']}</textarea></label>
  <label>候选项，每行 标识|名称 <textarea name="options" required>{escaped['options']}</textarea></label>
  <label>正确项标识 <input name="correct" value="{escaped['correct']}" required></label>
  <label>提示，每行 标识|名称|候选标识,候选标识 <textarea name="hints">{escaped['hints']}</textarea></label>
  <button>保存定版</button>
</form>'''


def question_form_values(version):
    return {
        'draft_key': version.draft_key,
        'prompt': version.prompt,
        'options': '\n'.join(f'{option.id}|{option.label}' for option in version.options),
        'correct': version.correct_id,
        'hints': '\n'.join(f'{hint.id}|{hint.label}|{",".join(hint.option_ids)}'
                           for hint in version.hints),
    }


def _rows(raw, width, name):
    for line_number, line in enumerate(raw.splitlines(), 1):
        if not line.strip():
            continue
        parts = line.split('|', width - 1)
        if len(parts) != width:
            raise Problem('invalid-row', f'{name}第 {line_number} 行的分隔符数量有误。')
        yield parts


def submit_question_form(conn, fields):
    values = {name: fields.get(name, [''])[0] for name in _FIELDS}
    try:
        options = tuple(Option(key, label) for key, label in _rows(values['options'], 2, '候选项'))
        hints = tuple(Hint(key, label, tuple(ids.split(',')))
                      for key, label, ids in _rows(values['hints'], 3, '提示'))
        draft = QuestionDraft(values['draft_key'], values['prompt'], options, values['correct'], hints)
        version_id = prepare_question(conn, draft)
    except Problem as error:
        return error.status, render_question_form(values, error)
    return 200, f'''<h1>题目已定版</h1>
<p>题版号 <code data-version="{version_id}">{version_id}</code></p>
<p><a href="/questions?version={version_id}">用此版继续备课</a></p>'''
