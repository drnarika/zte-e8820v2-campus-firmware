# ZTE E8820 V2 Campus Firmware (Monorepo)

面向 **中兴 ZTE E8820 V2**（`MT7621AT` / `64MB DDR2` / `16MB SPI NOR` / `AC1200`）的极简定制 OpenWrt/ImmortalWrt 21.02.7 固件 Monorepo 工程。

在不硬改内存/闪存、不依赖 U 盘的前提下，稳定实现：
- **TTL / 防共享加固**（`repos/ttl-guard`）：WAN 出包 TTL 统一（64/128）、WAN 入包 TTL=2、丢弃 TTL=1 探测包、一键关 LAN IPv6 / 封 QUIC / 封多播 / DNS 劫持 / 禁直连门户；
- **明文 HTTP UA 改写**（`repos/ua2f`）：基于 C 版 `UA2F`（`NFQUEUE`），仅拦截明文 HTTP，跳过 HTTPS 443；
- **锐捷 ePortal 自动登录与保活**（`repos/eportal-authd`）：零大依赖纯 C 守护进程（~30 KB / <1 MB RAM），支持动态抓重定向 `queryString`、`pageInfo` 拉公钥、锐捷 RSA-1024 加密登录、定时 `getOnlineUserInfo` 保活与指数退避重连；
- **精简中文 LuCI 管理界面**（`repos/luci-app-campus-guard`）：可视化查看在线状态/日志、一键重登与配置全部防检测开关。

> 注意：本项目明确**不包含**多账号多拨（`mwan3`/`macvlan`）与本地透明代理内核（`mihomo`/`sing-box`），以保证 16MB 闪存与 64MB 内存上的长期稳定零 OOM。

---

## Monorepo 目录结构

```text
.
├── repos/
│   ├── immortalwrt-base/         # ImmortalWrt 21.02.7 底座、E8820V2 DTS、补丁、64MB 裁剪配置
│   ├── ua2f/                     # HTTP UA 改写子仓（跟踪 Zxilly/UA2F 的 OpenWrt 集成）
│   ├── ttl-guard/                # TTL 改写与防共享 iptables 加固子仓
│   ├── eportal-authd/            # 锐捷 ePortal 纯 C 自动登录与保活守护进程子仓
│   └── luci-app-campus-guard/    # 精简 LuCI 中文管理界面子仓
├── scripts/                      # 构建树组装、固件红线校验、EEPROM 提取、敏感信息扫描
├── tests/                        # Mock 锐捷门户与 64MB QEMU 同架构端到端测试套件
├── docs/                         # 实施计划、协议说明、CH341A/TTL 刷机手册
└── .github/workflows/            # Loop 1 单测 + Loop 2 交叉编译 + Loop 3 64MB QEMU E2E CI
```

---

## 四层可验证闭环（Verifiable Loops）

| 闭环 | 验证内容 | 自动断言标准 |
|---|---|---|
| **Loop 1** | 本机/CI C 单测 + Mock 锐捷门户 + 静态检查 | RSA-1024 向量逐字节一致、5 大状态机全绿、`shellcheck`/`luac`/脱敏审计零告警 |
| **Loop 2** | GitHub Actions 交叉编译 `zte_e8820v2` 固件 | 产出 `squashfs-sysupgrade.bin` **≤ 10.5 MB**，ELF 架构与动态库完整 |
| **Loop 3** | 同架构 `malta/le` 镜像在 **`qemu-system-mipsel -m 64`** 启动 E2E 测试 | 64MB 下可用内存 **≥ 15 MB** 且 **0 OOM**、WAN 抓包验证 TTL/UA、Mock 认证自愈、LuCI 冒烟全绿 |
| **Loop 4** | ZTE E8820V2 真机刷入（CH341A + SOP8 夹子 / Breed） | 2.4G/5G Wi-Fi（WPA2 + 关 802.11w）、千兆网口、真实校园网长稳运行 |

---

## 快速开始

- 本地运行 Loop 1 单测与 Mock 门户闭环：
  ```bash
  python scripts/run_loop1.py
  ```
- 从备份的 16MB 原厂编程器固件 `whole.bin` 提取本机 64KB `eeprom.bin`：
  ```bash
  python scripts/extract_eeprom.py whole.bin -o eeprom.bin
  ```
- 详细刷机手册见 [docs/FLASHING_E8820V2.md](docs/FLASHING_E8820V2.md)，实施计划见 [docs/PLAN.md](docs/PLAN.md)。
