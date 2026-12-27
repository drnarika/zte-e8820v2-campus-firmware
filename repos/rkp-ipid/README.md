# repos/rkp-ipid

基于 [CHN-beta/rkp-ipid](https://github.com/CHN-beta/rkp-ipid)（GPL-2.0）改进的轻量级 IPv4 `IP-ID` 防共享检测内核模块（针对 Linux 5.4 / MT7621AT 双核四线程 SMP 适配 `atomic_inc_return` 与 `NF_IP_PRI_NAT_SRC + 1` 挂载点）。

## 工作方式
- 由 `ttl-guard` 在 `mangle POSTROUTING` 链对 WAN 出包打上 `fwmark`：
  - `0x10/0x30`：将出包 IPv4 `IP-ID` 改写为全局单调递增序列（推荐，低 CPU 开销）；
  - `0x30/0x30`：将出包 IPv4 `IP-ID` 改写为随机值。
- 仅占用约 4 KB 闪存，零用户态常驻进程。
