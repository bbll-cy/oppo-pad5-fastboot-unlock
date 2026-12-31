#!/usr/bin/env python3
"""Minimal raw USB fastboot client (read-only by default).

Why this exists
---------------
On OPPO Pad 5 (OPD2506) the real LK fastboot enumerates as USB 0E8D:201C
(interface class 0xFF / subclass 0x42 / protocol 0x03).  Windows has no
built-in driver for that ID.  Installing a generic WinUSB driver with Zadig
makes the device usable from libusb, but Google's fastboot.exe may still not
list it.  This script talks the fastboot protocol directly over libusb.

Protocol notes (fastboot 0.4 USB transport)
-------------------------------------------
* Host -> device: one raw ASCII command per bulk-OUT transfer (no length
  prefix, <= 64 bytes).
* Device -> host: packets starting with OKAY / FAIL / INFO followed by text.
  DATA packets (download data phase) are not supported here.
* The first read after boot can time out, so reads are retried until an
  OKAY/FAIL is seen or the overall timeout expires.

Default policy
--------------
Only the following commands are allowed without --allow-unsafe:
  getvar:*
  flashing get_unlock_ability
  reboot / reboot-bootloader / powerdown
Anything else (flash, erase, unlock, ...) is refused.  This tool never
implements the DATA phase, so it cannot flash/erase anything anyway.
"""

from __future__ import annotations

import argparse
import os
import sys
import time

DEFAULT_VID = 0x0E8D
DEFAULT_PID = 0x201C
MAX_CMD_LEN = 64


def allowed_command(cmd: str) -> bool:
    cmd = cmd.strip()
    if cmd.startswith("getvar:"):
        return True
    if cmd == "flashing get_unlock_ability":
        return True
    if cmd in ("reboot", "reboot-bootloader", "powerdown"):
        return True
    return False


def load_backend(explicit: str | None):
    try:
        import usb.backend.libusb1 as libusb1
    except Exception as exc:  # pragma: no cover
        raise SystemExit("pyusb is required: pip install pyusb") from exc

    candidates = []
    if explicit:
        candidates.append(explicit)
    if os.environ.get("LIBUSB1"):
        candidates.append(os.environ["LIBUSB1"])
    here = os.path.dirname(os.path.abspath(__file__))
    candidates += [
        os.path.join(here, "libusb-1.0.dll"),
        os.path.join(os.getcwd(), "libusb-1.0.dll"),
    ]

    def find_library(name: str):
        if explicit:
            if not os.path.isfile(explicit):
                raise SystemExit(f"libusb library not found: {explicit}")
            return explicit
        for cand in candidates:
            if os.path.isfile(cand):
                return cand
        return None  # let libusb1 search the system

    backend = libusb1.get_backend(find_library=find_library)
    if backend is None:
        raise SystemExit(
            "Could not load libusb-1.0. Install it or pass --libusb PATH "
            "(on Windows: libusb-1.0.dll; on Linux: libusb-1.0.so.0)."
        )
    return backend


def open_device(backend, vid: int, pid: int):
    import usb.core
    import usb.util

    dev = usb.core.find(idVendor=vid, idProduct=pid, backend=backend)
    if dev is None:
        raise SystemExit(
            f"No USB device {vid:04x}:{pid:04x} found. "
            "Is the tablet in fastboot mode and the driver installed?"
        )
    try:
        dev.set_configuration()
    except Exception:
        pass
    try:
        if dev.is_kernel_driver_active(0):
            dev.detach_kernel_driver(0)
    except Exception:
        pass
    try:
        usb.util.claim_interface(dev, 0)
    except Exception:
        pass

    cfg = dev.get_active_configuration()
    itf = cfg[(0, 0)]
    ep_out = usb.util.find_descriptor(
        itf,
        custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress)
        == usb.util.ENDPOINT_OUT,
    )
    ep_in = usb.util.find_descriptor(
        itf,
        custom_match=lambda e: usb.util.endpoint_direction(e.bEndpointAddress)
        == usb.util.ENDPOINT_IN,
    )
    if ep_out is None or ep_in is None:
        raise SystemExit("bulk IN/OUT endpoints not found on interface 0")
    return dev, ep_out, ep_in, itf


def read_reply(ep_in, timeout_s: float, quiet: bool):
    import usb.core

    deadline = time.time() + timeout_s
    messages: list[tuple[str, str]] = []
    while time.time() < deadline:
        try:
            data = bytes(ep_in.read(512, timeout=500))
        except usb.core.USBTimeoutError:
            if messages:
                # keep waiting until deadline for more packets
                continue
            continue
        if not data:
            continue
        text = data.decode("utf-8", "replace")
        status, payload = text[:4], text[4:]
        if status not in ("OKAY", "FAIL", "INFO", "DATA"):
            messages.append(("RAW", text))
            continue
        messages.append((status, payload))
        if not quiet:
            show = payload.replace("\n", "\\n")
            print(f"  {status}: {show}")
        if status in ("OKAY", "FAIL"):
            return messages, status
        if status == "DATA":
            print("  ! DATA phase is not supported by this script; stopping.")
            return messages, status
    return messages, None


def send_command(ep_out, ep_in, cmd: str, timeout_s: float, quiet: bool):
    raw = cmd.encode("ascii")
    if len(raw) > MAX_CMD_LEN:
        raise SystemExit(f"command too long ({len(raw)} > {MAX_CMD_LEN}): {cmd!r}")
    ep_out.write(raw, timeout=2000)
    return read_reply(ep_in, timeout_s, quiet)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Raw USB fastboot query tool (read-only by default)"
    )
    ap.add_argument("--vid", type=lambda s: int(s, 0), default=DEFAULT_VID)
    ap.add_argument("--pid", type=lambda s: int(s, 0), default=DEFAULT_PID)
    ap.add_argument("--libusb", help="path to libusb-1.0 shared library")
    ap.add_argument("--timeout", type=float, default=3.0, help="reply timeout (s)")
    ap.add_argument(
        "--allow-unsafe",
        action="store_true",
        help="allow commands outside the read-only allowlist",
    )
    sub = ap.add_subparsers(dest="action", required=True)

    sub.add_parser("info", help="run getvar:all")
    p_gv = sub.add_parser("getvar", help="run getvar:<name> (one or more names)")
    p_gv.add_argument("names", nargs="+")
    p_cmd = sub.add_parser("cmd", help="send raw command(s)")
    p_cmd.add_argument("commands", nargs="+")
    sub.add_parser("reboot", help="send 'reboot' (back to Android)")

    args = ap.parse_args(argv)

    if args.action == "info":
        commands = ["getvar:all"]
    elif args.action == "getvar":
        commands = [f"getvar:{n}" for n in args.names]
    elif args.action == "cmd":
        commands = args.commands
    elif args.action == "reboot":
        commands = ["reboot"]
    else:  # pragma: no cover
        ap.error("unknown action")

    for cmd in commands:
        if not allowed_command(cmd) and not args.allow_unsafe:
            raise SystemExit(
                f"refusing non-read-only command {cmd!r}; pass --allow-unsafe "
                "only if you really mean it"
            )

    backend = load_backend(args.libusb)
    _dev, ep_out, ep_in, _itf = open_device(backend, args.vid, args.pid)

    rc = 0
    for cmd in commands:
        print(f">>> {cmd}")
        try:
            messages, final = send_command(
                ep_out, ep_in, cmd, args.timeout, quiet=(args.action == "info")
            )
        except Exception as exc:
            print(f"  ERROR: {type(exc).__name__}: {exc}")
            rc = 1
            continue
        if args.action == "info":
            for status, payload in messages:
                if status == "INFO":
                    line = payload.strip()
                    if line.startswith("\t"):
                        line = line[1:]
                    print(line)
                elif status in ("FAIL", "RAW"):
                    print(f"{status}: {payload.strip()}")
        if final is None:
            print("  (no OKAY/FAIL within timeout)")
            rc = 1
        elif final == "FAIL":
            rc = 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
