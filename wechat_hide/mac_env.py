from __future__ import annotations

import platform
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path


WECHAT_BUNDLE_IDS = (
    "com.tencent.xinWeChat",  # 官方微信
    "com.tencent.WeChat",
)

WECHAT_APP_CANDIDATES = (
    Path("/Applications/WeChat.app"),
    Path.home() / "Applications/WeChat.app",
)


@dataclass
class MacEnvReport:
    is_macos: bool
    wechat_app_path: str | None
    wechat_process: str | None
    camera_hint: str
    accessibility_ok: bool | None
    notes: list[str]

    def print(self) -> None:
        print("=== macOS 环境检查 ===")
        print(f"系统: {'macOS' if self.is_macos else platform.system()}")
        print(f"微信 App: {self.wechat_app_path or '未找到 /Applications/WeChat.app'}")
        print(f"微信进程: {self.wechat_process or '未运行'}")
        print(f"摄像头: {self.camera_hint}")
        if self.accessibility_ok is True:
            print("辅助功能/自动化: 看起来可用")
        elif self.accessibility_ok is False:
            print("辅助功能/自动化: 可能未授权（锁定微信可能失败）")
        else:
            print("辅助功能/自动化: 无法判定")
        for note in self.notes:
            print(f"- {note}")


def find_wechat_app() -> Path | None:
    for path in WECHAT_APP_CANDIDATES:
        if path.exists():
            return path
    # Spotlight fallback
    if shutil.which("mdfind"):
        try:
            out = subprocess.check_output(
                ["mdfind", "kMDItemCFBundleIdentifier == 'com.tencent.xinWeChat'"],
                text=True,
                stderr=subprocess.DEVNULL,
            ).strip()
            if out:
                candidate = Path(out.splitlines()[0].strip())
                if candidate.exists():
                    return candidate
        except subprocess.CalledProcessError:
            pass
    return None


def list_process_names() -> list[str]:
    script = '''
    tell application "System Events"
      set procs to name of every process
    end tell
    return procs
    '''
    try:
        out = subprocess.check_output(
            ["osascript", "-e", script], text=True, stderr=subprocess.DEVNULL
        )
    except subprocess.CalledProcessError:
        return []
    return [n.strip() for n in out.split(",") if n.strip()]


def resolve_wechat_process_name(preferred: list[str] | None = None) -> str | None:
    names = list_process_names()
    if not names:
        return None
    preferred = preferred or ["WeChat", "微信", "Weixin"]
    lower_map = {n.lower(): n for n in names}
    for candidate in preferred:
        if candidate in names:
            return candidate
        if candidate.lower() in lower_map:
            return lower_map[candidate.lower()]
    # Bundle-id based match via process name containing WeChat
    for n in names:
        if "wechat" in n.lower() or n == "微信":
            return n
    return None


def probe_accessibility() -> bool | None:
    """Best-effort check: reading process list usually requires Accessibility on newer macOS."""
    script = 'tell application "System Events" to get name of first process'
    try:
        subprocess.check_output(["osascript", "-e", script], text=True, stderr=subprocess.PIPE)
        return True
    except subprocess.CalledProcessError:
        return False


def diagnose() -> MacEnvReport:
    notes: list[str] = []
    is_macos = platform.system() == "Darwin"
    if not is_macos:
        notes.append("当前不是 macOS，本版本仅支持 Mac。")
        return MacEnvReport(False, None, None, "N/A", None, notes)

    app = find_wechat_app()
    proc = resolve_wechat_process_name()
    access = probe_accessibility()
    if app is None:
        notes.append("请先安装微信到 /Applications/WeChat.app")
    if proc is None:
        notes.append("微信未运行时仍可录入人脸；锁定测试请先打开微信")
    notes.append("系统设置 → 隐私与安全性 → 摄像头：允许终端 / Python")
    notes.append("系统设置 → 隐私与安全性 → 辅助功能：允许终端 / Python（用于隐藏微信）")
    notes.append("若弹窗询问“控制微信/System Events”，请点允许")

    return MacEnvReport(
        is_macos=True,
        wechat_app_path=str(app) if app else None,
        wechat_process=proc,
        camera_hint="请在 enroll/run 时授权摄像头",
        accessibility_ok=access,
        notes=notes,
    )


def open_privacy_settings() -> None:
    """Open relevant macOS Settings panes (best effort)."""
    panes = [
        "x-apple.systempreferences:com.apple.preference.security?Privacy_Camera",
        "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility",
        "x-apple.systempreferences:com.apple.preference.security?Privacy_Automation",
    ]
    for url in panes:
        subprocess.run(["open", url], check=False, capture_output=True)
