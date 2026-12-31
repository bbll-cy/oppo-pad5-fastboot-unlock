# OPPO Pad 5 (OPD2506) 真 fastboot + 解锁能力实践记录

> 在**不解锁 BL、不清数据**的前提下，让 OPPO Pad 5（ColorOS 16.0.0.204 / Android 16 / 内核 6.6.66 / 天玑 9400+ MT6991）重新具备真正的 bootloader fastboot，**并已实测可以解锁 BL（`unlock_ability is true`）**。
>
> 仅作技术记录与个人设备维护参考。**Bootloader 刷写有不可逆的硬砖风险，请先完整读完 [`docs/04-faq-and-risks.md`](docs/04-faq-and-risks.md)。**

## 结果一览（实测）

| 项目 | 结果 |
| --- | --- |
| 设备 | OPPO Pad 5 `OPD2506`（`k6991v1_64`），ColorOS `16.0.0.204`，Android 16 |
| 内核 | `6.6.66-android15-8-g29d86c5fc9dd-abogki428889875-4k` |
| Bootloader | `k6991v1_64_653432f_202509231737` |
| 修改分区 | 仅 `lk_a`（A 槽活动槽；B 槽为空） |
| 写入后 `getvar` | `is-userspace: no`、`current-slot: a`、`unlocked: no`、`secure: yes` |
| 解锁能力 | `flashing get_unlock_ability` → `INFO unlock_ability is true` + `OKAY` |
| 是否执行解锁 | **否**（`unlocked` 仍为 `no`，数据未清） |
| 回系统 | `reboot` 后正常开机：`sys.boot_completed=1`、`verifiedbootstate=green`、`flash.locked=1` |
| 进入 fastboot | 系统内 `adb reboot bootloader`（已验证）；按键组合未验证 |
| 下载模式 / 备份 | 关机后**按住 音量上+音量下+电源键**连 USB → `22D9:0006`；Zadig 绑 WinUSB 后 DeepLoader（C16）可读 GPT、全盘备份 92 个分区（已验证） |

## 直接下载：补丁 lk 镜像

**[⬇ firmware/lk_a_patched_OPD2506_16.0.0.204.img](firmware/lk_a_patched_OPD2506_16.0.0.204.img)**（16 MiB）

| 项目 | 值 |
| --- | --- |
| 适用系统 | ColorOS `16.0.0.204`（Android 16） |
| 适用内核 | `6.6.66-android15-8-g29d86c5fc9dd-abogki428889875-4k` |
| 适用 bootloader | `k6991v1_64_653432f_202509231737` |
| 文件大小 | `16777216` 字节 |
| 补丁镜像 SHA-256 | `030c5a7d4a43a8e87745244b813372fb4304446539caaef113c00a93597d4905` |
| 原厂 `lk_a` SHA-256（刷前必须一致） | `9f640e0df3b4e31aecd695739f8258efd565e6a37bc340576da6f2b6024213f4` |

> **只适用于上面这一个固件版本。** 其他版本、其他机型、不同分区布局刷入可能直接变砖。刷前务必确认自己的 `lk_a` 原厂哈希是 `9f640e0d…`，并已准备好可用的救砖通道（如 DeepLoader/BROM）。
>
> 刷写方法见 [`docs/02-walkthrough.md`](docs/02-walkthrough.md) §4：临时 root 下 `dd` 写入 `/dev/block/by-name/lk_a`，写后回读 SHA-256。**不要**在锁态下用 fastboot 刷它（锁态 `fastboot flash` 会被拒绝）。

### 解锁 BL

刷入并重启到 `adb reboot bootloader` 后：

```bash
python scripts/fb_raw.py cmd "flashing get_unlock_ability"
# INFO unlock_ability is true
# OKAY
```

确认要解锁时（**会清空全部数据**）：

```bash
adb reboot bootloader
python scripts/fb_raw.py --allow-unsafe cmd "flashing unlock"
```

或在能让 `fastboot.exe` 识别设备的电脑上执行 `fastboot flashing unlock`。解锁后启动状态会变为 `orange`，银行/支付/检测类 App 的限制会变严，详见 [`docs/04-faq-and-risks.md`](docs/04-faq-and-risks.md)。

> 说明：作者实测到 `unlock_ability is true`，但**没有实际执行** `flashing unlock`（为了保留数据）。

## 核心思路

1. **临时 root**：用 LSPrivilege（KernelSU 越狱模式）拿到临时 root，重启即失效；仅用于读取/写入块设备。
2. **取自己的 `lk_a`**：`dd if=/dev/block/by-name/lk_a`（16 MB，按设备实机哈希核对）。
3. **离线打补丁**：用 [`ZincGluxx/mtk-lk-unlock`](https://github.com/ZincGluxx/mtk-lk-unlock)（基于 [`R0rt1z2/lkpatcher`](https://github.com/R0rt1z2/lkpatcher)）按字符串签名定位 `fastboot_unlock_verify`，NOP 掉唯一 BL 调用点；`lk` 子分区的 `cert2` 用 `override` 策略加 90 字节哈希覆盖块（原厂签名 cert 原样保留在尾部），重建后镜像多 80 字节，截断回 16 MB（丢掉的 80 字节全是尾部 0）。
4. **写回活动槽**：临时 root 下把 16 MB 补丁镜像 `dd` 到 `lk_a` 并回读校验 SHA-256。
5. **验证**：`adb reboot bootloader` 后 USB 枚举为 `0E8D:201C`（接口 Class `FF`/SubClass `42`/Protocol `03`，即 fastboot 接口），用 USB fastboot 协议只读查询得到上面的结果。

补丁的 lk 分区数据**只有 4 个字节变化**：`0xae04` 处 `375e0194 → 1f2003d5`（ARM64 `NOP`）；其余 4 个子分区（`bl2_ext`、`aee`、`lk_main_dtb`、`lk_dtbo`）逐字节不变。

## 为什么值得记录

- **Preloader / BROM 进入方式（实测）**：平板关机 → **一直按住 音量上 + 音量下 + 电源键**（全程不松）→ 用 USB 线连电脑 → Windows 会出现 OPPO 的下载端口 **`22D9:0006`**（不是 MTK 常见的 `0E8D:*`）→ 用 Zadig 2.9（`Options → List All Devices`）给这个端口装 WinUSB 驱动 → 打开 MTK DeepLoader v2.0.0，选 `C16`（成功日志为 `C16` + BROM，使用工具自带的 `OPLUS_DA_mt6991.bin` / `OPLUS_mt6991.auth`）连接，即可读取完整 GPT 并备份分区。
  - 作者用它完成了 92 个分区的全盘备份（含 `lk_a`、`boot`、`super`、`nvdata`、`persist`、`seccfg` 等）和关键分区备份。
  - 之前几次失败，是因为只盯着 `0E8D:0003` / `0E8D:2000` 端口、没有一直按住这个组合键（松开或只按一部分会进 ColorOS 恢复/充电），所以一直没等到 `22D9:0006`。
- **B 槽是空的**：`lk_b` 等分区全 0，社区常见的“刷到 inactive slot 再切槽”方案在这台机器上不可用，只能直接写活动槽 `lk_a`。
- **fastbootd ≠ fastboot**：`adb reboot fastboot` 进的是用户空间 fastbootd（`18D1:4EE0`，`is-userspace: yes`），`flashing unlock` 返回 `Unable to open fastboot HAL`，不能解锁，也不能在锁态刷分区。
- **Windows 驱动坑**：真正的 LK fastboot 枚举为 `0E8D:201C`，不是 Google USB 驱动里的 `18D1:*`。Zadig 装通用 WinUSB 后 libusb 能直接通信，但 Google `fastboot.exe` 可能仍然不识别；本仓库附了一个只读的裸 fastboot 协议脚本 [`scripts/fb_raw.py`](scripts/fb_raw.py)。

## 仓库内容

```text
README.md
firmware/
  lk_a_patched_OPD2506_16.0.0.204.img   # 补丁 lk（仅限 16.0.0.204，16 MiB）
docs/
  01-background-and-failures.md   # 背景、走过的弯路与为什么不采用其他方案
  02-walkthrough.md               # 从临时 root 到写入 lk_a 的完整步骤
  03-evidence.md                  # 实测输出、哈希与镜像自检结果（序列号已打码）
  04-faq-and-risks.md             # 风险、限制、日常使用与常见问题
scripts/
  fb_raw.py                       # 裸 USB fastboot 只读查询工具（pyusb + libusb）
  check_lk_patch.py               # 用 lkpatcher 自检原厂/补丁 lk 镜像
  requirements.txt
LICENSE
```

## 镜像说明与版权

- `firmware/` 里的补丁 lk 是从本机 `16.0.0.204` 原厂 `lk_a` 打补丁得到（仅 4 字节 NOP + cert2 override），**只针对这一个固件版本**；刷错版本后果自负。
- 原厂 `lk_a` 镜像不随仓库分发，请从自己的设备提取（哈希见上表，可据此确认版本一致）。
- 该二进制源自 OPPO/MediaTek 固件，版权归原权利人所有；放在这里仅用于同版本设备的个人修复/研究。如权利人要求，会立即删除。
- 不提供一键刷写脚本：写 bootloader 的最后一步必须由操作者自己确认。

## 复现前必须知道的事

- 本记录只在这**一台** `OPD2506` / `16.0.0.204` / 内核 `6.6.66` 上实测过；其他固件版本可能偏移不同、cert2 结构不同，甚至完全不支持。
- 写入前必须确认：活动槽是 `a`、`/dev/block/by-name/lk_a` 的大小是 `16777216`、设备读出的 `lk_a` 哈希与上表原厂值一致。
- 如果刷错或补丁无效，最坏结果是卡开机 logo、无法进入系统或 fastboot。已实测可按上面的按键组合进 `22D9:0006`（DeepLoader C16）做全盘备份/恢复，但恢复过程并不轻松，刷写前务必先备份 `lk_a` 并确认版本；不保证每台电脑/每次按键都能一次成功。
- **不要装系统 OTA 更新**：更新可能覆盖 `lk_a` 回到原厂（能力消失），或者在已修改引导上出现不可预期的结果。
- 真正执行 `fastboot flashing unlock` 会**清空全部数据**；本仓库只验证到“解锁能力为 true”，没有执行解锁。

## 致谢 / 参考

- [`ZincGluxx/OPPO-Pad-5-Unlock`](https://github.com/ZincGluxx/OPPO-Pad-5-Unlock) 与 [`ZincGluxx/mtk-lk-unlock`](https://github.com/ZincGluxx/mtk-lk-unlock)：思路与 `fastboot_unlock_verify` 定位/NOP 补丁工具
- [`R0rt1z2/lkpatcher`](https://github.com/R0rt1z2/lkpatcher)：MTK LK 镜像解析与 cert2 bypass 实现
- `LSPrivilege`（`org.lsposed.lsprivilege`）：临时 root 载体
- [`kazaf080726/MTK9400-Pro`](https://github.com/kazaf080726/MTK9400-Pro)：MTK DeepLoader 工具（作者后来用它从 BROM 成功读取 GPT 并完成全盘备份）

## License

文档与脚本采用 [MIT License](LICENSE)。引用到的第三方项目遵循各自许可证。
