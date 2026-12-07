from dataclasses import dataclass

from issue.exchange import DeskOutcome, GrantOffer, decode_exchange_message, encode_exchange_message
from lesson.core import Problem, write_transaction


@dataclass(frozen=True)
class DeskCard:
    round_id: str
    card_id: str
    offer: GrantOffer | None
    outcome: DeskOutcome | None


class DeskLedger:
    def __init__(self, conn, desk):
        self.conn = conn
        self.desk = desk

    def initialize(self):
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS desk_identity (
                singleton INTEGER PRIMARY KEY CHECK(singleton = 1), desk TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS desk_cards (
                round_id TEXT NOT NULL, card_id TEXT NOT NULL, offer TEXT,
                outcome TEXT, display_id TEXT UNIQUE,
                CHECK(offer IS NOT NULL OR outcome IS NOT NULL),
                PRIMARY KEY(round_id, card_id)
            );
            CREATE TABLE IF NOT EXISTS show_requests (
                request_id TEXT PRIMARY KEY, round_id TEXT NOT NULL,
                card_id TEXT NOT NULL, hint_id TEXT NOT NULL,
                FOREIGN KEY(round_id, card_id) REFERENCES desk_cards(round_id, card_id)
            );
        ''')
        with self.transaction():
            self.conn.execute('INSERT OR IGNORE INTO desk_identity VALUES (1, ?)', (self.desk,))
            row = self.conn.execute('SELECT desk FROM desk_identity WHERE singleton = 1').fetchone()
            if row['desk'] != self.desk:
                raise Problem('wrong-desk', '这份存储属于另一提示桌。', 409)

    def transaction(self):
        return write_transaction(self.conn)

    @staticmethod
    def _card(row):
        offer = decode_exchange_message(row['offer'], GrantOffer) if row['offer'] else None
        outcome = decode_exchange_message(row['outcome'], DeskOutcome) if row['outcome'] else None
        return DeskCard(row['round_id'], row['card_id'], offer, outcome)

    def get_card(self, round_id, card_id):
        row = self.conn.execute('SELECT * FROM desk_cards WHERE round_id = ? AND card_id = ?',
                                (round_id, card_id)).fetchone()
        return self._card(row) if row is not None else None

    def list_cards(self, round_id=None):
        if round_id:
            rows = self.conn.execute('SELECT * FROM desk_cards WHERE round_id = ? ORDER BY rowid',
                                     (round_id,))
        else:
            rows = self.conn.execute('SELECT * FROM desk_cards ORDER BY rowid')
        return tuple(self._card(row) for row in rows)

    def store_received(self, offer):
        if offer.desk != self.desk:
            raise Problem('wrong-desk', '原牌未分配给本桌。', 409)
        card = self.get_card(offer.round_id, offer.card_id)
        if card is not None:
            if card.offer is not None and card.offer != offer:
                raise Problem('offer-changed', '重复领到的牌快照与原领存不符。', 409)
            return card
        self.conn.execute('INSERT INTO desk_cards(round_id, card_id, offer) VALUES (?, ?, ?)',
                          (offer.round_id, offer.card_id, encode_exchange_message(offer)))
        return self.get_card(offer.round_id, offer.card_id)

    def store_outcome(self, outcome):
        if outcome.desk != self.desk:
            raise Problem('wrong-desk', '结局不属于本桌。', 409)
        encoded = encode_exchange_message(outcome)
        result = self.conn.execute('''
            INSERT INTO desk_cards(round_id, card_id, outcome, display_id) VALUES (?, ?, ?, ?)
            ON CONFLICT(round_id, card_id) DO UPDATE SET
                outcome = excluded.outcome, display_id = excluded.display_id
            WHERE desk_cards.outcome IS NULL
        ''', (outcome.round_id, outcome.card_id, encoded, outcome.display_id))
        if result.rowcount == 0:
            current = self.get_card(outcome.round_id, outcome.card_id)
            if current.outcome != outcome:
                raise Problem('terminal-card', '原牌已经有其他正式结局。', 409)
        return outcome

    def find_display(self, display_id):
        row = self.conn.execute('SELECT * FROM desk_cards WHERE display_id = ?', (display_id,)).fetchone()
        return self._card(row) if row is not None else None

    def get_show_request(self, request_id):
        row = self.conn.execute('SELECT round_id, card_id, hint_id FROM show_requests WHERE request_id = ?',
                                (request_id,)).fetchone()
        return tuple(row) if row is not None else None

    def store_show_request(self, request_id, round_id, card_id, hint_id):
        self.conn.execute('INSERT INTO show_requests VALUES (?, ?, ?, ?)',
                          (request_id, round_id, card_id, hint_id))
