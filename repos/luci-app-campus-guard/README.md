# repos/luci-app-campus-guard

面向 ImmortalWrt 21.02 的精简中文 LuCI 管理界面，聚合管理本 Monorepo 的全部核心与运维模块：
- **运行状态**：查看 `eportal-authd` / `ttl-guard` / `rkp-ipid` / `ua2f` / 安卓 `usbwan` 应急网实时状态、可用内存与日志，支持一键重登、下线与**导出脱敏诊断包**；
- **锐捷认证**：配置校园网账号密码、运营商、RSA 加密与保活参数；
- **TTL 与 UA 防检测**：一键开关 TTL 归一化（64/128）、IP-ID 模式（顺序/随机/关闭）、反探测、防共享加固及 UA2F；
- **伪装与运维**：配置 WAN DHCP 主机名与一键生成合法消费级 OUI MAC、访客隔离 Wi-Fi（`192.168.10.0/24`）、64MB 低内存看门狗与定时闲时重启。
