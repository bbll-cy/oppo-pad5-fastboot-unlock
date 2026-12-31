# 完整步骤：从临时 root 到写入 `lk_a`

> 以本机 OPPO Pad 5（`OPD2506`，`16.0.0.204`，内核 `6.6.66`）为准。所有路径、哈希都来自自己设备的实测。
>
> **警告**：最后一步写 `lk_a` 不可逆。作者写的时候还没有验证 BROM 通道；后来才实测出“按住 音量上+下+电源 进 `22D9:0006`”的方法（见文末附录和 `04-faq-and-risks.md`）。每一步都先核对输出，不要跳步。

## 0. 准备

- Windows 电脑 + 可用 adb（platform-tools）
- Python 3.10+（打补丁用）
- 设备已开启 USB 调试并授权电脑
- 临时 root 工具 LSPrivilege（`org.lsposed.lsprivilege`）已安装
- 工具：

```bash
pip install -r scripts/requirements.txt
# 另外获取 mtk-lk-unlock（按项目 README 安装/放置）
# https://github.com/ZincGluxx/mtk-lk-unlock
```

建议先建立自己的工作目录，并约定：

```text
work/
  lk_a.img                 # 原厂 lk_a（16 MB）
  lk_a_patched.img         # 工具输出（16 MB + 80 B）
  lk_a_patched_16m.img     # 截断到 16 MB，准备写入
```

## 1. 拿到临时 root

1. 平板开机，打开 LSPrivilege。
2. 主界面确认：配置已就绪、设备 `OPPO Pad 5`、内核 `6.6.66-...`。
3. 点底部 **执行**，等待走完；期间会出现内核日志滚动。
4. 完成标志：`exploit complete`、`SELinux permissive`（或之后回到 Enforcing）、出现 `[ksu] root script start uid=0`。

KernelSU 管理器显示“工作中 [越狱模式]”。

> 注意：普通重启后 root 会掉。之后每次操作前都要重做这一步。

### 让 adb 以 root 运行

```bash
adb devices
adb shell id          # 看到 uid=2000(shell) 说明还不是 root
```

打开 KernelSU 管理器 → 右上“设置” → 最下方 **以 Root 权限运行 adbd 守护进程**：

- 如果已经是开，**关一次再开一次**；
- 等几秒重连：

```bash
adb shell id                                  # uid=0(root) ... context=u:r:ksu:s0
adb shell ls -l /system/bin/su                # 应存在
```

（本机实战中仅 `adb root` 会报 `adbd cannot run as root in production builds`，必须在 KernelSU 设置里重开开关。）

### 确认设备状态

```bash
adb shell 'echo slot=$(getprop ro.boot.slot_suffix)'
# slot=_a

adb shell 'ls -l /dev/block/by-name/lk_a; readlink -f /dev/block/by-name/lk_a'
# lrwxrwxrwx ... /dev/block/by-name/lk_a -> /dev/block/sdc39

adb shell 'blockdev --getsize64 /dev/block/by-name/lk_a'
# 16777216
```

## 2. 提取并核对原厂 `lk_a`

```bash
adb shell 'dd if=/dev/block/by-name/lk_a of=/data/local/tmp/lk_a.img bs=1M'
adb pull /data/local/tmp/lk_a.img work/lk_a.img
sha256sum work/lk_a.img
```

本机 `16.0.0.204` 的值（仅供对照，其他固件会不同）：

```text
9f640e0df3b4e31aecd695739f8258efd565e6a37bc340576da6f2b6024213f4
```

设备端读一次哈希，确认两者一致：

```bash
adb shell 'sha256sum /dev/block/by-name/lk_a'
```

## 3. 离线打补丁（只读分析 → 生成）

假设 `mtk-lk-unlock` 已可 `python -m mtklkunlock`（包名以你获取的版本为准）。

```bash
python -m mtklkunlock analyze work/lk_a.img
```

本机输出：

```text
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

生成补丁镜像：

```bash
python -m mtklkunlock patch work/lk_a.img -o work/lk_a_patched.img --json
```

关键输出：

```text
"resigned_partitions": ["lk"]
"verification": { "ok": true, "detail": "single 4-byte nop at file offset 0xae04 (va 0xffff00009070ae04)" }
```

> 注：工具把 `lk` 子分区的文件偏移打印为 `0xae04`；整个 `lk_a` 镜像前有 0x200 字节包头，所以在 16 MB 全镜像里补丁位置是 `0xb004`，两者说的是同一处。

### 截断回分区大小

`lkpatcher` 的 cert2 override 让 `cert2` 从 995 字节变成 1085 字节（+90），重建后的镜像总长 **16,777,296 = 16 MB + 80 B**；多出的 80 字节在尾部，且**全是 0**（本来就属于 16 MB 分区末尾的零填充）。直接截到 16 MB：

```bash
python - <<'EOF'
p = open('work/lk_a_patched.img','rb').read()
assert len(p) == 16777296
tail = p[16777216:]
assert set(tail) == {0}, tail.hex()      # 确认丢掉的全是 0
open('work/lk_a_patched_16m.img','wb').write(p[:16777216])
print('ok, sha256 tail check passed')
EOF
sha256sum work/lk_a_patched_16m.img
```

本机结果：

```text
030c5a7d4a43a8e87745244b813372fb4304446539caaef113c00a93597d4905
```

### 自检（强烈建议）

```bash
python scripts/check_lk_patch.py work/lk_a.img work/lk_a_patched_16m.img
```

应看到：`lk` 分区只差 4 字节且为 NOP、`cert2` 前缀含新 header/image 哈希、原厂签名 cert2 完整保留、其他子分区未变。

## 4. 写入 `lk_a`（高风险，自行确认）

> 此时设备处于系统内、adb root 可用。写入前最后核对一次：

```bash
adb shell 'getprop ro.boot.slot_suffix; blockdev --getsize64 /dev/block/by-name/lk_a; sha256sum /dev/block/by-name/lk_a'
# _a
# 16777216
# 9f640e0d...（应等于原厂哈希）
```

推送并写入：

```bash
adb push work/lk_a_patched_16m.img /data/local/tmp/lk_a_patched_16m.img
adb shell 'sha256sum /data/local/tmp/lk_a_patched_16m.img'
# 应为 030c5a7d...

adb shell 'dd if=/data/local/tmp/lk_a_patched_16m.img of=/dev/block/by-name/lk_a bs=1048576 conv=fsync'
# 16+0 records in / 16+0 records out / 16777216 bytes copied

adb shell 'sync; sha256sum /dev/block/by-name/lk_a'
# 030c5a7d...（回读一致）
```

如果回读哈希不一致：**不要重启**，重新写入并再次回读；仍不一致就停下来排查（此时系统仍在内存中运行，重启前还有机会）。

## 5. 进入真正的 fastboot

```bash
adb reboot bootloader
```

等 10~20 秒，`adb devices` 会变空。检查 Windows 设备管理器 / PnP：

```powershell
Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match 'VID_0E8D|VID_18D1' }
# 应出现 USB\VID_0E8D&PID_201C\...
```

兼容 ID 会显示 `USB\COMPAT_VID_0E8D&Class_FF&SubClass_42&Prot_03`，即 fastboot 接口。

## 6. Windows 驱动与通信

### 6.1 让 libusb 能访问（Zadig）

Google `android_winusb.inf` 不含 `0E8D:201C`，系统默认 Code 28（无驱动）。

用 Zadig（官方：<https://github.com/pbatard/libwdi/releases>，写入时最新为 `v1.5.1` 的 `zadig-2.9.exe`）：

1. 以管理员运行 Zadig → `Options` → 勾 `List All Devices`
2. 选择 `Android (0E8D:201C)`
3. 目标驱动选 `WinUSB` → `Install Driver`

装好后设备状态变为 OK、类为 `USBDevice`、服务为 `WinUSB`。

### 6.2 为什么 `fastboot devices` 可能还是空

本机实测：装了通用 WinUSB 后，Google `fastboot.exe 37.0.3` 的 `fastboot devices` **仍然不列出设备**（它期望的驱动类/接口 GUID 与 Zadig 的 `USBDevice` 不同）。不需要重新折腾驱动，直接用本仓库的只读脚本通过 libusb 走 fastboot 协议：

```bash
python scripts/fb_raw.py --libusb path/to/libusb-1.0.dll info
```

Windows 上 `libusb-1.0.dll` 一般随 MTK 工具、pyusb 发行版或 libusb 官方包提供；脚本会依次尝试当前目录、脚本目录、`PATH`。

### 6.3 只读验证

```bash
python scripts/fb_raw.py getvar is-userspace    # OKAYno
python scripts/fb_raw.py getvar unlocked        # OKAYno
python scripts/fb_raw.py getvar secure          # OKAYyes
python scripts/fb_raw.py getvar current-slot    # OKAYa
python scripts/fb_raw.py cmd "flashing get_unlock_ability"
# INFO unlock_ability is true
# OKAY
python scripts/fb_raw.py info                   # 等同 getvar:all，变量较多
```

看到 `is-userspace: no` + `unlock_ability is true`，即目标达成。

> 本仓库脚本默认只允许只读命令/重启；不要在这里执行 `flashing unlock`，除非你明确要清数据解锁。

## 7. 回系统

在 fastboot 里发送：

```bash
python scripts/fb_raw.py reboot
```

或者长按平板电源键约 10 秒强制重启。回到系统后确认：

```bash
adb devices
adb shell 'getprop sys.boot_completed; getprop ro.boot.slot_suffix; getprop ro.boot.verifiedbootstate; getprop ro.boot.flash.locked'
# 1
# _a
# green
# 1
```

临时 root 会丢失；系统未解锁、数据未清。

## 8. 日常使用提醒

- 进真 fastboot：`adb reboot bootloader`（不要用 `adb reboot fastboot`，那是 fastbootd）。
- 解锁能力一直在，直到 `lk_a` 被覆盖（OTA / 线刷 / 重新锁 BL 等）。
- **不要 OTA**。如果必须更新，先确认新版 `lk_a` 状态或重新走一遍本流程。
- 解锁 `fastboot flashing unlock` 会清空数据；要做之前先备份并明确后果。

## 附：进入 Preloader / BROM（`22D9:0006`）做全盘备份

后来实测成功的进入方式：

1. 平板彻底关机；
2. **一直按住 音量上 + 音量下 + 电源键**，不要松手；
3. 插 USB 连电脑（继续按住）；
4. Windows 出现 OPPO 下载端口 **`22D9:0006`**；
5. Zadig 2.9：`Options → List All Devices` → 选 `22D9:0006` → `WinUSB` → `Install Driver`；
6. 打开 MTK DeepLoader v2.0.0，选 `C16`（成功日志为 `C16` + BROM，使用内置 `OPLUS_DA_mt6991.bin` / `OPLUS_mt6991.auth`）连接；
7. 在 DeepLoader 的“备份与恢复”里做全盘备份（作者备份到了 92 个分区）和关键分区备份（`nvdata`、`nvram`、`persist`、`otp`、`seccfg` 等）。

要点：**按键要一直按住**；端口是 OPPO 的 `22D9:0006`，不是 `0E8D:0003` / `0E8D:2000`（MTK 通用 BROM/Preloader）。写入/恢复操作仍然风险很高，备份是底线。
