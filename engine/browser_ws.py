"""DevTools client: a small RFC 6455 WebSocket over a plain socket, and the command and event loop on top of it."""
from __future__ import annotations
import base64, collections, contextlib, hashlib, json, os, socket, struct, time
from urllib.parse import urlsplit

GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
MAX_MESSAGE = 64 * 1024 * 1024  # a full-page screenshot is a few MB; more than this is a fault
QUEUE = 200  # unread events kept for wait(); older ones are dropped
MIN_TIMEOUT = 0.01  # a zero or tiny socket timeout would make the socket non-blocking


class CdpError(Exception):
    """The browser refused a command, went quiet or closed the connection. The text is safe to show."""


class ConnectionLost(CdpError):
    """The window was closed or the connection broke; the check ends with one plain line."""


class Socket:
    """One client connection: masked frames out; fragments, pings and large messages in.

    A read that times out keeps what it already received, so the next read resumes the same frame."""

    def __init__(self, url: str, timeout: float = 10.0) -> None:
        parts = urlsplit(url)
        if parts.scheme != 'ws' or parts.hostname != '127.0.0.1' or not parts.port:  # only this computer's browser
            raise CdpError('the browser address is not on this computer')
        self.buf = bytearray()  # received bytes not yet made into a complete frame
        self.parts: list[bytes] = []  # fragments of a message not yet complete
        self.total = 0
        self.sock: socket.socket | None = None
        try:
            self.sock = socket.create_connection(('127.0.0.1', parts.port), timeout=timeout)
            key = base64.b64encode(os.urandom(16)).decode()
            self.sock.sendall((f'GET {parts.path} HTTP/1.1\r\nHost: 127.0.0.1:{parts.port}\r\nUpgrade: websocket\r\n'
                               f'Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n').encode())
            status, headers = self._handshake()
        except OSError as exc:
            self.close()
            raise CdpError(f'could not reach the browser ({exc.__class__.__name__})') from None
        except CdpError:
            self.close()
            raise
        accept = base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()
        if not status.startswith('HTTP/1.1 101') or headers.get('sec-websocket-accept') != accept:
            self.close()  # a refused handshake must not leave the socket open until garbage collection
            raise CdpError('the browser did not accept the DevTools connection')

    def _fill(self) -> None:
        """One socket read into the buffer; a timeout raises socket.timeout and leaves the buffer as it was."""
        try:
            chunk = self.sock.recv(65536)
        except socket.timeout:
            raise  # the caller decides; the buffer keeps what arrived
        except OSError:
            raise ConnectionLost('the browser closed the DevTools connection') from None
        if not chunk:
            raise ConnectionLost('the browser closed the DevTools connection')
        self.buf += chunk

    def _handshake(self) -> tuple[str, dict]:
        while b'\r\n\r\n' not in self.buf:
            self._fill()
            if len(self.buf) > 65536:
                raise CdpError('the browser sent an oversized reply')
        head, _, rest = bytes(self.buf).partition(b'\r\n\r\n')
        self.buf = bytearray(rest)
        lines = head.decode('latin-1').split('\r\n')
        headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(':') for line in lines[1:])}
        return lines[0], headers

    def _frame(self) -> tuple[int, bool, bytes] | None:
        """The next complete frame, removed from the buffer; None, with nothing removed, while it is incomplete."""
        b = self.buf
        if len(b) < 2:
            return None
        n, head = b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, head = struct.unpack('!H', b[2:4])[0], 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, head = struct.unpack('!Q', b[2:10])[0], 10
        if n > MAX_MESSAGE:
            raise CdpError('a message from the browser is too large')
        if len(b) < head + n:
            return None
        op, fin = b[0] & 0x0F, bool(b[0] & 0x80)
        payload = bytes(b[head:head + n])
        del b[:head + n]
        return op, fin, payload

    def _send(self, op: int, payload: bytes) -> None:
        mask = os.urandom(4)  # clients must mask every frame
        n = len(payload)
        if n < 126:
            size = bytes([0x80 | n])
        elif n < 65536:
            size = bytes([0x80 | 126]) + struct.pack('!H', n)
        else:
            size = bytes([0x80 | 127]) + struct.pack('!Q', n)
        body = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        try:
            self.sock.sendall(bytes([0x80 | op]) + size + mask + body)
        except OSError:  # a send timeout too: the browser is not reading, so the connection is of no use
            raise ConnectionLost('the browser closed the DevTools connection') from None

    def send_text(self, text: str) -> None:
        self._send(0x1, text.encode('utf-8'))

    def recv(self) -> str:
        """The next complete text message: pings are answered; fragments survive a timeout in the middle."""
        while True:
            frame = self._frame()
            if frame is None:
                self._fill()
                continue
            op, fin, payload = frame
            if op == 0x9:
                self._send(0xA, payload)
                continue
            if op == 0xA:
                continue
            if op == 0x8:
                raise ConnectionLost('the browser closed the DevTools connection')
            if op != 0x0:  # a new message starts here; continuation frames (op 0) add to it
                self.parts, self.total = [], 0
            self.parts.append(payload)
            self.total += len(payload)
            if self.total > MAX_MESSAGE:
                raise CdpError('a message from the browser is too large')
            if fin:
                text = b''.join(self.parts).decode('utf-8', errors='replace')
                self.parts, self.total = [], 0
                return text

    def close(self) -> None:
        if self.sock is not None:
            with contextlib.suppress(OSError):
                self.sock.close()


class Cdp:
    """Commands with their replies. Events go to on_event, and the unread ones are kept for wait()."""

    def __init__(self, url: str, deadline: float, on_event=None) -> None:
        self.ws = Socket(url)
        self.deadline = deadline  # monotonic time after which every wait gives up
        self.on_event = on_event
        self.events: collections.deque = collections.deque(maxlen=QUEUE)
        self.next_id = 0

    def send(self, method: str, params: dict | None = None, session: str | None = None) -> int:
        """Send a command without waiting for its reply."""
        self.next_id += 1
        msg = {'id': self.next_id, 'method': method, 'params': params or {}}
        if session:
            msg['sessionId'] = session
        self.ws.send_text(json.dumps(msg))
        return self.next_id

    def call(self, method: str, params: dict | None = None, session: str | None = None, timeout: float = 10.0) -> dict:
        """Send a command and return its result; events that arrive first are handled, not lost."""
        want = self.send(method, params, session)
        try:
            while True:
                msg = self._read(timeout)
                if msg.get('id') == want:
                    if 'error' in msg:
                        raise CdpError((msg['error'] or {}).get('message') or 'the browser refused a command')
                    return msg.get('result') or {}
                self._handle(msg)
        except socket.timeout:
            raise CdpError('the browser did not answer in time') from None

    def wait(self, method: str, session: str | None = None, timeout: float = 10.0) -> dict | None:
        """The params of the next event with this name on this session, or None after timeout seconds."""
        end = time.monotonic() + timeout
        while True:
            for msg in self.events:
                if msg['method'] == method and msg.get('sessionId') == session:
                    self.events.remove(msg)
                    return msg.get('params') or {}
            left = end - time.monotonic()
            if left <= 0:
                return None
            try:
                self._handle(self._read(left))
            except socket.timeout:
                return None

    def pump(self, seconds: float) -> None:
        """Handle incoming messages for a while, so page requests and dialogs are answered during a pause."""
        end = time.monotonic() + seconds
        while end - time.monotonic() > 0:
            try:
                self._handle(self._read(end - time.monotonic()))
            except socket.timeout:
                return

    def forget(self) -> None:
        """Drop the unread events, so a wait after a navigation cannot match an old page's event."""
        self.events.clear()

    def close(self) -> None:
        self.ws.close()

    def _read(self, timeout: float) -> dict:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise CdpError('it took longer than its time limit')
        try:
            self.ws.sock.settimeout(max(min(timeout, left), MIN_TIMEOUT))
        except OSError:
            raise ConnectionLost('the browser closed the DevTools connection') from None
        try:
            return json.loads(self.ws.recv())
        except ValueError:
            raise CdpError('the browser sent a message that could not be read') from None

    def _handle(self, msg: dict) -> None:
        if 'method' not in msg:
            return  # a reply to a command nobody waits for any more
        self.events.append(msg)
        if self.on_event:
            self.on_event(msg)
