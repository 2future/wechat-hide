from __future__ import annotations

import time

import cv2
import numpy as np

from .camera import open_camera
from .config import Settings
from .face_engine import FaceEngine, draw_overlay


def enroll_owner(settings: Settings, samples: int = 12) -> None:
    """Capture several face embeddings of the current user."""
    engine = FaceEngine(settings)
    cap = open_camera(settings.camera_index)

    embeddings: list[np.ndarray] = []
    last_capture = 0.0
    print("录入模式：请正对摄像头，保持光线充足。按 Q 可提前结束。")
    print(f"目标采集 {samples} 张有效人脸样本。")

    try:
        while len(embeddings) < samples:
            ok, frame = cap.read()
            if not ok:
                continue
            # Mirror preview feels natural on Mac laptop cameras
            frame = cv2.flip(frame, 1)
            hits = engine.detect(frame)
            status = f"ENROLL {len(embeddings)}/{samples}"
            preview = draw_overlay(frame, hits, status)

            now = time.time()
            if hits and (now - last_capture) >= 0.35:
                best = max(hits, key=lambda h: h.box[2] * h.box[3])
                embeddings.append(best.embedding.copy())
                last_capture = now
                print(f"  已采集 {len(embeddings)}/{samples}")

            if settings.show_preview:
                cv2.imshow("WeChat Hide - Enroll", preview)
                key = cv2.waitKey(1) & 0xFF
                if key in (ord("q"), ord("Q"), 27):
                    break
            else:
                time.sleep(settings.frame_interval_ms / 1000.0)
    finally:
        cap.release()
        cv2.destroyAllWindows()

    if len(embeddings) < 3:
        raise RuntimeError("有效样本不足（至少 3 张），请重试。")

    engine.save_owner(embeddings)
    print(f"录入完成，已保存 {len(embeddings)} 个特征向量到 data/owner.json")
