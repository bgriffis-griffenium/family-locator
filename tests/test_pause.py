"""pause.py on its own: python3 -m unittest discover -s tests -p test_pause.py"""

import importlib.util
import pathlib
import unittest
from datetime import datetime, timezone

_P = pathlib.Path(__file__).resolve().parents[1] / "custom_components" / "clan_radar" / "pause.py"
_spec = importlib.util.spec_from_file_location("pause", _P)
pause = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pause)

LOCAL = datetime(2027, 1, 5, 15, 30, tzinfo=timezone.utc)
NOW = LOCAL.timestamp()


class PauseTest(unittest.TestCase):
    def test_an_hour_ends_by_itself(self):
        m = {}
        pause.start(m, "hour", NOW, LOCAL)
        self.assertTrue(pause.active(m, NOW + 3599))
        self.assertIsNone(pause.active(m, NOW + 3600))

    def test_until_tomorrow_is_the_next_midnight(self):
        m = {}
        pause.start(m, "tomorrow", NOW, LOCAL)
        self.assertEqual(m["pause"]["until"], datetime(2027, 1, 6, tzinfo=timezone.utc).timestamp())

    def test_late_points_from_a_pause_are_refused_after_it(self):
        m = {}
        pause.start(m, "indefinite", NOW, LOCAL)
        self.assertTrue(pause.covered(m, NOW + 100))
        self.assertFalse(pause.covered(m, NOW - 100))  # from before: still theirs to keep
        self.assertTrue(pause.finish(m, NOW + 600))
        self.assertTrue(pause.covered(m, NOW + 100))
        self.assertFalse(pause.covered(m, NOW + 700))

    def test_a_run_out_pause_keeps_its_own_end(self):
        m = {}
        pause.start(m, "hour", NOW, LOCAL)
        pause.finish(m, NOW + 9000)
        self.assertEqual(m["pauses"], [[int(NOW), int(NOW) + 3600]])

    def test_pausing_again_keeps_the_start(self):
        m = {}
        pause.start(m, "hour", NOW, LOCAL)
        pause.start(m, "indefinite", NOW + 60, LOCAL)
        self.assertEqual(m["pause"], {"at": int(NOW), "until": None})

    def test_who_may(self):
        self.assertTrue(pause.may_pause(own=True, kid=False, allowed=False))
        self.assertFalse(pause.may_pause(own=True, kid=True, allowed=False))
        self.assertTrue(pause.may_pause(own=True, kid=True, allowed=True))
        self.assertFalse(pause.may_pause(own=False, kid=False, allowed=True))

    def test_unknown_length(self):
        with self.assertRaises(ValueError):
            pause.start({}, "forever", NOW, LOCAL)


if __name__ == "__main__":
    unittest.main()
