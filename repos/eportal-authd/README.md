# repos/eportal-authd

纯 C 实现的轻量级锐捷 ePortal 校园网自动登录与保活守护进程（零外部大库依赖，编译体积 ~30 KB，运行内存 < 1 MB）。

## 核心特性
- **零依赖内置教科书式 RSA-1024/2048 模幂**：与锐捷门户 `security.js`（字符串反转 + 16-bit 小端无填充加密）数学严格等价，支持 1024/2048 位模数；
- **全动态会话捕获**：通过 HTTP 204 探活捕获 NAS 拦截跳转，自动提取实时 `portal_base` 与 `queryString`，不再受 WAN DHCP IP 变更影响；
- **双重/单重编码自适应**：支持锐捷 `login_bch.js` 双重 `encodeURIComponent` 与单重编码切换；
- **安全退避机制**：密码/账号错误自动停手防止反复尝试触发封号；网络波动采用指数退避；
- **跨平台可测**：同时支持 OpenWrt MIPS32 (`mipsel_24kc`) 交叉编译与 Windows/Linux 本机单测。
