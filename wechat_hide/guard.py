from __future__ import annotations

import time
from enum import Enum

import cv2

from .camera import open_camera
from .config import Settings
from .face_engine import FaceEngine, FaceHit, draw_overlay
from .wechat_control import WeChatController, create_controller


class GuardState(str, Enum):
    UNLOCKED = "UNLOCKED"  # only owner
    LOCKED = "LOCKED"  # others / stranger / absent
    UNKNOWN = "UNKNOWN"


def decide(hits: list[FaceHit]) -> GuardState:
    """Policy: only owner alone → unlock; 2+ faces or stranger → lock; empty → unknown."""
    if not hits:
        return GuardState.UNKNOWN
    if len(hits) >= 2:
        return GuardState.LOCKED
    return GuardState.UNLOCKED if hits[0].is_owner else GuardState.LOCKED


def run_guard(settings: Settings) -> None:
    engine = FaceEngine(settings)
    if not engine.has_owner:
        raise RuntimeError("尚未录入本人人脸。请先运行: python -m wechat_hide enroll")

    controller: WeChatController = create_controller(settings.wechat_names)
    cap = open_camera(settings.camera_index)

    print("守护已启动（macOS）")
    print("  仅本人 → 微信可用")
    print("  其他人脸 / 陌生人 / 离开摄像头 → 隐藏微信")
    print("按 Q 退出。")
    if not controller.is_running():
        print("提示：当前未检测到微信进程，请先打开微信；启动后会自动生效。")

    pending: GuardState | None = None
    pending_count = 0
    applied = GuardState.UNKNOWN
    absent_since: float | None = None
    last_log = ""

    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                time.sleep(0.01)
                continue
            for _ in range(2):
                peeked, nxt = cap.read()
                if peeked and nxt is not None:
                    frame = nxt
                else:
                    break

            frame = cv2.flip(frame, 1)
            hits = engine.detect(frame)
            decision = decide(hits)

            now = time.time()
            absent_timeout = False
            if decision == GuardState.UNKNOWN:
                if absent_since is None:
                    absent_since = now
                elif now - absent_since >= settings.absent_lock_seconds:
                    decision = GuardState.LOCKED
                    absent_timeout = True
            else:
                absent_since = None

            if absent_timeout and applied != GuardState.LOCKED:
                try:
                    controller.lock()
                    applied = GuardState.LOCKED
                    pending = GuardState.LOCKED
                    pending_count = settings.debounce_frames
                    msg = "本人离开摄像头 → 已锁定微信"
                except RuntimeError as exc:
                    msg = f"微信控制失败: {exc}"
                if msg != last_log:
                    print(msg)
                    last_log = msg
            elif decision == pending:
                pending_count += 1
            else:
                pending = decision
                pending_count = 1

            if (
                not absent_timeout
                and pending in (GuardState.LOCKED, GuardState.UNLOCKED)
                and pending_count >= settings.debounce_frames
                and pending != applied
            ):
                try:
                    if pending == GuardState.LOCKED:
                        controller.lock()
                        applied = GuardState.LOCKED
                        msg = "检测到其他人脸 → 已锁定微信"
                    else:
                        controller.unlock()
                        applied = GuardState.UNLOCKED
                        msg = "仅检测到本人 → 已解锁微信"
                except RuntimeError as exc:
                    print(f"微信控制失败: {exc}")
                    msg = str(exc)
                if msg != last_log:
                    print(msg)
                    last_log = msg

            status = f"{applied.value} faces={len(hits)}"
            if settings.show_preview:
                preview = draw_overlay(frame, hits, status)
                cv2.imshow("WeChat Hide - Guard", preview)
                key = cv2.waitKey(max(1, settings.frame_interval_ms)) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
            else:
                time.sleep(settings.frame_interval_ms / 1000.0)
    finally:
        try:
            controller.unlock()
        except Exception:
            pass
        cap.release()
        cv2.destroyAllWindows()
        print("守护已停止，已尝试恢复微信可见。")
