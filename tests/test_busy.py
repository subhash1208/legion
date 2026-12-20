"""Busy: the moving "Working..." line shown while the installer waits on a slow command."""
import io, sys, time, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from installer.busy import MARKS, TIPS, Busy, busy_factory  # noqa: E402


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class BrokenStream:
    def __init__(self, error):
        self.error, self.calls = error, 0

    def write(self, text):
        self.calls += 1
        raise self.error

    def flush(self):
        pass


def wait_for(predicate, limit=1.0):
    end = time.monotonic() + limit
    while not predicate() and time.monotonic() < end:
        time.sleep(0.005)
    return predicate()


def segments(stream):
    return stream.getvalue().split('\r')[1:]


def last_segment(stream):
    return segments(stream)[-1].rstrip()


class BusyThreadTest(unittest.TestCase):
    def test_busy_shows_working_and_tip_while_waiting(self):
        s = io.StringIO()
        with Busy(s, delay=0, tick=0.01, width=200):
            self.assertTrue(wait_for(lambda: 'Working...' in s.getvalue()))
        self.assertIn('Working... 0s   Tip: ', s.getvalue())

    def test_busy_clears_its_line_on_exit(self):
        s = io.StringIO()
        with Busy(s, delay=0, tick=0.01, width=200):
            wait_for(lambda: 'Working...' in s.getvalue())
        self.assertTrue(s.getvalue().endswith('\r'))

    def test_busy_writes_only_ascii(self):
        s = io.StringIO()
        with Busy(s, delay=0, tick=0.01, width=200):
            wait_for(lambda: 'Working...' in s.getvalue())
        self.assertTrue(s.getvalue().isascii())

    def test_busy_quick_command_draws_nothing(self):
        s = io.StringIO()
        with Busy(s, delay=5, tick=0.01):
            pass
        self.assertEqual(s.getvalue(), '')

    def test_busy_stream_errors_never_escape(self):
        for error in (OSError('closed'), ValueError('closed file')):
            with self.subTest(error=type(error).__name__):
                stream = BrokenStream(error)
                with Busy(stream, delay=0, tick=0.01, width=200):
                    wait_for(lambda: stream.calls > 0)
                self.assertGreater(stream.calls, 0)


class BusyDrawTest(unittest.TestCase):
    def test_tip_changes_every_tip_every_seconds(self):
        clock, s = Clock(), io.StringIO()
        with Busy(s, delay=5, tip_every=5, width=200, clock=clock) as b:
            b._draw(0)
            self.assertIn(TIPS[0], last_segment(s))
            clock.now = 104.9
            b._draw(1)
            self.assertIn(TIPS[0], last_segment(s))
            clock.now = 105.0
            b._draw(2)
            self.assertIn(TIPS[1], last_segment(s))
            clock.now = 150.0
            b._draw(3)
            self.assertIn(TIPS[0], last_segment(s))  # 50s wraps back to the first tip

    def test_draw_shows_whole_seconds_and_mark(self):
        clock, s = Clock(), io.StringIO()
        with Busy(s, delay=5, width=200, clock=clock) as b:
            clock.now = 107.9
            b._draw(1)
            self.assertIn(f'{MARKS[1]} Working... 7s', last_segment(s))

    def test_draw_never_exceeds_width_minus_one(self):
        clock, s = Clock(), io.StringIO()
        with Busy(s, delay=5, width=30, clock=clock) as b:
            clock.now = 100.0 + 12345
            b._draw(0)
        self.assertEqual(len(segments(s)[0]), 29)
        for seg in segments(s):
            self.assertLessEqual(len(seg), 29)

    def test_draw_pads_over_a_longer_previous_line(self):
        clock, s = Clock(), io.StringIO()
        with Busy(s, delay=5, width=200, clock=clock) as b:
            clock.now = 100.0 + 1000
            b._draw(0)
            clock.now = 100.0
            b._draw(1)
        first, second = segments(s)[0], segments(s)[1]
        self.assertEqual(len(second), len(first))


class BusyFactoryTest(unittest.TestCase):
    def test_busy_factory_is_none_when_not_interactive(self):
        self.assertIsNone(busy_factory(io.StringIO(), False))

    def test_busy_factory_builds_busy_on_the_stream_when_interactive(self):
        s = io.StringIO()
        made = busy_factory(s, True)()
        self.assertIsInstance(made, Busy)
        self.assertIsNone(made.thread)
        self.assertIs(made.stream, s)


if __name__ == '__main__':
    unittest.main()
