import json

from author.versions import QuestionVersions
from lesson.core import Problem, new_id, write_transaction
from lesson.rounds import RoundStore
from pair.compatibility import validate_menus
from pair.messages import PairDisplay, PairMenu, decode, encode


class PairRoundStore:
    def __init__(self, conn):
        self.conn = conn

    def initialize(self):
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS pair_rounds (
                round_id TEXT PRIMARY KEY REFERENCES rounds(round_id),
                menu_a TEXT NOT NULL,
                menu_b TEXT NOT NULL,
                collected INTEGER NOT NULL DEFAULT 0,
                CHECK(collected IN (0, 1))
            );
            CREATE TABLE IF NOT EXISTS pair_displays (
                round_id TEXT NOT NULL,
                desk TEXT NOT NULL,
                request_id TEXT NOT NULL,
                hint_id TEXT NOT NULL,
                option_ids TEXT NOT NULL,
                display_id TEXT NOT NULL,
                PRIMARY KEY(round_id, desk)
            );
        ''')

    def is_pair_round(self, round_id):
        row = self.conn.execute('SELECT 1 FROM pair_rounds WHERE round_id = ?', (round_id,)).fetchone()
        return row is not None

    def require_pair_round(self, round_id):
        if not self.is_pair_round(round_id):
            raise Problem('not-pair-round', '该轮次不是双桌选号轮。', 409)

    def require_normal_round(self, round_id):
        if self.is_pair_round(round_id):
            raise Problem('pair-round-rejected', '双桌选号轮不办理普通发收牌。', 409)

    def open_pair_round(self, version_id, a_hint_ids, b_hint_ids):
        with write_transaction(self.conn):
            version = QuestionVersions(self.conn).get(version_id)
            menu_a, menu_b = validate_menus(version, a_hint_ids, b_hint_ids)
            round_id = new_id()
            self.conn.execute("INSERT INTO rounds VALUES (?, ?, 'discussion', NULL)",
                              (round_id, version_id))
            self.conn.execute('INSERT INTO pair_rounds(round_id, menu_a, menu_b) VALUES (?, ?, ?)',
                              (round_id,
                               encode(PairMenu(round_id, 'a', menu_a)),
                               encode(PairMenu(round_id, 'b', menu_b))))
            return RoundStore(self.conn).get(round_id), menu_a, menu_b

    def get_menu(self, round_id, desk):
        if desk not in ('a', 'b'):
            raise Problem('unknown-desk', '请选择甲桌或乙桌。')
        row = self.conn.execute('SELECT menu_a, menu_b FROM pair_rounds WHERE round_id = ?',
                                (round_id,)).fetchone()
        if row is None:
            raise Problem('unknown-pair-round', '找不到指定双桌轮次。', 404)
        return decode(row['menu_a'] if desk == 'a' else row['menu_b'], PairMenu)

    def list_displays(self, round_id):
        rows = self.conn.execute(
            'SELECT * FROM pair_displays WHERE round_id = ? ORDER BY desk', (round_id,))
        result = {}
        for row in rows:
            result[row['desk']] = PairDisplay(
                row['round_id'], row['desk'], row['request_id'], row['hint_id'],
                tuple(json.loads(row['option_ids'])), row['display_id'])
        return result

    def is_collected(self, round_id):
        row = self.conn.execute('SELECT collected FROM pair_rounds WHERE round_id = ?',
                                (round_id,)).fetchone()
        if row is None:
            raise Problem('unknown-pair-round', '找不到指定双桌轮次。', 404)
        return bool(row['collected'])

    def require_collected(self, round_id):
        if not self.is_collected(round_id):
            raise Problem('pair-not-collected', '两桌相容原执尚未核齐，不能揭晓或封存。', 409)

    def record_display(self, display):
        with write_transaction(self.conn):
            self.require_pair_round(display.round_id)
            existing = self.conn.execute(
                'SELECT display_id FROM pair_displays WHERE round_id = ? AND desk = ?',
                (display.round_id, display.desk)).fetchone()
            if existing is not None:
                if existing['display_id'] != display.display_id:
                    raise Problem('conflicting-pair-display', '该桌已有不同的实际出示。', 409)
                return
            self.conn.execute('''
                INSERT INTO pair_displays
                    (round_id, desk, request_id, hint_id, option_ids, display_id)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (display.round_id, display.desk, display.request_id, display.hint_id,
                  json.dumps(list(display.option_ids), ensure_ascii=False), display.display_id))

    def mark_collected(self, round_id):
        with write_transaction(self.conn):
            self.require_pair_round(round_id)
            displays = self.list_displays(round_id)
            if set(displays) != {'a', 'b'}:
                return False
            self.conn.execute('UPDATE pair_rounds SET collected = 1 WHERE round_id = ?', (round_id,))
            return True
