"""Unit tests for the TAP parser (qnxtest.tap)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from qnxtest.tap import parse_tap, summarise


class TestParseTap(unittest.TestCase):
    def test_all_pass(self):
        res = parse_tap("1..2\nok 1 - first\nok 2 - second\n")
        self.assertTrue(res.ok)
        self.assertEqual(res.total, 2)
        self.assertEqual(res.passed, 2)
        self.assertEqual(res.failed, 0)
        self.assertEqual(res.skipped, 0)
        self.assertEqual(res.plan, 2)

    def test_failure(self):
        res = parse_tap("1..2\nok 1 - first\nnot ok 2 - second\n")
        self.assertFalse(res.ok)
        self.assertEqual(res.failed, 1)
        self.assertEqual(res.tests[1].name, "second")

    def test_skip_directive(self):
        res = parse_tap(
            "1..2\nok 1 - real test\n"
            "ok 2 - ChannelCreate succeeds # SKIP requires QNX target\n"
        )
        self.assertTrue(res.ok)
        self.assertEqual(res.skipped, 1)
        self.assertEqual(res.passed, 1)
        self.assertIn("QNX", res.tests[1].reason)

    def test_empty_plan_skip(self):
        res = parse_tap("1..0 # SKIP no tests for this platform\n")
        self.assertTrue(res.ok)
        self.assertEqual(res.total, 0)
        self.assertTrue(res.plan_skipped)

    def test_plan_mismatch_is_not_ok(self):
        res = parse_tap("1..3\nok 1 - a\nok 2 - b\n")
        self.assertFalse(res.ok)
        self.assertEqual(res.plan, 3)

    def test_missing_plan(self):
        res = parse_tap("ok 1 - a\n")
        self.assertFalse(res.ok)
        self.assertTrue(any("plan" in e for e in res.parse_errors))

    def test_bail_out(self):
        res = parse_tap("1..2\nok 1 - a\nBail out! target crashed\n")
        self.assertFalse(res.ok)
        self.assertEqual(res.bail_out, "target crashed")

    def test_diagnostics_collected(self):
        res = parse_tap("1..1\n# host build (sim)\nok 1 - a\n")
        self.assertTrue(res.ok)
        self.assertEqual(res.diagnostics, ["host build (sim)"])

    def test_garbage_line_is_parse_error(self):
        res = parse_tap("1..1\nhello world\nok 1 - a\n")
        self.assertFalse(res.ok)
        self.assertEqual(len(res.parse_errors), 1)

    def test_summarise(self):
        res = parse_tap(
            "1..3\nok 1 - a\nnot ok 2 - b\nok 3 - c # SKIP needs QNX\n"
        )
        self.assertEqual(summarise(res), "1 passed, 1 failed, 1 skipped")


if __name__ == "__main__":
    unittest.main()
