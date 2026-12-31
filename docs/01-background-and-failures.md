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

**最初几次尝试（失败）**：

- `adb reboot edl`：只是普通重启，进系统；
- 关机键组合：当时没有**一直按住音量上+音量下+电源键**（松开或只按一部分），进的是 ColorOS 恢复菜单或自动充电开机；
- MTK9400-Pro / MTK DeepLoader v2.0.0（内置 `OPLUS_DA_mt6991.bin` + `OPLUS_mt6991.auth`，`mtk.py printgpt`）轮询：只盯着 MTK 常见的 `0E8D:0003` / `0E8D:2000` 设备，全程没有出现，DA 握手从未开始，自然“拿不到分区表”。

**后来成功的方法（实测）**：

1. 平板彻底关机；
2. **一直按住 音量上 + 音量下 + 电源键**，不要松手；
3. 插 USB 线连电脑（继续按住）；
4. Windows 会出现 OPPO 的下载/Preloader 端口 **`22D9:0006`**（不是 `0E8D:*`，也不是正常系统的 ADB 端口 `22D9:2769`）；
5. 用 Zadig 2.9：`Options → List All Devices` → 选 `22D9:0006` → 驱动选 `WinUSB` → `Install Driver`；
6. 打开 MTK DeepLoader v2.0.0，选 `C16`（成功日志配置为 `C16` + BROM，auth 使用工具内置的 `OPLUS_DA_mt6991.bin` / `OPLUS_mt6991.auth`），连接后即可读取完整 GPT。

作者用这套方法完成了 **92 个分区的全盘备份** 和 **关键分区备份**（含 `lk_a`、`boot`、`super`、`nvdata`、`nvram`、`persist`、`otp`、`seccfg` 等）。所以进入下载模式的关键是：**按键组合要一直按住，并且端口是 OPPO 的 `22D9:0006`**。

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

- 写错/镜像不兼容可能硬砖；虽然后来实测能进 `22D9:0006`（DeepLoader C16）做备份/恢复，但恢复过程繁琐，仍应视为高风险操作；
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
