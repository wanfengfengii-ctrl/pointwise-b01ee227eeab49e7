from dataclasses import dataclass

from author.versions import QuestionVersions
from lesson.core import Problem, new_id, write_transaction


@dataclass(frozen=True)
class Round:
    round_id: str
    version_id: str
    phase: str
    reveal_id: str | None


class RoundStore:
    def __init__(self, conn):
        self.conn = conn

    def initialize(self):
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS rounds (
                round_id TEXT PRIMARY KEY,
                version_id TEXT NOT NULL REFERENCES question_versions(version_id),
                phase TEXT NOT NULL CHECK(phase IN ('discussion', 'revealed')),
                reveal_id TEXT UNIQUE,
                CHECK((phase = 'revealed') = (reveal_id IS NOT NULL))
            );
        ''')

    def get(self, round_id):
        row = self.conn.execute('SELECT * FROM rounds WHERE round_id = ?', (round_id,)).fetchone()
        if row is None:
            raise Problem('unknown-round', '找不到指定轮次。', 404)
        return Round(row['round_id'], row['version_id'], row['phase'], row['reveal_id'])

    def mark_revealed(self, round_id, reveal_id):
        return self.conn.execute('''
            UPDATE rounds SET phase = 'revealed', reveal_id = ?
            WHERE round_id = ? AND phase = 'discussion'
        ''', (reveal_id, round_id)).rowcount == 1


def open_round(conn, version_id):
    with write_transaction(conn):
        QuestionVersions(conn).get(version_id)
        round_id = new_id()
        conn.execute("INSERT INTO rounds VALUES (?, ?, 'discussion', NULL)", (round_id, version_id))
        return Round(round_id, version_id, 'discussion', None)


def require_discussion(round_):
    if round_.phase != 'discussion':
        raise Problem('round-revealed', '本轮已揭晓，不能再发牌。', 409)
    return round_
