#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Buddy加油站 · 登录态导入向导（第一次用跑一次，之后不用管）

把 Chrome 登录 www.codebuddy.cn/console/account 后的三个 cookie 和浏览器 UA
写进 scripts/cookies.json（权限 600），然后自动试跑一次签到验证。

用法（按推荐顺序）：
    python3 scripts/setup.py --from-chrome          # macOS 首选：从「日常 Chrome」只读导入，无需登录、无需复制
    python3 scripts/setup.py --from-chrome --check # 只检查能不能读到，不写入、不试跑
    python3 scripts/setup.py                       # 通用：交互式，按提示粘贴
    python3 scripts/setup.py --from-file x.json    # 从文件读（给 AI / 高级用户）
    python3 scripts/setup.py --from-json '...'     # 直接传 JSON 字符串

输入格式（两种都认）：
    {"cookies":[{"name":"session","value":"..."},
                {"name":"session_2","value":"..."},
                {"name":"tgw_l7_route","value":"..."}],
     "user_agent":"Mozilla/5.0 ... Chrome/158..."}
或纯数组 [{"name":..,"value":..}, ...]（UA 会尝试自动探测）。

⚠ 关于「让 AI 帮你抓 cookie」（2026-11-30 实测）：
    浏览器自动化工具（MCP / Playwright 等）通常用**独立 profile**，和你日常用的 Chrome
    不是同一份 cookie。你在日常 Chrome 里登录了，AI 去它的浏览器里抓，抓到的仍是未登录状态。
    所以：macOS 请直接走 --from-chrome（读日常 Chrome，不用登录）；
    若确实要让 AI 抓，请先确认登录发生在「AI 能控制的那个浏览器」里，别让用户白登一次。

安全：输入用 getpass 不回显；脚本绝不打印 cookie 值、钥匙串密码或派生密钥，只打印长度；
      cookie 不写日志、不写 stdout、不经过任何第三方；凭证文件权限 600。
"""

import argparse
import getpass
import glob
import hashlib
import json
import os
import plistlib
import shutil
import sqlite3
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
COOKIE_FILE = os.path.join(HERE, "cookies.json")
CHECKIN = os.path.join(HERE, "checkin.py")
NEEDED = ("session", "session_2", "tgw_l7_route")


def log(msg):
    print(msg, flush=True)


def configure_console():
    """Windows 终端默认可能是 cp1252，统一用 UTF-8 输出中文日志。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass


# ---------------------------------------------------------------- 通用：UA 探测

def guess_ua():
    """兜底：探测本机 Chrome 大版本拼一个 UA。建议仍手动粘贴真实 UA。"""
    version = ""
    try:
        p = "/Applications/Google Chrome.app/Contents/Info.plist"
        if os.path.exists(p):
            with open(p, "rb") as f:
                version = (plistlib.load(f).get("CFBundleShortVersionString") or "")
    except Exception:
        pass
    if not version:
        for cmd in ("google-chrome", "chromium", "chromium-browser"):
            try:
                out = subprocess.run([cmd, "--version"], capture_output=True,
                                    text=True, timeout=5).stdout
                import re
                m = re.search(r"(\d+)\.\d+\.\d+\.\d+", out)
                if m:
                    version = m.group(1)
                    break
            except Exception:
                continue
    if not version:
        return ""
    major = version.split(".")[0]
    return ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/{}.0.0.0 Safari/537.36".format(major))


# ------------------------------------------------- macOS：从日常 Chrome 只读导入

def chrome_db_candidates():
    """返回日常 Chrome 的 Cookies 数据库候选路径（只读，不改任何浏览器文件）。"""
    base = os.path.expanduser("~/Library/Application Support/Google/Chrome")
    paths = []
    # Default 优先；再扫 Profile 1/2/... 等
    paths.append(os.path.join(base, "Default", "Cookies"))
    paths.extend(sorted(glob.glob(os.path.join(base, "Profile *", "Cookies"))))
    return [p for p in paths if os.path.exists(p)]


def chrome_storage_password():
    """取 macOS 钥匙串里的 Chrome Safe Storage 密码。绝不返回到日志/输出。"""
    # 路线 1：系统命令（普通终端、绝大多数 AI 工具都可用）
    try:
        r = subprocess.run(
            ["security", "find-generic-password", "-s", "Chrome Safe Storage", "-w"],
            capture_output=True, timeout=10)
        pwd = r.stdout.strip()
        if r.returncode == 0 and pwd:
            return pwd
    except Exception:
        pass

    # 路线 2：ctypes 直调 Security.framework（某些沙箱会拦上面的命令）
    try:
        import ctypes
        sec = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
        sec.SecKeychainFindGenericPassword.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_char_p,
            ctypes.c_uint32, ctypes.c_char_p,
            ctypes.POINTER(ctypes.c_uint32), ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_void_p,
        ]
        sec.SecKeychainFindGenericPassword.restype = ctypes.c_int32
        svc = b"Chrome Safe Storage"
        acct = b"Chrome"
        length = ctypes.c_uint32(0)
        data = ctypes.c_void_p(0)
        rc = sec.SecKeychainFindGenericPassword(
            None, len(svc), svc, len(acct), acct,
            ctypes.byref(length), ctypes.byref(data), None)
        if rc == 0 and length.value:
            raw = ctypes.string_at(data, length.value)
            sec.SecKeychainItemFreeContent(None, data)
            return raw.strip()
    except Exception:
        pass
    return b""


def derive_chrome_key(password):
    """Chrome v10 cookie 的 AES 密钥：PBKDF2-HMAC-SHA1(pwd, saltysalt, 1003, 16)。"""
    return hashlib.pbkdf2_hmac("sha1", password, b"saltysalt", 1003, 16)


def decrypt_chrome_value(blob, host_key, key):
    """解密一个 v10 加密值，返回明文字符串；失败返回 None。全程不打印密文/密钥。"""
    if not blob or not blob.startswith(b"v10"):
        return None
    cipher = blob[3:]
    if not cipher:
        return None

    openssl = shutil.which("openssl") or "/usr/bin/openssl"
    if not os.path.exists(openssl):
        raise RuntimeError("找不到 openssl（macOS 自带 /usr/bin/openssl），无法解密 Chrome cookie")

    try:
        proc = subprocess.run(
            [openssl, "enc", "-d", "-aes-128-cbc",
             "-K", key.hex(), "-iv", (b" " * 16).hex()],
            input=cipher, capture_output=True, timeout=15)
    except Exception:
        return None
    if proc.returncode != 0:
        return None

    plain = proc.stdout
    # 新版 Chrome 可能在明文前加 32 字节 sha256(host_key) 前缀，比对后剥掉
    for h in (host_key, host_key.lstrip(".")):
        if hashlib.sha256(h.encode("utf-8")).digest() == plain[:32]:
            plain = plain[32:]
            break
    else:
        # 兜底：前 32 字节不可打印、后面全是可打印字符，也判为前缀
        if (len(plain) > 32
                and not all(32 <= b < 127 for b in plain[:32])
                and all(32 <= b < 127 for b in plain[32:])):
            plain = plain[32:]

    try:
        return plain.decode("utf-8").strip("\x00")
    except UnicodeDecodeError:
        return None


def import_from_chrome():
    """从日常 Chrome 的 Cookies DB 只读取出三项登录态，返回 (cookies, ua)。

    不修改浏览器任何文件，不打印任何 cookie 值 / 密码 / 密钥。
    """
    if sys.platform != "darwin":
        raise RuntimeError(
            "--from-chrome 目前仅支持 macOS（读 Chrome Cookies DB + 钥匙串）。\n"
            "  Windows / Linux 请改用：python3 scripts/setup.py（手动粘贴），"
            "或让 AI 用它自己的浏览器登录后抓取 cookie。")

    dbs = chrome_db_candidates()
    if not dbs:
        raise RuntimeError(
            "没找到日常 Chrome 的 Cookies 数据库（~/Library/Application Support/Google/Chrome/Default/Cookies）。\n"
            "  请确认本机装了 Google Chrome 并至少打开过一次；或改走手动粘贴路线。")

    password = chrome_storage_password()
    if not password:
        raise RuntimeError(
            "读不到 macOS 钥匙串里的「Chrome Safe Storage」（可能弹窗被拒，或终端被沙箱拦截）。\n"
            "  建议：在「系统终端」里重跑本命令；或改走 python3 scripts/setup.py 手动粘贴。")
    key = derive_chrome_key(password)

    for db in dbs:
        try:
            con = sqlite3.connect("file:" + db + "?mode=ro", uri=True, timeout=3)
            rows = con.execute(
                "select host_key, name, value, encrypted_value from cookies "
                "where host_key like '%codebuddy.cn%'").fetchall()
            con.close()
        except Exception:
            continue

        found = {}
        for host_key, name, value, enc in rows:
            if name not in NEEDED:
                continue
            if value:
                found[name] = value
            elif enc:
                dec = decrypt_chrome_value(enc, host_key, key)
                if dec:
                    found[name] = dec

        if all(n in found for n in NEEDED):
            ua = guess_ua()
            if not ua:
                raise RuntimeError("读到 cookie 但探测不到 Chrome 版本，无法生成 UA，请改走手动粘贴路线。")
            log("已从日常 Chrome 读到 3 项登录态（只显示名称，不显示值）：{}".format(
                ", ".join(NEEDED)))
            return [{"name": n, "value": found[n]} for n in NEEDED], ua

    raise RuntimeError(
        "日常 Chrome 里没找到有效的 codebuddy.cn 登录态（session / session_2 / tgw_l7_route）。\n"
        "  请先在**你日常用的那个 Chrome** 里打开并登录 https://www.codebuddy.cn/console/account ，"
        "然后重跑本命令。\n"
        "  注意：如果你是把链接发给 AI 让它装，AI 用的浏览器往往是独立 profile，"
        "你在日常 Chrome 登录是对的，但别让 AI 去它自己的浏览器里抓。")


# ------------------------------------------------------------------ 通用：解析

def parse_input(raw):
    """返回 (cookies列表, ua)，校验是否含必需的三项。"""
    data = json.loads(raw)
    ua = ""
    if isinstance(data, dict):
        ua = (data.get("user_agent") or "").strip()
        data = data.get("cookies", [])
    if not isinstance(data, list):
        raise ValueError("JSON 顶层应是数组，或含 cookies 数组的对象")

    pairs = []
    for c in data:
        if isinstance(c, dict) and c.get("name") and c.get("value"):
            pairs.append({"name": str(c["name"]).strip(),
                          "value": str(c["value"]).strip()})

    names = {c["name"] for c in pairs}
    missing = [n for n in NEEDED if n not in names]
    if missing:
        raise ValueError("缺少 cookie：{}".format(", ".join(missing)))
    # 只保留必需三项，避免把无关 cookie 一起存盘
    pairs = [c for c in pairs if c["name"] in NEEDED]
    return pairs, ua


def interactive():
    print("""
== 第 1 步：拿 cookie ==
在 Chrome 打开并登录 https://www.codebuddy.cn/console/account
按 F12 → Application（应用）→ Storage → Cookies → https://www.codebuddy.cn
找到下面三项，逐项双击 Value 复制（httpOnly 也能在这里复制）：
    session / session_2 / tgw_l7_route

== 第 2 步：拿 UA ==
同一个页面的 Console 里执行：copy(navigator.userAgent)
然后粘贴到下面的提示里（直接回车则尝试自动探测，不推荐）。

粘贴时输入不会回显，脚本也不会把内容显示出来或写进日志。
""")

    cookies = []
    for name in NEEDED:
        while True:
            v = getpass.getpass("粘贴 {} 的 Value：".format(name)).strip()
            if v:
                cookies.append({"name": name, "value": v})
                print("  已收到 {}（长度 {}）".format(name, len(v)))
                break
            print("  不能为空，请重新粘贴。")

    ua = getpass.getpass("粘贴 User-Agent（回车=自动探测）：").strip()
    if not ua:
        ua = guess_ua()
        if ua:
            print("  已自动探测到 UA：{}".format(ua[:60] + "..."))
            print("  注意：自动探测的 UA 可能与你抓 cookie 的浏览器不完全一致，")
            print("        若稍后验证返回 401，请重新运行并手动粘贴真实 UA。")
        else:
            print("  未能自动探测 UA。请重新运行本向导，并在 Console 里")
            print("  执行 copy(navigator.userAgent) 后粘贴。")
            sys.exit(2)
    else:
        print("  已收到 UA（长度 {}）".format(len(ua)))

    return cookies, ua


def save(cookies, ua):
    # 已存在则先留一份备份（同样 600），避免覆盖后无从回退
    if os.path.exists(COOKIE_FILE):
        try:
            bak = COOKIE_FILE + ".bak"
            shutil.copy2(COOKIE_FILE, bak)
            os.chmod(bak, 0o600)
        except Exception:
            pass
    tmp = COOKIE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"cookies": cookies, "user_agent": ua}, f, ensure_ascii=False)
    os.chmod(tmp, 0o600)
    os.replace(tmp, COOKIE_FILE)
    print("已写入 scripts/cookies.json（权限 600）")


def verify():
    print("\n== 自动试跑验证 ==")
    rc = subprocess.run([sys.executable, CHECKIN]).returncode
    if rc == 0:
        print("验证通过：签到成功或今天已签到。接下来配一个定时任务即可每天自动领。")
    elif rc == 1:
        print("验证未通过（401）：UA 与抓 cookie 的浏览器不一致，或会话已失效。")
        print("建议：Chrome 重新登录 console 页面 → 重跑 python3 scripts/setup.py --from-chrome")
        print("      （macOS 会直接读日常 Chrome；别让 AI 去它自己的独立浏览器里抓）")
    else:
        print("验证未通过（exit {}）：看上面的报错。网络问题可稍后重试。".format(rc))
    return rc


def main():
    configure_console()
    ap = argparse.ArgumentParser(description="导入 Buddy加油站 浏览器登录态")
    ap.add_argument("--from-chrome", action="store_true",
                    help="macOS：从日常 Chrome 只读导入 cookie + UA（无需登录、无需复制）")
    ap.add_argument("--check", action="store_true",
                    help="只检查能否读到登录态，不写入 cookies.json、不试跑")
    ap.add_argument("--from-file", help="从 JSON 文件读取（给 AI / 高级用户）")
    ap.add_argument("--from-json", help="直接传 JSON 字符串")
    args = ap.parse_args()

    if args.from_chrome:
        try:
            cookies, ua = import_from_chrome()
        except RuntimeError as e:
            print("自动导入失败：{}".format(e))
            return 2
        if args.check:
            print("检查通过：读到了 3 项登录态，UA 大版本 {}。未写入任何文件。".format(
                ua.split("Chrome/")[-1].split(".")[0] if "Chrome/" in ua else "?"))
            return 0
    elif args.from_file:
        with open(args.from_file, "r", encoding="utf-8") as f:
            cookies, ua = parse_input(f.read())
    elif args.from_json:
        cookies, ua = parse_input(args.from_json)
    else:
        cookies, ua = interactive()

    if not ua:
        ua = guess_ua()
    if not ua:
        print("缺少 user_agent，无法继续。请重新运行并粘贴真实 UA。")
        return 2

    save(cookies, ua)
    return verify()


if __name__ == "__main__":
    sys.exit(main())
