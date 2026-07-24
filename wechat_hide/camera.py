from __future__ import annotations

import platform

import cv2


def open_camera(index: int = 0) -> cv2.VideoCapture:
    """Open webcam with the best backend for the current OS."""
    errors: list[str] = []
    backends: list[tuple[str, int | None]]
    if platform.system() == "Darwin":
        backends = [("AVFoundation", cv2.CAP_AVFOUNDATION), ("default", None)]
    else:
        backends = [("default", None)]

    for name, backend in backends:
        try:
            cap = cv2.VideoCapture(index) if backend is None else cv2.VideoCapture(index, backend)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{name}: {exc}")
            continue
        if cap.isOpened():
            # Lower capture resolution → less data to decode & detect
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_FPS, 30)
            try:
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            except Exception:
                pass
            ok, frame = cap.read()
            if ok and frame is not None and getattr(frame, "size", 0) > 0:
                return cap
            cap.release()
            errors.append(f"{name}: opened but read() failed (often camera permission denied)")
        else:
            errors.append(f"{name}: open failed")

    detail = "；".join(errors) if errors else "unknown"
    raise RuntimeError(
        f"无法打开摄像头 index={index}（{detail}）。\n"
        "macOS：系统设置 → 隐私与安全性 → 摄像头，勾选「终端」"
        "（若用 Cursor / iTerm 启动，则勾选对应应用），然后重新打开本程序。"
    )
