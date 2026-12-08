"""Unit tests for the static validator (qnxtest.checks)."""

import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from qnxtest.checks import check_project, has_errors
from qnxtest.scaffold import scaffold_project


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _write(path, text):
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def _codes(issues):
    return {i.code for i in issues}


class TestChecks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="qnxtest-check-")
        self.proj = os.path.join(self.tmp, "demo")
        scaffold_project(self.proj, "demo")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_scaffold_passes(self):
        issues, _cfg = check_project(self.proj)
        self.assertFalse(has_errors(issues), issues)
        self.assertNotIn("boot-order", _codes(issues))

    def test_boot_order_error(self):
        path = os.path.join(self.proj, "demo.build")
        text = _read(path)
        # Swap startup and procnto lines in .bootstrap.
        text = text.replace(
            "    startup-x86 -v -D8250.0x3f8.115200\n"
            "    PATH=/proc/boot:/bin:/usr/bin "
            "LD_LIBRARY_PATH=/proc/boot:/lib:/usr/lib:/lib/dll procnto-smp-instr -v",
            "    PATH=/proc/boot:/bin:/usr/bin "
            "LD_LIBRARY_PATH=/proc/boot:/lib:/usr/lib:/lib/dll procnto-smp-instr -v\n"
            "    startup-x86 -v -D8250.0x3f8.115200",
        )
        _write(path, text)
        issues, _cfg = check_project(self.proj)
        self.assertTrue(has_errors(issues))
        self.assertIn("boot-order", _codes(issues))

    def test_missing_procnto(self):
        path = os.path.join(self.proj, "demo.build")
        text = _read(path).replace(" procnto-smp-instr -v", " NOPE -v")
        _write(path, text)
        issues, _cfg = check_project(self.proj)
        self.assertIn("boot-no-procnto", _codes(issues))

    def test_makefile_buildfile_mismatch(self):
        path = os.path.join(self.proj, "qnxtest.toml")
        text = _read(path).replace(
            'binaries = ["test_ipc", "test_timer"]',
            'binaries = ["test_ipc", "test_timer", "test_ghost"]',
        )
        _write(path, text)
        issues, _cfg = check_project(self.proj)
        self.assertIn("makefile-missing-binary", _codes(issues))
        self.assertIn("buildfile-missing-binary", _codes(issues))

    def test_unguarded_qnx_api(self):
        path = os.path.join(self.proj, "tests", "test_ipc.c")
        text = _read(path)
        # Remove every __QNX__ guard from the file (keep the API calls).
        text = text.replace("#ifdef __QNX__", "#if 1 /* guard removed */")
        _write(path, text)
        issues, _cfg = check_project(self.proj)
        self.assertIn("unguarded-qnx-api", _codes(issues))

    def test_missing_config(self):
        os.remove(os.path.join(self.proj, "qnxtest.toml"))
        issues, _cfg = check_project(self.proj)
        self.assertIn("no-config", _codes(issues))

    def test_missing_buildfile(self):
        os.remove(os.path.join(self.proj, "demo.build"))
        issues, _cfg = check_project(self.proj)
        self.assertIn("no-buildfile", _codes(issues))

    def test_secpol_absent_is_info_not_error(self):
        os.remove(os.path.join(self.proj, "demo.secpol"))
        issues, _cfg = check_project(self.proj)
        self.assertFalse(has_errors(issues))
        self.assertIn("secpol-absent", _codes(issues))


if __name__ == "__main__":
    unittest.main()
