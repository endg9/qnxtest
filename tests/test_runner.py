"""Unit tests for the qemu serial-TAP handling (qnxtest.runner)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from qnxtest.runner import _split_serial_tap, _stream_complete

TWO_STREAMS = """1..4
ok 1 - ipc payload encode/decode round-trip
ok 2 - ChannelCreate succeeds
ok 3 - MsgSend/MsgReceive/MsgReply round-trip on own channel
ok 4 - ChannelDestroy succeeds
1..3
ok 1 - monotonic non-decreasing
ok 2 - sleep measurable
ok 3 - qnx timer test
"""


class TestSplitSerialTap(unittest.TestCase):
    def test_two_streams_split_by_plan(self):
        suites = _split_serial_tap(TWO_STREAMS, ["test_ipc", "test_timer"])
        self.assertEqual(len(suites), 2)
        self.assertEqual(suites[0][0], "test_ipc")
        self.assertEqual(suites[1][0], "test_timer")
        for _name, result in suites:
            self.assertTrue(result.ok, result.to_dict())
            self.assertTrue(_stream_complete(result))

    def test_partial_second_stream_is_not_complete(self):
        partial = TWO_STREAMS.split("1..3")[0] + "1..3\nok 1 - monotonic non-decreasing\n"
        suites = _split_serial_tap(partial, ["test_ipc", "test_timer"])
        self.assertEqual(len(suites), 2)
        self.assertTrue(_stream_complete(suites[0][1]))
        self.assertFalse(_stream_complete(suites[1][1]))

    def test_single_stream(self):
        suites = _split_serial_tap("1..1\nok 1 - only\n", ["test_ipc"])
        self.assertEqual(len(suites), 1)
        self.assertTrue(_stream_complete(suites[0][1]))

    def test_boot_chatter_before_first_plan_is_dropped(self):
        raw = ("SeaBIOS (version 1.16.3)\n"
               "Booting from ROM..\n"
               "Unable to access \"/dev/pty\" (2)\n"
               + TWO_STREAMS +
               "sh: No controlling tty (open /dev/tty: No such device)\n"
               "sh: warning: won't have full job control\n")
        suites = _split_serial_tap(raw, ["test_ipc", "test_timer"])
        self.assertEqual(len(suites), 2)
        self.assertEqual(suites[0][0], "test_ipc")
        self.assertEqual(suites[1][0], "test_timer")
        for _name, result in suites:
            self.assertTrue(result.ok, result.to_dict())
            self.assertEqual(result.parse_errors, [])
            self.assertTrue(_stream_complete(result))


if __name__ == "__main__":
    unittest.main()
