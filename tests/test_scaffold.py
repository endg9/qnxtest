"""Unit tests for scaffolding and the sim backend end to end."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from qnxtest.scaffold import scaffold_project
from qnxtest.checks import check_project, has_errors
from qnxtest.runner import run_sim
from qnxtest.junit import validate_junit

STAGING = os.path.join(os.path.dirname(__file__), "..")


class TestScaffold(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qnxtest-scaffold-")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_init_creates_all_files(self):
        dest = os.path.join(self.tmp, "demo")
        written = scaffold_project(dest, "demo")
        expected = {
            "qnx_tap.h",
            os.path.join("tests", "test_ipc.c"),
            os.path.join("tests", "test_timer.c"),
            "Makefile",
            "demo.build",
            "qnxtest.toml",
            "demo.secpol",
            "README.md",
        }
        self.assertEqual(set(written), expected)
        for rel in expected:
            self.assertTrue(os.path.isfile(os.path.join(dest, rel)), rel)

    def test_scaffold_uses_real_qnx_apis(self):
        dest = os.path.join(self.tmp, "demo")
        scaffold_project(dest, "demo")
        with open(os.path.join(dest, "tests", "test_ipc.c"), encoding="utf-8") as fh:
            ipc = fh.read()
        for api in ("ChannelCreate", "MsgSend", "MsgReceive", "MsgReply",
                    "ChannelDestroy"):
            self.assertIn(api, ipc)
        with open(os.path.join(dest, "tests", "test_timer.c"), encoding="utf-8") as fh:
            timer = fh.read()
        self.assertIn("ClockTime", timer)
        self.assertIn("#ifdef __QNX__", ipc)
        self.assertIn("#ifdef __QNX__", timer)

    def test_sim_run_end_to_end(self):
        dest = os.path.join(self.tmp, "demo")
        scaffold_project(dest, "demo")
        code, report = run_sim(dest, timeout=60)
        self.assertEqual(code, 0, report)
        self.assertTrue(report["ok"])
        # Real passes exist (payload + timer), and QNX-only tests SKIP.
        total_passed = sum(s["passed"] for s in report["suites"].values())
        total_skipped = sum(s["skipped"] for s in report["suites"].values())
        total_failed = sum(s["failed"] for s in report["suites"].values())
        self.assertGreater(total_passed, 0)
        self.assertGreater(total_skipped, 0)
        self.assertEqual(total_failed, 0)
        # JUnit XML exists and is valid.
        junit_path = os.path.join(dest, "junit.xml")
        self.assertTrue(os.path.isfile(junit_path))
        with open(junit_path, encoding="utf-8") as fh:
            xml = fh.read()
        self.assertTrue(validate_junit(xml))
        root = ET.fromstring(xml)
        self.assertGreater(int(root.get("tests")), 0)
        # SKIP reasons name the QNX API / target explicitly.
        self.assertIn("QNX", xml)

    def test_cli_init_check_run(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = os.path.abspath(STAGING)
        proj = os.path.join(self.tmp, "demo")
        cmds = [
            [sys.executable, "-m", "qnxtest", "init", "demo"],
            [sys.executable, "-m", "qnxtest", "check", "demo"],
            [sys.executable, "-m", "qnxtest", "run", "--backend", "sim", "demo"],
        ]
        for cmd in cmds:
            proc = subprocess.run(cmd, cwd=self.tmp, env=env,
                                  stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,
                                  universal_newlines=True, timeout=120)
            self.assertEqual(proc.returncode, 0,
                             "%s failed:\n%s\n%s" % (cmd, proc.stdout, proc.stderr))
        self.assertTrue(os.path.isfile(os.path.join(proj, "junit.xml")))


if __name__ == "__main__":
    unittest.main()
