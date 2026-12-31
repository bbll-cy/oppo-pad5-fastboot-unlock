#!/usr/bin/env python3
"""Verify a patched LK image before flashing it.

Usage:
    python check_lk_patch.py ORIGINAL_LK.img PATCHED_LK_16M.img

Checks (using lkpatcher's LK image parser):
  1. The 'lk' sub-partition has the same size in both images.
  2. Its data differs by exactly 4 bytes, and the new bytes are the ARM64 NOP
     instruction (1f 20 03 d5) -- i.e. the unlock-verify BL call was NOPed.
  3. All other sub-partitions (bl2_ext, aee, lk_main_dtb, lk_dtbo) have
     identical sizes and data.
  4. The patched cert2 starts with an override block that contains the new
     header hash and image hash, and ends with the ORIGINAL cert2 bytes
     (so the original signature is preserved).
  5. Both files parse as valid LK images.

Notes:
  * The tool prints the NOP at lk-partition offset 0xae04; the full 16 MB
    lk_a image has a 0x200-byte header, so the byte lives at 0xb004 there.
  * This script only reads files; it never touches a device.

Requires: lkpatcher (see requirements.txt).
"""

from __future__ import annotations

import os
import sys

NOP = b"\x1f\x20\x03\xd5"


def fail(msg: str) -> None:
    print(f"FAIL: {msg}")
    raise SystemExit(1)


def main() -> int:
    if len(sys.argv) != 3:
        print(__doc__)
        return 2

    orig_path, new_path = sys.argv[1], sys.argv[2]

    try:
        from lkpatcher.patcher import LkPatcher
    except Exception as exc:
        fail(f"cannot import lkpatcher ({exc}); pip install -r requirements.txt")

    orig = LkPatcher(image=orig_path).image
    new = LkPatcher(image=new_path).image

    for label, img in (("original", orig), ("patched", new)):
        if "lk" not in img.partitions:
            fail(f"{label} image has no 'lk' sub-partition")

    o_lk, n_lk = orig.partitions["lk"], new.partitions["lk"]
    o_data, n_data = bytes(o_lk.data), bytes(n_lk.data)

    if len(o_data) != len(n_data):
        fail(f"lk size changed: {len(o_data)} -> {len(n_data)}")

    diffs = [i for i in range(len(o_data)) if o_data[i] != n_data[i]]
    if len(diffs) != 4 or diffs[0] + 3 != diffs[3]:
        fail(
            f"expected exactly 4 consecutive differing bytes in lk data, "
            f"got {len(diffs)} (first at {hex(diffs[0]) if diffs else 'n/a'})"
        )
    off = diffs[0]
    if n_data[off:off + 4] != NOP:
        fail(
            f"bytes at lk offset {hex(off)} are {n_data[off:off + 4].hex()}, "
            f"expected NOP {NOP.hex()}"
        )
    # The NOP must replace a BL to the verify function; original should not
    # already be NOP (otherwise the image was patched twice / wrong file).
    if o_data[off:off + 4] == NOP:
        fail("original image already has NOP at the call site")

    # Other sub-partitions must be untouched.
    names = set(orig.partitions) | set(new.partitions)
    for name in sorted(names - {"lk"}):
        if name not in orig.partitions or name not in new.partitions:
            fail(f"sub-partition '{name}' missing on one side")
        a, b = orig.partitions[name], new.partitions[name]
        if bytes(a.data) != bytes(b.data):
            fail(f"sub-partition '{name}' data changed")
        if len(a.cert2.data) != len(b.cert2.data) or bytes(a.cert2.data) != bytes(b.cert2.data):
            fail(f"sub-partition '{name}' cert2 changed")

    # cert2 override check for lk.
    o_cert = bytes(o_lk.cert2.data)
    n_cert = bytes(n_lk.cert2.data)
    if len(n_cert) <= len(o_cert):
        fail("patched cert2 is not larger than the original (no override block?)")
    if n_cert[-len(o_cert):] != o_cert:
        fail("patched cert2 does not end with the untouched original cert2")
    override = n_cert[: len(n_cert) - len(o_cert)]
    header_hash, image_hash = n_lk.compute_hashes()
    if header_hash not in override or image_hash not in override:
        fail("override block does not contain the patched header/image hashes")

    size_orig = os.path.getsize(orig_path)
    size_new = os.path.getsize(new_path)
    print(f"OK  original : {orig_path}  ({size_orig} bytes)")
    print(f"OK  patched  : {new_path}  ({size_new} bytes)")
    print(f"OK  lk sub-partition: {len(n_data)} bytes, exactly 4 bytes differ")
    print(f"OK    at lk offset {hex(off)}: {o_data[off:off+4].hex()} -> {n_data[off:off+4].hex()} (NOP)")
    print(f"OK    full-image offset = {hex(off + 0x200)} (0x200-byte LK image header)")
    print(
        f"OK  cert2: {len(o_cert)} -> {len(n_cert)} bytes "
        f"(+{len(n_cert) - len(o_cert)} override block, original signature kept)"
    )
    print(f"OK  override carries header hash {header_hash.hex()[:16]}... and image hash {image_hash.hex()[:16]}...")
    print(f"OK  other sub-partitions unchanged: {', '.join(sorted(names - {'lk'}))}")

    if size_new % 4096 == 0 and size_new in (0x1000000, 0x2000000):
        print(f"OK  patched file size {size_new} matches a partition-size multiple ({hex(size_new)})")
    else:
        print(f"NOTE patched file size is {size_new} bytes; make sure it fits your lk partition")
    print("RESULT: PASS (still verify the device-side hash yourself before flashing)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
