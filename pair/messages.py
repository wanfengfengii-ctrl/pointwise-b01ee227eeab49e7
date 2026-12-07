from dataclasses import asdict, dataclass
import json

from author.hints import Hint
from lesson.core import Problem, identifier


@dataclass(frozen=True)
class PairMenu:
    round_id: str
    desk: str
    hints: tuple[Hint, ...]


@dataclass(frozen=True)
class PairCheckRequest:
    round_id: str
    desk: str
    request_id: str


@dataclass(frozen=True)
class PairFinalize:
    round_id: str
    desk: str
    request_id: str
    winner_id: str
    compatible: bool


@dataclass(frozen=True)
class PairCheckStatus:
    round_id: str
    desk: str
    request_id: str | None
    state: str  # idle | pending | shown | refused
    hint_id: str | None = None
    option_ids: tuple[str, ...] = ()
    display_id: str | None = None
    reason: str | None = None


@dataclass(frozen=True)
class PairDisplay:
    round_id: str
    desk: str
    request_id: str
    hint_id: str
    option_ids: tuple[str, ...]
    display_id: str


def _text(value, name):
    if not isinstance(value, str) or not value:
        raise ValueError(f'Expected nonempty {name}')
    return value


def _options(items):
    if not isinstance(items, list):
        raise ValueError('Expected an option array')
    result = tuple(_text(item, 'option') for item in items)
    if not result or len(set(result)) != len(result):
        raise ValueError('Invalid option array')
    return result


def _hint(item):
    return Hint(_text(item['id'], 'hint id'), _text(item['label'], 'hint label'),
                _options(item['option_ids']))


def encode(message):
    return json.dumps(asdict(message), ensure_ascii=False)


def _identity(data):
    round_id = identifier(_text(data.get('round_id'), 'round_id'))
    desk = _text(data.get('desk'), 'desk')
    if desk not in ('a', 'b'):
        raise ValueError('Unknown desk')
    return round_id, desk


def decode(payload, message_type):
    try:
        data = json.loads(payload)
        if not isinstance(data, dict):
            raise ValueError('Expected an exchange object')
        round_id, desk = _identity(data)
        if message_type is PairMenu:
            raw = data['hints']
            if not isinstance(raw, list) or not raw:
                raise ValueError('Expected a nonempty menu')
            hints = tuple(_hint(item) for item in raw)
            if len({hint.id for hint in hints}) != len(hints):
                raise ValueError('Repeated hint')
            return PairMenu(round_id, desk, hints)
        if message_type is PairCheckRequest:
            return PairCheckRequest(round_id, desk, identifier(_text(data.get('request_id'), 'request_id')))
        if message_type is PairFinalize:
            winner_id = identifier(_text(data.get('winner_id'), 'winner_id'))
            compatible = data.get('compatible')
            if not isinstance(compatible, bool):
                raise ValueError('compatible must be boolean')
            return PairFinalize(round_id, desk,
                                identifier(_text(data.get('request_id'), 'request_id')),
                                winner_id, compatible)
        if message_type is PairCheckStatus:
            raw_request = data.get('request_id')
            request_id = identifier(raw_request) if raw_request else None
            state = _text(data.get('state'), 'state')
            if state not in ('idle', 'pending', 'shown', 'refused'):
                raise ValueError('Unknown state')
            hint_id = data.get('hint_id')
            display_id = data.get('display_id')
            reason = data.get('reason')
            if state == 'idle':
                if request_id is not None or hint_id is not None or display_id is not None or reason:
                    raise ValueError('Idle status carries no outcome')
                if data.get('option_ids'):
                    raise ValueError('Idle status carries no options')
                return PairCheckStatus(round_id, desk, None, state)
            raw_options = data.get('option_ids', [])
            options = tuple(raw_options) if isinstance(raw_options, list) else ()
            if not all(isinstance(item, str) and item for item in options) or len(set(options)) != len(options):
                raise ValueError('Invalid option array')
            if request_id is None:
                raise ValueError('Non-idle status needs a request id')
            if state == 'shown':
                if not options:
                    raise ValueError('Shown status needs retained options')
                if not isinstance(hint_id, str) or not hint_id:
                    raise ValueError('Shown status needs a hint')
                if not isinstance(display_id, str) or not display_id:
                    raise ValueError('Shown status needs a display id')
                return PairCheckStatus(round_id, desk, request_id, state, hint_id, options, display_id)
            if state == 'pending':
                if display_id is not None or options or reason is not None:
                    raise ValueError('Pending status carries no terminal outcome')
                if not isinstance(hint_id, str) or not hint_id:
                    raise ValueError('Pending status needs its chosen hint')
                return PairCheckStatus(round_id, desk, request_id, state, hint_id)
            if not isinstance(reason, str) or not reason:
                raise ValueError('Refused status needs a reason')
            if hint_id is not None or display_id is not None or options:
                raise ValueError('Refused status carries no display outcome')
            return PairCheckStatus(round_id, desk, request_id, state, None, (), None, reason)
        if message_type is PairDisplay:
            request_id = identifier(_text(data.get('request_id'), 'request_id'))
            hint_id = _text(data.get('hint_id'), 'hint_id')
            display_id = _text(data.get('display_id'), 'display_id')
            return PairDisplay(round_id, desk, request_id, hint_id, _options(data.get('option_ids', [])),
                               display_id)
    except (ValueError, TypeError, KeyError, Problem) as error:
        raise Problem('invalid-message', '交换资料格式无效。') from error
    raise TypeError('Unknown pair message type')
