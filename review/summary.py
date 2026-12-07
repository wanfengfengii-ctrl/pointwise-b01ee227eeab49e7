from dataclasses import dataclass

from author.versions import QuestionVersions
from review.evidence import EvidenceItem, collect_display_evidence, collect_pair_evidence
from pair.teacher_store import PairRoundStore


@dataclass(frozen=True)
class ReviewSnapshot:
    round_id: str
    version_id: str
    reveal_id: str
    displays: tuple[EvidenceItem, ...]
    kind: str = 'normal'


def build_review_snapshot(conn, round_):
    pair_store = PairRoundStore(conn)
    if pair_store.is_pair_round(round_.round_id):
        pair_store.require_collected(round_.round_id)
        version = QuestionVersions(conn).get(round_.version_id)
        items = collect_pair_evidence(conn, round_.round_id, version)
        return ReviewSnapshot(round_.round_id, round_.version_id, round_.reveal_id, items, 'pair')
    return ReviewSnapshot(round_.round_id, round_.version_id, round_.reveal_id,
                          collect_display_evidence(conn, round_.round_id))
