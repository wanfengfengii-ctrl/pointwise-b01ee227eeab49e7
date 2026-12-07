import json

from lesson.core import Problem, new_id, write_transaction
from pair.messages import PairMenu, decode, encode


class PairDeskLedger:
    def __init__(self, conn, desk):
        self.conn = conn
        self.desk = desk

    def initialize(self):
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS pair_menus (
                round_id TEXT PRIMARY KEY,
                desk TEXT NOT NULL,
                menu TEXT NOT NULL,
                peer_menu TEXT,
                CHECK(desk IN ('a', 'b'))
            );
            CREATE TABLE IF NOT EXISTS pair_requests (
                request_id TEXT PRIMARY KEY,
                round_id TEXT NOT NULL,
                hint_id TEXT NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('pending', 'shown', 'refused')),
                display_id TEXT,
                option_ids TEXT,
                reason TEXT,
                FOREIGN KEY(round_id) REFERENCES pair_menus(round_id)
            );
        ''')

    def transaction(self):
        return write_transaction(self.conn)

    def known_rounds(self):
        rows = self.conn.execute('SELECT round_id FROM pair_menus ORDER BY rowid')
        return tuple(row['round_id'] for row in rows)

    def get_menu(self, round_id):
        row = self.conn.execute('SELECT menu, desk FROM pair_menus WHERE round_id = ?',
                                (round_id,)).fetchone()
        if row is None:
            return None
        if row['desk'] != self.desk:
            raise Problem('wrong-desk', '这份双桌菜单属于另一提示桌。', 409)
        return decode(row['menu'], PairMenu)

    def require_menu(self, round_id):
        menu = self.get_menu(round_id)
        if menu is None:
            raise Problem('unknown-pair-round', '本桌尚未领取该双桌轮次的菜单。', 404)
        return menu

    def store_menu(self, menu, peer_menu=None):
        if menu.desk != self.desk:
            raise Problem('wrong-desk', '双桌菜单未分配给本桌。', 409)
        encoded_peer = encode(peer_menu) if peer_menu is not None else None
        with self.transaction():
            row = self.conn.execute('SELECT menu, peer_menu FROM pair_menus WHERE round_id = ?',
                                    (menu.round_id,)).fetchone()
            if row is not None:
                existing = decode(row['menu'], PairMenu)
                if existing != menu:
                    raise Problem('menu-changed', '重复领回的双桌菜单与原领存不符。', 409)
                if encoded_peer is not None and row['peer_menu'] is None:
                    self.conn.execute('UPDATE pair_menus SET peer_menu = ? WHERE round_id = ?',
                                      (encoded_peer, menu.round_id))
                return existing
            self.conn.execute('INSERT INTO pair_menus(round_id, desk, menu, peer_menu) VALUES (?, ?, ?, ?)',
                              (menu.round_id, self.desk, encode(menu), encoded_peer))
        return self.get_menu(menu.round_id)

    def get_peer_menu(self, round_id):
        row = self.conn.execute('SELECT peer_menu FROM pair_menus WHERE round_id = ?',
                                (round_id,)).fetchone()
        if row is None or row['peer_menu'] is None:
            return None
        return decode(row['peer_menu'], PairMenu)

    def get_request(self, request_id):
        row = self.conn.execute('SELECT * FROM pair_requests WHERE request_id = ?',
                                (request_id,)).fetchone()
        if row is None:
            return None
        return {
            'request_id': row['request_id'], 'round_id': row['round_id'],
            'hint_id': row['hint_id'], 'state': row['state'],
            'display_id': row['display_id'],
            'option_ids': tuple(json.loads(row['option_ids'])) if row['option_ids'] else (),
            'reason': row['reason'],
        }

    def list_round_requests(self, round_id):
        rows = self.conn.execute(
            'SELECT * FROM pair_requests WHERE round_id = ? ORDER BY rowid', (round_id,))
        return tuple(self._request_dict(row) for row in rows)

    @staticmethod
    def _request_dict(row):
        return {
            'request_id': row['request_id'], 'round_id': row['round_id'],
            'hint_id': row['hint_id'], 'state': row['state'],
            'display_id': row['display_id'],
            'option_ids': tuple(json.loads(row['option_ids'])) if row['option_ids'] else (),
            'reason': row['reason'],
        }

    def active_request(self, round_id):
        row = self.conn.execute(
            "SELECT * FROM pair_requests WHERE round_id = ? AND state = 'pending' ORDER BY rowid",
            (round_id,)).fetchone()
        return self._request_dict(row) if row is not None else None

    def shown_request(self, round_id):
        row = self.conn.execute(
            "SELECT * FROM pair_requests WHERE round_id = ? AND state = 'shown' ORDER BY rowid",
            (round_id,)).fetchone()
        return self._request_dict(row) if row is not None else None

    def insert_pending(self, request_id, round_id, hint_id):
        self.conn.execute(
            "INSERT INTO pair_requests(request_id, round_id, hint_id, state) VALUES (?, ?, ?, 'pending')",
            (request_id, round_id, hint_id))

    def mark_shown(self, request_id, display_id, option_ids):
        self.conn.execute('''
            UPDATE pair_requests SET state = 'shown', display_id = ?, option_ids = ?
            WHERE request_id = ? AND state = 'pending'
        ''', (display_id, json.dumps(list(option_ids), ensure_ascii=False), request_id))

    def mark_refused(self, request_id, reason):
        self.conn.execute(
            "UPDATE pair_requests SET state = 'refused', reason = ? WHERE request_id = ? AND state = 'pending'",
            (reason, request_id))

    def find_display(self, display_id):
        row = self.conn.execute(
            "SELECT * FROM pair_requests WHERE display_id = ? AND state = 'shown'",
            (display_id,)).fetchone()
        return self._request_dict(row) if row is not None else None

    def new_display_id(self):
        return new_id()
