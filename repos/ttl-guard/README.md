# repos/ttl-guard

面向校园网防多设备 NAT 检测的 `iptables` 防火墙加固与 64MB 轻量运维子仓（零常驻进程、零内存开销）。

## 功能清单
1. **TTL 归一化**：WAN 出方向统一固定为 `64`（Android/Linux/macOS）或 `128`（Windows）；
2. **IPv4 IP-ID & TCP Timestamp 防检测联动**：配合 `repos/rkp-ipid`，在 `mangle POSTROUTING` 对 WAN 出包打 `0x10/0x30`（顺序递增 IP-ID）、`0x30/0x30`（随机 IP-ID）及 `0x40/0x40`（就地剥离 TCP Timestamp 选项）；
3. **反探测**：WAN 入方向包 TTL 置 `2`，在 `mangle PREROUTING` 直接丢弃 `TTL=1` 探测包；
4. **可选一键加固**：封禁 QUIC（UDP 443）、屏蔽 mDNS/SSDP/LLMNR/NetBIOS/WSD 多播泄漏、DNS(53)/NTP(123) 透明劫持、禁止 LAN 直连认证门户、单机并发连接数上限、局域网专用设备禁外网（按源 MAC）；
5. **WAN 终端伪装**（`spoof.sh`）：自定义 WAN DHCP Hostname 与消费级合法 OUI 随机 MAC 克隆；
6. **访客隔离 Wi-Fi**（`guest_wifi.sh`）：一键启停 `192.168.10.0/24` 访客子网，仅通 WAN、禁止互访及访问 LAN；
7. **64MB 内存看门狗与定时闲时重启**（`watchdog.sh`）：通过 BusyBox `crond` 每 10 分钟巡检低内存释缓存/回收非核心进程，支持可选每周闲时重启；
8. **一键导出脱敏诊断包**（`diag_export.sh`）与 **Sysupgrade 保留配置白名单**（`/lib/upgrade/keep.d/campus-guard`）。
