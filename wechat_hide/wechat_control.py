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


def _osascript(script: str, timeout: float = 2.0) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            ["osascript", "-e", script],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return False, "osascript timeout"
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
        self._name_checked_at = 0.0

    def _running_name(self, *, force: bool = False) -> Optional[str]:
        # Cache process name briefly — resolving via AppleScript is slow
        now = time.time()
        if (
            not force
            and self._active_name
            and (now - self._name_checked_at) < 5.0
        ):
            return self._active_name
        name = resolve_wechat_process_name(self.app_names)
        self._name_checked_at = now
        if name:
            self._active_name = name
        return name

    def is_running(self) -> bool:
        return self._running_name() is not None

    def lock(self) -> bool:
        name = self._running_name()
        if not name:
            name = self._running_name(force=True)
        if not name:
            return False

        # One AppleScript round-trip: hide + optional Finder activate
        script = f'''
        set didHide to false
        tell application "System Events"
          if exists process "{name}" then
            set frontApp to name of first application process whose frontmost is true
            set visible of process "{name}" to false
            set didHide to true
            if frontApp is "{name}" then
              tell application "Finder" to activate
            end if
          end if
        end tell
        return didHide
        '''
        ok, out = _osascript(script, timeout=1.5)
        if not ok or out.lower() in ("false", "0"):
            ok2, err2 = _osascript(
                f'tell application "System Events" to set visible of process "{name}" to false',
                timeout=1.0,
            )
            if not ok2:
                raise RuntimeError(
                    "无法锁定微信。请到「系统设置 → 隐私与安全性 → 辅助功能」"
                    f"允许当前终端/Python。详情: {err2}"
                )

        self._locked = True
        return True

    def unlock(self) -> bool:
        name = self._active_name or self._running_name(force=True)
        if not name:
            self._locked = False
            return False

        script = f'''
        tell application "System Events"
          if exists process "{name}" then
            set visible of process "{name}" to true
          end if
        end tell
        '''
        ok, err = _osascript(script, timeout=1.5)
        if not ok:
            raise RuntimeError(
                "无法恢复微信显示。"
                f"请检查辅助功能权限。详情: {err}"
            )

        self._locked = False
        return True


def demo_toggle(controller: WeChatController, seconds: float = 2.0) -> None:
    print("正在锁定微信 …")
    controller.lock()
    print("已锁定，等待恢复 …")
    time.sleep(seconds)
    print("正在解锁微信 …")
    controller.unlock()
    print("已解锁")
