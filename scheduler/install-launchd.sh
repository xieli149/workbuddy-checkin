#!/bin/bash
# macOS 每日签到定时任务安装（请在本机「系统终端」里运行，不要在 AI 会话终端里跑）
# 作用：每天 09:00 / 21:00 各跑一次，开机登录后补跑一次；接口幂等，重复无害。
set -e

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$(command -v python3 || true)"
LABEL="com.buddycheckin.daily"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
LOG="$HOME/Library/Logs/buddy-checkin.log"

if [ -z "$PY" ]; then
  echo "没找到 python3，请先安装 Python 3。" >&2
  exit 1
fi
if [ ! -f "$ROOT/scripts/cookies.json" ]; then
  echo "还没导入登录态，请先运行：python3 $ROOT/scripts/setup.py --from-chrome" >&2
  echo "（macOS 会直接从日常 Chrome 只读导入；其它平台去掉 --from-chrome 手动粘贴）" >&2
  exit 1
fi

mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"

"$PY" - "$ROOT" "$PY" "$PLIST" "$LOG" <<'PYEOF'
import sys, plistlib
root, py, plist_path, log = sys.argv[1:5]
data = {
    "Label": "com.buddycheckin.daily",
    "ProgramArguments": [py, root + "/scripts/checkin.py"],
    "StartCalendarInterval": [
        {"Hour": 9, "Minute": 0},
        {"Hour": 21, "Minute": 0},
    ],
    "RunAtLoad": True,
    "StandardOutPath": log,
    "StandardErrorPath": log,
}
with open(plist_path, "wb") as f:
    plistlib.dump(data, f)
PYEOF

# 先卸载同名旧任务（没有也不报错）
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true

if launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null; then
  echo "已加载：$PLIST"
elif launchctl load -w "$PLIST" 2>/dev/null; then
  echo "已加载（旧版 launchctl）：$PLIST"
else
  echo "自动加载失败，请在系统终端手动执行：" >&2
  echo "  launchctl bootstrap gui/\$(id -u) $PLIST" >&2
  exit 1
fi

echo "日志：$LOG"
echo "查看状态：launchctl list | grep buddycheckin"
echo "卸载：launchctl bootout gui/\$(id -u)/$LABEL"
