from dataclasses import dataclass
import json

from author.hints import resolve_hints
from author.versions import QuestionVersions
from issue.admission import can_issue
from issue.exchange import DeskOutcome, GrantOffer, decode_exchange_message, encode_exchange_message
from lesson.core import Problem, identifier, new_id, write_transaction
from lesson.rounds import RoundStore, require_discussion


class OutcomeMismatch(Problem):
    def __init__(self):
        super().__init__('outcome-mismatch', '回报与原牌许可或已核回结局不符。', 409)


@dataclass(frozen=True)
class Grant:
    offer: GrantOffer
    state: str
    outcome: DeskOutcome | None


class GrantRegister:
    def __init__(self, conn):
        self.conn = conn

    def initialize(self):
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS grants (
                sequence INTEGER PRIMARY KEY, card_id TEXT NOT NULL UNIQUE,
                round_id TEXT NOT NULL REFERENCES rounds(round_id), offer TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('open', 'pending', 'shown', 'unused')),
                outcome TEXT,
                CHECK((state IN ('shown', 'unused')) = (outcome IS NOT NULL))
            );
            CREATE INDEX IF NOT EXISTS grants_by_round ON grants(round_id, sequence);
            CREATE TABLE IF NOT EXISTS issue_requests (
                request_id TEXT PRIMARY KEY, parameters TEXT NOT NULL,
                card_id TEXT REFERENCES grants(card_id)
            );
            CREATE TABLE IF NOT EXISTS return_requests (
                request_id TEXT PRIMARY KEY, card_id TEXT NOT NULL REFERENCES grants(card_id)
            );
        ''')

    @staticmethod
    def _grant(row):
        offer = decode_exchange_message(row['offer'], GrantOffer)
        outcome = decode_exchange_message(row['outcome'], DeskOutcome) if row['outcome'] else None
        return Grant(offer, row['state'], outcome)

    def get_grant(self, card_id):
        row = self.conn.execute('SELECT * FROM grants WHERE card_id = ?', (card_id,)).fetchone()
        if row is None:
            raise Problem('unknown-card', '找不到指定原牌。', 404)
        return self._grant(row)

    def get_offer(self, round_id, desk, card_id):
        offer = self.get_grant(card_id).offer
        if offer.identity != (round_id, desk, card_id):
            raise Problem('unknown-card', '本桌本轮没有这张牌。', 404)
        return offer

    def list_round_grants(self, round_id):
        rows = self.conn.execute('SELECT * FROM grants WHERE round_id = ? ORDER BY sequence', (round_id,))
        return tuple(self._grant(row) for row in rows)

    def _return_card_id(self, request_id):
        row = self.conn.execute('SELECT card_id FROM return_requests WHERE request_id = ?',
                                (request_id,)).fetchone()
        return row['card_id'] if row else None

    def begin_return(self, round_id, card_id, request_id):
        identifier(request_id)
        with write_transaction(self.conn):
            from pair.teacher_store import PairRoundStore
            PairRoundStore(self.conn).require_normal_round(round_id)
            previous = self._return_card_id(request_id)
            if previous is not None:
                original = self.get_grant(previous)
                if (original.offer.round_id, previous) != (round_id, card_id):
                    raise Problem('changed-request', '收牌原号已经绑定另一张牌或轮次。', 409)
                return original
            grant = self.get_grant(card_id)
            if grant.offer.round_id != round_id:
                raise Problem('unknown-card', '本轮没有这张牌。', 404)
            self.conn.execute('INSERT INTO return_requests VALUES (?, ?)', (request_id, card_id))
            if grant.state == 'open':
                self.conn.execute("UPDATE grants SET state = 'pending' WHERE card_id = ?", (card_id,))
            return self.get_grant(card_id)

    def read_return(self, request_id):
        card_id = self._return_card_id(request_id)
        if card_id is None:
            raise Problem('unknown-return', '找不到指定收牌请求。', 404)
        return self.get_grant(card_id)

    def _confirm_outcome(self, grant, outcome, *, can_close_unused):
        if outcome.identity != grant.offer.identity:
            raise OutcomeMismatch()
        if outcome.kind == 'shown':
            hint = next((hint for hint in grant.offer.hints if hint.id == outcome.hint_id), None)
            if (hint is None or hint.option_ids != outcome.option_ids or not outcome.display_id):
                raise OutcomeMismatch()
        elif (outcome.kind != 'unused' or not can_close_unused or outcome.hint_id is not None
              or outcome.option_ids or outcome.display_id is not None):
            raise OutcomeMismatch()
        if grant.outcome is not None:
            if grant.outcome != outcome:
                raise OutcomeMismatch()
            return grant
        if outcome.kind == 'unused' and grant.state != 'pending':
            raise OutcomeMismatch()
        self.conn.execute('UPDATE grants SET state = ?, outcome = ? WHERE card_id = ?',
                          (outcome.kind, encode_exchange_message(outcome), grant.offer.card_id))
        return Grant(grant.offer, outcome.kind, outcome)

    def apply_return_outcome(self, request_id, outcome):
        with write_transaction(self.conn):
            grant = self.read_return(request_id)
            return self._confirm_outcome(grant, outcome, can_close_unused=True)

    def record_display(self, outcome):
        with write_transaction(self.conn):
            grant = self.get_grant(outcome.card_id)
            return self._confirm_outcome(grant, outcome, can_close_unused=False)

    def has_unsettled_grants(self, round_id):
        return self.conn.execute('''
            SELECT 1 FROM grants WHERE round_id = ? AND state IN ('open', 'pending') LIMIT 1
        ''', (round_id,)).fetchone() is not None

    def confirmed_displays(self, round_id):
        rows = self.conn.execute('''
            SELECT * FROM grants WHERE round_id = ? AND state = 'shown' ORDER BY sequence
        ''', (round_id,))
        return tuple(self._grant(row) for row in rows)


def issue_card(conn, round_id, desk, request_id, hint_ids):
    identifier(request_id)
    selected = sorted({identifier(hint_id) for hint_id in hint_ids})
    parameters = json.dumps([round_id, desk, selected])
    register = GrantRegister(conn)
    with write_transaction(conn):
        previous = conn.execute('SELECT * FROM issue_requests WHERE request_id = ?',
                                (request_id,)).fetchone()
        if previous is not None:
            if previous['parameters'] != parameters:
                raise Problem('changed-request', '发牌原号已绑定不同参数。', 409)
            card_id = previous['card_id']
            return register.get_grant(card_id).offer if card_id else None
        if desk not in ('a', 'b'):
            raise Problem('unknown-desk', '请选择甲桌或乙桌。')
        round_ = require_discussion(RoundStore(conn).get(round_id))
        from pair.teacher_store import PairRoundStore
        PairRoundStore(conn).require_normal_round(round_id)
        version = QuestionVersions(conn).get(round_.version_id)
        hints = resolve_hints(version.hints, selected)
        actual = []
        allowed = []
        for grant in register.list_round_grants(round_id):
            if grant.state == 'shown':
                actual.append(grant.outcome.option_ids)
            elif grant.state in ('open', 'pending'):
                allowed.append(tuple(hint.option_ids for hint in grant.offer.hints))
        allowed.append(tuple(hint.option_ids for hint in hints))
        offer = None
        if can_issue((option.id for option in version.options), actual, allowed):
            offer = GrantOffer(round_id, desk, new_id(), hints)
            conn.execute('''
                INSERT INTO grants(card_id, round_id, offer, state) VALUES (?, ?, ?, 'open')
            ''', (offer.card_id, round_id, encode_exchange_message(offer)))
        conn.execute('INSERT INTO issue_requests VALUES (?, ?, ?)',
                     (request_id, parameters, offer.card_id if offer else None))
        return offer
