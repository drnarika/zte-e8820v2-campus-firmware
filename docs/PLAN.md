# ZTE E8820 V2 校园网定制固件实施计划（公开脱敏版）

> 目标机型：中兴 ZTE E8820 V2（ZXHN E8820 V2.0，MT7621AT / 64MB DDR2 / 16MB SPI NOR / AC1200）  
> 核心目标：在原机 16MB/64MB 条件下稳定实现 **TTL 防检测 + HTTP UA 改写 + 锐捷 ePortal 自动登录保活 + 精简中文 LuCI 管理界面**。

## 1. 硬件与资源红线

- **固件体积**：`squashfs-sysupgrade.bin` ≤ **10.5 MB**（16MB SPI NOR 的 `firmware` 分区为 15.69 MB，保留 ≥ 5 MB overlay）
- **运行内存**：64MB RAM 下全套服务启动并访问 LuCI 后，可用内存 ≥ **15 MB**，内核日志 **0 次 OOM**（配 16MB `zram-swap`，`nf_conntrack_max = 4096`）
- **网络转发**：默认关闭 Flow Offload，保证每个转发包都经过 `iptables mangle` TTL 链（MT7621AT 纯软 NAT 仍有 200–300+ Mbps 转发能力）
- **无线兼容**：ImmortalWrt 21.02.7（Linux 5.4 + `mt76`）默认设为 **WPA2-PSK (AES) + 关闭 802.11w**，避开 MT7612EN 开 WPA3 掉驱动缺陷

## 2. 锐捷 ePortal 通用协议与加密实现

`repos/eportal-authd` 采用纯 C 实现，零外部大依赖（内置轻量大数模幂，也支持 `mbedtls` 编译选项）：

1. **动态捕获重定向**：使用统一伪装 `User-Agent` 探测轻量 HTTP 204 URL（如 `http://connect.rom.miui.com/generate_204` 或 `http://123.123.123.123/`）；若返回 JS 跳转（`location.href='http://<portal>/eportal/index.jsp?<queryString>'`）或 HTTP 302，则动态提取门户地址和 `queryString`。
2. **拉取公钥**：`POST /eportal/InterFace.do?method=pageInfo` 获取 `publicKeyExponent`（如 `10001`）、`publicKeyModulus`（256 位十六进制）与 `passwordEncrypt` 标志。
3. **教科书式 RSA-1024 加密**：
   - 明文构造：`secret = password + ">" + mac`（`mac` 取自 `queryString`，缺失时兜底 `"111111111"`）；
   - 锐捷前端 `security.js` 将字符串反转后按 16-bit 小端序打包并执行无填充模幂，数学上严格等价于大端序无填充模幂：
     $$m = \text{BigEndianBytesToInt}(\text{secret}), \quad c = m^e \bmod n$$
   - 密文格式化为 256 位小写十六进制（不足左侧补 `'0'`）。
4. **登录与保活**：
   - `POST /eportal/InterFace.do?method=login`（支持双重 `encodeURIComponent` 与单重编码切换）；
   - 定时 `POST /eportal/InterFace.do?method=getOnlineUserInfo`（支持自动按源 IP 查或携带 `userIndex`，`result` 为 `success`/`wait` 均判在线）+ HTTP 204 连通性复检；
   - 密码错误立即停止重试防封号；网络异常采用指数退避（4s → 8s → … → 300s）。

## 3. Monorepo 模块拆分（`repos/`）

1. `repos/immortalwrt-base`：锁定 ImmortalWrt `v21.02.7`，提供 E8820V2 DTS、目标板补丁、64MB 精简 `.config` 与 QEMU 64MB `malta/le` 验证 `.config`。
2. `repos/ua2f`：集成 `Zxilly/UA2F`，以 `NFQUEUE` 改写明文 HTTP `User-Agent`，默认跳过 443 HTTPS。
3. `repos/ttl-guard`：纯 `iptables` 防检测模块（出包 TTL=64/128、WAN 入包 TTL=2、丢弃 TTL=1，以及关 LAN IPv6、封 QUIC UDP443、封多播、DNS/NTP 劫持、禁 LAN 直连门户、限并发）。
4. `repos/eportal-authd`：纯 C 锐捷 ePortal 自动登录与保活守护进程（含本机单测与状态 JSON 输出）。
5. `repos/luci-app-campus-guard`：精简中文 LuCI 插件，在路由器后台提供「校园网」统一状态面板与配置页。

## 4. 四层自动化可验证闭环

- **Loop 1（本机/CI 秒级单测）**：编译本机 `eportal-authd` → RSA-1024 向量对拍 → 对接 `tests/mock_eportal_server.py` 跑通 5 大状态机场景 + `shellcheck`/`luac`/脱敏审计。
- **Loop 2（CI 交叉编译与红线）**：组装 ImmortalWrt 21.02.7 + 本地 Feed，编译 `zte_e8820v2-squashfs-sysupgrade.bin`，自动校验体积 ≤ 10.5 MB 及 MIPS32 ELF 动态库完整。
- **Loop 3（64MB QEMU 同架构 E2E）**：用同一套源码和包编译 `malta/le` 镜像，在 `qemu-system-mipsel -m 64` 挂虚拟双网卡启动，自动验证：64MB 内存余量与零 OOM、WAN 抓包验证 TTL/UA、Mock 门户自动登录与被踢重连、LuCI 网页冒烟测试。
- **Loop 4（真机刷入验收）**：CH341A 备份 `whole.bin` → 提取 `eeprom.bin` → 刷专用 Breed 与本仓产出固件 → 验证 Wi-Fi/千兆口/宿舍网 72h 稳定性。
