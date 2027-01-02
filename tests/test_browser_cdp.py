"""The command layer over the DevTools socket: split replies, pauses, events, stale replies, pings, close, timeouts and deadlines."""
import sys, time, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from fake_devtools import (FakeBrowser, encode, handshake, one_command, only_handshake, paused_reply,  # noqa: E402
                           read_frame, reply)

from engine.browser_ws import Cdp, CdpError  # noqa: E402


def cdp_for(fb, seconds=10, **kwargs):
    return Cdp(fb.url, time.monotonic() + seconds, **kwargs)


class CdpCommands(unittest.TestCase):
    def test_pause_inside_header_keeps_the_stream_in_step(self):
        with FakeBrowser(paused_reply(1)) as fb:
            cdp = cdp_for(fb)
            try:
                with self.assertRaises(CdpError):
                    cdp.call('A', timeout=0.2)
                self.assertEqual(cdp.call('B', timeout=5), {'v': 'B'})
            finally:
                cdp.close()

    def test_pause_after_header_keeps_the_stream_in_step(self):
        with FakeBrowser(paused_reply(2)) as fb:
            cdp = cdp_for(fb)
            try:
                with self.assertRaises(CdpError):
                    cdp.call('A', timeout=0.2)
                self.assertEqual(cdp.call('B', timeout=5), {'v': 'B'})
            finally:
                cdp.close()

    def test_zero_timeout_raises_plain_error(self):
        with FakeBrowser(one_command(b'')) as fb:
            cdp = cdp_for(fb)
            try:
                with self.assertRaisesRegex(CdpError, 'did not answer in time'):
                    cdp.call('A', timeout=0)
            finally:
                cdp.close()

    def test_event_before_reply_is_kept_for_wait(self):
        answer = reply({'method': 'Page.loadEventFired', 'sessionId': 's1', 'params': {'timestamp': 1}}) + reply({'id': 1, 'result': {'x': 1}})
        seen = []
        with FakeBrowser(one_command(answer)) as fb:
            cdp = cdp_for(fb, on_event=seen.append)
            try:
                self.assertEqual(cdp.call('Page.enable', session='s1'), {'x': 1})
                self.assertEqual(cdp.wait('Page.loadEventFired', 's1', timeout=1), {'timestamp': 1})
            finally:
                cdp.close()
        self.assertEqual([m['method'] for m in seen], ['Page.loadEventFired'])

    def test_stale_reply_is_ignored_and_error_reply_is_plain(self):
        answer = reply({'id': 99, 'result': {}}) + reply({'id': 1, 'error': {'message': 'No such target'}})
        with FakeBrowser(one_command(answer)) as fb:
            cdp = cdp_for(fb)
            try:
                with self.assertRaisesRegex(CdpError, 'No such target'):
                    cdp.call('Target.attachToTarget')
            finally:
                cdp.close()

    def test_ping_before_reply_gets_a_pong(self):
        def script(conn, received):
            handshake(conn)
            received.append(read_frame(conn))
            conn.sendall(encode(b'p', op=0x9) + reply({'id': 1, 'result': {'ok': True}}))
            received.append(read_frame(conn))
        with FakeBrowser(script) as fb:
            cdp = cdp_for(fb)
            try:
                self.assertEqual(cdp.call('Browser.getVersion'), {'ok': True})
            finally:
                cdp.close()
        self.assertEqual(fb.received[1], (0xA, True, True, b'p'))

    def test_close_frame_or_dropped_connection_raises_plain_error(self):
        def drop(conn, received):
            handshake(conn)
            received.append(read_frame(conn))  # then the connection ends
        for name, script in (('close frame', one_command(encode(b'\x03\xe8', op=0x8))), ('dropped', drop)):
            with self.subTest(case=name), FakeBrowser(script) as fb:
                cdp = cdp_for(fb)
                try:
                    with self.assertRaisesRegex(CdpError, 'closed the DevTools connection'):
                        cdp.call('Page.enable')
                finally:
                    cdp.close()

    def test_silent_browser_times_out_in_plain_words(self):
        with FakeBrowser(one_command(b'')) as fb:
            cdp = cdp_for(fb)
            try:
                with self.assertRaisesRegex(CdpError, 'did not answer in time'):
                    cdp.call('Page.enable', timeout=0.2)
            finally:
                cdp.close()

    def test_passed_deadline_stops_every_wait(self):
        with FakeBrowser(only_handshake) as fb:
            cdp = cdp_for(fb, seconds=-1)
            try:
                with self.assertRaisesRegex(CdpError, 'longer than its time limit'):
                    cdp.call('Page.enable')
            finally:
                cdp.close()

    def test_wait_returns_none_when_no_event_comes(self):
        with FakeBrowser(only_handshake) as fb:
            cdp = cdp_for(fb)
            try:
                self.assertIsNone(cdp.wait('Page.loadEventFired', 's1', timeout=0.1))
            finally:
                cdp.close()


if __name__ == '__main__':
    unittest.main()
