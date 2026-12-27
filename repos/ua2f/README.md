# repos/ua2f

HTTP `User-Agent` 改写子仓，基于上游开源项目 [Zxilly/UA2F](https://github.com/Zxilly/UA2F)（纯 C + `libnetfilter-queue` 实现），针对 **ImmortalWrt 21.02.7（iptables/fw3）+ 64MB RAM** 进行了低内存与 CI 交叉编译适配：

- 禁用 `libbacktrace` 与 CI 下自动触发的 `gcov` 覆盖率插桩，显著缩小二进制体积与运行内存；
- 默认限制并发 HTTP 会话表（`UA2F_MAX_HTTP_SESSIONS=256`）避免 64MB RAM 下内存暴涨；
- 默认 `handle_tls=0`（跳过 443 HTTPS）、`handle_intranet=1`、`handle_fw=1`，配合 `ttl-guard` 和 `luci-app-campus-guard` 统一管理。
