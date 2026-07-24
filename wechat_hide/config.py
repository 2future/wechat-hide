from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
MODELS_DIR = ROOT / "models"
OWNER_PROFILE = DATA_DIR / "owner.json"
CONFIG_PATH = DATA_DIR / "config.json"

# OpenCV zoo models
DETECT_MODEL = MODELS_DIR / "face_detection_yunet_2023mar.onnx"

# Primary + mirrors (GitHub raw can be flaky in some networks)
DETECT_URLS = [
    "https://cdn.jsdelivr.net/gh/opencv/opencv_zoo@main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "https://ghfast.top/https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx",
]


@dataclass
class Settings:
    """Runtime settings for the face guard."""

    camera_index: int = 0
    # Cosine similarity threshold for owner matching (0~1, higher = stricter)
    match_threshold: float = 0.78
    # Require this many consecutive frames before changing lock state
    debounce_frames: int = 2
    # Poll interval in milliseconds between processed frames
    frame_interval_ms: int = 30
    # Max width for face detection (downscale camera frame first — big speed win)
    detect_width: int = 320
    # Preview / stream max width
    preview_width: int = 640
    # Lock WeChat when no face is visible for this many seconds
    absent_lock_seconds: float = 0.2
    # Show local camera preview window
    show_preview: bool = True
    # macOS process names (official app is usually "WeChat")
    wechat_names: list[str] = field(
        default_factory=lambda: ["WeChat", "微信", "Weixin"]
    )

    def save(self, path: Path = CONFIG_PATH) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path = CONFIG_PATH) -> "Settings":
        if not path.exists():
            settings = cls()
            settings.save(path)
            return settings
        data = json.loads(path.read_text(encoding="utf-8"))
        known = {f.name for f in cls.__dataclass_fields__.values()}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in known})
