from __future__ import annotations

import platform
import subprocess
import time
from abc import ABC, abstractmethod
from typing import Optional

from .mac_env import resolve_wechat_process_name


class WeChatController(ABC):
    @abstractmethod
    def lock(self) -> bool:
        """Hide WeChat. Return True if an action was attempted."""

    @abstractmethod
    def unlock(self) -> bool:
        """Restore WeChat visibility."""

    @abstractmethod
    def is_running(self) -> bool:
        ...

    @property
    def locked(self) -> bool:
        return getattr(self, "_locked", False)


def create_controller(app_names: list[str]) -> WeChatController:
    system = platform.system()
    if system == "Darwin":
        return MacWeChatController(app_names)
    raise RuntimeError(
        f"当前版本仅支持 macOS（检测到 {system}）。Windows 版本尚未实现。"
    )


def _osascript(script: str) -> tuple[bool, str]:
    proc = subprocess.run(
        ["osascript", "-e", script],
        capture_output=True,
        text=True,
    )
    out = (proc.stdout or "").strip()
    err = (proc.stderr or "").strip()
    if proc.returncode != 0:
        return False, err or out or f"osascript exit {proc.returncode}"
    return True, out


class MacWeChatController(WeChatController):
    """Hide / show WeChat on macOS via System Events."""

    def __init__(self, app_names: list[str]):
        self.app_names = app_names
        self._locked = False
        self._active_name: Optional[str] = None
        self._was_frontmost = False

    def _running_name(self) -> Optional[str]:
        name = resolve_wechat_process_name(self.app_names)
        if name:
            self._active_name = name
        return name

    def is_running(self) -> bool:
        return self._running_name() is not None

    def _is_frontmost(self, name: str) -> bool:
        ok, out = _osascript(
            'tell application "System Events" to get name of first application process whose frontmost is true'
        )
        return ok and out.strip() == name

    def lock(self) -> bool:
        name = self._running_name()
        if not name:
            return False

        self._was_frontmost = self._is_frontmost(name)

        # 1) Hide from Dock / App Switcher clutter
        # 2) Minimize any visible windows (fallback if hide is blocked)
        # 3) If WeChat was frontmost, activate Finder so content is not left on screen
        script = f'''
        tell application "System Events"
          if exists process "{name}" then
            set visible of process "{name}" to false
          end if
        end tell
        try
          tell application "{name}"
            set miniaturized of every window to true
          end tell
        end try
        '''
        ok, err = _osascript(script)
        if not ok:
            # Retry with only System Events hide
            ok2, err2 = _osascript(
                f'tell application "System Events" to set visible of process "{name}" to false'
            )
            if not ok2:
                raise RuntimeError(
                    "无法锁定微信。请到「系统设置 → 隐私与安全性 → 辅助功能」"
                    f"允许当前终端/Python。详情: {err or err2}"
                )

        if self._was_frontmost:
            _osascript('tell application "Finder" to activate')

        self._locked = True
        return True

    def unlock(self) -> bool:
        name = self._active_name or self._running_name()
        if not name:
            # WeChat may have been quit while locked
            self._locked = False
            return False

        script = f'''
        tell application "System Events"
          if exists process "{name}" then
            set visible of process "{name}" to true
          end if
        end tell
        try
          tell application "{name}"
            set miniaturized of every window to false
          end tell
        end try
        '''
        ok, err = _osascript(script)
        if not ok:
            ok2, err2 = _osascript(
                f'tell application "System Events" to set visible of process "{name}" to true'
            )
            if not ok2:
                raise RuntimeError(
                    "无法恢复微信显示。"
                    f"请检查辅助功能权限。详情: {err or err2}"
                )

        # Do not force WeChat to front — only restore visibility
        self._locked = False
        self._was_frontmost = False
        return True


def demo_toggle(controller: WeChatController, seconds: float = 2.0) -> None:
    print("正在锁定微信 …")
    controller.lock()
    print("已锁定，等待恢复 …")
    time.sleep(seconds)
    print("正在解锁微信 …")
    controller.unlock()
    print("已解锁")
