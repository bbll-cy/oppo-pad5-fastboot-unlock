# 风险、限制与常见问题

## 风险（必须读）

### 1. Preloader / BROM：可以进，但刷写仍有风险

进入方式（实测）：

1. 平板彻底关机；
2. **一直按住 音量上 + 音量下 + 电源键**（不要中途松开）；
3. 插 USB 线连电脑（继续按住）；
4. Windows 会出现 OPPO 的下载端口 **`22D9:0006`**；
5. 用 Zadig 2.9：`Options → List All Devices` → 选 `22D9:0006` → 驱动选 `WinUSB` → `Install Driver`；
6. 打开 MTK DeepLoader v2.0.0，选 `C16`（成功日志为 `C16` + BROM，auth 使用内置 `OPLUS_DA_mt6991.bin` / `OPLUS_mt6991.auth`）连接，即可读取完整 GPT、备份分区。

作者用这套方法完成了 **92 个分区的全盘备份**和**关键分区备份**（含 `nvdata`、`nvram`、`persist`、`otp`、`seccfg` 等）。

之前的失败原因：只盯着 MTK 常见的 `0E8D:0003` / `0E8D:2000` 轮询，而且没有**一直按住**音量上+下+电源；松开或按法不对会进 ColorOS 恢复菜单或直接充电开机。端口是 OPPO 的 `22D9:0006`，不是 `0E8D:*`，也不是正常系统的 ADB 端口 `22D9:2769`。

> 能进下载模式/有备份 ≠ 可以随便刷。写错分区仍然可能变砖，需要重新进 `22D9:0006` 用 DeepLoader 写回；请先备份再操作。

### 2. B 槽为空

`lk_b` 等 B 槽分区全 0，没有可启动的备用系统。社区常见的“写入 inactive slot 再切槽”的路线在这台机器上不成立，只能直接覆盖活动槽 `lk_a`。

### 3. 只在这一个固件版本上验证过

实测配置：`OPD2506` / ColorOS `16.0.0.204`（Android 16）/ 内核 `6.6.66-android15-8-g29d86c5fc9dd-abogki428889875-4k` / bootloader `k6991v1_64_653432f_202509231737`。

- 其他固件版本的 LK 结构、偏移、cert2 解析可能不同；
- 工具 `mtk-lk-unlock` 是按字符串签名定位的，理论上可移植，但**没有在其他版本上验证**；
- cert2 `override` 依赖 bootROM/preloader 接受前置的哈希覆盖块；如果设备启用了更严格的启动校验（社区提到的 SBC），可能直接拒绝启动。

### 4. 系统更新会覆盖

OTA 更新可能重写 `lk_a` 为原厂镜像（解锁能力消失），也可能在修改过的引导上出现异常。**建议冻结/关闭系统更新**，更新前先确认 `lk_a` 状态。

### 5. 解锁会清数据

本仓库只验证到 `flashing get_unlock_ability` 返回 `unlock_ability is true`，**没有执行** `flashing unlock`。真正解锁会恢复出厂、清空全部数据（包括内部存储）。解锁前必须备份。

### 6. 其他

- 写入 `lk_a` 时设备是开机状态，走的是 root `dd`；如果写入过程中断电/死机，同样可能损坏 `lk`。保持电量充足、连接稳定。
- 本记录只针对自己拥有、用于个人维护的设备。不要拿来做未经授权的设备修改。

## 常见问题

### Q：我自己怎么进 fastboot？

已实测：系统正常开机、USB 调试已授权后，在电脑上执行：

```bash
adb reboot bootloader
```

或双击仓库外的 `enter-fastboot.bat`（本仓库未附带；等价命令就是上面这句）。

成功标志：

- `adb devices` 里的平板消失；
- Windows 设备管理器出现 `Android`，硬件 ID `USB\VID_0E8D&PID_201C`；
- 用 `scripts/fb_raw.py` 查 `is-userspace` 返回 `no`。

注意：`adb reboot fastboot` 进的是 fastbootd（`18D1:4EE0`，`is-userspace: yes`），不能解锁；不要用错。

### Q：能纯按键进 fastboot 吗？

**未验证。** 本机实测：**一直按住 音量上+音量下+电源键** 再插 USB 进的是 OPPO 的 Preloader 下载端口 `22D9:0006`（见下面 Q），不是 fastboot；只按音量上+下+插线等不完整操作会进 ColorOS 恢复菜单或充电开机。理论上可能还有别的组合进 fastboot，但 `OPD2506` 上没测过。想确认可以接电脑逐个试，同时看 USB 是否出现 `0E8D:201C`。

### Q：怎么进 Preloader / BROM（`22D9:0006`）？

1. 平板彻底关机；
2. **一直按住 音量上 + 音量下 + 电源键**，全程不松；
3. 插 USB 连电脑；
4. Windows 会出现 `22D9:0006`（OPPO 下载端口，不是 `0E8D:*`，也不是 ADB 的 `22D9:2769`）；
5. Zadig 2.9：`Options → List All Devices` → 选 `22D9:0006` → `WinUSB` → `Install Driver`；
6. MTK DeepLoader v2.0.0 选 `C16`（成功日志为 `C16` + BROM，用内置 `OPLUS_DA_mt6991.bin` / `OPLUS_mt6991.auth`）连接，即可读 GPT、备份/恢复分区。

### Q：怎么退出 fastboot？

- 在 fastboot 下发 `reboot`（`scripts/fb_raw.py reboot`，或驱动正常时的 `fastboot reboot`）；
- 或长按电源键约 10 秒强制重启。

回到系统后临时 root 会丢，这是正常的（重新跑 LSPrivilege 即可）。

### Q：为什么 `fastboot devices` 看不到设备？

真正的 LK fastboot 是 `0E8D:201C`，不在 Google `android_winusb.inf` 的设备列表里，Windows 默认无驱动（Code 28）。

- 用 Zadig 安装通用 WinUSB 后，libusb/pyusb 可以直接通信；
- 但 Google `fastboot.exe` 在本机实测仍不枚举这个设备（驱动类不同）。所以本仓库提供 `scripts/fb_raw.py` 直接用 fastboot 协议查询。
- 如果一定要让 `fastboot.exe` 正常用，可尝试在设备管理器里手动把驱动换成 `Android Bootloader Interface`（Google USB Driver 的 `android_winusb.inf`，选择“从列表中选取”），或者给该 VID/PID 制作带签名的 WinUSB INF；这部分未在仓库里脚本化。

### Q：解锁能力会一直有吗？

只要 `lk_a` 不被覆盖、不重新锁 BL，就会一直有。`fastboot getvar unlocked` 会一直是 `no`（直到你主动解锁）。每次重启回系统再 `adb reboot bootloader`，仍然能进同一个 fastboot。

### Q：以后想解锁怎么做？

先备份数据，然后：

1. `adb reboot bootloader`
2. 发 `flashing unlock`（`fastboot flashing unlock` 或 `scripts/fb_raw.py --allow-unsafe cmd "flashing unlock"`，脚本默认拦截写操作）
3. 按屏幕/协议提示确认（部分设备需要音量键确认，本机未走到这一步）

**此操作会清空数据，且不可逆；仓库作者没有在本机执行过。**

### Q：仓库里上传的补丁 lk 是什么？原厂 lk 有吗？

- 仓库 `firmware/lk_a_patched_OPD2506_16.0.0.204.img` 是**仅针对 `16.0.0.204` / 内核 `6.6.66` / bootloader `k6991v1_64_653432f_202509231737`** 的补丁 `lk_a`（SHA-256 `030c5a7d…`），可直接用于同版本设备。
- **原厂 `lk_a` 不随仓库分发**，请从自己的设备提取；它的 SHA-256 应为 `9f640e0d…`。刷补丁前必须核对当前设备的 `lk_a` 哈希与这个原厂值一致，否则**绝对不要刷**——版本不匹配可能直接变砖。
- 该文件源自 OPPO/MediaTek 固件，版权归原权利人；仅用于同版本设备的个人修复/研究，如权利人要求会立即删除。
- 不想用现成镜像的话，仍可按 `docs/02-walkthrough.md` 从自己设备提取 `lk_a` 后离线打补丁；`scripts/check_lk_patch.py` 可以校验产物是否只有那 4 字节变化。

### Q：临时 root 掉了怎么办？

重跑 LSPrivilege（打开 App → 执行），然后在 KernelSU 管理器设置里把“以 Root 权限运行 adbd 守护进程”关一次再开一次。详见 `02-walkthrough.md` §1。

### Q：更新系统后还能用吗？

不一定。OTA 可能覆盖 `lk_a` 回到原厂，fastboot/解锁能力会消失；更糟的是在已修改的 bootloader 上做 A/B 更新可能带来其他问题。**建议关闭自动更新**；如果已经更新，重新用 `mtk-lk-unlock analyze` 看新 `lk_a` 是否还支持，再按同样流程重做。

### Q：这算不算“破解”？

这是对**自己设备**的 bootloader 修改，用于恢复 fastboot 与解锁能力。它不绕过账户锁，不提供盗抢设备利用方法。请遵守当地法律与设备保修条款；修改引导分区通常会导致失去官方保修。
