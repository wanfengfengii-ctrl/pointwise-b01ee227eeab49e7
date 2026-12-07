from dataclasses import asdict, dataclass
import json

from lesson.core import Problem, new_id, write_transaction
from lesson.rounds import RoundStore
from review.evidence import EvidenceItem
from review.summary import ReviewSnapshot, build_review_snapshot


@dataclass(frozen=True)
class SealedReview:
    review_id: str
    snapshot: ReviewSnapshot


class ReviewArchives:
    def __init__(self, conn):
        self.conn = conn

    def initialize(self):
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS review_archives (
                review_id TEXT PRIMARY KEY, round_id TEXT NOT NULL UNIQUE REFERENCES rounds(round_id),
                snapshot TEXT NOT NULL
            );
        ''')

    @staticmethod
    def _read_row(row):
        raw = json.loads(row['snapshot'])
        items = tuple(EvidenceItem(item['card_id'], item['desk'], item['hint_id'], item['hint_label'],
                                   tuple(item['option_ids']), item['display_id'])
                      for item in raw['displays'])
        snapshot = ReviewSnapshot(raw['round_id'], raw['version_id'], raw['reveal_id'], items,
                                  raw.get('kind', 'normal'))
        return SealedReview(row['review_id'], snapshot)

    def seal(self, round_id):
        with write_transaction(self.conn):
            round_ = RoundStore(self.conn).get(round_id)
            if round_.phase != 'revealed':
                raise Problem('review-before-reveal', '揭晓后才可封存复盘。', 409)
            row = self.conn.execute('SELECT * FROM review_archives WHERE round_id = ?', (round_id,)).fetchone()
            if row is not None:
                return self._read_row(row)
            snapshot = build_review_snapshot(self.conn, round_)
            review_id = new_id()
            self.conn.execute('INSERT INTO review_archives VALUES (?, ?, ?)',
                              (review_id, round_id, json.dumps(asdict(snapshot), ensure_ascii=False)))
            return SealedReview(review_id, snapshot)

    def get(self, review_id):
        row = self.conn.execute('SELECT * FROM review_archives WHERE review_id = ?', (review_id,)).fetchone()
        if row is None:
            raise Problem('unknown-review', '找不到指定复盘号。', 404)
        return self._read_row(row)


def review_round(conn, round_id):
    return ReviewArchives(conn).seal(round_id)
