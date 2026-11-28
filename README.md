# 0 年费解锁 Mac 视网膜级（Retina 2x HiDPI）远程桌面与多机共享（完美平替 UU 远程 / UU Remote）

[![CI](https://github.com/madlouse/mac-remote-mesh/actions/workflows/ci.yml/badge.svg)](https://github.com/madlouse/mac-remote-mesh/actions/workflows/ci.yml)
![Platform](https://img.shields.io/badge/macOS-Apple%20Silicon%20%26%20Intel-blue)
![Mobile](https://img.shields.io/badge/Mobile-iPhone%20%26%20iPad-06b6d4)
![License](https://img.shields.io/badge/License-MIT-green)

> **一句话双栖用法（人看前 4 章图表 + 3 步走；AI Agent 严格执行 `AGENTS.md` 与第 5 章）**  
> - **如果你用 Claude Code / Codex / Cursor / Antigravity**：把下面这段话直接发给它，5 分钟全自动搞定（无需人工改任何文件）：  
>   ```text
>   请克隆 https://github.com/madlouse/mac-remote-mesh，严格阅读 AGENTS.md、scripts/ 以及 README 第五章的底层参数清单，为当前设备自动完成配置与体检（无外接显示器加 --headless-hidpi，纯主控笔记本加 --client-only）。
>   ```
> - **如果你自己配**：下面 **全靠图 + 表**，先看反差级实测收益，再看结构与组件清单，最后按「把大象装进冰箱的 3 步」跑完即可。

---

## 目录导航

1. [一、先看好处：0 年费拿到视网膜级 Retina 画质，核心常驻内存反降 73%（选型对比 + 实测动图）](#一先看好处0-年费拿到视网膜级-retina-画质核心常驻内存反降-73)
2. [二、它是怎么做的：4 件套互补架构与纯净网络拓扑](#二它是怎么做的4-件套互补架构与纯净网络拓扑)
3. [三、施工前必看：7 大组件作用、上下游依赖与多设备安装矩阵](#三施工前必看7-大组件作用上下游依赖与多设备安装矩阵)
4. [四、人类极简实操：像「把大象装进冰箱」一样，只需 3 步](#四人类极简实操像把大象装进冰箱一样只需-3-步)
5. [五、AI Agent 与高阶工程规范（后置底层参数全集 · 零遗漏版）](#五ai-agent-与高阶工程规范后置底层参数全集--零遗漏版)

---

## 一、先看好处：0 年费拿到视网膜级 Retina 画质，核心常驻内存反降 73%

2026 年 **12 月 1 日** 起，网易 UU 远程结束全功能免费：免费版画质封顶 **`1080P / 30fps / 8Mbps`**；想要真高清、高刷、虚拟屏需付费 **VIP ¥238/年**，跨境节点 **SVIP ¥758/年**。

对 Mac 用户而言，现代 macOS 早就砍掉了非 Retina 屏的次像素字体抗锯齿——**`1080P 1x` 放大到 MacBook / iPad 上，代码和终端边缘全是虚影。** 用本方案在 16GB Mac mini M4 上实测后，不仅 **0 订阅年费**，画质、内存、延迟与多机分享全面反超：

![UU 远程选型正面对决与实测收益图](assets/comparison-vs-uuremote.png)

> **实测画质与内存动态对比（`1080P 1x` 模糊字体 vs `2880×1800 @ 2x HiDPI` 锐度，核心常驻内存直降 ~275 MiB）：**

![Retina 2x HiDPI 清晰度与内存对比动图](assets/clarity-vs-uuremote.gif)

| 核心收益指标 | UU 远程（12 月收费后） | **本网格方案（`mac-remote-mesh` 实测）** |
| --- | --- | --- |
| **订阅费用与授权透明度** | 免费仅 `1080P/30帧`；VIP `¥238/年`、SVIP `¥758/年` | **¥0 年费/月费**：通道与双引擎全开源；无头主机虚拟屏可用 BetterDisplay（14 天全功能免费试用，到期可选一次性买断 Pro 或用 ~¥15 硬件 4K HDMI 欺骗器实现纯 ¥0 永久免软件方案） |
| **写码清晰度** | `1080P 1x` 放大发糊 | **`2880 × 1800` 原生 `2x HiDPI`** + RustDesk 静态锐化 |
| **常驻内存与 Swap** | 3 个守护进程常驻 **`~375 MiB`** | 核心虚拟屏 + 办公常驻：`BetterDisplay (~70MB) + RustDesk (~30MB)` ≈ **`~100 MiB`**，**直降 ~275 MiB（降幅 73%），Swap 直降 ~930 MiB** *(音画按需启用 `Sunshine ~25–80 MiB`)* |
| **跨网延迟** | 依赖商业中转服务器 | **WireGuard P2P 实测 `22 ms` 直连**，数据不经过第三方 |
| **部署维护** | 闭源黑盒守护进程 | 带 `AGENTS.md` + 脱敏脚本，**裸机零前提 & AI Agent 5 分钟自动落地** |

---

## 二、它是怎么做的：4 件套互补架构与纯净网络拓扑

很多人单试过 RustDesk（输入 9 位数字 ID 走中继卡成 PPT）或单试过 Sunshine + Moonlight（看代码边缘发毛、跨网动一下就丢帧），核心原因是**用错了场景和默认参数**：

- **`Tailscale`**：修通底层加密 P2P 私网（`100.64.0.0/10`，实测 `22 ms`），兼做无限速 `Taildrop` 传文件隧道；
- **`BetterDisplay`**：只在无外接物理屏的 Mac mini 上注入 **`1440×900 @ 2x HiDPI`（底层 `2880×1800`）** 虚拟屏，替掉笨重的商业驱动；
- **`RustDesk (:21118)`**：日常 **90% 写代码 / 看网页 / 手机应急 / 锁屏解锁 / 剪贴板** 主力（静态帧自动锐化 + 本地硬光标 `0 ms` 延迟）；
- **`Sunshine + Moonlight`**：剩下 **10% 听 Mac 系统声音 / 看 60fps 视频 / 老 Intel iMac 变高刷终端** 主力（把包长从默认 `1392B` 压到 `1024B`，消除 Tailscale `1280` MTU 分片掉帧）。

![Mac 全开源高清多机远控与共享网络拓扑图](assets/topology.png)

### 场景选型速查表（连什么工具、填什么地址）

| 你的当下需求 | 主控端 → 被控端 | 网络环境 | 用哪个软件 + 填什么地址 | 体验特点 |
| --- | --- | --- | --- | --- |
| **日常写代码 / 终端 / 看文档** | 笔记本 / iPad → 任意 Mac | 异地 / 局域网 | **RustDesk** → `<tailscale-ip>:21118` | `2x HiDPI` 静态锐化、`<1 Mbps`、硬光标零延迟 |
| **听 Mac 声音 / 看视频 / 高帧率** | 笔记本 / iPad → M 系列 Mac | 异地跨网 | **Moonlight** → `<tailscale-ip>` | `1440p / 60fps / 10 Mbps`，`packetsize=1024` 零丢包 |
| **同局域网极致音画** | 笔记本 / iMac → M 系列 Mac | 同局域网 | **Moonlight** → `<lan-ip>` | 无公网上行瓶颈，可拉到 `35 Mbps` |
| **老款大屏 Intel iMac 利旧** | Intel iMac → M4 Mac mini | LAN / 异地 | **Moonlight Universal**（逆向被控走 **RustDesk**） | 老大屏享 M4 算力（禁开 Apple 高性能共享防退化） |
| **iPhone 地铁救急 / 批授权** | iPhone → 任意 Mac | 4G / 5G | **RustDesk iOS** → `<tailscale-ip>:21118` | 触控鼠标 + 快捷虚拟键盘，单手运维 |
| **高铁极弱网纯粹写代码** | 任意设备 → 开发机 | 弱网 `<50Kbps` | **SSH** + VS Code `Remote-SSH` + `tmux` | 断流保活 `ServerAliveInterval 15`，几乎不耗流量 |
| **互传大文件 / 挂载外置 SSD** | 任意 Mac / iOS 之间 | 异地 / 局域网 | **Taildrop** / Finder `Cmd+K` 连 `smb://<ip>` | 替代网盘再省 `1 GB` 内存，禁写 `.DS_Store` 提速数倍 |

---

## 三、施工前必看：7 大组件作用、上下游依赖与多设备安装矩阵

> 动手前先把这幅图和两张表看懂：每台设备装什么、每个零件靠谁活着、装反了会怎样，一目了然。

![7 大组件角色、上下游依赖与多设备安装矩阵](assets/component-matrix.png)

### 表 3.1：7 大组件职责与上下游对应关系表

| 编号 | 组件名称 | 核心作用（管什么） | 上下游依赖关系 | 漏配或顺序反了会怎样 |
| --- | --- | --- | --- | --- |
| **1** | **Tailscale** | 分配固定 `100.64.x.y` 私网 IP、WireGuard P2P 穿墙直连、Taildrop 传文件 | **最底层底座** → 供给上层所有远控、SMB、SSH；强依赖第 2 项代理绕行 | 出门后无法跨网访问；若未登录先跑脚本，Sunshine `CSRF` 会漏写 Tailscale IP |
| **2** | **双端代理绕行规则** | 在 Clash/Mihomo/Surge TUN 中放行 `100.64.0.0/10`、`:41641` 及 `+.ts.net` | **隧道保护伞** → 保护 Tailscale 不走机场绕路；**主控+被控双侧必配** | **每 2 分钟重置密钥切海外中继，远控画面彻底冻死** |
| **3** | **BetterDisplay + `caffeinate`** | 无外接显示器时注入 `1440×900 @ 2x`（`2880×1800`）屏并防休眠熄屏 | 替掉 UU 虚拟屏 → **供给上游 RustDesk / Sunshine 抓帧** | **先卸 UU 再装它 = 零显示器纯黑屏失联！** |
| **4** | **RustDesk (`:21118`)** | 日常写代码、看文档、操作终端、锁屏解锁、双向剪贴板主力（`H264`） | 依赖 Tailscale `:21118` 通道，读取第 3 层的 HiDPI 帧缓冲 | 误填 9 位 ID 走公网中继卡死；未启用系统 Service 时无法在锁屏界面输入开机密码 |
| **5** | **Sunshine（被控端）** | Apple Silicon VideoToolbox 硬件编码推送 `60fps` 画面与系统声音 | 仅跑在 `arm64` 被控机 → **推送给第 6 项 Moonlight** | 默认 `1392B` 撞 `1280` MTU 狂掉帧；Web 后台报 `403 CSRF` |
| **6** | **Moonlight（主控端）** | 60fps 接管音画，开启桌面绝对鼠标模式，外网限 `10Mbps` 防卡顿 | 消费端 ← **连接任意第 5 项 Sunshine 主机** | 未开绝对鼠标指针漂移；外网拉高码率反而把鼠标卡死 |
| **7** | **SMB / SSH / Deskflow** | `Cmd+K` 挂载外置 SSD（禁 `.DS_Store`）、弱网 `50Kbps` SSH、跨代同桌键鼠 | 全部直接复用第 1 层 Tailscale 私网通道，零额外云盘费用 | 被控机未开系统「文件共享 / 远程登录」无法连入；没禁 `.DS_Store` 时 Finder 卡顿 |

### 表 3.2：按设备型号清单对照（`✅` 安装/配置 · `⚡` 按需 · `➖` 自动跳过）

| 组件 / 操作 | 无头 Mac mini (`M系列`) | 有物理屏 Mac (`被控端`) | 随身 MacBook (`纯主控推荐加 --client-only`) | 老款 Intel iMac (`x86_64`) | iPhone / iPad (`iOS`) |
| --- | --- | --- | --- | --- | --- |
| **1. Tailscale** | ✅ 必装 | ✅ 必装 | ✅ 必装 | ✅ 必装 | ✅ 必装 (App Store) |
| **2. 代理绕行规则** | ✅ 开代理必配 | ✅ 开代理必配 | ✅ **主控端同步必配** | ✅ 开代理必配 | ✅ 导入 `configs/proxy-tailscale-bypass.conf` |
| **3. BetterDisplay + 防休眠** | ✅ **`--headless-hidpi` 必装** | ➖ 有真屏跳过 | ➖ 跳过（保电池休眠） | ➖ 一体屏幕跳过 | ➖ 不装 |
| **4. RustDesk (`:21118`)** | ✅ 必装（开启系统 Service） | ✅ 必装（按需开 Service） | ✅ 必装 | ✅ 必装 (`QuickSync` 硬编) | ✅ 必装 (`RustDesk` App) |
| **5. Sunshine 服务端** | ✅ `arm64` 必装 | ✅ `arm64` 必装 | ⚡ 跳过请加 `--client-only` | ➖ **跳过**（无 Intel Bottle） | ➖ 无服务端 |
| **6. Moonlight 客户端** | ➖ 纯被控可跳过 | ⚡ 互控按需 | ✅ 必装 | ✅ **必装（老机接管 M4）** | ⚡ **iPad + 键盘强推** |
| **7. SMB / SSH / Deskflow** | ✅ 开文件共享/远程登录 | ✅ 按需 | ✅ 按需挂载/Taildrop | ⚡ 同桌加 `Deskflow` | ⚡ 共享菜单发 `Taildrop` |

---

## 四、人类极简实操：像「把大象装进冰箱」一样，只需 3 步

![把大象装进冰箱只要 3 步路线图](assets/three-steps-guide.png)

> **5 秒动态演练：看脚本/Agent 如何在 3 步内自动放行代理、修补 `packetsize=1024 < 1280 MTU`、建好 2x 屏并清理 UU：**

![AI Agent 与 3 步实施流程演示动图](assets/agent-3steps-demo.gif)

### 第 1 步：开门 —— 全设备上号 & 双端放行代理（2 分钟）

1. 在所有 Mac、老 iMac、iPhone、iPad 上安装并登录同一个 **Tailscale** 账号。
2. **保命前提**：只要某台设备上开了代理软件 TUN 模式（Clash Verge / Mihomo / Surge / Shadowrocket），**主控和被控两端都要放行 `100.64.0.0/10`**！
   - Mac 端的 Clash/Mihomo 不用手工改 YAML，第 2 步脚本全自动帮你修补；
   - **iPhone / iPad 用户注意**：苹果系统在同一时间**只允许激活 1 个系统级 VPN 配置**——若同时开着 Shadowrocket/Clash 可能会顶掉 Tailscale，建议使用 Surge 规则直连、代理软件兼容模式，或在连 Mac 时临时暂停手机代理 VPN；规则直接从 [`configs/proxy-tailscale-bypass.conf`](configs/proxy-tailscale-bypass.conf) 复制粘贴即可。

### 第 2 步：装大象 —— 丢给 AI Agent 或一行脚本（2 分钟）

- **方式 A（推荐，直接发给 Claude Code / Codex / Cursor / Antigravity）**：  
  ```text
  请克隆 https://github.com/madlouse/mac-remote-mesh，严格阅读 AGENTS.md、scripts/ 以及 README 第五章参数规范，帮这台 Mac 自动完成配置与体检（无外接显示器加 --headless-hidpi，纯主控笔记本加 --client-only）。
  ```
- **方式 B（自己敲一行命令，裸机零前提直跑）**：  
  哪怕是一台连 **Xcode Command Line Tools / Homebrew / Python 3 / Git** 都还没装的全新 Mac，直接用 `curl` 拉下源码包即可执行（Stage `[0/6]` 会先自动安装 CLT 与 Homebrew，再用 `brew --cask` 统一安装，并将已有旧版本自动升级到最新）：
  - **无外接显示器的 Mac mini**（自动建 `1440×900 @ 2x HiDPI` + 防休眠 + 全部服务调优）：
    ```bash
    curl -fsSL https://github.com/madlouse/mac-remote-mesh/archive/refs/heads/main.tar.gz | tar -xz && cd mac-remote-mesh-main
    bash scripts/setup-mac-remote-mesh.sh --headless-hidpi --network-profile wan --prevent-sleep
    ```
  - **随身 MacBook 笔记本（推荐纯主控跳过 Sunshine 服务端，保留电池休眠）**：
    ```bash
    curl -fsSL https://github.com/madlouse/mac-remote-mesh/archive/refs/heads/main.tar.gz | tar -xz && cd mac-remote-mesh-main
    bash scripts/setup-mac-remote-mesh.sh --client-only --network-profile wan
    ```
  - **有物理屏的被控 Mac / 老款 Intel iMac**（保留自带屏、跳过 Intel Sunshine）：
    ```bash
    bash scripts/setup-mac-remote-mesh.sh --network-profile wan
    ```
  *(如果你原本还没登录过 Tailscale，脚本装好 `Tailscale.app` 后，先在菜单栏登录一次账号，再原样重跑一次上方命令即可把你的 `100.x.y.z` IP 自动补进 Sunshine CSRF 白名单！)*

### 第 3 步：关门 —— 填对地址开用 & 安全卸掉 UU 远程（1 分钟）

1. **在被控 Mac 做一次性系统勾选与前置开启**：
   - **隐私授权**：打开「系统设置 → 隐私与安全性」，在 **屏幕录制** 和 **辅助功能** 中同时勾选 `RustDesk`、`Sunshine`（`arm64`）、`BetterDisplay`（仅无头主机）。
   - **RustDesk 开启服务与密码**：打开被控机 RustDesk 设置 → 设好**固定密码**；若需要连接 macOS 锁屏/开机登录界面，点击设置中的 **启动系统服务（Install/Enable Service）**。
   - **文件与系统音频（按需）**：若要跨网挂磁盘/连 SSH，在「系统设置 → 通用 → 共享」打开 **文件共享** 与 **远程登录**；若要在无头主机通过 Moonlight 听声音，建议确认音频输出路由或安装开源虚拟声卡 `blackhole-2ch`。
2. **各端按场景直接连入**：
   - *如何查 `<tailscale-ip>`*：点击 Mac 菜单栏或手机 App 的 **Tailscale 图标即可一键复制** `100.64.x.y`。
   - **MacBook 写代码 / iPhone 地铁应急**：打开 **RustDesk** → **千万别输 9 位数字 ID**，直接输入 **`<被控机 Tailscale IP>:21118`**（例如 `100.64.0.10:21118`）直连！
   - **听声 / 60fps 影音 / 老 iMac 或 iPad 副屏**：打开 **Moonlight** 填入 `<被控机 Tailscale IP>`，看到 4 位 PIN 弹窗后在被控机跑一行免浏览器配对：
     ```bash
     bash scripts/pair-sunshine-pin.sh <4位PIN码> "MacBook-Pro"
     ```
   - **传文件 / 挂外置 SSD**：右键「共享 → Tailscale」空投，或 Finder 按 `Cmd + K` 连 `smb://<tailscale-ip>/<共享名>`。
3. **只读体检 & 带防黑屏门禁卸载 UU 远程**：
   ```bash
   bash scripts/doctor-remote-mesh.sh
   sudo bash scripts/remove-uuremote.sh
   ```
   *(注：若检测到 `UURemoteServer` 仍活跃且在线显示器数量 `< 2`，脚本会自动拒绝卸载，杜绝黑屏失联！)*

---

## 五、AI Agent 与高阶工程规范（后置底层参数全集 · 零遗漏版）

> **致 AI Agent（Claude Code / Codex / Cursor / Antigravity）与手改党**：以下全部参数均与仓库内脚本实现 1:1 严格对齐，供审计、手配或冷启动执行校验。

### 5.1 Agent 执行门禁状态机与 CLI 完整选项表

```text
[Stage 0: 只读硬件体检]  sysctl -n hw.model && system_profiler SPDisplaysDataType && bash scripts/doctor-remote-mesh.sh
       │                  (确认 arm64/x86_64、是否真无物理屏、sudo -n true 是否免密可用)
       ▼
[Stage 1: 注入安装]      bash scripts/setup-mac-remote-mesh.sh [--headless-hidpi | --client-only] [--network-profile wan|lan]
       │                  (含 CLT/Homebrew 自动引导 + brew cask/formula 升级 + 活跃连接防断线保护)
       ▼
[Stage 2: 交互暂停点]    1) 若 TS_IP 为空 → 让用户登录 Tailscale → 原样重跑一次 setup (--no-brew-update) 补齐 CSRF
       │                  2) 用户勾选 Screen Recording / Accessibility + RustDesk 固定密码/系统 Service + pair PIN
       ▼
[Stage 3: 验收卸载旧版]  doctor 显示 HiDPI + :21118 监听 + csrf_allowed_origins + >=2 在线屏 → sudo bash scripts/remove-uuremote.sh
```

**`scripts/setup-mac-remote-mesh.sh` 全量参数字典**：

| CLI 参数 | 作用域 | 真实行为 |
| --- | --- | --- |
| `--headless-hidpi` | 无头 `Mac mini/Studio` | 安装/升级 `BetterDisplay`，添加隐藏 Login Item，注入 `2x HiDPI` 主屏并安装 `ai.home.display-keepawake`（`caffeinate -d -i`） |
| `--hidpi-res <WxH>` | 配合 `--headless-hidpi` | 自定义逻辑 HiDPI 分辨率（默认 `1440x900` → 底层 `2880×1800 @ 60Hz`） |
| `--network-profile <wan\|lan>` | 全架构 | 写入 Moonlight 码率预设：`wan`（默认 `10000` kbps）或 `lan`（`35000` kbps） |
| `--prevent-sleep` | 24/7 服务器 | 执行 `sudo pmset -a sleep 0 displaysleep 0 autorestart 1 womp 1` 并启用 `caffeinate` 保活 |
| `--client-only` | `arm64` 纯主控笔记本 | 跳过安装和开机自启 `Sunshine` 服务端（仅装 RustDesk + Moonlight + Tailscale + 代理修复） |
| `--no-brew-update` | 二次重跑 / 离线 | 跳过前置 `brew update --quiet`，直接复查安装与配置 |
| `--force-upgrade` | 紧急升级 | 即使 `:21118` 或 `:47984-48010` 当前有活跃连接也强制执行 `brew upgrade` |
| `--check` | 只读检查 | 等效运行 `scripts/doctor-remote-mesh.sh` 并退出 |

### 5.2 网络与双端代理绕行声明规范（仅加本地 `DIRECT` 绕行规则，绝不触碰任何代理节点）

> **声明式原则**：本文档与脚本**完全不依赖也不读取任何用户的订阅链接或 `proxies` 代理节点**，只定义**需要向 Clash Verge / 小火箭 Shadowrocket / Surge 注入哪些纯本地 `DIRECT` 放行规则**——AI Agent 看懂下面这张“要加什么”的规则定义表后，会自动在目标端安全写入：

| 代理客户端 | 你（或 AI Agent）需要加入的精确规则内容 | 操作位置与工程注意 |
| --- | --- | --- |
| **Clash Verge / Mihomo（Mac）** | ① `tun.route-exclude-address`: **`100.64.0.0/10`**, **`fd7a:115c:a1e0::/48`**<br>② `find-process-mode`: **`'off'`**（单引号字符串）<br>③ `dns.fake-ip-filter`: `'+.ts.net'`, `'+.tailscale.com'`, `'+.tailscale.io'`, `'stun.*'`<br>④ `dns.nameserver-policy`: **`'+.ts.net': '100.100.100.100'`**<br>⑤ 顶部前置 `rules:`（或 `Merge.yaml` `prepend-rules:`）：`IP-CIDR,100.64.0.0/10,DIRECT,no-resolve`、`IP-CIDR6,fd7a:115c:a1e0::/48,DIRECT,no-resolve`、`DOMAIN-SUFFIX,ts.net,DIRECT`、`DOMAIN-SUFFIX,tailscale.com,DIRECT`、`DOMAIN-SUFFIX,tailscale.io,DIRECT`、`DST-PORT,41641,DIRECT`、`DST-PORT,3478,DIRECT`、`DST-PORT,21115-21119,DIRECT` | 只写全局扩展 `Merge.yaml` / TUN 与规则顶部（**不碰用户订阅里的任何节点**），剥离顶层过期 `.ts.net` 静态 `hosts:`；热重载调 `verge-mihomo.sock` `PUT /configs?force=true` 传 `{"payload": "..."}`（不能传 `path`） |
| **小火箭 Shadowrocket / Stash（iPhone / iPad）** | 在本地规则组最顶部加入 **8 条 `DIRECT` 规则**：`IP-CIDR,100.64.0.0/10,DIRECT,no-resolve`、`IP-CIDR6,fd7a:115c:a1e0::/48,DIRECT,no-resolve`、`DOMAIN-SUFFIX,ts.net,DIRECT`、`DOMAIN-SUFFIX,tailscale.com,DIRECT`、`DOMAIN-SUFFIX,tailscale.io,DIRECT`、`DST-PORT,41641,DIRECT`、`DST-PORT,3478,DIRECT`、`DST-PORT,21115-21119,DIRECT` | 完整无注释片段见 [`configs/proxy-tailscale-bypass.conf`](configs/proxy-tailscale-bypass.conf)；**注意 iOS 同一时间只能启用 1 个系统 VPN 配置** |
| **Surge（Mac / iPhone / iPad）** | `[General]` 追加：`skip-proxy = %APPEND%, 100.64.0.0/10, *.ts.net` 与 `tun-excluded-routes = %APPEND%, 100.64.0.0/10, fd7a:115c:a1e0::/48`；`[Rule]` 前置同上 8 条 `DIRECT`（端口规则写 `DEST-PORT`） | 可在 Surge 内与 Tailscale 策略共存或通过绕行免切 VPN |

### 5.3 无头 `BetterDisplay`、`RustDesk`、`Sunshine` 与 `Moonlight` 底层参数全集

| 组件 | 目标路径 / 接口 | 精确参数 / 真实命令 | 背后解决的坑 |
| --- | --- | --- | --- |
| **BetterDisplay** | `BetterDisplay` CLI（`<prefix>/bin/betterdisplaycli` 或 `/Applications/BetterDisplay.app/Contents/MacOS/BetterDisplay`） | 逻辑 `1440×900 @ 2x HiDPI`（底层 `2880×1800 @ 60Hz SDR`）；查帮助用无连字符 **`help`** | Cask 安装后 `BetterDisplay --help` / `RustDesk --help` 会阻塞进入 GUI 循环；无头用 `1440×900 @ 2x` 比 4K HiDPI 像素负荷低 38% |
| **RustDesk** | `com.carriez.RustDesk/RustDesk2.toml` **`[options]` 段内** | `direct-server = 'Y'` · `direct-access-port = '21118'`<br>`enable-lan-discovery = 'Y'` · `codec-preference = 'h264'`<br>`verification-method = 'use-both-passwords'` | 必须位于 **`[options]`** TOML 表下才生效；有 `/Library/LaunchDaemons/com.carriez.RustDesk_service.plist` 时自动跳过用户 LaunchAgent |
| **Sunshine**（仅 `arm64` 且非 `--client-only`） | `$HOME/.config/sunshine/sunshine.conf` | 先 `launchctl bootout` 等待进程退出，再写入 `vt_coder = hardware`、`vt_realtime = enabled`、`hevc_mode = 2`、**`packetsize = 1024`**、`fec_percentage = 20`、`csrf_allowed_origins`（自动取 Tailscale + `route get default` 网卡 IP） | `1024 < 1280 MTU` 消灭关键帧分片丢包；`admin` 凭据先确认 `--creds` 成功后再存 macOS Keychain |
| **Moonlight 客户端** | `defaults write com.moonlight-stream.Moonlight` | `absolutemousemode = true` · **`fps = 60`** · **`videocfg = 2`** (HEVC)<br>`width = 2560` · `height = 1600` · `bitrate = 10000` (WAN) / `35000` (LAN) | 对应 macOS Moonlight plist 真实键名 `fps` 与 `videocfg`；外网克制在 `10 Mbps` 防上行 Bufferbloat 拖慢鼠标 |

### 5.4 一键回滚 / 卸载本网格与故障速查

如需试用后完全还原默认状态（停止并清理 `ai.home.*` LaunchAgents 并还原 Network `.DS_Store` 开关）：
```bash
for svc in ai.home.display-keepawake ai.home.rustdesk ai.home.sunshine; do
  launchctl bootout "gui/$(id -u)/${svc}" 2>/dev/null || true
  rm -f "$HOME/Library/LaunchAgents/${svc}.plist"
done
defaults delete com.apple.desktopservices DSDontWriteNetworkStores 2>/dev/null || true
```

| 故障现象 | 根因定位 | 10 秒修复动作 |
| --- | --- | --- |
| **连上看得见桌面但鼠标点不动 / 锁屏界面输不了密码** | 缺「辅助功能」权限，或未启用 RustDesk 系统级 Service | 隐私设置同时勾「屏幕录制 & 辅助功能」；被控机 RustDesk 设置点击启用系统 Service |
| **连带 `tag:` 主机正常，连未打 Tag 个人电脑 `:21118` 瞬间报 `error: reset by peer`** | Tailscale ACL 仅放行了带 Tag 主机，未打 Tag 的个人设备 `PacketFilter: []` 拦截了入站 WireGuard 包（`tstun_in_from_wg_drop_filter` 递增） | **不要**给随身 MacBook 打 `tag:` 或开 `Subnets`（会破坏 Taildrop）；到 Tailscale Admin `acls/file` 在 `grants`/`acls` 中放行 `autogroup:member` 互访 |
| **远控几分钟后画面彻底冻死、切网卡才恢复** | 主控或被控一侧开代理 TUN 未绕行（或使用自定义 Clash `Script.js` 动态改写了 `fake-ip-filter`/路由，或 iOS 代理顶掉 Tailscale VPN） | 两端跑本脚本或导入 [`configs/proxy-tailscale-bypass.conf`](configs/proxy-tailscale-bypass.conf)；若有动态 `Script.js`，显式豁免 `ts.net`、`tailscale.io`、`tailscale.com`、`rustdesk.com` 并保留 `+.ts.net -> 100.100.100.100` |
| **RustDesk `local-ip-addr` 显示 `198.18.0.1` Fake-IP** | 开启代理 TUN 虚拟网卡时 RustDesk 自动捕获了 Fake-IP 网段地址 | 主控端连接时显式在地址栏填被控机 **`<tailscale-ip>:21118`**（不依赖局域网发现），必要时停用服务后清理该项配置 |
| **Moonlight 配对报 `403 CSRF` 或外网卡顿/模糊** | Tailscale 后装未重跑刷新 IP、包长未压 1024、或看代码误用 YUV 4:2:0 | 登录 Tailscale 后重跑 `setup --no-brew-update` + 用 `pair-sunshine-pin.sh`；写码切 **RustDesk `:21118`** |

---

## 本仓库文件结构

| 路径 | 职责说明 |
| --- | --- |
| [`AGENTS.md`](AGENTS.md) | 供 AI Agent 冷启动遵守的 5 阶段施工合同、角色判断逻辑与安全门禁 |
| [`skills/mac-remote-mesh/SKILL.md`](skills/mac-remote-mesh/SKILL.md) | 可直接装入本地 Agent（包括独立 `~/.agents/skills/`）的标准化 Skill |
| [`scripts/setup-mac-remote-mesh.sh`](scripts/setup-mac-remote-mesh.sh) | 主安装升级入口：CLT/Homebrew 自动引导、`brew --cask` 安装升级、`2x HiDPI`、双引擎调优与代理绕行 |
| [`scripts/patch_mesh_configs.py`](scripts/patch_mesh_configs.py) | 幂等修补 Clash/Mihomo YAML / RustDesk `[options]` / `sunshine.conf` / `~/.ssh/config`（附全量单元测试） |
| [`scripts/pair-sunshine-pin.sh`](scripts/pair-sunshine-pin.sh) | Keychain 读取凭据，免浏览器一行完成 Moonlight 4 位 PIN 配对 |
| [`scripts/doctor-remote-mesh.sh`](scripts/doctor-remote-mesh.sh) | 只读诊断：检查显示分辨率、`Tailscale` 直连、端口监听（`:21118`/`:47990`）、`CSRF` IP 与代理安全 |
| [`scripts/remove-uuremote.sh`](scripts/remove-uuremote.sh) | 带 `>= 2` 在线屏防黑屏门禁的 UU 远程干净卸载脚本 |
| [`scripts/check_sanitization.py`](scripts/check_sanitization.py) | 零指纹脱敏门禁（拦截个人路径、非白名单内公网 IP、PNG 元数据与提交历史泄露） |

如果这套方案帮你零订阅获得超越商业软件的 Retina 远程体验，欢迎点一个 **Star**！
