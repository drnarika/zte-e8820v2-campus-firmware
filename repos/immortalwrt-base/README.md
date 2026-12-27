# repos/immortalwrt-base

原社区固件底座（ImmortalWrt 21.02.7，Linux 5.4）与中兴 **ZTE E8820 V2** 硬件适配层，以及用于 Loop 3 自动化验证的 **64MB QEMU (`malta/le`)** 同架构配置。

## 包含内容
- `upstream.lock`：锁定 ImmortalWrt `v21.02.7` tag 与 commit SHA。
- `dts/mt7621_zte_e8820v2.dts`：适配 Linux 5.4 DSA 架构的 E8820V2 设备树（16MB SPI NOR `0x50000` 公版布局、MT7603EN + MT7612EN PCIe EEPROM 偏移、1WAN+4LAN 千兆交换机、LED 与 Reset/WPS 按键）。
- `patches/001-add-zte-e8820v2-target.patch`：向 `target/linux/ramips/image/mt7621.mk` 注册 `zte_e8820v2` 机型（`IMAGE_SIZE := 16064k`）。
- `configs/e8820v2_min.config`：64MB DDR2 / 16MB SPI NOR 极简裁剪配置（含精简中文 LuCI、`zram-swap`、`iptables` TTL/NFQUEUE、全部校园网模块；剔除 IPv6/PPPoE/重型组件）。
- `configs/malta_qemu64.config`：同架构（`mipsel_24kc` / Linux 5.4）QEMU 64MB 仿真验证配置。
- `files/`：默认出厂配置覆盖（关闭 Flow Offload、设置 `nf_conntrack_max=4096`、无线默认 WPA2 + 关闭 802.11w、启用 16MB zram）。
