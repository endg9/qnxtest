"""Command-line interface for qnxtest.

Subcommands:

* ``qnxtest doctor`` — check the host for the QNX SDP, qcc,
  mkifs and QEMU. Works without the SDP; missing pieces are
  reported honestly and the exit code is non-zero.
* ``qnxtest init <name>`` — scaffold a QNX test project.
* ``qnxtest check [project]`` — offline static validation.
* ``qnxtest run [--backend sim|qemu] [project]`` — build, execute,
  parse TAP, write JUnit XML; exit code is the test verdict.
"""

import argparse
import json
import os
import shutil
import sys

from . import __version__
from .checks import check_project, has_errors, render_text_report
from .runner import run_qemu, run_sim
from .scaffold import scaffold_project


# ---------------------------------------------------------------- doctor

DOCTOR_CHECKS = (
    ("qcc", "QNX compiler (qcc) — needs QNX SDP 8.0"),
    ("mkifs", "QNX image filesystem builder (mkifs) — needs QNX SDP 8.0"),
    ("qemu-system-x86_64", "QEMU x86_64 emulator"),
    ("gcc", "Host C compiler (sim backend)"),
    ("make", "Build tool (make)"),
)


def _env_status():
    checks = []
    qnx_host = os.environ.get("QNX_HOST", "")
    qnx_target = os.environ.get("QNX_TARGET", "")
    checks.append((
        "QNX_HOST env",
        bool(qnx_host),
        qnx_host or "not set — source ~/qnx800/qnxsdp-env.sh after installing the SDP",
    ))
    checks.append((
        "QNX_TARGET env",
        bool(qnx_target),
        qnx_target or "not set — source ~/qnx800/qnxsdp-env.sh after installing the SDP",
    ))
    env_script = os.path.expanduser("~/qnx800/qnxsdp-env.sh")
    checks.append((
        "SDP env script (~/qnx800/qnxsdp-env.sh)",
        os.path.isfile(env_script),
        env_script if os.path.isfile(env_script) else "not found — SDP not installed",
    ))
    return checks


def cmd_doctor(_args):
    print("qnxtest doctor — QNX 8.0 host check")
    print("")
    all_ok = True
    for name, desc in DOCTOR_CHECKS:
        found = shutil.which(name) is not None
        all_ok = all_ok and found
        print("  [%s] %-20s %s" % ("OK " if found else "MISS", name, desc))
    for name, ok, detail in _env_status():
        all_ok = all_ok and ok
        print("  [%s] %-32s %s" % ("OK " if ok else "MISS", name, detail))
    print("")
    if all_ok:
        print("All checks passed. Ready for `python3 -m qnxtest run --backend qemu <project>`.")
        return 0
    print(
        "Some checks are missing. The sim backend only needs gcc + make;\n"
        "the qemu backend needs the QNX SDP 8.0 (qcc, mkifs) and QEMU.\n"
        "Get the SDP with a free myQNX account at https://www.qnx.com/getqnx\n"
        "then install it and source ~/qnx800/qnxsdp-env.sh."
    )
    return 1


# ---------------------------------------------------------------- init

def cmd_init(args):
    dest = os.path.abspath(args.name)
    # The project name is the last path component; the directory may
    # be nested (e.g. `qnxtest init examples/demo`).
    proj_name = os.path.basename(dest)
    if os.path.exists(dest) and os.listdir(dest) and not args.force:
        print("error: %s already exists and is not empty (use --force)" % dest,
              file=sys.stderr)
        return 2
    os.makedirs(dest, exist_ok=True)
    written = scaffold_project(dest, proj_name)
    print("Created QNX test project %r in %s:" % (proj_name, dest))
    for rel in written:
        print("  %s" % rel)
    print("")
    print("Next steps (from the repository root — do not cd into the project):")
    print("  python3 -m qnxtest check %s" % args.name)
    print("  python3 -m qnxtest run --backend sim %s    # no SDP needed" % args.name)
    print("  python3 -m qnxtest run --backend qemu %s   # needs QNX SDP 8.0 + QEMU" % args.name)
    return 0


# ---------------------------------------------------------------- check

def cmd_check(args):
    project_dir = os.path.abspath(args.project)
    if not os.path.isdir(project_dir):
        print("error: no such directory: %s" % project_dir, file=sys.stderr)
        return 2
    issues, _config = check_project(project_dir)
    if args.json:
        payload = {
            "project": project_dir,
            "ok": not has_errors(issues),
            "issues": [i.to_dict() for i in issues],
        }
        print(json.dumps(payload, indent=2))
    else:
        print(render_text_report(project_dir, issues, _config))
    return 0 if not has_errors(issues) else 1


# ---------------------------------------------------------------- run

def cmd_run(args):
    project_dir = os.path.abspath(args.project)
    if not os.path.isdir(project_dir):
        print("error: no such directory: %s" % project_dir, file=sys.stderr)
        return 2
    if not os.path.isfile(os.path.join(project_dir, "qnxtest.toml")):
        print("error: %s is not a qnxtest project (no qnxtest.toml)" % project_dir,
              file=sys.stderr)
        return 2
    # QEMU under TCG (no KVM) boots slowly; give the guest 120 s to
    # boot and finish, while sim keeps the 60 s default.
    timeout = args.timeout or (120 if args.backend == "qemu" else 60)
    try:
        if args.backend == "sim":
            code, report = run_sim(project_dir, timeout=timeout)
        else:
            code, report = run_qemu(project_dir, timeout=timeout)
    except RuntimeError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    print("qnxtest run --backend %s: %s" % (args.backend, project_dir))
    if report.get("error"):
        print("  harness error: %s" % report["error"])
    if report.get("summary"):
        print("  %s" % report["summary"])
    for binary, suite in report.get("suites", {}).items():
        skips = [t for t in suite["tests"] if t["skipped"]]
        for t in skips:
            print("  SKIP %s: %s (%s)" % (binary, t["name"], t["reason"]))
    if report.get("junit"):
        print("  JUnit XML: %s" % report["junit"])
    if report.get("serial_log"):
        print("  serial log: %s" % report["serial_log"])
    if code == 0:
        print("  RESULT: PASS")
    elif code == 1:
        print("  RESULT: FAIL")
    else:
        print("  RESULT: HARNESS ERROR")
    return code


# ---------------------------------------------------------------- main

def build_parser():
    parser = argparse.ArgumentParser(
        prog="qnxtest",
        description="On-target test harness for QNX 8.0: run C tests on "
                    "a real QNX target (QEMU) or in host simulation, "
                    "with TAP + JUnit verdicts for CI.",
    )
    parser.add_argument("--version", action="version",
                        version="qnxtest %s" % __version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("doctor", help="check the host for SDP/qcc/QEMU")
    p.set_defaults(func=cmd_doctor)

    p = sub.add_parser("init", help="scaffold a new QNX test project")
    p.add_argument("name", help="project directory/name")
    p.add_argument("--force", action="store_true",
                   help="scaffold into a non-empty directory")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("check", help="offline static validation (no SDP)")
    p.add_argument("project", nargs="?", default=".",
                   help="project directory (default: .)")
    p.add_argument("--json", action="store_true", help="JSON report")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("run", help="build, execute tests, report verdict")
    p.add_argument("project", nargs="?", default=".",
                   help="project directory (default: .)")
    p.add_argument("--backend", choices=("sim", "qemu"), default="sim",
                   help="sim: host gcc (no SDP); qemu: real QNX 8.0 target")
    p.add_argument("--timeout", type=int, default=None,
                   help="per-test timeout in seconds (default: 60)")
    p.set_defaults(func=cmd_run)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
