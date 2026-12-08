# demo

QNX 8.0 test project, created by `qnxtest init demo`.

## Layout

- `tests/test_ipc.c` — QNX native message passing
  (ChannelCreate / MsgSend / MsgReceive / MsgReply / ChannelDestroy).
- `tests/test_timer.c` — ClockTime / timer tests.
- `qnx_tap.h` — tiny dependency-free TAP framework.
- `Makefile` — `make` (qcc, QNX target) or `make sim` (gcc, host).
- `demo.build` — mkifs buildfile for the QEMU image.
- `demo.secpol` — minimal security policy.
- `qnxtest.toml` — qnxtest configuration.

## Commands (run from the repository root)

```sh
python3 -m qnxtest check demo              # static checks, offline, no SDP needed
python3 -m qnxtest run --backend sim demo  # host simulation (gcc, no SDP needed)
python3 -m qnxtest run --backend qemu demo # real QNX 8.0 target in QEMU (needs SDP)
```

On the host, QNX-only tests are reported as TAP `SKIP` — never a
fake pass. On the real target they run for real.
