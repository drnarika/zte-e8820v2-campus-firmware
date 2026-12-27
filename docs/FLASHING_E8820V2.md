# ZTE E8820 V2 刷机与救砖手册

> **重要提醒**：请先核对机身与主板确认为 **ZXHN E8820 V2.0**（MT7621AT + 64MB DDR2 + 16MB SOP8 SPI NOR `MX25L12835`），**不是 E8820S**（256MB DDR3 + 128MB NAND）。两者 Breed、分区与固件均不可混刷。

---

## 方法一：CH341A 编程器 + SOP8 烧录夹（免焊接、推荐）

1. **彻底断电并拆机**：拔掉电源适配器，拧下隐藏螺丝撬开外壳，找到主板上的 8 脚 SOP8 闪存芯片（`MX25L12835FM2I-10G`）。
2. **夹稳芯片**：将 SOP8 夹子的**红线对准芯片 1 脚圆点**，夹稳 8 根引脚；编程器切至 **3.3V** 档（如有开关）并插电脑 USB。
3. **备份 16MB 完整原厂固件（必做）**：
   - 使用开源工具 **NeoProgrammer** 或 **AsProgrammer** 检测芯片（识别为 `MX25L12835F`，16MB / 128Mbit）。
   - 连续读取 **两次** 分别保存为 `whole_1.bin` 和 `whole_2.bin`，核对大小严格等于 **`16,777,216` 字节** 且两者 SHA256 完全一致后，重命名为 `whole.bin` 多处备份。
4. **提取本机 64KB `eeprom.bin`**：
   ```bash
   python scripts/extract_eeprom.py whole.bin -o eeprom.bin
   ```
   确认终端输出 `2.4G header: 0376...` 与 `5G header: 6276...`。
5. **写入 E8820V2 专用 Breed**：
   - 必须使用适配 64MB DDR2 的 **E8820V2 专用 `e8820v2_breed.bin`**（不要用通用 DDR3 版 MT7621 Breed）。
   - 将 `e8820v2_breed.bin` 写入闪存起始地址 `0x00000`（或擦除后将 `whole.bin` 前部替换为 Breed 写回）。
6. **进入 Breed 刷 EEPROM 与本仓固件**：
   - 取下夹子，网线连接路由器 **LAN 口** 与电脑；
   - 按住机身 **Reset 键** 不放再通电，持续 5–10 秒至指示灯闪烁后松开；
   - 电脑浏览器访问 `http://192.168.1.1` → **「固件更新」**：
     1. 先勾选 **EEPROM**，刷入第 4 步提取的 `eeprom.bin`（建议顺手在「MAC 地址修改」核对贴纸 MAC）；
     2. 再勾选 **固件**，选择本仓 CI 产出的 `immortalwrt-21.02.7-ramips-mt7621-zte_e8820v2-squashfs-sysupgrade.bin`，闪存布局选 **公版 (`0x50000`)**，勾选自动重启。

---

## 方法二：3.3V USB-TTL 串口 + FAT32 U 盘

1. 接 3 根线（**绝对不接 VCC**）：`GND↔GND`、`TX↔RX`、`RX↔TX`，串口 `115200 / 8 / N / 1`，无流控。
2. 开机跑完日志后敲回车登录原厂控制台，插入存有 `e8820v2_breed.bin` 的 FAT32 U 盘：
   ```sh
   ls /mnt && cat /proc/mtd
   cd /mnt/usb1_1
   cat /dev/mtd0 > whole.bin
   ls -l whole.bin            # 必须为 16777216 字节
   cat e8820v2_breed.bin > /dev/mtdblock1
   sync && reboot
   ```
3. 重启后按方法一第 4、6 步提取 `eeprom.bin` 并在 Breed 网页刷入 EEPROM 与固件。

---

## 首次进入系统检查项

1. 访问 `http://192.168.1.1` 登录 LuCI 后台。
2. 确认 2.4G / 5G Wi-Fi 信号正常；保持加密为 **WPA2-PSK (AES)** 且 **关闭 802.11w**（避免 MT7612EN 掉驱动）。
3. 进入后台 **「服务 / 校园网」** 填写自己的账号、密码、运营商服务名与防检测开关（切勿将真实账号密码提交到任何 Git 仓库）。
