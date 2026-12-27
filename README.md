# ZTE E8820 V2 Campus Firmware (Monorepo)

面向 **中兴 ZTE E8820 V2**（`MT7621AT` / `64MB DDR2` / `16MB SPI NOR` / `AC1200`）的极简定制 OpenWrt/ImmortalWrt 21.02.7 固件 Monorepo 工程。

在不硬改内存/闪存、不依赖 U 盘的前提下，稳定实现：
- **TTL / IP-ID / TCP Timestamp 防共享四件套**（`repos/ttl-guard` + `repos/rkp-ipid`）：WAN 出包 TTL 统一（64/128）、SMP 安全 IPv4 IP-ID 顺序递增/随机化、出站 TCP Timestamp 选项就地剥离与增量校验和修正（消除多终端时钟偏移指纹）、WAN 入包 TTL=2、丢弃 TTL=1 探测包、封 QUIC / 封多播 / DNS & NTP 劫持 / 禁直连门户；
- **明文 HTTP UA 改写**（`repos/ua2f`）：基于 C 版 `UA2F`（`NFQUEUE`），仅拦截明文 HTTP，跳过 HTTPS 443；
- **锐捷 ePortal 自动登录与保活**（`repos/eportal-authd`）：零大依赖纯 C 守护进程（~30 KB / <1 MB RAM），支持动态抓重定向 `queryString`、`pageInfo` 拉公钥、锐捷 RSA-1024 加密登录、定时 `getOnlineUserInfo` 保活与指数退避重连；
- **精简中文 LuCI 管理界面与运维套件**（`repos/luci-app-campus-guard`）：实时状态面板、一键导出脱敏诊断包、WAN DHCP 主机名与合法终端 OUI MAC 伪装、访客隔离 Wi-Fi、局域网专用设备禁止外网（按 MAC）、Sysupgrade 升级保留配置白名单（`/lib/upgrade/keep.d/campus-guard`）、64MB 内存看门狗与定时闲时重启；
- **轻量实用扩展包（64MB 精准调优）**：安卓 USB 网络共享应急切网（RNDIS/CDC-NCM `usbwan` 自动热插拔）、SQM QoS（CAKE 防游戏卡顿）、WOL 远程开机 + 内核态 WireGuard 异地回连、SmartDNS（DoH/DoT 防污染与轻量去广告，默认待机）、nlbwmon 流量统计（tmpfs 零闪存磨损）、KSMBD 内核 SMB 共享 + USB 存储/Extroot 就绪（`ext4`/`exfat`/`vfat`/`e2fsprogs`，默认待机）、网页终端 `ttyd`（仅绑定 `@lan`）。

> 注意：本项目明确**不包含**多账号多拨（`mwan3`/`macvlan`）与本地透明代理内核（`mihomo`/`sing-box`），以保证 16MB 闪存与 64MB 内存上的长期稳定零 OOM。

---

## Monorepo 目录结构

```text
.
├── repos/
│   ├── immortalwrt-base/         # ImmortalWrt 21.02.7 底座、E8820V2 DTS、补丁、64MB 裁剪配置与热插拔
│   ├── ua2f/                     # HTTP UA 改写子仓（跟踪 Zxilly/UA2F 的 OpenWrt 集成）
│   ├── rkp-ipid/                 # IPv4 IP-ID 防共享检测内核模块子仓（SMP 安全版）
│   ├── ttl-guard/                # TTL/IPID 防火墙加固、终端伪装、访客 Wi-Fi、看门狗与脱敏诊断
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

---

## 参考文献与致谢（References & Acknowledgments）

### 1. 社区固件底座与硬件引导
- **ImmortalWrt（`v21.02.7`）**：https://github.com/immortalwrt/immortalwrt （本项目固件底座，锁定 Linux 5.4 / `ramips/mt7621` DSA 与 LuCI 21.02）
- **OpenWrt Project**：https://github.com/openwrt/openwrt （UCI、procd、netfilter 与 LuCI 文档参考）
- **Breed Bootloader（hackpascal）**：https://breed.hackpascal.net/ （MT7621 公版 `0x50000` 闪存布局与不死引导机制）

### 2. 恩山无线论坛与社区 E8820 V2 研究记录
- **恩山 `yumeimm`（tid=530906）**：《中兴E8820V2(电信天翼宽带类似新路由3歌华链)-拆机及OpenWrt固件》— https://www.right.com.cn/forum/thread-530906-1-1.html （硬件拆机规格、TTL 串口、E8820V2 专用 Breed 及 `whole.bin` 中 2.4G `0x2F000` / 5G `0x2F800` EEPROM 偏移）
- **恩山 `ROOTQb`（tid=8433413）**：《中兴E8820V2比较完美的DTS，以及个人编译的固件分享。》— https://www.right.com.cn/forum/thread-8433413-1-1.html （64MB 内存下 ImmortalWrt 21.02.7 稳定性验证、23.05/24.10 OOM 结论及 MT7612EN 在 Linux 5.4 下 WPA3/802.11w 避坑说明）
- **恩山讨论贴（tid=8373011）**：https://www.right.com.cn/forum/thread-8373011-1-1.html （32MB NOR / 128–256MB DDR2 硬改实录与专用 Breed 内存限制）
- **Jonny's Blog**：https://jonnys.top/posts/0024/ （E8820V2 刷机踩坑与验证记录）
- **Gocloud 论坛（tid=14248）**：http://www.gocloud.cn/bbs/forum.php?mod=viewthread&tid=14248 （E8820V2 / E8822 V2 硬件配置核对）
- **NTPCB（tid=120027）**：https://bbs.ntpcb.com/forum.php?mod=viewthread&tid=120027 （中兴 E8820S 拆机对照，用于区分 E8820S 与 E8820V2）

### 3. 校园网防检测与锐捷 ePortal 协议参考
- **LINUX DO 社区**：《锐捷校园网解限探索记录》— https://linux.do/t/topic/2892407 （TTL 统一改写、WAN 入站 TTL=2、丢弃 TTL=1 探测、HTTP UA 改写、封 QUIC/组播、DNS 劫持等整体防共享探测架构参考）
- **Zxilly/UA2F（`v4.0.6`, GPL-3.0）**：https://github.com/Zxilly/UA2F （本项目 `repos/ua2f` 直接跟踪的上游 C 实现，MIPS32 仅 16 KB）
- **Barabama/RuijieEportal**：https://github.com/Barabama/RuijieEportal （锐捷 `pageInfo` / `login` / `getOnlineUserInfo` 接口结构与 RSA 加密流程参考）
- **amlkiller/HustWebAuth**：https://github.com/amlkiller/HustWebAuth （锐捷 `security.js` 反转拼接 RSA-1024 与 `login_bch.js` 双重 URL 编码参考）

### 4. 自动化验证工具链
- **QEMU（`qemu-system-mipsel` / Malta）**：https://www.qemu.org/ （Loop 3 严格 64MB RAM 同架构端到端测试环境）

> **开源协议说明**：本仓库自研脚本、配置、`eportal-authd`、`ttl-guard` 与 `luci-app-campus-guard` 采用 MIT 协议；集成的上游组件（如 `ImmortalWrt`、`Zxilly/UA2F`）分别遵循其各自的开源协议（GPL-2.0 / GPL-3.0）。
