"""Test execution backends for ``qnxtest run``.

Two backends share the same pipeline — build, execute, parse TAP,
write JUnit XML + summary — so results are comparable:

* ``sim``  — compile with host gcc, run natively. Verified end to
  end locally from a clean checkout (no SDP); GitHub Actions CI
  has not run yet — blocked by a billing lock on the account.
  QNX-only tests come back as TAP SKIP (see the example tests);
  nothing is faked.
* ``qemu`` — build with qcc, build a QEMU image with mkqnximage,
  boot it in QEMU, read TAP from the serial console. The code is
  complete, but it has NOT been verified end to end yet: it needs a
  QNX SDP 8.0 install (myQNX account + licence) which this machine
  does not have. The CLI refuses to pretend otherwise — if qcc or
  mkqnximage is missing it exits with a clear error instead of
  fabricating a result.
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

def _run_capture(cmd, cwd, timeout):
    proc = subprocess.run(
        cmd, cwd=cwd, timeout=timeout,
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
# NOTE: implemented, NOT yet verified end to end (needs QNX SDP 8.0).
# See module docstring and README "Backend status".

def _require_tool(name):
    path = shutil.which(name)
    if path is None:
        raise RuntimeError(
            "%s not found on PATH — the qemu backend needs the QNX SDP 8.0 "
            "installed (qcc, mkqnximage) and QEMU. Run `python3 -m qnxtest doctor`." % name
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
    """Build the QEMU IFS image with mkqnximage.

    Uses the documented QNX 8.0 flow: ``mkqnximage --type=qemu
    --arch=x86_64 --build`` with the project's ``.build`` file.
    Returns the path of the produced ``ifs.bin``.
    """
    _require_tool("mkqnximage")
    buildfiles = [f for f in os.listdir(project_dir) if f.endswith(".build")]
    if not buildfiles:
        raise RuntimeError("no .build file found in project")
    cmd = [
        "mkqnximage", "--type=qemu", "--arch=x86_64",
        "--build", buildfiles[0],
    ]
    rc, out, err = _run_capture(cmd, project_dir, timeout)
    if rc != 0:
        raise RuntimeError("mkqnximage failed (exit %d): %s" % (rc, err.strip() or out.strip()))
    for candidate in (
        os.path.join(project_dir, "output", "ifs.bin"),
        os.path.join(project_dir, "ifs.bin"),
    ):
        if os.path.isfile(candidate):
            return candidate
    raise RuntimeError("mkqnximage succeeded but no ifs.bin was produced")


def boot_qemu_and_collect(ifs_path, disk_path=None, timeout=QEMU_TIMEOUT_DEFAULT):
    """Boot the image in QEMU, collect serial output, parse TAP.

    Serial console is attached to stdio (``-serial mon:stdio``), so the
    harness reads test output directly. QEMU is killed on timeout or
    when the TAP stream ends with the guest halting.
    Returns ``(raw_serial_output, TapResult)``.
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
    build_qnx_target(project_dir)
    ifs_path = build_qemu_image(project_dir)
    disk = os.path.join(project_dir, "output", "disk-qemu.vmdk")
    raw, tap = boot_qemu_and_collect(
        ifs_path, disk_path=disk if os.path.isfile(disk) else None,
        timeout=timeout,
    )
    log_path = os.path.join(out_dir, "serial.log")
    with open(log_path, "w", encoding="utf-8") as fh:
        fh.write(raw)
    report["serial_log"] = log_path
    config = load_toml(os.path.join(project_dir, "qnxtest.toml"))
    binaries = list(config.get("tests", {}).get("binaries", []))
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
    report["summary"] = "; ".join(
        "%s: %s" % (binary, summarise(t)) for binary, t in suites
    )
    return (0 if report["ok"] else 1), report


def _split_serial_tap(raw, binaries):
    """Split one serial log into per-binary TAP streams.

    Each binary prints its own ``1..N`` plan; a new plan line starts a
    new stream. Streams are attributed to binaries in order.
    """
    streams, current = [], []
    for line in raw.splitlines():
        stripped = line.strip()
        if re.match(r"^1\.\.\d+", stripped) and current:
            streams.append(current)
            current = [line]
        else:
            current.append(line)
    if current:
        streams.append(current)
    suites = []
    for i, stream in enumerate(streams):
        name = binaries[i] if i < len(binaries) else ("target-%d" % (i + 1))
        suites.append((name, parse_tap("\n".join(stream))))
    return suites
