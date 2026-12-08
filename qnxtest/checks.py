"""Static project validation for ``qnxtest check``.

Runs fully OFFLINE and without the QNX SDP. It checks:

* boot order in the ``.build`` file (``startup-*`` first, ``procnto``
  last in the bootstrap section),
* that every test binary in ``qnxtest.toml`` is a Makefile target
  AND is listed in the ``.build`` file,
* basic ``secpol`` sanity when a secpol file is present,
* that QNX-specific API use in C sources is guarded by
  ``#ifdef __QNX__`` (so host/sim builds stay honest).

Returns a list of :class:`Issue` objects; the CLI turns them into a
text report and JSON. Exit code is non-zero when any error is present.
"""

import os
import re

# QNX-specific APIs whose use in a host build would be a lie if
# unguarded. The scaffold's example tests use exactly these.
QNX_APIS = (
    "ChannelCreate",
    "ChannelDestroy",
    "ConnectAttach",
    "ConnectDetach",
    "MsgSend",
    "MsgReceive",
    "MsgReply",
    "MsgError",
    "ClockTime",
    "ClockAdjust",
    "TimerCreate",
    "InterruptAttach",
    "ThreadCreate",
    "SchedSet",
    "procmgr_daemon",
    "name_attach",
    "name_open",
)

STDLIB_GUARD_HINT = "#ifdef __QNX__"


class Issue(object):
    LEVELS = ("error", "warning", "info")

    def __init__(self, level, code, message, file=""):
        assert level in self.LEVELS
        self.level = level
        self.code = code
        self.message = message
        self.file = file

    def to_dict(self):
        return {
            "level": self.level,
            "code": self.code,
            "message": self.message,
            "file": self.file,
        }

    def __repr__(self):
        return "Issue(%r, %r, %r, %r)" % (
            self.level,
            self.code,
            self.message,
            self.file,
        )


def _read(path):
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def _find_file(project_dir, wanted):
    for name in wanted:
        path = os.path.join(project_dir, name)
        if os.path.isfile(path):
            return path
    return None


def check_buildfile(project_dir, issues):
    """Validate the mkifs ``.build`` file (boot order)."""
    build_path = _find_file(
        project_dir, [f for f in os.listdir(project_dir) if f.endswith(".build")]
    )
    if build_path is None:
        issues.append(
            Issue("error", "no-buildfile", "no .build file found in project")
        )
        return None
    text = _read(build_path)
    base = os.path.basename(build_path)
    # Bootstrap section: everything between ".bootstrap = {" and the
    # matching close. We only need the relative order of startup/procnto.
    boot_lines = []
    in_bootstrap = False
    for line in text.splitlines():
        stripped = line.strip()
        if ".bootstrap" in stripped and "{" in stripped:
            in_bootstrap = True
            continue
        if in_bootstrap:
            if stripped.startswith("}"):
                in_bootstrap = False
                continue
            if stripped and not stripped.startswith("#"):
                boot_lines.append(stripped)
    startup_idx = None
    procnto_idx = None
    for i, line in enumerate(boot_lines):
        # procnto usually shares its line with PATH=/... assignments,
        # so match the word anywhere in the line, not just position 0.
        if re.search(r"\bstartup-\S+", line) and startup_idx is None:
            startup_idx = i
        if re.search(r"\bprocnto\b", line) and procnto_idx is None:
            procnto_idx = i
    if startup_idx is None:
        issues.append(
            Issue(
                "error",
                "boot-no-startup",
                ".bootstrap section has no startup-* entry",
                base,
            )
        )
    if procnto_idx is None:
        issues.append(
            Issue(
                "error",
                "boot-no-procnto",
                ".bootstrap section has no procnto entry",
                base,
            )
        )
    if startup_idx is not None and procnto_idx is not None:
        if startup_idx != 0:
            issues.append(
                Issue(
                    "warning",
                    "boot-startup-not-first",
                    "startup-* is not the first entry in .bootstrap",
                    base,
                )
            )
        if procnto_idx != len(boot_lines) - 1:
            issues.append(
                Issue(
                    "warning",
                    "boot-procnto-not-last",
                    "procnto is not the last entry in .bootstrap",
                    base,
                )
            )
        if startup_idx > procnto_idx:
            issues.append(
                Issue(
                    "error",
                    "boot-order",
                    "startup-* must come before procnto in .bootstrap",
                    base,
                )
            )
    return build_path


def check_makefile_consistency(project_dir, build_path, binaries, issues):
    """Makefile targets must match .build binaries."""
    make_path = os.path.join(project_dir, "Makefile")
    if not os.path.isfile(make_path):
        issues.append(
            Issue("error", "no-makefile", "no Makefile found in project")
        )
        return
    make_text = _read(make_path)
    build_text = _read(build_path) if build_path else ""
    for binary in binaries:
        target_re = re.compile(r"^%s\s*[:=]" % re.escape(binary), re.M)
        listed_in_make = bool(target_re.search(make_text)) or (
            binary in make_text
        )
        if not listed_in_make:
            issues.append(
                Issue(
                    "error",
                    "makefile-missing-binary",
                    "test binary %r is not mentioned in the Makefile" % binary,
                    "Makefile",
                )
            )
        if binary not in build_text:
            issues.append(
                Issue(
                    "error",
                    "buildfile-missing-binary",
                    "test binary %r is not listed in the .build file" % binary,
                    os.path.basename(build_path) if build_path else "",
                )
            )


def check_secpol(project_dir, issues):
    """Basic secpol sanity — only when a secpol file exists."""
    secpol_files = [
        f
        for f in os.listdir(project_dir)
        if f.endswith(".secpol") or f == "secpol"
    ]
    if not secpol_files:
        issues.append(
            Issue(
                "info",
                "secpol-absent",
                "no secpol file present (optional; add one to "
                "enforce a QNX security policy on target)",
            )
        )
        return
    for name in secpol_files:
        text = _read(os.path.join(project_dir, name))
        entries = [
            ln.strip()
            for ln in text.splitlines()
            if ln.strip() and not ln.strip().startswith("#")
        ]
        if not entries:
            issues.append(
                Issue(
                    "warning",
                    "secpol-empty",
                    "secpol file %r has no entries" % name,
                    name,
                )
            )
        for line in entries:
            # A secpol entry is a capability grant; it must name a
            # binary or a capability. Anything else is suspect.
            if not re.match(r"^[A-Za-z0-9_./*-]+(\s+.*)?$", line):
                issues.append(
                    Issue(
                        "warning",
                        "secpol-suspicious-line",
                        "suspicious secpol line: %r" % line,
                        name,
                    )
                )


def check_source_guards(project_dir, issues):
    """QNX API use must be guarded by ``#ifdef __QNX__``."""
    for root, _dirs, files in os.walk(project_dir):
        if ".git" in root:
            continue
        for name in files:
            if not name.endswith((".c", ".h")):
                continue
            path = os.path.join(root, name)
            rel = os.path.relpath(path, project_dir)
            text = _read(path)
            guarded = STDLIB_GUARD_HINT in text
            for api in QNX_APIS:
                if re.search(r"\b%s\s*\(" % re.escape(api), text):
                    if not guarded:
                        issues.append(
                            Issue(
                                "error",
                                "unguarded-qnx-api",
                                "%s() used in %s without %s guard — "
                                "host/sim builds would fail or lie"
                                % (api, rel, STDLIB_GUARD_HINT),
                                rel,
                            )
                        )
                    break


def check_project(project_dir):
    """Run all static checks. Returns ``(issues, config)``.

    ``config`` is the parsed ``qnxtest.toml`` (``{}`` when absent).
    """
    from .tomlmini import load_toml

    issues = []
    config = {}
    toml_path = os.path.join(project_dir, "qnxtest.toml")
    if not os.path.isfile(toml_path):
        issues.append(
            Issue(
                "error",
                "no-config",
                "qnxtest.toml not found — run `python3 -m qnxtest init <name>` first",
            )
        )
        return issues, config
    try:
        config = load_toml(toml_path)
    except (ValueError, OSError) as exc:
        issues.append(
            Issue("error", "bad-config", "cannot parse qnxtest.toml: %s" % exc)
        )
        return issues, config

    binaries = list(config.get("tests", {}).get("binaries", []))
    if not binaries:
        issues.append(
            Issue(
                "warning",
                "no-tests",
                "[tests] binaries is empty in qnxtest.toml",
                "qnxtest.toml",
            )
        )
    build_path = check_buildfile(project_dir, issues)
    check_makefile_consistency(project_dir, build_path, binaries, issues)
    check_secpol(project_dir, issues)
    check_source_guards(project_dir, issues)
    return issues, config


def has_errors(issues):
    return any(i.level == "error" for i in issues)


def render_text_report(project_dir, issues, config):
    lines = ["qnxtest check: %s" % project_dir, ""]
    if not issues:
        lines.append("OK: no issues found.")
        return "\n".join(lines)
    for issue in issues:
        where = " (%s)" % issue.file if issue.file else ""
        lines.append("[%s] %s: %s%s" % (issue.level.upper(), issue.code, issue.message, where))
    errors = sum(1 for i in issues if i.level == "error")
    warnings = sum(1 for i in issues if i.level == "warning")
    lines.append("")
    lines.append(
        "%d error(s), %d warning(s), %d total issue(s)"
        % (errors, warnings, len(issues))
    )
    return "\n".join(lines)
