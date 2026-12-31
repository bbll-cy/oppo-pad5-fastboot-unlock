# 实测证据与输出

以下均为本机（OPPO Pad 5 / `OPD2506` / `16.0.0.204` / 内核 `6.6.66`）在 Windows 上实际跑出来的结果。序列号等个人标识已用 `<REDACTED>` 替换。

## 1. 写入前的分区与镜像

```text
$ adb shell 'getprop ro.boot.slot_suffix'
_a

$ adb shell 'ls -l /dev/block/by-name/lk_a; readlink -f /dev/block/by-name/lk_a; blockdev --getsize64 /dev/block/by-name/lk_a'
lrwxrwxrwx 1 root root 16 ... /dev/block/by-name/lk_a -> /dev/block/sdc39
/dev/block/sdc39
16777216
```

```text
$ sha256sum lk_a.img
9f640e0df3b4e31aecd695739f8258efd565e6a37bc340576da6f2b6024213f4  lk_a.img
```

设备端读出的哈希与之相同：

```text
$ adb shell 'sha256sum /dev/block/by-name/lk_a'
9f640e0df3b4e31aecd695739f8258efd565e6a37bc340576da6f2b6024213f4  /dev/block/by-name/lk_a
```

## 2. 补丁分析与自检

`mtk-lk-unlock analyze`（原厂镜像）：

```text
mode: analyze
lk_size: 1311344
base_va: 0xffff000090700000
signatures_ok: True
ok_string_offsets: ['0xfded1']
pass_string_offsets: ['0xfdeb3']
extra_signatures_found: 3
verify_function_va: 0xffff0000907626e0
call_sites: ['0xffff00009070ae04']
supported: True
patch_site:
    file_offset: 0xae04
    bytes: 375e0194 -> 1f2003d5 (nop)
```

`mtk-lk-unlock patch --json`：

```json
{
  "lk_size": 1311344,
  "base_va": "0xffff000090700000",
  "verify_function_va": "0xffff0000907626e0",
  "errors": [],
  "resigned_partitions": ["lk"],
  "verification": {
    "ok": true,
    "detail": "single 4-byte nop at file offset 0xae04 (va 0xffff00009070ae04)",
    "file_offset": "0xae04"
  }
}
```

镜像结构（lkpatcher 重新解析）：

```text
partitions: lk, bl2_ext, aee, lk_main_dtb, lk_dtbo

original:
  lk:         header.size=512 data_size=1311344 cert2_len=995  matches_cert2=True
  bl2_ext:    header.size=512 data_size=885256  cert2_len=995  matches_cert2=True
  aee:        header.size=512 data_size=929376  cert2_len=995  matches_cert2=True
  lk_main_dtb:header.size=512 data_size=540954  cert2_len=995  matches_cert2=True
  lk_dtbo:    header.size=512 data_size=5100359 cert2_len=995  matches_cert2=True

patched:
  lk:         header.size=512 data_size=1311344 cert2_len=1085 matches_cert2=None (override bypass)
  lk computed header_hash 23da7db5fb686456c27f1fe67196fe8f1abe2af4f9059e9e9989162ed3b4fa9a
  lk computed image_hash  9ecc9673f237dcac9dc1280ffcb1046921e6861d5cccd2064bc5c64c15a96e23
```

进一步逐字节验证：

- `lk` 分区数据长度不变（1,311,344）；仅 4 字节差异，位于分区内偏移 `0xae04`：`375e0194 → 1f2003d5`
- 整个 16 MB `lk_a` 镜像里该位置为 `0xb004`（前面有 0x200 字节镜像头）
- `cert2`：995 → 1085 字节；新增前缀 90 字节为 DER 的 `[0]` 哈希覆盖块：

```text
a05806076086769316020403210023da7db5fb686456c27f1fe67196fe8f1abe2af4f9059e9e9989162ed3b4fa9a
a0600607608676931602010321009ecc9673f237dcac9dc1280ffcb1046921e6861d5cccd2064bc5c64c15a96e23
```

  其中分别包含上面的 header_hash 与 image_hash；尾部的 995 字节与**原厂 cert2 完全一致**（原厂签名保留）
- `bl2_ext`、`aee`、`lk_main_dtb`、`lk_dtbo` 内容未变
- 重建后总长 16,777,296 字节；第 16,777,216 字节之后的 80 字节全为 `00`，截断得到 16,777,216 字节镜像

最终写入镜像哈希：

```text
030c5a7d4a43a8e87745244b813372fb4304446539caaef113c00a93597d4905  lk_a_patched_16m.img
```

用同一工具重跑一遍 `patch`，产物 SHA-256 与已有文件逐字节一致（可复现）。

## 3. 写入与回读

```text
$ adb push lk_a_patched_16m.img /data/local/tmp/lk_a_patched_16m.img
lk_a_patched_16m.img: 1 file pushed ... 16777216 bytes

$ adb shell 'sha256sum /data/local/tmp/lk_a_patched_16m.img'
030c5a7d4a43a8e87745244b813372fb4304446539caaef113c00a93597d4905  /data/local/tmp/lk_a_patched_16m.img

$ adb shell 'dd if=/data/local/tmp/lk_a_patched_16m.img of=/dev/block/by-name/lk_a bs=1048576 conv=fsync'
16+0 records in
16+0 records out
16777216 bytes (16 M) copied, 0.038 s, 421 M/s

$ adb shell 'sync; sha256sum /dev/block/by-name/lk_a'
030c5a7d4a43a8e87745244b813372fb4304446539caaef113c00a93597d4905  /dev/block/by-name/lk_a
```

## 4. `adb reboot bootloader` 之后

`adb devices`：空。

Windows PnP（安装驱动之前）：

```text
Status Class FriendlyName InstanceId
Error  Android  USB\VID_0E8D&PID_201C\<REDACTED>
Problem: CM_PROB_FAILED_INSTALL (Code 28)
CompatibleIds: USB\COMPAT_VID_0E8D&Class_FF&SubClass_42&Prot_03; ...
```

用 libusb 读取 USB 描述符：

```text
DEV 0x0e8d 0x201c bcdUSB 512 bcdDevice 256 bus 1 addr 8 speed 3
itf 0 alt 0 class 0xff sub 0x42 proto 0x3
  ep 0x81 (bulk IN, 512), ep 0x01 (bulk OUT, 512)
```

`Class FF / SubClass 42 / Protocol 03` 即 fastboot 接口。

安装 Zadig WinUSB 后：

```text
Status Class     FriendlyName InstanceId
OK     USBDevice Android      USB\VID_0E8D&PID_201C\<REDACTED>
Service: WinUSB
INF: oem67.inf
```

但 Google `fastboot.exe 37.0.3` 的 `fastboot devices` 仍为空（原因见 `02-walkthrough.md` §6.2）。

## 5. 裸 fastboot 协议查询

使用 `scripts/fb_raw.py`（pyusb + libusb）直接通信：

```text
>>> getvar:unlocked
    'OKAYno'
>>> getvar:current-slot
    'OKAYa'
>>> getvar:is-userspace
    'OKAYno'
>>> flashing get_unlock_ability
    'INFOunlock_ability is true\n'
    'OKAY'
```

`getvar:all`（序列号已打码，保留了高频关注的项；完整输出较长）：

```text
INFO	off-mode-charge: 1
INFO	slot-retry-count:b: 7
INFO	slot-retry-count:a: 7
INFO	slot-successful:b: no
INFO	slot-successful:a: yes
INFO	slot-unbootable:b: no
INFO	slot-unbootable:a: no
INFO	slot-count: 2
INFO	current-slot: a
INFO	unlocked: no
INFO	secure: yes
INFO	partition-type:userdata: f2fs
INFO	partition-size:userdata: 36aeff8000
INFO	partition-size:vbmeta_vendor_b: 800000
INFO	partition-size:vbmeta_vendor_a: 800000
INFO	partition-size:vbmeta_system_b: 800000
INFO	partition-size:vbmeta_system_a: 800000
INFO	partition-size:vbmeta_b: 800000
INFO	partition-size:vbmeta_a: 800000
INFO	partition-size:super: 40d000000
INFO	partition-size:dtbo_b: 800000
INFO	partition-size:dtbo_a: 800000
INFO	partition-size:vendor_boot_b: 6000000
INFO	partition-size:vendor_boot_a: 6000000
INFO	partition-size:init_boot_b: 800000
INFO	partition-size:init_boot_a: 800000
INFO	partition-size:boot_b: 4000000
INFO	partition-size:boot_a: 4000000
INFO	partition-type:lk_b: raw
INFO	partition-type:lk_a: raw
INFO	partition-size:lk_b: 1000000
INFO	partition-size:lk_a: 1000000
INFO	version-baseband:
INFO	protocol_version: 2
INFO	is-userspace: no
INFO	serialno: <REDACTED>
INFO	product: k6991v1_64
INFO	max-download-size: 0x8000000
INFO	version-bootloader: k6991v1_64_653432f_202509231737
INFO	version: 0.5
OKAYDone!!
```

说明（十六进制）：`lk_a` 大小 `0x1000000` = 16 MB，`boot` 64 MB，`super` 0x40d000000 ≈ 16.2 GB。

> 对照：修改 lk 之前通过 `adb reboot fastboot` 进的是 fastbootd（`18D1:4EE0`），`getvar` 返回 `is-userspace: yes`、`product: ossi`、`secure: yes`、`unlocked: no`，且 `fastboot flashing unlock` → `FAILED (remote: 'Unable to open fastboot HAL')`。

## 6. 回系统

fastboot 下发送 `reboot` 后约 18 秒：

```text
$ adb devices
List of devices attached
<REDACTED>      device

$ adb shell 'getprop sys.boot_completed; getprop ro.boot.slot_suffix; getprop ro.boot.verifiedbootstate; getprop ro.boot.flash.locked; getprop ro.boot.veritymode; uptime'
1
_a
green
1
enforcing
 19:22:34 up 0 min, ...
```

系统正常启动、仍为锁定状态（`flash.locked=1`）、启动验证为绿色（`green`）。`su` 不可用（临时 root 按预期失效）。
