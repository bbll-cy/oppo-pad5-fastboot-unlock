# 背景、走过的弯路与方案取舍

## 目标

对 OPPO Pad 5（`OPD2506`，ColorOS 16.0.0.204，内核 6.6.66，MT6991 / 天玑 9400+）：

- 只想要“**能进真正的 fastboot 且具备解锁 BL 的能力**”；
- **不实际解锁**、不清数据、不升级到 16.0.9.400 + 内核 6.6.118；
- 尽量不依赖不可靠的刷机工具。

## 先明确几个概念

| 模式 | 进入方式 | USB ID | 能做什么 |
| --- | --- | --- | --- |
| 系统 / Android | 正常开机 | OPPO `22D9:*` (ADB) | 日常使用，`adb reboot bootloader` |
| fastbootd（用户空间 fastboot） | `adb reboot fastboot` 或从系统“重启到 fastboot” | `18D1:4EE0`，`is-userspace: yes` | 逻辑分区刷写；**锁态不能解锁**；`flashing unlock` 报 `Unable to open fastboot HAL` |
| LK fastboot（真 bootloader fastboot） | 修改后的 `lk_a` 生效后 `adb reboot bootloader` | `0E8D:201C`，接口 `FF/42/03`，`is-userspace: no` | `fastboot` 协议；`flashing get_unlock_ability`、`flashing unlock` 等 |
| BROM / Preloader | 关机组合键 / EDL | `0E8D:0003` / `0E8D:2000` 等 | 底层读写；**本机从未枚举成功** |

## 走过的弯路

### 1. 官方 16.0.9.400 教程路线

社区教程（`ZincGluxx/OPPO-Pad-5-Unlock`）的已知真机配置是 `16.0.9.400` + 内核 `6.6.118`，通过下载全量包、写 inactive slot、系统更新切槽，再进 fastboot 解锁。

- 用户明确不想升级到 9.400；
- `16.0.0.204` 的全量包直链已 403 过期，无法在线重新提取 9.400 镜像；
- 本机 **B 槽是空的**（`lk_b` / `boot_b` 等全 0），没有“先写另一槽再切槽”的条件，写空槽也开不了机。

### 2. `adb reboot fastboot`（fastbootd）

这是最早验证成功的“fastboot”，但 `getvar all` 明确显示：

```text
is-userspace: yes
unlocked: no
secure: yes
current-slot: a
```

`fastboot flashing unlock` 返回：

```text
FAILED (remote: 'Unable to open fastboot HAL')
```

fastbootd 只是用户空间的 fastboot 实现，锁态下既不能解锁也不能刷分区。**它不是我们要的 fastboot。**

### 3. BROM / Preloader / DA 路线

试过：

- `adb reboot edl`：只是普通重启，进系统；
- 关机键组合（音量上下 + 插线等）：进的是 **ColorOS 恢复菜单**（重启/格式化/关机），不是 BROM；
- `adb reboot -p` 关机插电：自动以 `cold,charger` 开机；
- MTK9400-Pro / MTK DeepLoader v2.0.0（内置 `OPLUS_DA_mt6991.bin` + `OPLUS_mt6991.auth`，`mtk.py printgpt`）轮询：全程没有出现任何 Preloader/BROM USB 设备，DA 握手从未开始，自然“拿不到分区表”。

结论：**按当时尝试的方式，本机的 Preloader/BROM 不向 Windows 暴露**，没有可用的底层救砖/回读通道。这也是后来“直接写 `lk_a` 风险很高”的根本原因。

> **后续更新（2026-12-31 晚）**：作者之后通过另一套断电/按键时序成功进入 BROM，MTK DeepLoader（C16）读到了完整 GPT，并完成了 92 个分区的全盘备份与关键分区备份。因此 BROM 不是绝对进不去；具体入口步骤待作者补充。写 `lk_a` 前的风险评估应以“你当前是否能进 BROM”为准。

### 4. 临时 root 反复掉

LSPrivilege 的 root 在普通重启后必然失效；每次重开都要重新执行一次。KernelSU 的“ADB Root”开关在越狱模式下偶尔需要手动关-开一次才会让 `adbd` 以 root 跑起来（`/system/bin/su` 才会出现）。这些细节写在 `02-walkthrough.md`。

## 最终方案：只改 `lk_a` 的 `fastboot_unlock_verify`

关键观察：解锁校验逻辑在 LK 里的 `fastboot_unlock_verify` 函数，`mtk-lk-unlock` 通过字符串签名定位它和唯一 BL 调用点，把它 NOP 掉（4 字节），使解锁校验直接通过；为了让 preloader 接受被改过的镜像，再用 `lkpatcher` 的 cert2 `override` 策略重签 `lk` 子分区。

优点：

- 不需要全量包、不需要切槽、不需要降级/升级；
- 只改 A 槽 `lk`，**boot / vbmeta / super / 数据分区全不动**；
- 改完 still locked（`unlocked: no`），系统正常启动；
- 补丁镜像与原厂镜像的 `lk` 数据差异**可证明只有 4 字节**。

代价：

- 写错/镜像不兼容时没有 BROM 可救；
- 以后 OTA 可能覆盖 `lk_a`；
- `cert2` 的 override 依赖 MTK 校验实现接受前置的哈希覆盖块，未在本机之外的设备上验证。

## 实测结果

写完 `lk_a` 重启到 bootloader 后：

```text
getvar:is-userspace   -> OKAYno
getvar:unlocked       -> OKAYno
getvar:secure         -> OKAYyes
getvar:current-slot   -> OKAYa
getvar:all            -> version-bootloader: k6991v1_64_653432f_202509231737
flashing get_unlock_ability -> INFO unlock_ability is true / OKAY
```

之后发送 `reboot` 回系统正常开机（`verifiedbootstate=green`，`flash.locked=1`）。详见 `03-evidence.md`。
