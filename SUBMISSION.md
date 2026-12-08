# qnxtest — Devpost Submission Draft

> Status: READY to paste into Devpost. Video LIVE at
> <https://youtu.be/rPYdUuDvkgw> (public, uploaded by yz 9 Dec 2026;
> real terminal recording, 100.5 s < 3 min). Only remaining gap is the
> qemu end-to-end proof (needs SDP install — see Backend status).

## Category

**Developer Tooling & Host Tools** — QNX Global Hackathon
(<https://qnx.devpost.com/>). Also targets the **Best Use of
QNX-specific Technologies** bonus ($3,500) via native QNX message
passing in the example tests.

## Project URL

- Repository: <https://github.com/endg9/qnxtest> (public, MIT)
- Demo video: <https://youtu.be/rPYdUuDvkgw> (public, uploaded by yz 9 Dec 2026)

## Title

**qnxtest — On-Target Test Harness for QNX 8.0**

## Tagline

One command from C test source to a pass/fail verdict on a real QNX
8.0 target (QEMU) — or in host simulation when no SDP is available.

## Description (for Devpost)

Testing QNX code usually means hand-rolling the whole loop:
cross-compile, build an IFS image, boot QEMU, watch the serial
console, and eyeball whether the tests passed. `qnxtest` turns that
loop into one command with a machine-readable verdict:

```sh
# Run from the repository root — no installation needed.
python3 -m qnxtest init demo                 # scaffold a QNX test project
python3 -m qnxtest check demo                # offline static checks, no SDP
python3 -m qnxtest run --backend sim demo    # host simulation (gcc)
python3 -m qnxtest run --backend qemu demo   # real QNX 8.0 target in QEMU
```

`qnxtest` is a Python standard-library-only CLI (Python 3.8+, zero
pip dependencies). It scaffolds real QNX 8.0 test projects, validates
them statically without the SDP, and executes them either on a real
QNX target in QEMU or in host simulation — with the same TAP parsing
and JUnit XML reporting pipeline in both cases, so CI can consume the
verdict either way.

**How it is different:** `qnxrun` boots QEMU images; QNX-Pulse is a
web studio for tracing and inspection. `qnxtest` is neither — it is
CLI-first and CI-native, focused on one job: execute tests on target
and judge them (TAP + JUnit + exit code).

**No fake passes:** a test that was not actually executed on QNX is
never reported as a pass. In `sim` mode, QNX-only tests are reported
as TAP `SKIP` with an explicit reason
(`requires QNX target (ChannelCreate)`), and timer tests are labelled
`(sim: clock_gettime stands in for ClockTime)`.

## Features

- `doctor` — checks the host for the QNX SDP (`qcc`, `mkqnximage`),
  QEMU, and the host toolchain; honest non-zero exit when anything
  is missing.
- `init` — scaffolds a real QNX 8.0 test project (TAP framework,
  example tests, `qcc` Makefile, mkifs `.build`, secpol,
  `qnxtest.toml`).
- `check` — offline static validation: `.build` boot order
  (`startup-*` first, `procnto` last), Makefile ↔ `.build` binary
  consistency, basic secpol sanity, `#ifdef __QNX__` guard scan.
  Text + JSON reports.
- `run` — build → image → boot → execute → parse TAP from serial →
  JUnit XML → exit code is the verdict. Backends: `sim` (verified end
  to end locally from a clean checkout; GitHub Actions CI is blocked
  by a billing lock on the account) and `qemu` (implemented; needs
  SDP to verify E2E).

## Proof of QNX connection (for judges)

- `examples/demo/tests/test_ipc.c` — real calls: `ChannelCreate`,
  `ConnectAttach`, `MsgSend`, `MsgReceive`, `MsgReply`,
  `ChannelDestroy` (under `#ifdef __QNX__`).
- `examples/demo/tests/test_timer.c` — `ClockTime(CLOCK_MONOTONIC)`
  and `ClockTime(CLOCK_REALTIME)`.
- `examples/demo/demo.build` — real mkifs buildfile: `startup-x86`
  first, `procnto` last, test binaries listed, autostart script runs
  the tests on boot.
- `examples/demo/Makefile` — `qcc -V gcc_ntox86_64` target build;
  `gcc` host build for `sim`.
- `examples/demo/demo.secpol` — minimal security policy.
- `qnxtest/runner.py` — `run_qemu()`, `build_qemu_image()`,
  `boot_qemu_and_collect()` (QEMU serial TAP collection).
- `qnxtest/checks.py` — static validator (`boot-order`,
  `makefile-missing-binary`, `unguarded-qnx-api`).

## How to reproduce (judges)

```sh
git clone https://github.com/endg9/qnxtest.git
cd qnxtest
python3 -m unittest discover -s tests -v   # 22 unit tests
python3 -m qnxtest init demo
python3 -m qnxtest check demo
python3 -m qnxtest run --backend sim demo  # exit 0, JUnit XML in demo/junit.xml
```

No SDP, no QEMU, no pip install needed for the above — run everything
from the repository root (do not `cd` into `demo`: `python3 -m qnxtest`
only resolves from the repository root). For the `qemu` backend:
install QNX SDP 8.0 with a free myQNX account
(<https://www.qnx.com/getqnx>), `source ~/qnx800/qnxsdp-env.sh`,
then `python3 -m qnxtest run --backend qemu demo` (`demo` here is the
freshly scaffolded project; the checked-in equivalent is `examples/demo`).

## Backend status (honest)

| Backend | Status |
|---|---|
| `sim` | Verified end to end locally from a clean checkout (no SDP).
GitHub Actions CI has not run yet — blocked by a billing lock on the
account. |
| `qemu` | Implemented, **not yet verified end to end** — the SDP 8.0
licence is deployed and activated on the myQNX account and QNX
Software Center 2.0.4 is installed, but the SDP baseline install
is blocked on repository authorisation (the installer CLI needs
the myQNX password, which cannot be passed from the Secure Vault).
Code path is complete; verification needs the SDP 8.0 install, then
`run --backend qemu` on real QNX 8.0 in QEMU. |

## Video — RECORDED 9 Dec 2026

- Real terminal recording (no AI video), **100.5 s** (< 3 minutes), no
  copyrighted music. File: `~/workspace/hackathons/qnx/qnxtest-demo.mp4`
  (1280x720, H.264, SHA-256
  `b6a7fb9fc0112c28f6bfb757cab4ca90b46e782f9b2a155483de596d1cedbe62`).
- Shows: `doctor` (missing SDP reported honestly) → `init` →
  `check` → `run --backend sim` (TAP + JUnit) → unit tests 22/22.
- Title + description + tags ready in `~/workspace/hackathons/qnx/VIDEO.md`.
- Title: "qnxtest — On-Target Test Harness for QNX 8.0
  (QNX Global Hackathon)"
- Tags: QNX, QNX 8.0, QNX SDP, test harness, TAP, JUnit,
  QEMU, embedded testing, CI

## Steps left for yz (submit on Devpost)

1. DONE — video public at <https://youtu.be/rPYdUuDvkgw> (uploaded by yz
   9 Dec 2026; title/description/tags in `~/workspace/hackathons/qnx/VIDEO.md`).
2. (Recommended, for the strongest proof) Finish the qemu end-to-end
   proof: the free SDP 8.0 licence is already requested, accepted,
   deployed and activated on the myQNX account (Endang Rusli), and
   QNX Software Center 2.0.4 is installed — but installing the SDP
   baseline is blocked on repository authorisation: the installer
   CLI only accepts the myQNX password (`-myqnx.password`), which
   cannot be handed to the command line from the Secure Vault. Once
   that is resolved, install the baseline, run
   `python3 -m qnxtest run --backend qemu examples/demo`, and update the
   "Backend status" line to "verified E2E" with the terminal output.
   The submission is valid without this step (sim backend verified,
   qemu backend implemented) — it only strengthens it.
3. On <https://qnx.devpost.com/>: "Enter a Submission", category
   **Developer Tooling & Host Tools**, paste title/tagline/description
   from this file, repo URL <https://github.com/endg9/qnxtest>,
   video URL, submit before **15 Dec 2026 14:00 ET (= 16 Dec 2026
   02:00 WIB)**.

## What is NOT yet proven (honest list)

- `run --backend qemu` end to end on real QNX 8.0 — blocked on the
  SDP **install**, not on the licence: the myQNX account is active,
  the free SDP 8.0 licence is requested, accepted, deployed and
  activated, and QNX Software Center 2.0.4 is installed. What is
  still missing is the SDP baseline download: the installer
  repository requires myQNX authorisation, and the installer CLI
  only accepts the myQNX password (`-myqnx.password`), which cannot
  be handed to the command line from the Secure Vault (parent asked
  yz on 9 Dec; unanswered). Once the baseline is installed,
  `python3 -m qnxtest run --backend qemu examples/demo` can run.
  Everything else in this package is proven and reproducible without
  it.
