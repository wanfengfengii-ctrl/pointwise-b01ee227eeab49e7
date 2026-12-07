from dataclasses import dataclass

from author.versions import QuestionVersions
from issue.register import GrantRegister
from lesson.core import Problem, new_id, write_transaction
from lesson.rounds import RoundStore


@dataclass(frozen=True)
class RevealResult:
    round_id: str
    reveal_id: str
    correct_id: str
    correct_label: str


def reveal(conn, round_id):
    rounds = RoundStore(conn)
    with write_transaction(conn):
        round_ = rounds.get(round_id)
        if round_.reveal_id is None:
            if GrantRegister(conn).has_unsettled_grants(round_id):
                raise Problem('unsettled-grants', '仍有可兑现或待核提示牌，请先结清。', 409)
            rounds.mark_revealed(round_id, new_id())
            round_ = rounds.get(round_id)
        version = QuestionVersions(conn).get(round_.version_id)
        label = next(option.label for option in version.options if option.id == version.correct_id)
        return RevealResult(round_id, round_.reveal_id, version.correct_id, label)
