#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Buddy加油站 · 每日自动签到（通用分发版）

原理：用浏览器登录态（cookie）直调官方签到接口，不需要打开浏览器、
不需要模拟鼠标点击。WorkBuddy 是 Electron 应用，会过滤模拟点击，点按钮方案不可用。

用法：
    python3 scripts/checkin.py

配置（第一次用，约 2 分钟）：
    python3 scripts/setup.py        # 交互式导入 cookie + UA，并自动试跑验证

退出码（方便定时任务判断）：
    0  签到成功 / 今天已签到
    1  登录态失效（HTTP 401），需要重跑 setup.py
    2  还没配置或配置文件不对
    3  其它失败（网络、接口异常等）

安全：只请求官方域名 www.codebuddy.cn，纯标准库、零第三方依赖；
      绝不打印、绝不记录、绝不外传 cookie 值；凭证文件权限 600。
"""

import datetime
import json
import os
import sys
import urllib.error
import urllib.request

BASE_URL = "https://www.codebuddy.cn"
DAILY_CHECKIN_URL = BASE_URL + "/billing/meter/daily-checkin"

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(SCRIPT_DIR, "cookies.json")

# 网关需要这三个 cookie 一起发，缺一个就会 401
KEEP_COOKIES = ("session", "session_2", "tgw_l7_route")

EXIT_OK = 0
EXIT_AUTH = 1
EXIT_CONFIG = 2
EXIT_OTHER = 3


def log(msg):
    print("[{}] {}".format(
        datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"), msg), flush=True)


def configure_console():
    """Windows 终端默认可能是 cp1252，统一用 UTF-8 输出中文日志。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass


def load_cookies():
    """读取 cookies.json，返回 ([(name, value), ...], user_agent)。

    只校验结构，绝不打印任何 cookie 值。
    """
    if not os.path.exists(COOKIE_FILE):
        raise RuntimeError(
            "还没配置登录态。请先运行 python3 scripts/setup.py（一次性，约 2 分钟）")

    with open(COOKIE_FILE, "r", encoding="utf-8") as f:
        data = json.load(f)

    ua = ""
    if isinstance(data, dict):
        ua = (data.get("user_agent") or "").strip()
        data = data.get("cookies", [])
    if not isinstance(data, list):
        raise RuntimeError(
            'cookies.json 格式不对，应为 {"cookies":[{"name":..,"value":..}], "user_agent":".."}')

    pairs = []
    for c in data:
        if isinstance(c, dict) and c.get("name") and c.get("value"):
            pairs.append((str(c["name"]).strip(), str(c["value"]).strip()))

    names = set(n for n, _ in pairs)
    missing = [n for n in KEEP_COOKIES if n not in names]
    if missing:
        raise RuntimeError(
            "cookies.json 缺少 cookie：{}，请重跑 setup.py".format(", ".join(missing)))

    # 网关会校验 UA 与抓 cookie 那台浏览器一致。不写死兜底 UA，
    # 因为「写死一个 UA」正是 Chrome 升级后 401 的根因。
    if not ua:
        raise RuntimeError(
            "cookies.json 缺 user_agent。请重跑 setup.py，一并记录抓 cookie 时的浏览器 UA。")

    return pairs, ua


def save_cookies(pairs, ua):
    """原子写回，权限 600。用响应里的 Set-Cookie 滚动续期。"""
    tmp = COOKIE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(
            {"cookies": [{"name": n, "value": v} for n, v in pairs],
             "user_agent": ua},
            f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, COOKIE_FILE)


def merge_cookies(pairs, resp):
    """把响应 Set-Cookie 里更新的 session 系列合并回来（续期）。

    只要定时任务每天至少成功请求一次，cookie 就会一直往后续，
    不需要反复重导。连续多天没跑才需要重新导入。
    """
    try:
        raw = resp.headers.get_all("Set-Cookie") or []
    except Exception:
        return pairs
    updated = dict(pairs)
    changed = False
    for line in raw:
        part = line.split(";")[0].strip()
        if "=" not in part:
            continue
        name, _, value = part.partition("=")
        if name in KEEP_COOKIES and value and updated.get(name) != value:
            updated[name] = value
            changed = True
    if not changed:
        return pairs
    out = [(n, updated[n]) for n in KEEP_COOKIES if n in updated]
    out += [(n, v) for n, v in pairs if n not in KEEP_COOKIES]
    return out


def post(url, pairs, ua, timeout=30):
    """POST 签到接口，返回 (http_status, 解析后的结果, 续期后的 cookies)。"""
    data = json.dumps({}).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    req.add_header("User-Agent", ua)
    req.add_header("Cookie", "; ".join("{}={}".format(n, v) for n, v in pairs))
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            try:
                result = json.loads(raw)
            except Exception:
                result = {"code": -1, "msg": raw[:120]}
            return resp.status, result, merge_cookies(pairs, resp)
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            result = json.loads(raw)
        except Exception:
            # 401 时网关返回的是 HTML 页，截断保存，不落盘、不打印全文
            result = {"code": -1, "msg": raw[:120]}
        return e.code, result, merge_cookies(pairs, e)
    except Exception as e:
        return -1, {"code": -1, "msg": str(e)}, pairs


def notify(text):
    """可选：失败时发一条 webhook 通知（不配就不发，不发任何凭证）。

    兼容飞书 / 企业微信 / 钉钉机器人常见的文本消息格式。
    """
    url = os.environ.get("CHECKIN_NOTIFY_WEBHOOK", "").strip()
    if not url:
        return
    payload = json.dumps({
        "msg_type": "text", "msgtype": "text",
        "content": {"text": text}, "text": {"content": text},
    }).encode("utf-8")
    req = urllib.request.Request(url, data=payload, method="POST")
    req.add_header("Content-Type", "application/json")
    try:
        urllib.request.urlopen(req, timeout=10)
    except Exception as e:
        log("通知发送失败（不影响签到结果）：{}".format(e))


def main():
    configure_console()
    try:
        pairs, ua = load_cookies()
    except RuntimeError as e:
        log("未执行：{}".format(e))
        return EXIT_CONFIG
    except Exception as e:
        log("cookies.json 读取失败：{}".format(e))
        return EXIT_CONFIG

    log("使用浏览器登录态签到（cookie 模式）")
    status, result, newpairs = post(DAILY_CHECKIN_URL, pairs, ua)
    code = result.get("code")
    msg = str(result.get("msg", ""))[:120]

    if code == 0:
        data = result.get("data") or {}
        save_cookies(newpairs, ua)
        log("签到成功：今日 +{} 积分，连续第 {} 天".format(
            data.get("credit", "?"), data.get("streak_days", "?")))
        return EXIT_OK

    if code == 10001:
        save_cookies(newpairs, ua)
        log("今天已签到，跳过（{}）".format(msg))
        return EXIT_OK

    if status == 401 or code == 401:
        log("登录态失效（HTTP 401）。常见原因：超过 7 天没跑，或 Chrome 大版本升级后 UA 不匹配。")
        log("恢复：macOS 优先跑 python3 scripts/setup.py --from-chrome（只读导入日常 Chrome，无需重新登录）；")
        log("      其它平台跑 python3 scripts/setup.py 手动粘贴。别用浏览器工具的独立 profile 去抓 cookie。")
        notify("Buddy加油站签到失败：登录态失效（401），需重新导入 cookie + UA。")
        return EXIT_AUTH

    log("签到失败：HTTP {} code={} msg={}".format(status, code, msg))
    notify("Buddy加油站签到失败：HTTP {} code={} {}".format(status, code, msg))
    return EXIT_OTHER


if __name__ == "__main__":
    sys.exit(main())
