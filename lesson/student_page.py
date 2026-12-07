from html import escape

from author.versions import QuestionVersions
from lesson.rounds import RoundStore


def render_student_page(conn, round_id):
    round_ = RoundStore(conn).get(round_id)
    question = QuestionVersions(conn).get(round_.version_id)
    choices = ''.join(f'<li>{escape(option.id)} · {escape(option.label)}</li>'
                      for option in question.options)
    answer = ''
    if round_.phase == 'revealed':
        label = next(option.label for option in question.options if option.id == question.correct_id)
        answer = f'<p data-answer="{escape(question.correct_id)}">正确项：{escape(label)}</p>'
    return f'<h1>{escape(question.prompt)}</h1><ul>{choices}</ul>{answer}'
