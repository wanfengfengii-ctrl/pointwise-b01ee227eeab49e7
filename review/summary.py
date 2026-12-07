from dataclasses import dataclass

from review.evidence import EvidenceItem, collect_display_evidence


@dataclass(frozen=True)
class ReviewSnapshot:
    round_id: str
    version_id: str
    reveal_id: str
    displays: tuple[EvidenceItem, ...]


def build_review_snapshot(conn, round_):
    return ReviewSnapshot(round_.round_id, round_.version_id, round_.reveal_id,
                          collect_display_evidence(conn, round_.round_id))
