from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from pair.messages import (PairCheckRequest, PairCheckStatus, PairDisplay, PairFinalize, PairMenu,
                           decode, encode)


class PairExchangeUnavailable(Exception):
    pass


class PairExchange:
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
            if status == 404 and role == 'teacher' and path.startswith('/pair/wire/menu?'):
                return None
            raise PairExchangeUnavailable(f'Exchange returned HTTP {status}') from error
        except (URLError, OSError) as error:
            raise PairExchangeUnavailable(str(error)) from error

    def fetch_menu(self, round_id, desk):
        query = urlencode({'round': round_id, 'desk': desk})
        payload = self._call('teacher', '/pair/wire/menu?' + query)
        if payload is None:
            return None
        menu = decode(payload, PairMenu)
        if menu.round_id != round_id or menu.desk != desk:
            raise PairExchangeUnavailable('Menu identity differs from the request')
        return menu

    def fetch_peer_menu(self, round_id, desk):
        peer = 'b' if desk == 'a' else 'a'
        query = urlencode({'round': round_id, 'desk': peer})
        try:
            payload = self._call('teacher', '/pair/wire/menu?' + query)
        except PairExchangeUnavailable:
            return None
        if payload is None:
            return None
        menu = decode(payload, PairMenu)
        if menu.round_id != round_id or menu.desk != peer:
            raise PairExchangeUnavailable('Peer menu identity differs')
        return menu

    def check_peer(self, round_id, desk, request_id):
        peer = 'b' if desk == 'a' else 'a'
        body = encode(PairCheckRequest(round_id, peer, request_id)).encode()
        payload = self._call(peer, '/pair/wire/check', body)
        status = decode(payload, PairCheckStatus)
        if status.round_id != round_id or status.desk != peer:
            raise PairExchangeUnavailable('Peer status identity differs')
        return status

    def finalize_peer(self, round_id, desk, request_id, winner_id, compatible):
        peer = 'b' if desk == 'a' else 'a'
        body = encode(PairFinalize(round_id, peer, request_id, winner_id, compatible)).encode()
        payload = self._call(peer, '/pair/wire/finalize', body)
        status = decode(payload, PairCheckStatus)
        if status.round_id != round_id or status.desk != peer:
            raise PairExchangeUnavailable('Peer finalize identity differs')
        return status

    def report_display(self, display):
        body = encode(display).encode()
        self._call('teacher', '/pair/wire/display', body)

    def fetch_display(self, round_id, desk):
        query = urlencode({'round': round_id, 'desk': desk})
        payload = self._call('teacher', '/pair/wire/display?' + query)
        if payload == b'null':
            return None
        display = decode(payload, PairDisplay)
        if display.round_id != round_id or display.desk != desk:
            raise PairExchangeUnavailable('Display identity differs')
        return display
