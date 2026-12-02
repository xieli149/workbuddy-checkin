---
name: workbuddy-checkin
description: WorkBuddy「Buddy加油站」每日积分自动签到。用浏览器登录态直调官方签到接口，无需模拟点击。适用于「每日签到」「领积分」「Buddy加油站」「自动签到」「workbuddy check-in」。装好配一次登录态 + 一个定时任务，之后每天自动领。
agent_created: true
---

# Buddy加油站 · 每日自动签到

每天自动领 WorkBuddy「Buddy加油站」通用积分。原理是拿浏览器登录态直接调官方签到接口，不开浏览器、不模拟鼠标点击。

> 为什么不能点按钮：WorkBuddy 是 Electron 应用，会过滤 `isTrusted=false` 的模拟点击，鼠标自动点「立即领取」这条路走不通。

## 给 AI 助手的执行要点（拿到本包后照做）

1. **先判断平台**：`darwin` + 装了 Google Chrome → 直接跑 `python3 scripts/setup.py --from-chrome`，它会只读解密日常 Chrome 的 Cookies 库，自动写入 `scripts/cookies.json` 并试跑验证。**这一步不需要用户登录、不需要手动复制 cookie、不需要浏览器工具**。
2. 🔴 **不要用你自己的浏览器工具（MCP / Playwright）去抓 cookie**：这类工具通常用**独立 profile**，和用户日常 Chrome 的 cookie 完全隔离。让用户在「日常 Chrome」登录后你去抓，抓到的仍是未登录状态，用户会白登一次。2026-11-30 实测踩过这个坑。
3. 非 macOS、或 `--from-chrome` 报「没找到登录态」→ 让用户在**日常 Chrome** 打开 `https://www.codebuddy.cn/console/account` 登录一次，再重跑 `--from-chrome`（读的是同一个库）；仍不行才走手动粘贴或 AI 抓 cookie 路线。
4. 全程**不要把 cookie / UA / 钥匙串密码打进对话**，不要把 `scripts/cookies.json` 提交进 git。
5. 最后配一个定时任务（`automation-prompt.txt` / `scheduler/`），跑一次 `python3 scripts/checkin.py` 确认退出码 0。

## 先说清楚三件事

| 事项 | 说明 |
|---|---|
| 凭证是你自己的 | cookie 等价于账号登录态，只能用自己的。装完必须导入一次，这一步省不掉，也不要把别人的 cookie 拿来用 |
| 定时任务要配一次 | 本 skill 只是脚本，每天什么时候跑由调度器决定。下面给了三种，选一个配上即可 |
| 不用反复重导 | cookie 名义有效期约 7 天，但脚本每次成功请求会用响应里的 `Set-Cookie` 自动续期。只要定时任务每天至少跑一次，登录态就一直有效。只有连续多天没跑，或 Chrome 大版本升级改了 UA，才需要重导一次 |

## 四步上手

### 第 1 步：放好目录

- WorkBuddy 用户：整个文件夹放到 `~/.workbuddy/skills/` 下，之后可以直接让 AI 帮你跑和排查。
- 只想用脚本：放任意目录都行，脚本路径全部相对自身目录，不依赖 WorkBuddy。

需要 Python 3（macOS / Linux 一般自带，Windows 装任意 Python 3 即可）。纯标准库，零第三方依赖。

### 第 2 步：导入登录态（一次性）

**路线 A｜macOS 一键导入（首选，2026-11-30 新增）**

```bash
python3 scripts/setup.py --from-chrome
```

前提：本机装了 Google Chrome，且**已经在日常用的那个 Chrome 里登录过** `https://www.codebuddy.cn/console/account`。

- 脚本只读 `~/Library/Application Support/Google/Chrome/Default/Cookies`（也扫 `Profile *`），取 `session` / `session_2` / `tgw_l7_route` 三项；`v10` 加密值用 macOS 钥匙串里的 `Chrome Safe Storage` 密码派生密钥解密（PBKDF2-HMAC-SHA1，1003 轮，AES-128-CBC），只在本机完成。
- UA 从本机 Chrome 的 `Info.plist` 读大版本自动拼出，保证与抓 cookie 的浏览器一致。
- 写入 `scripts/cookies.json`（权限 600），并自动试跑一次验证。
- 想先探一下能不能读到、不写入任何文件：`python3 scripts/setup.py --from-chrome --check`。
- **不修改 Chrome 任何文件，不打印 cookie 值、钥匙串密码或派生密钥。**

> 🔴 如果 AI 帮你装：别让它用自己浏览器工具的独立 profile 去抓 cookie，那个 profile 和你的日常 Chrome 不互通。直接让它跑上面这条命令即可。

**路线 B｜通用手动粘贴（Windows / Linux / 未装 Chrome）**

1. Chrome 打开并登录 `https://www.codebuddy.cn/console/account`（微信或腾讯云账号）。
2. 按 F12 → Application（应用）→ Storage → Cookies → `https://www.codebuddy.cn`。
3. 找到 `session`、`session_2`、`tgw_l7_route` 三项，逐项双击 Value 复制。这三项里有些是 httpOnly，在 Application 面板里能看到并复制，但 `document.cookie` 读不到，别用 Console 取 cookie。
4. 同一个页面的 Console 里执行 `copy(navigator.userAgent)`，把结果也复制下来。**UA 必须和抓 cookie 的浏览器一致，填错会直接 401。**
5. 运行向导，按提示粘贴（输入不回显，脚本不打印内容）：

```bash
python3 scripts/setup.py
```

**路线 C｜让 AI 帮你抓（只在你确认登录发生在 AI 能控制的浏览器里时用）**

把下面这句发给你的 AI 助手，然后运行向导导入：

> 帮我把 `www.codebuddy.cn` 的登录态导出来：用浏览器工具读取该域下 `session`、`session_2`、`tgw_l7_route` 三个 cookie（httpOnly 也要能读到，用 `context.cookies()` 而不是 `document.cookie`），连同当前 `navigator.userAgent`，写成 `{"cookies":[...],"user_agent":"..."}` 存到 `/tmp/buddy-cookies.json`。不要把 cookie 内容输出到对话里。

```bash
python3 scripts/setup.py --from-file /tmp/buddy-cookies.json
rm -f /tmp/buddy-cookies.json
```

全程 cookie 不进对话、不进日志，临时文件用完删掉。AI 如果直接写文件更方便，也可以让它写到包里的 `scripts/cookies.json`（同样别把值回显）。

> ⚠️ 用路线 C 时，**登录动作必须发生在 AI 控制的那个浏览器里**。如果你是在自己日常 Chrome 里登录的，AI 的浏览器工具读不到，请改用路线 A。

### 第 3 步：试跑一次

```bash
python3 scripts/checkin.py
```

返回 `code=0` 带 `credit` / `streak_days` 是签到成功；返回「今天已签到」是今天已经领过，正常跳过。两者都算成功。

### 第 4 步：配一个定时任务（三选一）

**方式一：WorkBuddy 自动化**（最省心，适合电脑常开 WorkBuddy）

新建一条每日自动化，prompt 直接复制 `automation-prompt.txt`。建议在一天里设两三个时点补跑，接口幂等，重复执行不会多领。

**方式二：macOS launchd**（推荐，不依赖 WorkBuddy 会话，开机自动补跑）

在**系统终端**（不是 AI 会话里的终端）里执行：

```bash
bash scheduler/install-launchd.sh
```

脚本会按本机实际路径生成 plist 并加载，默认每天 09:00 和 21:00 各跑一次。日志在 `~/Library/Logs/buddy-checkin.log`。

**方式三：Linux / 服务器 cron**（电脑关机也不漏）

见 `scheduler/crontab.example`。注意服务器是共享或别人的机器时别放凭证。

## 结果判读与退出码

| 情况 | 输出 | 退出码 | 动作 |
|---|---|---|---|
| 签到成功 | `code=0` + `credit` / `streak_days` | 0 | 无需处理 |
| 今天已领 | 「今天已签到」 | 0 | 幂等跳过，无需处理 |
| 登录态失效 | HTTP 401 | 1 | 见下方「401 了怎么办」 |
| 没配置 / 配置不对 | 提示缺 cookie 或缺 UA | 2 | 重跑 `setup.py` |
| 网络或其它异常 | 具体报错 | 3 | 稍后重试 |

> 状态查询接口 `checkin-status` 的字段有时与实际不符，**判断结果一律以 `daily-checkin` 返回的 `code` 为准**。

## 401 了怎么办

按可能性从高到低排查：

1. **UA 不匹配**（最常见）：Chrome 大版本升级后，浏览器 UA 变了，但 `cookies.json` 里存的还是旧的。重跑 `setup.py --from-chrome`（macOS 会自动重新读新 UA）；手动路线则要重新粘贴真实 UA。
2. **连续多天没跑**：cookie 超过有效期且没被滚动续期，服务端会话已注销。重新导入一次即可。
3. **页面没真正登录**：确认 `https://www.codebuddy.cn/console/account` 打开后是已登录状态，不是登录页。
4. 🔴 **别让用户白登**：如果用户说「我已经登录了」，先确认他登在**哪个浏览器**。日常 Chrome 和 AI 浏览器工具的独立 profile 不互通。macOS 直接跑 `--from-chrome` 读日常 Chrome 的 Cookies 库即可，不需要重新登录。

想让失败时收到通知，给脚本加一个环境变量即可（飞书 / 企业微信 / 钉钉机器人 webhook 都兼容，不配就不发）：

```bash
CHECKIN_NOTIFY_WEBHOOK="https://你的机器人地址" python3 scripts/checkin.py
```

## 安全说明

- 包里**不含任何账号凭证**。`cookies.json` 由每个人自己生成，且必须 `chmod 600`；`.gitignore` 已排除凭证文件。
- 只请求官方域名 `www.codebuddy.cn`，不请求任何第三方服务器，无后台常驻进程。
- 绝不打印、绝不记录、绝不外传 cookie 值、钥匙串密码或派生密钥；日志里只有签到结果。
- `--from-chrome` 只读 Chrome 的 Cookies 数据库，解密全在本机完成，不改动任何浏览器文件。
- 请只用于自己的账号，遵守平台当期规则。积分规则（每日额度、连签奖励等）以客户端展示为准，脚本不写死数值。

## 文件结构

```
workbuddy-checkin/
├── SKILL.md                    # 本说明
├── README.md                   # 一页速览 + 发给 AI 的指令
├── .gitignore                  # 排除凭证文件
├── scripts/
│   ├── checkin.py              # 签到主脚本（Python 3，纯标准库）
│   ├── setup.py                # 登录态导入向导：--from-chrome / 交互式 / --from-file
│   └── cookies.json            # 运行 setup.py 后生成，不在分发包里
├── automation-prompt.txt       # WorkBuddy 定时任务 prompt 模板
└── scheduler/
    ├── install-launchd.sh      # macOS 定时安装脚本
    └── crontab.example         # Linux / 服务器 cron 模板
```
