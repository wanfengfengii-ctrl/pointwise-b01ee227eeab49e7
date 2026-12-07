from dataclasses import asdict, dataclass
import json

from author.hints import Hint
from author.options import Option
from lesson.core import Problem, new_id, write_transaction


@dataclass(frozen=True)
class QuestionVersion:
    version_id: str
    draft_key: str
    prompt: str
    options: tuple[Option, ...]
    correct_id: str
    hints: tuple[Hint, ...]


class QuestionVersions:
    def __init__(self, conn):
        self.conn = conn

    def initialize(self):
        self.conn.executescript('''
            CREATE TABLE IF NOT EXISTS question_drafts (
                draft_key TEXT PRIMARY KEY, submitted TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS question_versions (
                version_id TEXT PRIMARY KEY, draft_key TEXT NOT NULL
                    REFERENCES question_drafts(draft_key), document TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS question_samples (
                sample_key TEXT PRIMARY KEY, version_id TEXT NOT NULL
                    REFERENCES question_versions(version_id)
            );
        ''')

    def _insert_version(self, draft, validated):
        version_id = new_id()
        self.conn.execute('''
            INSERT INTO question_drafts(draft_key, submitted) VALUES (?, ?)
            ON CONFLICT(draft_key) DO UPDATE SET submitted = excluded.submitted
        ''', (validated.draft_key, json.dumps(asdict(draft), ensure_ascii=False)))
        self.conn.execute('INSERT INTO question_versions VALUES (?, ?, ?)',
                          (version_id, validated.draft_key,
                           json.dumps(asdict(validated), ensure_ascii=False)))
        return version_id

    def save(self, draft, validated):
        with write_transaction(self.conn):
            return self._insert_version(draft, validated)

    def get(self, version_id):
        row = self.conn.execute('SELECT document FROM question_versions WHERE version_id = ?',
                                (version_id,)).fetchone()
        if row is None:
            raise Problem('unknown-version', '找不到指定的定版。', 404)
        data = json.loads(row['document'])
        options = tuple(Option(item['id'], item['label']) for item in data['options'])
        hints = tuple(Hint(item['id'], item['label'], tuple(item['option_ids']))
                      for item in data['hints'])
        return QuestionVersion(version_id, data['draft_key'], data['prompt'], options,
                               data['correct_id'], hints)

    def sample_version(self, sample_key):
        row = self.conn.execute('SELECT version_id FROM question_samples WHERE sample_key = ?',
                                (sample_key,)).fetchone()
        return row['version_id'] if row else None

    def save_sample_once(self, sample_key, draft, validated):
        with write_transaction(self.conn):
            original = self.sample_version(sample_key)
            if original is not None:
                return original
            version_id = self._insert_version(draft, validated)
            self.conn.execute('INSERT INTO question_samples VALUES (?, ?)', (sample_key, version_id))
            return version_id
