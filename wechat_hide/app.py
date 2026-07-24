from __future__ import annotations

import platform
import threading
import time
import tkinter as tk
from enum import Enum, auto
from tkinter import messagebox
from typing import Optional

import cv2
from PIL import Image, ImageTk

from .camera import open_camera
from .config import Settings
from .face_engine import FaceEngine, draw_overlay
from .guard import GuardState, decide
from .mac_env import diagnose, open_privacy_settings
from .models import ensure_models
from .wechat_control import WeChatController, create_controller


class AppMode(Enum):
    IDLE = auto()
    ENROLL = auto()
    GUARD = auto()


# Use dark text — macOS Tk often ignores custom bg and forces white/light chrome.
TEXT = "#111827"
MUTED = "#4b5563"
ACCENT = "#0071e3"
OK = "#1a7f37"
DANGER = "#d1242f"
LINE = "#d1d5db"


class WeChatHideApp:
    PREVIEW_W = 640
    PREVIEW_H = 480
    ENROLL_SAMPLES = 12

    def __init__(self, root: tk.Tk):
        if platform.system() != "Darwin":
            messagebox.showerror("不支持", "当前版本仅支持 macOS。")
            root.destroy()
            raise SystemExit(1)

        self.root = root
        self.root.title("WeChat Hide")
        self.root.minsize(980, 640)
        self.root.geometry("1100x700")

        self.settings = Settings.load()
        self.mode = AppMode.IDLE
        self.engine: Optional[FaceEngine] = None
        self.controller: Optional[WeChatController] = None
        self.cap = None
        self._photo = None
        self._running = True
        self._preview_item = None
        self._placeholder_items: list[int] = []

        self.enroll_embeddings: list = []
        self._last_enroll_ts = 0.0
        self._pending: Optional[GuardState] = None
        self._pending_count = 0
        self._applied = GuardState.UNKNOWN
        self._absent_since: Optional[float] = None

        self._build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self._show_placeholder("正在初始化…\n请稍候")
        self.root.after(120, self._bootstrap)

    def _font(self, size: int = 13, bold: bool = False):
        return ("Helvetica", size, "bold" if bold else "normal")

    def _btn(self, parent, text, command) -> tk.Button:
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=self._font(13),
            fg=TEXT,
            padx=10,
            pady=8,
        )

    def _build_ui(self) -> None:
        shell = tk.Frame(self.root)
        shell.pack(fill=tk.BOTH, expand=True, padx=16, pady=16)

        header = tk.Frame(shell)
        header.pack(fill=tk.X, pady=(0, 10))
        tk.Label(header, text="WeChat Hide", font=self._font(22, True), fg=TEXT).pack(side=tk.LEFT)
        self.mode_badge = tk.Label(header, text="待命", font=self._font(12, True), fg=MUTED)
        self.mode_badge.pack(side=tk.RIGHT)

        body = tk.Frame(shell)
        body.pack(fill=tk.BOTH, expand=True)

        # Left: Canvas preview (always visible, independent of Label bg quirks)
        left = tk.Frame(body)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 12))
        self.canvas = tk.Canvas(left, width=self.PREVIEW_W, height=self.PREVIEW_H, highlightthickness=1, highlightbackground=LINE, bg="white")
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind("<Configure>", self._on_canvas_resize)

        # Right panel
        side = tk.Frame(body, width=300)
        side.pack(side=tk.RIGHT, fill=tk.Y)
        side.pack_propagate(False)

        tk.Label(side, text="状态", font=self._font(12), fg=MUTED).pack(anchor="w")
        self.lbl_owner = tk.Label(side, text="本人：—", font=self._font(14, True), fg=TEXT)
        self.lbl_owner.pack(anchor="w", pady=(4, 2))
        self.lbl_wechat = tk.Label(side, text="微信：—", font=self._font(14, True), fg=TEXT)
        self.lbl_wechat.pack(anchor="w", pady=2)
        self.lbl_faces = tk.Label(side, text="人脸：—", font=self._font(14, True), fg=TEXT)
        self.lbl_faces.pack(anchor="w", pady=2)
        self.lbl_lock = tk.Label(side, text="锁定：—", font=self._font(14, True), fg=TEXT)
        self.lbl_lock.pack(anchor="w", pady=(2, 12))

        self.btn_enroll = self._btn(side, "录入本人人脸", self._start_enroll)
        self.btn_enroll.pack(fill=tk.X, pady=4)
        self.btn_guard = self._btn(side, "开始守护", self._toggle_guard)
        self.btn_guard.pack(fill=tk.X, pady=4)
        self.btn_test = self._btn(side, "测试锁定微信", self._test_lock)
        self.btn_test.pack(fill=tk.X, pady=4)

        tk.Frame(side, height=1, bg=LINE).pack(fill=tk.X, pady=12)

        self._btn(side, "环境检查", self._run_doctor).pack(fill=tk.X, pady=4)
        self._btn(side, "打开系统权限设置", self._open_settings).pack(fill=tk.X, pady=4)

        tk.Label(side, text="日志", font=self._font(12), fg=MUTED).pack(anchor="w", pady=(14, 4))
        self.log = tk.Text(side, height=12, font=("Menlo", 11), fg=TEXT, wrap=tk.WORD, relief=tk.SOLID, borderwidth=1)
        self.log.pack(fill=tk.BOTH, expand=True)
        self.log.configure(state=tk.DISABLED)

        tk.Label(
            shell,
            text="绿色框=本人 · 红色框=其他人 · 双击 .command 启动时请给「终端」打开摄像头权限",
            font=self._font(11),
            fg=MUTED,
            anchor="w",
            justify=tk.LEFT,
        ).pack(fill=tk.X, pady=(10, 0))

    def _on_canvas_resize(self, _event=None) -> None:
        # Keep placeholder centered when resized
        if self._photo is None and self._placeholder_items:
            self._show_placeholder(self._placeholder_text)

    def _show_placeholder(self, text: str) -> None:
        self._placeholder_text = text
        self.canvas.delete("all")
        self._preview_item = None
        self._photo = None
        w = max(self.canvas.winfo_width(), self.PREVIEW_W)
        h = max(self.canvas.winfo_height(), self.PREVIEW_H)
        self.canvas.create_rectangle(0, 0, w, h, fill="#f3f4f6", outline="")
        item = self.canvas.create_text(
            w // 2,
            h // 2,
            text=text,
            fill="#111827",
            font=self._font(16),
            justify=tk.CENTER,
            width=max(240, w - 80),
        )
        self._placeholder_items = [item]

    def _log(self, msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.log.configure(state=tk.NORMAL)
        self.log.insert(tk.END, f"[{stamp}] {msg}\n")
        self.log.see(tk.END)
        self.log.configure(state=tk.DISABLED)

    def _set_badge(self, text: str, color: str) -> None:
        self.mode_badge.configure(text=text, fg=color)

    def _bootstrap(self) -> None:
        try:
            ensure_models()
            self.engine = FaceEngine(self.settings)
            self.controller = create_controller(self.settings.wechat_names)
            self._refresh_static_status()
            try:
                self.cap = open_camera(self.settings.camera_index)
                self._log("摄像头已打开。")
                self._show_placeholder("摄像头已连接\n等待画面…")
            except Exception as cam_exc:
                self.cap = None
                tip = (
                    "摄像头未授权或无法打开\n\n"
                    "请打开：系统设置 → 隐私与安全性 → 摄像头\n"
                    "开启「终端」(或 iTerm / Cursor)\n"
                    "然后关闭本窗口重新打开\n\n"
                    f"详情：{cam_exc}"
                )
                self._show_placeholder(tip)
                self._log(f"摄像头失败: {cam_exc}")
                messagebox.showwarning(
                    "需要摄像头权限",
                    "双击启动时，权限归「终端」所有。\n"
                    "请到 系统设置 → 隐私与安全性 → 摄像头 里勾选「终端」，然后重新打开。",
                )
            self._set_badge("待命", MUTED)
            self._tick()
        except Exception as exc:
            self._log(f"启动失败: {exc}")
            self._show_placeholder(f"启动失败\n{exc}")
            messagebox.showerror("启动失败", str(exc))

    def _refresh_static_status(self) -> None:
        if self.engine and self.engine.has_owner:
            self.lbl_owner.configure(text="本人：已录入")
        else:
            self.lbl_owner.configure(text="本人：未录入")
        if self.controller and self.controller.is_running():
            locked = "已锁定" if self.controller.locked else "运行中"
            self.lbl_wechat.configure(text=f"微信：{locked}")
        else:
            self.lbl_wechat.configure(text="微信：未运行")

    def _tick(self) -> None:
        if not self._running:
            return
        try:
            self._process_frame()
        except Exception as exc:
            self._log(f"画面处理错误: {exc}")
        self.root.after(max(40, self.settings.frame_interval_ms), self._tick)

    def _process_frame(self) -> None:
        if self.cap is None or self.engine is None:
            return
        ok, frame = self.cap.read()
        if not ok or frame is None:
            return
        frame = cv2.flip(frame, 1)
        hits = self.engine.detect(frame)

        status = "IDLE"
        if self.mode == AppMode.ENROLL:
            status = f"ENROLL {len(self.enroll_embeddings)}/{self.ENROLL_SAMPLES}"
            self._handle_enroll(hits)
        elif self.mode == AppMode.GUARD:
            status = f"GUARD {self._applied.value}"
            self._handle_guard(hits)

        overlay = draw_overlay(frame, hits, status)
        self._show_frame(overlay)
        self.lbl_faces.configure(text=f"人脸：{len(hits)}")
        if self.mode == AppMode.GUARD:
            self.lbl_lock.configure(text=f"锁定：{self._applied.value}")
        elif self.controller and self.controller.locked:
            self.lbl_lock.configure(text="锁定：LOCKED")
        else:
            self.lbl_lock.configure(text="锁定：—")

    def _show_frame(self, frame) -> None:
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        cw = max(self.canvas.winfo_width(), 2)
        ch = max(self.canvas.winfo_height(), 2)
        h, w = rgb.shape[:2]
        scale = min(cw / w, ch / h)
        nw, nh = max(1, int(w * scale)), max(1, int(h * scale))
        rgb = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
        image = Image.fromarray(rgb)
        self._photo = ImageTk.PhotoImage(image=image)
        self.canvas.delete("all")
        self._preview_item = self.canvas.create_image(cw // 2, ch // 2, image=self._photo, anchor=tk.CENTER)
        self._placeholder_items = []

    def _handle_enroll(self, hits) -> None:
        if len(self.enroll_embeddings) >= self.ENROLL_SAMPLES:
            return
        now = time.time()
        if not hits or (now - self._last_enroll_ts) < 0.35:
            return
        best = max(hits, key=lambda h: h.box[2] * h.box[3])
        self.enroll_embeddings.append(best.embedding.copy())
        self._last_enroll_ts = now
        n = len(self.enroll_embeddings)
        self._log(f"已采集样本 {n}/{self.ENROLL_SAMPLES}")
        if n >= self.ENROLL_SAMPLES and self.engine is not None:
            self.engine.save_owner(self.enroll_embeddings)
            self.mode = AppMode.IDLE
            self.enroll_embeddings = []
            self._set_badge("待命", MUTED)
            self.btn_enroll.configure(state=tk.NORMAL)
            self.btn_guard.configure(state=tk.NORMAL)
            self._refresh_static_status()
            self._log("录入完成。")
            messagebox.showinfo("录入完成", "本人人脸已保存，可以开始守护。")

    def _handle_guard(self, hits) -> None:
        if self.controller is None:
            return
        decision = decide(hits)
        now = time.time()
        if decision == GuardState.UNKNOWN:
            if self._absent_since is None:
                self._absent_since = now
            elif now - self._absent_since >= self.settings.absent_lock_seconds:
                decision = GuardState.LOCKED
        else:
            self._absent_since = None

        if decision == self._pending:
            self._pending_count += 1
        else:
            self._pending = decision
            self._pending_count = 1

        if (
            self._pending in (GuardState.LOCKED, GuardState.UNLOCKED)
            and self._pending_count >= self.settings.debounce_frames
            and self._pending != self._applied
        ):
            try:
                if self._pending == GuardState.LOCKED:
                    self.controller.lock()
                    self._applied = GuardState.LOCKED
                    self._log("检测到其他人脸或本人离开 → 已锁定微信")
                    self._set_badge("已锁定", DANGER)
                else:
                    self.controller.unlock()
                    self._applied = GuardState.UNLOCKED
                    self._log("仅检测到本人 → 已解锁微信")
                    self._set_badge("守护中", OK)
            except RuntimeError as exc:
                self._log(f"微信控制失败: {exc}")

    def _start_enroll(self) -> None:
        if self.mode == AppMode.GUARD:
            messagebox.showwarning("提示", "请先停止守护再录入。")
            return
        if self.engine is None:
            messagebox.showwarning("未就绪", "引擎尚未初始化完成。")
            return
        if self.cap is None:
            messagebox.showwarning("无摄像头", "请先给「终端」授权摄像头后重新打开。")
            self._open_settings()
            return
        self.enroll_embeddings = []
        self._last_enroll_ts = 0.0
        self.mode = AppMode.ENROLL
        self._set_badge("录入中", ACCENT)
        self.btn_enroll.configure(state=tk.DISABLED)
        self.btn_guard.configure(state=tk.DISABLED)
        self._log("录入开始：请正对摄像头。")

    def _toggle_guard(self) -> None:
        if self.mode == AppMode.GUARD:
            self._stop_guard()
            return
        if self.mode == AppMode.ENROLL:
            messagebox.showwarning("提示", "录入进行中，请稍候。")
            return
        if not self.engine or not self.engine.has_owner:
            messagebox.showwarning("未录入", "请先录入本人人脸。")
            return
        if self.cap is None:
            messagebox.showwarning("无摄像头", "请先给「终端」授权摄像头后重新打开。")
            self._open_settings()
            return
        if self.controller and not self.controller.is_running():
            if not messagebox.askyesno("微信未运行", "未检测到微信进程，仍要开始守护吗？"):
                return
        self.mode = AppMode.GUARD
        self._pending = None
        self._pending_count = 0
        self._applied = GuardState.UNKNOWN
        self._absent_since = None
        self.btn_guard.configure(text="停止守护")
        self.btn_enroll.configure(state=tk.DISABLED)
        self._set_badge("守护中", OK)
        self._log("守护已启动。")

    def _stop_guard(self) -> None:
        self.mode = AppMode.IDLE
        self.btn_guard.configure(text="开始守护")
        self.btn_enroll.configure(state=tk.NORMAL)
        self._set_badge("待命", MUTED)
        if self.controller:
            try:
                self.controller.unlock()
            except Exception:
                pass
        self._applied = GuardState.UNKNOWN
        self._log("守护已停止，已尝试恢复微信。")
        self._refresh_static_status()

    def _test_lock(self) -> None:
        if not self.controller:
            return
        if self.mode != AppMode.IDLE:
            messagebox.showwarning("提示", "请先停止当前操作。")
            return
        if not self.controller.is_running():
            messagebox.showwarning("微信未运行", "请先打开微信再测试。")
            return

        def worker() -> None:
            try:
                self.root.after(0, lambda: self._log("测试：锁定微信…"))
                self.controller.lock()
                time.sleep(2.5)
                self.root.after(0, lambda: self._log("测试：恢复微信…"))
                self.controller.unlock()
                self.root.after(0, lambda: self._log("测试完成。"))
                self.root.after(0, self._refresh_static_status)
            except Exception as exc:
                err = str(exc)
                self.root.after(0, lambda: self._log(f"测试失败: {err}"))
                self.root.after(0, lambda: messagebox.showerror("测试失败", err))

        threading.Thread(target=worker, daemon=True).start()

    def _run_doctor(self) -> None:
        report = diagnose()
        access = {True: "可用", False: "可能未授权", None: "未知"}[report.accessibility_ok]
        lines = [
            f"微信 App: {report.wechat_app_path or '未找到'}",
            f"微信进程: {report.wechat_process or '未运行'}",
            f"辅助功能: {access}",
            f"摄像头: {'已打开' if self.cap is not None else '未打开（请授权终端）'}",
        ]
        lines.extend(report.notes)
        self._log("环境检查完成。")
        messagebox.showinfo("环境检查", "\n".join(f"• {x}" for x in lines))

    def _open_settings(self) -> None:
        open_privacy_settings()
        self._log("已打开系统隐私设置。")

    def _on_close(self) -> None:
        self._running = False
        if self.mode == AppMode.GUARD and self.controller:
            try:
                self.controller.unlock()
            except Exception:
                pass
        if self.cap is not None:
            self.cap.release()
            self.cap = None
        self.root.destroy()


def run_gui() -> int:
    root = tk.Tk()
    WeChatHideApp(root)
    root.lift()
    root.attributes("-topmost", True)
    root.after(500, lambda: root.attributes("-topmost", False))
    root.mainloop()
    return 0
