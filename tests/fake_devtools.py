"""A fake browser's DevTools port for the browser tests: a WebSocket server on 127.0.0.1 that runs one script per test."""
import base64, hashlib, json, socket, struct, threading, time

GUID = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'


def recv_exact(conn, n):
    data = b''
    while len(data) < n:
        chunk = conn.recv(n - len(data))
        if not chunk:
            raise ConnectionError('client closed the connection')
        data += chunk
    return data


def handshake(conn):
    """Answer the client's upgrade request the way a browser does."""
    head = b''
    while b'\r\n\r\n' not in head:
        head += recv_exact(conn, 1)
    key = next(line.split(b':', 1)[1].strip() for line in head.split(b'\r\n') if line.lower().startswith(b'sec-websocket-key:'))
    accept = base64.b64encode(hashlib.sha1(key + GUID).digest())
    conn.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n'
                 b'Sec-WebSocket-Accept: ' + accept + b'\r\n\r\n')


def encode(payload: bytes, op=0x1, fin=True) -> bytes:
    """A server frame (never masked), in the length form its size needs."""
    n = len(payload)
    if n < 126:
        size = bytes([n])
    elif n < 65536:
        size = bytes([126]) + struct.pack('!H', n)
    else:
        size = bytes([127]) + struct.pack('!Q', n)
    return bytes([(0x80 if fin else 0) | op]) + size + payload


def read_frame(conn):
    """A client frame as (op, fin, masked, payload), with the mask removed."""
    first, second = recv_exact(conn, 2)
    n = second & 0x7F
    if n == 126:
        n = struct.unpack('!H', recv_exact(conn, 2))[0]
    elif n == 127:
        n = struct.unpack('!Q', recv_exact(conn, 8))[0]
    mask = recv_exact(conn, 4) if second & 0x80 else b'\0\0\0\0'
    data = bytes(b ^ mask[i & 3] for i, b in enumerate(recv_exact(conn, n)))
    return first & 0x0F, bool(first & 0x80), bool(second & 0x80), data


def reply(obj) -> bytes:
    return encode(json.dumps(obj).encode())


class FakeBrowser:
    """The DevTools port of a fake browser: one client, served by script(conn, received) in a thread."""

    def __init__(self, script):
        self.listener = socket.create_server(('127.0.0.1', 0))
        self.listener.settimeout(10)
        self.url = f'ws://127.0.0.1:{self.listener.getsockname()[1]}/devtools/browser/fake'
        self.script, self.received = script, []
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *exc):
        self.thread.join(timeout=10)
        self.listener.close()

    def _serve(self):
        try:
            conn, _ = self.listener.accept()
            with conn:
                conn.settimeout(10)
                self.script(conn, self.received)
        except (OSError, ValueError):  # the client went away; the test reports what it saw
            pass


def collect(count, answer):
    """Read `count` client frames, then send `answer`."""
    def script(conn, received):
        handshake(conn)
        for _ in range(count):
            received.append(read_frame(conn))
        conn.sendall(answer)
    return script


def paused_reply(cut):
    """Reply to the first command in two parts with a pause of 0.6 s between them, cut after `cut` bytes."""
    first = reply({'id': 1, 'result': {'v': 'A'}})

    def script(conn, received):
        handshake(conn)
        received.append(read_frame(conn))
        conn.sendall(first[:cut])
        time.sleep(0.6)
        conn.sendall(first[cut:])
        received.append(read_frame(conn))
        conn.sendall(reply({'id': 2, 'result': {'v': 'B'}}))
    return script


def one_command(answer):
    """Read one client frame, send `answer` (bytes), then wait until the client closes."""
    def script(conn, received):
        handshake(conn)
        received.append(read_frame(conn))
        conn.sendall(answer)
        wait_for_close(conn)
    return script


def only_handshake(conn, received):
    handshake(conn)
    wait_for_close(conn)


def wait_for_close(conn):
    try:
        conn.recv(1)
    except OSError:
        pass
