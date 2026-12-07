from dataclasses import asdict, dataclass
from http.client import HTTPException
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from author.hints import Hint


@dataclass(frozen=True)
class GrantOffer:
    round_id: str
    desk: str
    card_id: str
    hints: tuple[Hint, ...]

    @property
    def identity(self):
        return self.round_id, self.desk, self.card_id


@dataclass(frozen=True)
class DeskOutcome:
    round_id: str
    desk: str
    card_id: str
    kind: str
    hint_id: str | None = None
    option_ids: tuple[str, ...] = ()
    display_id: str | None = None

    @property
    def identity(self):
        return self.round_id, self.desk, self.card_id


class ExchangeUnavailable(Exception):
    pass


def encode_exchange_message(message):
    return json.dumps(asdict(message), ensure_ascii=False)


def _nonempty_text(value):
    if not isinstance(value, str) or not value:
        raise ValueError('Expected nonempty text')
    return value


def _option_ids(items):
    if not isinstance(items, list):
        raise ValueError('Expected an option array')
    result = tuple(_nonempty_text(item) for item in items)
    if len(set(result)) != len(result):
        raise ValueError('Repeated option')
    return result


def decode_exchange_message(payload, message_type):
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError('Expected an exchange object')
    identity = tuple(_nonempty_text(data[name]) for name in ('round_id', 'desk', 'card_id'))
    if identity[1] not in ('a', 'b'):
        raise ValueError('Unknown desk')
    if message_type is GrantOffer:
        raw_hints = data['hints']
        if not isinstance(raw_hints, list) or not raw_hints:
            raise ValueError('Expected granted hints')
        hints = []
        for item in raw_hints:
            if not isinstance(item, dict):
                raise ValueError('Expected a hint object')
            hint = Hint(_nonempty_text(item['id']), _nonempty_text(item['label']),
                        _option_ids(item['option_ids']))
            if not hint.option_ids:
                raise ValueError('Empty hint')
            hints.append(hint)
        if len({hint.id for hint in hints}) != len(hints):
            raise ValueError('Repeated hint')
        return GrantOffer(*identity, tuple(hints))
    if message_type is DeskOutcome:
        kind = data['kind']
        hint_id = data['hint_id']
        options = _option_ids(data['option_ids'])
        display_id = data['display_id']
        if kind == 'shown' and options:
            return DeskOutcome(*identity, kind, _nonempty_text(hint_id), options,
                               _nonempty_text(display_id))
        if kind == 'unused' and hint_id is None and display_id is None and not options:
            return DeskOutcome(*identity, kind)
        raise ValueError('Invalid terminal outcome')
    raise TypeError('Unknown exchange message type')


class ClassroomExchange:
    def __init__(self, addresses, timeout=5):
        self.addresses = addresses
        self.timeout = timeout

    def _call(self, role, path, body=None):
        headers = {'Content-Type': 'application/json'} if body is not None else {}
        req = Request(self.addresses[role] + path, data=body, headers=headers)
        try:
            with urlopen(req, timeout=self.timeout) as response:
                return response.read()
        except HTTPError as error:
            status = error.code
            error.close()
            if status == 404 and role == 'teacher' and path.startswith('/wire/offer?'):
                return None
            raise ExchangeUnavailable(f'Exchange returned HTTP {status}') from error
        except (URLError, OSError, HTTPException) as error:
            raise ExchangeUnavailable(str(error)) from error

    def fetch_offer(self, round_id, desk, card_id):
        query = urlencode({'round': round_id, 'desk': desk, 'card': card_id})
        payload = self._call('teacher', '/wire/offer?' + query)
        if payload is None:
            return None
        try:
            offer = decode_exchange_message(payload, GrantOffer)
            if offer.identity != (round_id, desk, card_id):
                raise ValueError('Offer identity differs from the request')
            return offer
        except (ValueError, TypeError, KeyError) as error:
            raise ExchangeUnavailable('Invalid offer response') from error

    def request_return(self, identity, request_id):
        round_id, desk, card_id = identity
        body = json.dumps({'round': round_id, 'desk': desk, 'card': card_id, 'request': request_id})
        payload = self._call(desk, '/wire/return', body.encode())
        try:
            receipt = json.loads(payload)
            if receipt['request'] != request_id:
                raise ValueError('Receipt belongs to a different request')
            outcome = decode_exchange_message(json.dumps(receipt['outcome']), DeskOutcome)
            if outcome.identity != identity:
                raise ValueError('Outcome belongs to a different card')
            return outcome
        except (ValueError, TypeError, KeyError) as error:
            raise ExchangeUnavailable('Invalid return receipt') from error

    def report_display(self, outcome):
        body = encode_exchange_message(outcome).encode()
        self._call('teacher', '/wire/display', body)
