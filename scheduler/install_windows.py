#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Register the Buddy daily check-in as Windows Scheduled Tasks.

Usage (PowerShell or Command Prompt, no admin rights required):
    python scripts/install_windows.py           # register 09:00, 21:00 and logon tasks
    python scripts/install_windows.py --check   # inspect environment only, change nothing
    python scripts/install_windows.py --uninstall

Notes:
- Pure Python standard library; calls the built-in Windows schtasks.exe.
- Uses the current user's Python interpreter and the package's relative paths.
- Never reads or prints cookies.json contents or any credentials.
- Logs are written under %LOCALAPPDATA%\\BuddyCheckin\\.
- If the package path contains non-ASCII characters, Windows Python handles it
  through subprocess argument lists; no .bat/.ps1 files are generated.
"""

import argparse
import os
import platform
import subprocess
import sys

TASK_PREFIX = "BuddyCheckinDaily"
DAILY_HOURS = ("09:00", "21:00")
TASK_SUFFIXES = ("0900", "2100", "Logon")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHECKIN = os.path.join(ROOT, "scripts", "checkin.py")
COOKIE_FILE = os.path.join(ROOT, "scripts", "cookies.json")


def log(message):
    print(message, flush=True)


def schtasks_path():
    system_root = os.environ.get("SystemRoot", r"C:\Windows")
    return os.path.join(system_root, "System32", "schtasks.exe")


def log_dir():
    local = os.environ.get("LOCALAPPDATA", "")
    if not local:
        local = os.path.join(os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(local, "BuddyCheckin")


def task_name(suffix):
    return TASK_PREFIX + "-" + suffix


def log_path(suffix):
    return os.path.join(log_dir(), "checkin-" + suffix.lower() + ".log")


def build_arguments(suffix, python_exe):
    """Build the schtasks /TR command line (deterministic, easy to test)."""
    command = 'cmd.exe /d /c ""{}" "{}" >> "{}" 2>&1"'.format(
        python_exe, CHECKIN, log_path(suffix))
    if suffix == "Logon":
        return command, ["/SC", "ONLOGON", "/IT"]
    return command, ["/SC", "DAILY", "/ST", suffix[:2] + ":" + suffix[2:]]


def run_schtasks(args):
    exe = schtasks_path()
    if not os.path.exists(exe):
        raise RuntimeError("schtasks.exe not found: " + exe)
    proc = subprocess.run([exe] + args, capture_output=True, text=True, timeout=30)
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "unknown error").strip()
        raise RuntimeError("schtasks failed (exit {}): {}".format(proc.returncode, detail))
    return proc


def environment_report():
    """Return a list of (label, ok, detail). Never reads credential contents."""
    return [
        ("Operating system", platform.system() == "Windows", platform.system()),
        ("Python 3", sys.version_info >= (3, 0), sys.executable),
        ("Check-in script", os.path.isfile(CHECKIN), CHECKIN),
        ("cookies.json", os.path.isfile(COOKIE_FILE), COOKIE_FILE),
        ("schtasks.exe", os.path.isfile(schtasks_path()), schtasks_path()),
    ]


def register(python_exe):
    os.makedirs(log_dir(), exist_ok=True)
    for suffix in TASK_SUFFIXES:
        command, schedule = build_arguments(suffix, python_exe)
        args = ["/Create", "/TN", task_name(suffix), "/TR", command,
                "/RL", "LIMITED", "/F"] + schedule
        run_schtasks(args)
        log("Registered: {} ({})".format(task_name(suffix), " ".join(schedule)))


def task_exists(name):
    """Query by exit code only, so localized Windows error text does not matter."""
    exe = schtasks_path()
    if not os.path.exists(exe):
        raise RuntimeError("schtasks.exe not found: " + exe)
    proc = subprocess.run([exe, "/Query", "/TN", name],
                          capture_output=True, text=True, timeout=30)
    return proc.returncode == 0


def uninstall():
    for suffix in TASK_SUFFIXES:
        name = task_name(suffix)
        if not task_exists(name):
            log("Not registered: " + name)
            continue
        run_schtasks(["/Delete", "/TN", name, "/F"])
        log("Removed: " + name)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Register/unregister Windows scheduled tasks for Buddy daily check-in")
    parser.add_argument("--check", action="store_true",
                        help="inspect environment only; do not register anything")
    parser.add_argument("--uninstall", action="store_true",
                        help="remove the three scheduled tasks created by this script")
    args = parser.parse_args(argv)

    if platform.system() != "Windows":
        log("This installer only runs on Windows. On macOS use scheduler/install-launchd.sh; "
            "on Linux use scheduler/crontab.example.")
        return 2

    if args.uninstall:
        try:
            uninstall()
        except RuntimeError as exc:
            log("Uninstall failed: {}".format(exc))
            return 1
        log("Done. Logs are kept at: " + log_dir())
        return 0

    report = environment_report()
    for label, ok, detail in report:
        log("[{}] {}: {}".format("OK" if ok else "MISSING", label, detail))

    failed = [label for label, ok, _ in report if not ok]
    if failed:
        log("Cannot continue. Missing: " + ", ".join(failed))
        if "cookies.json" in failed:
            log("First run: python scripts/setup.py (paste your own cookie + UA).")
        return 2

    log("Plan: daily at 09:00 and 21:00, plus at user logon. Interface is idempotent.")
    log("Logs: " + log_dir())
    if args.check:
        log("Check only. No task was registered.")
        return 0

    try:
        register(sys.executable)
    except RuntimeError as exc:
        log("Registration failed: {}".format(exc))
        return 1

    log("Done. Open Task Scheduler and run 'BuddyCheckinDaily-0900' once to verify.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
