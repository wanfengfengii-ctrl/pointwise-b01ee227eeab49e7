from html import escape

from lesson.core import field
from review.archive import review_round


def render_review_lookup():
    return '''<form id="find-review" method="get" action="/review">
<label>复盘号 <input name="number" required></label><button>读取原件</button></form>'''


def render_review_page(review):
    snapshot = review.snapshot
    rows = []
    for item in snapshot.displays:
        desk = '甲桌' if item.desk == 'a' else '乙桌'
        options = escape(','.join(item.option_ids))
        rows.append(f'''<tr data-evidence="{escape(item.card_id)}" data-hint="{escape(item.hint_id)}"
 data-options="{options}" data-display="{escape(item.display_id)}" data-desk="{item.desk}">
<td>{desk}</td><td>{escape(item.card_id)}</td><td>{escape(item.hint_label)}</td>
<td>{options}</td><td>{escape(item.display_id)}</td></tr>''')
    table = '<p>本轮没有实际出示。</p>'
    if rows:
        table = ('<table><thead><tr><th>提示桌</th><th>原牌</th><th>提示</th><th>选项</th>'
                 '<th>原出示号</th></tr></thead><tbody>' + ''.join(rows) + '</tbody></table>')
    return f'''<h1>课堂复盘</h1>
<p>复盘号 <a href="/review?number={review.review_id}" data-review="{review.review_id}">{review.review_id}</a></p>
<p>轮次号 <code data-round="{snapshot.round_id}">{snapshot.round_id}</code> · 揭晓号 {snapshot.reveal_id}</p>
{table}{render_review_lookup()}'''


def submit_review_form(conn, fields):
    return render_review_page(review_round(conn, field(fields, 'round')))
