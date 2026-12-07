import json
from pathlib import Path

from author.hints import Hint
from author.options import Option
from author.questions import QuestionDraft, validate_question
from author.versions import QuestionVersions
from desk.ledger import DeskLedger
from issue.register import GrantRegister
from lesson.rounds import RoundStore
from pair.desk_ledger import PairDeskLedger
from pair.teacher_store import PairRoundStore
from review.archive import ReviewArchives


_SAMPLE = Path(__file__).resolve().parents[1] / 'samples' / 'evening.json'


def initialize_teacher(conn):
    QuestionVersions(conn).initialize()
    RoundStore(conn).initialize()
    GrantRegister(conn).initialize()
    ReviewArchives(conn).initialize()
    PairRoundStore(conn).initialize()


def initialize_desk(conn, desk):
    DeskLedger(conn, desk).initialize()
    PairDeskLedger(conn, desk).initialize()


def install_sample_question(conn):
    sample = json.loads(_SAMPLE.read_text(encoding='utf-8'))
    versions = QuestionVersions(conn)
    original = versions.sample_version(sample['sample_key'])
    if original is not None:
        return original
    draft = QuestionDraft(
        sample['draft_key'], sample['prompt'],
        tuple(Option(*option) for option in sample['options']), sample['correct_id'],
        tuple(Hint(key, label, tuple(ids)) for key, label, ids in sample['hints']),
    )
    return versions.save_sample_once(sample['sample_key'], draft, validate_question(draft))
