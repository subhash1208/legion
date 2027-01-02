"""The DevTools WebSocket client against a fake browser: handshake, masked frames, fragments, pings and large messages."""
import sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))
from fake_devtools import FakeBrowser, collect, encode, handshake, read_frame, recv_exact  # noqa: E402

from engine import browser_ws  # noqa: E402
from engine.browser_ws import CdpError, Socket  # noqa: E402


class Ws(unittest.TestCase):
    def test_refused_handshake_raises_plain_error(self):
        def refuse(conn, received):
            head = b''
            while b'\r\n\r\n' not in head:
                head += recv_exact(conn, 1)
            conn.sendall(b'HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\n\r\n')
        with FakeBrowser(refuse) as fb, self.assertRaisesRegex(CdpError, 'did not accept'):
            Socket(fb.url)

    def test_refused_handshake_closes_the_socket(self):
        sock = mock.Mock()
        sock.recv.return_value = b'HTTP/1.1 403 Forbidden\r\n\r\n'
        with mock.patch.object(browser_ws.socket, 'create_connection', return_value=sock), self.assertRaises(CdpError):
            Socket('ws://127.0.0.1:9222/devtools/browser/x')
        sock.close.assert_called_once()

    def test_address_off_this_computer_is_refused_before_connecting(self):
        for url in ('ws://example.com:9222/devtools', 'wss://127.0.0.1:9222/x', 'ws://127.0.0.1/x'):
            with self.subTest(url=url), self.assertRaisesRegex(CdpError, 'not on this computer'):
                Socket(url)

    def test_client_frames_are_masked_at_every_length(self):
        with FakeBrowser(collect(3, encode(b'ok'))) as fb:
            ws = Socket(fb.url)
            try:
                for text in ('x' * 5, 'y' * 300, 'z' * 70000):
                    ws.send_text(text)
                self.assertEqual(ws.recv(), 'ok')
            finally:
                ws.close()
        self.assertEqual([(op, fin, masked, len(data)) for op, fin, masked, data in fb.received],
                         [(1, True, True, 5), (1, True, True, 300), (1, True, True, 70000)])
        self.assertEqual(fb.received[2][3], b'z' * 70000)

    def test_fragmented_reply_is_joined(self):
        with FakeBrowser(collect(1, encode(b'hel', fin=False) + encode(b'lo', op=0x0))) as fb:
            ws = Socket(fb.url)
            try:
                ws.send_text('{}')
                self.assertEqual(ws.recv(), 'hello')
            finally:
                ws.close()

    def test_ping_between_fragments_is_answered_and_message_still_joins(self):
        def script(conn, received):
            handshake(conn)
            received.append(read_frame(conn))
            conn.sendall(encode(b'a', fin=False) + encode(b'ping!', op=0x9) + encode(b'b', op=0x0))
            received.append(read_frame(conn))
        with FakeBrowser(script) as fb:
            ws = Socket(fb.url)
            try:
                ws.send_text('{}')
                self.assertEqual(ws.recv(), 'ab')
            finally:
                ws.close()
        self.assertEqual(fb.received[1], (0xA, True, True, b'ping!'))

    def test_large_replies_are_read_whole(self):
        answer = encode(('é' * 40000).encode()) + encode(b'x' * 300)
        with FakeBrowser(collect(1, answer)) as fb:
            ws = Socket(fb.url)
            try:
                ws.send_text('{}')
                self.assertEqual(ws.recv(), 'é' * 40000)
                self.assertEqual(ws.recv(), 'x' * 300)
            finally:
                ws.close()

    def test_message_over_size_limit_is_refused(self):
        with mock.patch.object(browser_ws, 'MAX_MESSAGE', 1000), FakeBrowser(collect(1, encode(b'a' * 2000))) as fb:
            ws = Socket(fb.url)
            try:
                ws.send_text('{}')
                with self.assertRaisesRegex(CdpError, 'too large'):
                    ws.recv()
            finally:
                ws.close()


if __name__ == '__main__':
    unittest.main()
