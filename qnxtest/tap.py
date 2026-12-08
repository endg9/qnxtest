"""Minimal TAP (Test Anything Protocol) parser.

Parses the TAP output produced by test binaries (see ``qnx_tap.h``)
and by the ``sim`` / ``qemu`` backends. No dependencies.
"""

import re

_PLAN_RE = re.compile(r"^1\.\.(\d+)\s*(?:#\s*SKIP\s*(.*))?\s*$")
_RESULT_RE = re.compile(
    r"^(not ok|ok)\s+(\d+)(?:\s+-\s+(.*?))?\s*(?:#\s*(SKIP|TODO)\b\s*(.*))?\s*$"
)
_BAIL_RE = re.compile(r"^Bail out!\s*(.*)$")


class TapTest(object):
    """One TAP test result."""

    def __init__(self, number, name, passed, skipped=False, reason=""):
        self.number = number
        self.name = name or ""
        self.passed = passed
        self.skipped = skipped
        self.reason = reason or ""

    def to_dict(self):
        return {
            "number": self.number,
            "name": self.name,
            "passed": self.passed,
            "skipped": self.skipped,
            "reason": self.reason,
        }


class TapResult(object):
    """Aggregate result of parsing one TAP stream."""

    def __init__(self):
        self.tests = []
        self.plan = None
        self.plan_skipped = False
        self.plan_skip_reason = ""
        self.diagnostics = []
        self.bail_out = ""
        self.parse_errors = []

    @property
    def total(self):
        return len(self.tests)

    @property
    def passed(self):
        return sum(1 for t in self.tests if t.passed and not t.skipped)

    @property
    def failed(self):
        return sum(1 for t in self.tests if not t.passed and not t.skipped)

    @property
    def skipped(self):
        return sum(1 for t in self.tests if t.skipped)

    @property
    def ok(self):
        """True when nothing failed and the plan (if any) matches."""
        if self.failed:
            return False
        if self.bail_out:
            return False
        if self.parse_errors:
            return False
        if self.plan is not None and self.plan != self.total:
            return False
        return True

    def to_dict(self):
        return {
            "plan": self.plan,
            "total": self.total,
            "passed": self.passed,
            "failed": self.failed,
            "skipped": self.skipped,
            "ok": self.ok,
            "bail_out": self.bail_out,
            "parse_errors": self.parse_errors,
            "diagnostics": self.diagnostics,
            "tests": [t.to_dict() for t in self.tests],
        }


def parse_tap(text):
    """Parse TAP text into a :class:`TapResult`.

    Accepts the usual forms: ``1..N`` plan, ``ok N - name``,
    ``not ok N - name``, ``ok N - name # SKIP reason`` and the
    empty-plan ``1..0 # SKIP reason``. Anything else is recorded as a
    diagnostic (``# ...``) or a parse error.
    """
    result = TapResult()
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        m = _PLAN_RE.match(line)
        if m:
            if result.plan is not None:
                result.parse_errors.append("duplicate plan line: %r" % line)
            result.plan = int(m.group(1))
            if result.plan == 0:
                result.plan_skipped = True
                result.plan_skip_reason = (m.group(2) or "").strip()
            continue
        m = _RESULT_RE.match(line)
        if m:
            status, num, name, directive, reason = m.groups()
            skipped = directive == "SKIP"
            # A "not ok ... # TODO" is a known failure, not a hard fail;
            # TAP semantics: TODO failing tests do not fail the run.
            passed = status == "ok" or directive == "TODO"
            result.tests.append(
                TapTest(
                    number=int(num),
                    name=(name or "").strip(),
                    passed=passed,
                    skipped=skipped,
                    reason=(reason or "").strip(),
                )
            )
            continue
        m = _BAIL_RE.match(line)
        if m:
            result.bail_out = (m.group(1) or "").strip()
            continue
        if line.startswith("#"):
            result.diagnostics.append(line[1:].strip())
            continue
        result.parse_errors.append("unrecognised TAP line: %r" % line)
    if result.plan is None and result.tests:
        result.parse_errors.append("missing plan line (no '1..N' found)")
    return result


def summarise(result):
    """One-line human summary, e.g. ``5 passed, 1 failed, 2 skipped``."""
    parts = []
    if result.passed:
        parts.append("%d passed" % result.passed)
    if result.failed:
        parts.append("%d failed" % result.failed)
    if result.skipped:
        parts.append("%d skipped" % result.skipped)
    if not parts:
        if result.plan_skipped:
            return "all skipped (%s)" % (result.plan_skip_reason or "no reason")
        return "no tests"
    return ", ".join(parts)
