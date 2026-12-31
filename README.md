# OPPO Pad 5 (OPD2506) 真 fastboot + 解锁能力实践记录

> 在**不解锁 BL、不清数据**的前提下，让 OPPO Pad 5（ColorOS 16.0.0.204 / Android 16 / 内核 6.6.66 / 天玑 9400+ MT6991）重新具备真正的 bootloader fastboot，并让 `flashing get_unlock_ability` 返回 `true`。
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

## 核心思路

1. **临时 root**：用 LSPrivilege（KernelSU 越狱模式）拿到临时 root，重启即失效；仅用于读取/写入块设备。
2. **取自己的 `lk_a`**：`dd if=/dev/block/by-name/lk_a`（16 MB，按设备实机哈希核对）。
3. **离线打补丁**：用 [`ZincGluxx/mtk-lk-unlock`](https://github.com/ZincGluxx/mtk-lk-unlock)（基于 [`R0rt1z2/lkpatcher`](https://github.com/R0rt1z2/lkpatcher)）按字符串签名定位 `fastboot_unlock_verify`，NOP 掉唯一 BL 调用点；`lk` 子分区的 `cert2` 用 `override` 策略加 90 字节哈希覆盖块（原厂签名 cert 原样保留在尾部），重建后镜像多 80 字节，截断回 16 MB（丢掉的 80 字节全是尾部 0）。
4. **写回活动槽**：临时 root 下把 16 MB 补丁镜像 `dd` 到 `lk_a` 并回读校验 SHA-256。
5. **验证**：`adb reboot bootloader` 后 USB 枚举为 `0E8D:201C`（接口 Class `FF`/SubClass `42`/Protocol `03`，即 fastboot 接口），用 USB fastboot 协议只读查询得到上面的结果。

补丁的 lk 分区数据**只有 4 个字节变化**：`0xae04` 处 `375e0194 → 1f2003d5`（ARM64 `NOP`）；其余 4 个子分区（`bl2_ext`、`aee`、`lk_main_dtb`、`lk_dtbo`）逐字节不变。

## 为什么值得记录

- 这台机器最初**没有抓到 BROM / Preloader 下载模式**：`adb reboot edl`、按键组合、MTK DeepLoader / mtkclient 轮询都抓不到 `0E8D:0003` / `0E8D:2000` 等设备，DA 握手从未成功。所以写坏 `lk_a` 在该状态下没有本机自救通道，风险必须先讲清楚。
  - **后续更新（2026-12-31 晚）**：作者之后用 MTK DeepLoader（C16 / BROM）成功连上并读取了完整 GPT、做了 92 个分区的全盘备份；说明 BROM 并非绝对不可用，只是与进入时机/操作方式有关。具体进入步骤待补充。写 `lk_a` 之前是否已有这条通道，请以你自己的实测为准。
- **B 槽是空的**：`lk_b` 等分区全 0，社区常见的“刷到 inactive slot 再切槽”方案在这台机器上不可用，只能直接写活动槽 `lk_a`。
- **fastbootd ≠ fastboot**：`adb reboot fastboot` 进的是用户空间 fastbootd（`18D1:4EE0`，`is-userspace: yes`），`flashing unlock` 返回 `Unable to open fastboot HAL`，不能解锁，也不能在锁态刷分区。
- **Windows 驱动坑**：真正的 LK fastboot 枚举为 `0E8D:201C`，不是 Google USB 驱动里的 `18D1:*`。Zadig 装通用 WinUSB 后 libusb 能直接通信，但 Google `fastboot.exe` 可能仍然不识别；本仓库附了一个只读的裸 fastboot 协议脚本 [`scripts/fb_raw.py`](scripts/fb_raw.py)。

## 仓库内容

```text
README.md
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

## 仓库不包含什么

- **不包含任何 OPPO 原厂或修改后的 `lk` 镜像、APK、固件**。`lk` 是你设备自己的分区转储；修改后的镜像与具体固件版本绑定，分发 binary 既涉及版权也有误导风险。需要复现请按 [`docs/02-walkthrough.md`](docs/02-walkthrough.md) 从你自己的机器提取、打补丁。
- 不提供一键脚本：写 bootloader 的最后一步必须由操作者自己确认。

## 复现前必须知道的事

- 本记录只在这**一台** `OPD2506` / `16.0.0.204` / 内核 `6.6.66` 上实测过；其他固件版本可能偏移不同、cert2 结构不同，甚至完全不支持。
- 写入前必须确认：活动槽是 `a`、`/dev/block/by-name/lk_a` 的大小是 `16777216`、设备读出的 `lk_a` 哈希与你的原厂备份一致。
- **没有 BROM 救砖通道**。补丁无效时的最坏结果是卡开机 logo / 无法进 fastboot，本机无法刷回，只能找 OPPO 售后。请自行评估是否接受。
- **不要装系统 OTA 更新**：更新可能覆盖 `lk_a` 回到原厂（能力消失），或者在已修改引导上出现不可预期的结果。
- 真正执行 `fastboot flashing unlock` 会**清空全部数据**；本仓库只验证到“解锁能力为 true”，没有执行解锁。

## 致谢 / 参考

- [`ZincGluxx/OPPO-Pad-5-Unlock`](https://github.com/ZincGluxx/OPPO-Pad-5-Unlock) 与 [`ZincGluxx/mtk-lk-unlock`](https://github.com/ZincGluxx/mtk-lk-unlock)：思路与 `fastboot_unlock_verify` 定位/NOP 补丁工具
- [`R0rt1z2/lkpatcher`](https://github.com/R0rt1z2/lkpatcher)：MTK LK 镜像解析与 cert2 bypass 实现
- `LSPrivilege`（`org.lsposed.lsprivilege`）：临时 root 载体
- [`kazaf080726/MTK9400-Pro`](https://github.com/kazaf080726/MTK9400-Pro)：尝试过但本机无法完成 DA 握手的 Preloader 工具

## License

文档与脚本采用 [MIT License](LICENSE)。引用到的第三方项目遵循各自许可证。
