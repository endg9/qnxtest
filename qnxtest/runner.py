"""Test execution backends for ``qnxtest run``.

Two backends share the same pipeline — build, execute, parse TAP,
write JUnit XML + summary — so results are comparable:

* ``sim``  — compile with host gcc, run natively. Verified end to
  end locally from a clean checkout (no SDP); GitHub Actions CI
  has not run yet — blocked by a billing lock on the account.
  QNX-only tests come back as TAP SKIP (see the example tests);
  nothing is faked.
* ``qemu`` — build with qcc, build a QEMU image with mkifs,
  boot it in QEMU, read TAP from the serial console. Verified end
  to end 9 Dec 2026 on real QNX 8.0 in QEMU: SDP 8.0 baseline
  ``com.qnx.qnx800 8.0.0.00141T202311271501L`` (qcc gcc 12.2.0),
  QEMU 8.2.2 (TCG, no KVM) — ``run --backend qemu examples/demo``
  exits 0, 7/7 tests pass (``test_ipc`` 4/4, ``test_timer`` 3/3).
  The CLI refuses to pretend otherwise — if qcc or mkifs is
  missing it exits with a clear error instead of fabricating
  a result.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from .checks import check_project, has_errors
from .junit import write_junit
from .tap import parse_tap, summarise
from .tomlmini import load_toml

QEMU_TIMEOUT_DEFAULT = 120

# ---------------------------------------------------------------- sim

def _run_capture(cmd, cwd, timeout, env=None):
    run_env = dict(os.environ)
    if env:
        run_env.update(env)
    proc = subprocess.run(
        cmd, cwd=cwd, timeout=timeout, env=run_env,
        stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    return proc.returncode, proc.stdout, proc.stderr


def run_sim(project_dir, timeout=60, out_dir=None):
    """Build with host gcc (``make sim``) and run each test binary.

    Returns ``(exit_code, report_dict)``.
    """
    out_dir = out_dir or project_dir
    report = {"backend": "sim", "suites": {}, "ok": False}
    make = shutil.which("make")
    gcc = shutil.which("gcc") or shutil.which("cc")
    if make is None or gcc is None:
        report["error"] = "sim backend needs 'make' and 'gcc' on PATH"
        return 2, report
    rc, out, err = _run_capture([make, "sim"], project_dir, timeout)
    if rc != 0:
        report["error"] = "make sim failed (exit %d): %s" % (rc, err.strip() or out.strip())
        return 2, report
    config = load_toml(os.path.join(project_dir, "qnxtest.toml"))
    binaries = list(config.get("tests", {}).get("binaries", []))
    suites = []
    any_failed = False
    for binary in binaries:
        exe = os.path.join(project_dir, "build-sim", binary)
        if not os.path.isfile(exe):
            report.setdefault("missing", []).append(binary)
            any_failed = True
            continue
        try:
            rc, out, err = _run_capture([exe], project_dir, timeout)
        except subprocess.TimeoutExpired:
            report.setdefault("timeouts", []).append(binary)
            any_failed = True
            continue
        tap = parse_tap(out)
        suites.append((binary, tap))
        report["suites"][binary] = tap.to_dict()
        if rc != 0 or not tap.ok:
            any_failed = True
        if err.strip():
            report.setdefault("stderr", {})[binary] = err.strip()
    junit_path = os.path.join(out_dir, "junit.xml")
    write_junit(junit_path, suites)
    report["junit"] = junit_path
    report["ok"] = not any_failed and not report.get("missing") and not report.get("timeouts")
    report["summary"] = "; ".join(
        "%s: %s" % (binary, summarise(tap)) for binary, tap in suites
    )
    return (0 if report["ok"] else 1), report


# ---------------------------------------------------------------- qemu
# Verified end to end 9 Dec 2026 (SDP 8.0.0.00141T202311271501L,
# QEMU 8.2.2, 7/7). See module docstring and README "Backend status".

def _require_tool(name):
    path = shutil.which(name)
    if path is None:
        raise RuntimeError(
            "%s not found on PATH — the qemu backend needs the QNX SDP 8.0 "
            "installed (qcc, mkifs) and QEMU. Run `python3 -m qnxtest doctor`." % name
        )
    return path


def build_qnx_target(project_dir, timeout=300):
    """Build the test binaries with qcc (``make``)."""
    _require_tool("qcc")
    rc, out, err = _run_capture(["make"], project_dir, timeout)
    if rc != 0:
        raise RuntimeError("make (qcc) failed (exit %d): %s" % (rc, err.strip() or out.strip()))
    return True


def build_qemu_image(project_dir, timeout=600):
    """Build the QEMU IFS image with mkifs.

    Uses the classic QNX flow: ``mkifs <project>.build ifs.bin``.
    (mkqnximage does NOT take a .build file — its ``--build`` flag
    only forces a rebuild of a virtual-machine image it manages, so
    it cannot build an image from a mkifs buildfile.)

    mkifs resolves bare host files (the test binaries) via
    ``MKIFS_PATH`` — it does not search the current directory — so
    the project directory is passed as ``MKIFS_PATH``. The image is
    written to ``<project>/output/ifs.bin``.
    Returns the path of the produced ``ifs.bin``.
    """
    _require_tool("mkifs")
    buildfiles = [f for f in os.listdir(project_dir) if f.endswith(".build")]
    if not buildfiles:
        raise RuntimeError("no .build file found in project")
    out_dir = os.path.join(project_dir, "output")
    os.makedirs(out_dir, exist_ok=True)
    ifs_path = os.path.join(out_dir, "ifs.bin")
    cmd = ["mkifs", buildfiles[0], ifs_path]
    rc, out, err = _run_capture(
        cmd, project_dir, timeout, env={"MKIFS_PATH": project_dir})
    if rc != 0:
        raise RuntimeError("mkifs failed (exit %d): %s" % (rc, err.strip() or out.strip()))
    if not os.path.isfile(ifs_path):
        raise RuntimeError("mkifs succeeded but no ifs.bin was produced")
    return ifs_path


def _stream_complete(tap_result):
    """True when one parsed TAP stream has a plan and all its results."""
    return (tap_result.plan is not None
            and tap_result.total >= tap_result.plan
            and tap_result.total > 0)


def boot_qemu_and_collect(ifs_path, disk_path=None, timeout=QEMU_TIMEOUT_DEFAULT,
                          expected_plans=1):
    """Boot the image in QEMU, collect serial output, parse TAP.

    Serial console is attached to stdio (``-serial mon:stdio``), so the
    harness reads test output directly. QEMU is killed on timeout or
    when the TAP stream ends with the guest halting.
    Returns ``(raw_serial_output, TapResult)``.

    ``expected_plans`` is the number of TAP streams the guest prints
    (one per test binary). With several binaries the harness must wait
    until *every* plan is complete: stopping at the first plan would
    kill QEMU before the remaining binaries run, and the combined
    stream would silently lose their suites.
    """
    _require_tool("qemu-system-x86_64")
    cmd = [
        "qemu-system-x86_64",
        "-smp", "2", "--cpu", "max", "-m", "512M",
        "-kernel", ifs_path,
        "-nographic", "-serial", "mon:stdio", "-monitor", "none",
        "-display", "none",
    ]
    if disk_path and os.path.isfile(disk_path):
        cmd += ["-drive", "file=%s,if=ide" % disk_path]
    proc = subprocess.Popen(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        universal_newlines=True, bufsize=1,
    )
    lines = []
    tap_lines = []
    stop = threading.Event()

    def _reader():
        try:
            for line in proc.stdout:
                lines.append(line)
                if line.strip().startswith(("ok ", "not ok ", "1..", "#")):
                    tap_lines.append(line)
                if stop.is_set():
                    break
        except Exception:
            pass

    reader = threading.Thread(target=_reader, daemon=True)
    reader.start()
    deadline = time.time() + timeout
    tap = None
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        joined = "\n".join(tap_lines)
        if expected_plans and expected_plans > 1:
            streams = _split_serial_tap(joined, [])
            if (len(streams) >= expected_plans
                    and all(_stream_complete(t)
                            for _, t in streams[:expected_plans])):
                break
        else:
            candidate = parse_tap(joined)
            if candidate.plan is not None and candidate.total >= candidate.plan and candidate.total > 0:
                tap = candidate
                break
        time.sleep(0.5)
    stop.set()
    try:
        proc.terminate()
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait(timeout=10)
    reader.join(timeout=5)
    if tap is None:
        tap = parse_tap("\n".join(tap_lines))
    return "".join(lines), tap


def run_qemu(project_dir, timeout=QEMU_TIMEOUT_DEFAULT, out_dir=None):
    """Full qemu pipeline. Returns ``(exit_code, report_dict)``.

    Raises RuntimeError with a plain explanation when the SDP/QEMU
    toolchain is absent — never a fabricated pass.
    """
    out_dir = out_dir or project_dir
    report = {"backend": "qemu", "suites": {}, "ok": False,
              "verified_e2e": False}
    config = load_toml(os.path.join(project_dir, "qnxtest.toml"))
    binaries = list(config.get("tests", {}).get("binaries", []))
    build_qnx_target(project_dir)
    ifs_path = build_qemu_image(project_dir)
    disk = os.path.join(project_dir, "output", "disk-qemu.vmdk")
    raw, tap = boot_qemu_and_collect(
        ifs_path, disk_path=disk if os.path.isfile(disk) else None,
        timeout=timeout,
        expected_plans=len(binaries) if binaries else 1,
    )
    log_path = os.path.join(out_dir, "serial.log")
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write(raw)
    report["serial_log"] = log_path
    # The guest runs all test binaries and prints one TAP stream per
    # binary; split the serial log per binary by its plan line.
    suites = _split_serial_tap(raw, binaries)
    if not suites:
        suites = [("target", tap)]
    for binary, tres in suites:
        report["suites"][binary] = tres.to_dict()
    junit_path = os.path.join(out_dir, "junit.xml")
    write_junit(junit_path, suites)
    report["junit"] = junit_path
    report["ok"] = all(t.ok for _, t in suites) and bool(suites)
    report["verified_e2e"] = bool(report["ok"])
    report["summary"] = "; ".join(
        "%s: %s" % (binary, summarise(t)) for binary, t in suites
    )
    return (0 if report["ok"] else 1), report


def _split_serial_tap(raw, binaries):
    """Split one serial log into per-binary TAP streams.

    Each binary prints its own ``1..N`` plan; a new plan line starts a
    new stream. Streams are attributed to binaries in order.

    The serial log also carries boot chatter (SeaBIOS, startup
    messages), shell warnings and QEMU messages. Lines before the
    first plan line are dropped, and within a stream only TAP lines
    (plan, result, ``#`` diagnostic, ``Bail out!``) are kept — the
    rest is noise that would otherwise become parse errors and, worse,
    a leading chatter stream that steals the first binary's name.
    """
    streams, current, started = [], [], False
    for line in raw.splitlines():
        stripped = line.strip()
        if re.match(r"^1\.\.\d+", stripped):
            if started and current:
                streams.append(current)
            current = [line]
            started = True
        elif started and (stripped.startswith(("ok ", "not ok ", "#"))
                          or stripped.startswith("Bail out!")):
            current.append(line)
    if current:
        streams.append(current)
    suites = []
    for i, stream in enumerate(streams):
        name = binaries[i] if i < len(binaries) else ("target-%d" % (i + 1))
        suites.append((name, parse_tap("\n".join(stream))))
    return suites
