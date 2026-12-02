# Buddy加油站 · 每日自动签到

一个可以直接装、直接分享的 skill：用浏览器登录态直调官方签到接口，每天自动领通用积分，不用点按钮。纯 Python 标准库，零依赖，跨平台（导入登录态的最省事方式在 macOS）。

仓库地址：**https://github.com/xieli149/workbuddy-checkin**

## 把这段发给你的 AI（推荐用法）

把这个仓库链接发给你的 AI 助手，附上下面这段话，它就能自己装好：

> 帮我装好这个 Buddy加油站 自动签到 skill：clone `https://github.com/xieli149/workbuddy-checkin`，放到 `~/.workbuddy/skills/workbuddy-checkin/`（或任意目录），然后按它的 `SKILL.md` 完成登录态导入和试跑验证，最后帮我配一个每天自动跑的定时任务。
>
> 注意：登录态要用**我日常用的 Chrome**，不要用你自己浏览器工具的独立 profile 去抓 cookie（那个 profile 和我的 Chrome 不互通，会白登录一次）。macOS 直接跑 `python3 scripts/setup.py --from-chrome` 就能只读导入，不需要我手动复制 cookie，也不需要我重新登录。
>
> 全程不要把 cookie 内容输出到对话里，也不要把凭证文件放进 git。

## 自己动手（三步）

```bash
git clone https://github.com/xieli149/workbuddy-checkin
cd workbuddy-checkin
python3 scripts/setup.py --from-chrome   # 1. macOS：从日常 Chrome 只读导入（无需登录/复制）；其它平台见 SKILL.md
python3 scripts/checkin.py               # 2. 试跑一次
```

3. 配个定时任务：把 `automation-prompt.txt` 复制进 WorkBuddy 自动化，或在**系统终端**跑 `bash scheduler/install-launchd.sh`（Linux/服务器见 `scheduler/crontab.example`）。

完整说明、401 排查、安全边界见 `SKILL.md`。

## 三点提醒

- 包里**不含任何账号凭证**，`scripts/cookies.json` 由每个人自己生成，且必须 `chmod 600`。已配 `.gitignore`，别把凭证提交进仓库。
- cookie 会自动滚动续期：只要定时任务每天至少成功跑一次，就不用反复重导。只有连续多天没跑、或 Chrome 大版本升级改了 UA，才需要重导一次。
- 请只用于自己的账号，遵守平台当期规则。积分规则以客户端展示为准，脚本不写死数值。

## 结果判读

| 输出 | 退出码 | 动作 |
|---|---|---|
| `code=0` + `credit` / `streak_days` | 0 | 签到成功，无需处理 |
| 「今天已签到」 | 0 | 幂等跳过，无需处理 |
| HTTP 401 | 1 | 重跑 `setup.py --from-chrome`（macOS）；其它平台见 SKILL.md |
| 提示缺 cookie / 缺 UA | 2 | 重跑 `setup.py` |
| 其它报错 | 3 | 稍后重试 |
