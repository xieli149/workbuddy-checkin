# Buddy加油站 · 每日自动签到

一个可以直接装、直接分享的 skill：用浏览器登录态直调官方签到接口，每天自动领通用积分，不用点按钮。纯 Python 标准库，零依赖，支持 macOS / Windows / Linux。

仓库地址：**https://github.com/xieli149/workbuddy-checkin**

## 把这段发给你的 AI（推荐用法）

把这个仓库链接发给你的 AI 助手，附上下面这段话，它就能自己装好：

> 帮我装好这个 Buddy加油站 自动签到 skill：clone `https://github.com/xieli149/workbuddy-checkin`，放到任意目录（macOS / Linux 可放 `~/.workbuddy/skills/workbuddy-checkin/`，Windows 放 `C:\Tools\workbuddy-checkin` 即可），然后按它的 `SKILL.md` 完成登录态导入和试跑验证，最后帮我配一个每天自动跑的定时任务。
>
> **先判断平台**：macOS + Chrome 直接跑 `python3 scripts/setup.py --from-chrome` 一键导入；Windows / Linux **不要跑 `--from-chrome`**（它只支持 macOS），有浏览器工具就走「路线 C：让 AI 帮你抓」，没有就走「路线 B：通用手动粘贴」。
>
> 注意：登录态要用**我自己的账号**。不要用你浏览器工具的独立 profile 去抓我日常 Chrome 的 cookie（两个 profile 不互通，会白登录一次）。如果走路线 C，登录必须发生在你能控制的那个浏览器里。Windows 的 Chrome 127+ 有 App-Bound Encryption，外部脚本不能一键读取，这是 Chrome 的安全机制，不要用注入/提权绕过。
>
> 全程不要把 cookie 内容输出到对话里，也不要把凭证文件放进 git。定时：macOS 用 `scheduler/install-launchd.sh`，Windows 用 `python scheduler/install_windows.py`，Linux 用 `scheduler/crontab.example`。

## 自己动手

### macOS / Linux

```bash
python3 scripts/setup.py --from-chrome   # 仅 macOS；Linux 用 python3 scripts/setup.py 手动粘贴
python3 scripts/checkin.py               # 试跑一次
bash scheduler/install-launchd.sh        # macOS 定时（系统终端里执行）
# Linux 定时见 scheduler/crontab.example
```

### Windows

```powershell
python scripts/setup.py                  # 手动粘贴 3 个 cookie + UA（约 2 分钟）
python scripts/checkin.py                # 试跑一次
python scheduler/install_windows.py --check
python scheduler/install_windows.py      # 注册 09:00 / 21:00 / 登录时三个任务
```

Windows 定时卸载：`python scheduler/install_windows.py --uninstall`。日志在 `%LOCALAPPDATA%\BuddyCheckin\`。

Windows 安装脚本已在 GitHub Actions 的真实 Windows 环境中通过冒烟测试（脚本编译、平台拦截、任务注册、查询、卸载）；测试只用假凭证，不执行真实签到。Windows 登录态仍需手动粘贴或由 AI 在其控制的浏览器里登录后抓取，Chrome 的安全机制不允许外部脚本直接读取。

完整说明、401 排查、安全边界见 `SKILL.md`。

## 三点提醒

- 包里**不含任何账号凭证**，`scripts/cookies.json` 由每个人自己生成，且必须限制访问权限。已配 `.gitignore`，别把凭证提交进仓库。
- cookie 会自动滚动续期：只要定时任务每天至少成功跑一次，就不用反复重导。只有连续多天没跑、或 Chrome 大版本升级改了 UA，才需要重导一次。
- 请只用于自己的账号，遵守平台当期规则。积分规则以客户端展示为准，脚本不写死数值。

## 结果判读

| 输出 | 退出码 | 动作 |
|---|---|---|
| `code=0` + `credit` / `streak_days` | 0 | 签到成功，无需处理 |
| 「今天已签到」 | 0 | 幂等跳过，无需处理 |
| HTTP 401 | 1 | macOS 重跑 `setup.py --from-chrome`；Windows / Linux 重新粘贴或让 AI 重抓 |
| 提示缺 cookie / 缺 UA | 2 | 重跑 `setup.py` |
| 其它报错 | 3 | 稍后重试 |
