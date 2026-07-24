from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from .config import DETECT_MODEL, OWNER_PROFILE, Settings
from .models import ensure_models

# Feature size: 64x64 grayscale + 10 normalized landmark coords
_PATCH = 64


@dataclass
class FaceHit:
    box: tuple[int, int, int, int]  # x, y, w, h
    score: float
    embedding: np.ndarray
    is_owner: bool
    similarity: float


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom < 1e-9:
        return 0.0
    return float(np.dot(a, b) / denom)


def _embedding_from_row(frame: np.ndarray, row: np.ndarray) -> tuple[tuple[int, int, int, int], np.ndarray]:
    """Build a lighting-robust embedding from YuNet box + 5 landmarks."""
    x, y, w, h = [int(v) for v in row[:4]]
    fh, fw = frame.shape[:2]
    x = max(0, x)
    y = max(0, y)
    w = max(1, min(w, fw - x))
    h = max(1, min(h, fh - y))

    # landmarks: right eye, left eye, nose, right mouth, left mouth
    lms = row[4:14].reshape(5, 2).astype(np.float32)
    # Normalize landmarks relative to face box
    norm = lms.copy()
    norm[:, 0] = (norm[:, 0] - x) / max(w, 1)
    norm[:, 1] = (norm[:, 1] - y) / max(h, 1)

    face = frame[y : y + h, x : x + w]
    if face.size == 0:
        gray = np.zeros((_PATCH, _PATCH), dtype=np.float32)
    else:
        gray = cv2.cvtColor(face, cv2.COLOR_BGR2GRAY)
        gray = cv2.resize(gray, (_PATCH, _PATCH), interpolation=cv2.INTER_AREA)
        gray = cv2.equalizeHist(gray).astype(np.float32) / 255.0

    # Multi-scale local energy to reduce exact-pixel sensitivity
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    feat = np.concatenate([gray.flatten(), blur.flatten() * 0.5, norm.flatten()])
    feat = feat.astype(np.float32)
    feat /= max(float(np.linalg.norm(feat)), 1e-9)
    return (x, y, w, h), feat


class FaceEngine:
    """YuNet detector + lightweight owner matching."""

    def __init__(self, settings: Settings):
        ensure_models()
        self.settings = settings
        self._owner_embeddings: list[np.ndarray] = []
        self._detector: Optional[cv2.FaceDetectorYN] = None
        self._input_size = (320, 320)
        self._load_owner()

    def _make_detector(self, width: int, height: int) -> cv2.FaceDetectorYN:
        return cv2.FaceDetectorYN.create(
            str(DETECT_MODEL),
            "",
            (width, height),
            score_threshold=0.7,
            nms_threshold=0.3,
            top_k=5000,
        )

    def _ensure_detector(self, frame: np.ndarray) -> cv2.FaceDetectorYN:
        h, w = frame.shape[:2]
        size = (w, h)
        if self._detector is None or self._input_size != size:
            self._input_size = size
            self._detector = self._make_detector(w, h)
        return self._detector

    def _load_owner(self) -> None:
        if not OWNER_PROFILE.exists():
            self._owner_embeddings = []
            return
        data = json.loads(OWNER_PROFILE.read_text(encoding="utf-8"))
        self._owner_embeddings = [np.asarray(v, dtype=np.float32) for v in data.get("embeddings", [])]

    @property
    def has_owner(self) -> bool:
        return len(self._owner_embeddings) > 0

    def save_owner(self, embeddings: list[np.ndarray], path: Path = OWNER_PROFILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "embeddings": [e.astype(float).tolist() for e in embeddings],
            "count": len(embeddings),
            "version": 2,
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        self._owner_embeddings = embeddings

    def detect(self, frame: np.ndarray) -> list[FaceHit]:
        detector = self._ensure_detector(frame)
        _, faces = detector.detect(frame)
        if faces is None:
            return []

        hits: list[FaceHit] = []
        for row in faces:
            box, embedding = _embedding_from_row(frame, row)
            score = float(row[-1])
            similarity, is_owner = self._match_owner(embedding)
            hits.append(
                FaceHit(
                    box=box,
                    score=score,
                    embedding=embedding,
                    is_owner=is_owner,
                    similarity=similarity,
                )
            )
        return hits

    def _match_owner(self, embedding: np.ndarray) -> tuple[float, bool]:
        if not self._owner_embeddings:
            return 0.0, False
        best = max(_cosine(embedding, owner) for owner in self._owner_embeddings)
        # Default threshold tuned for this embedding; config.match_threshold still applies
        return best, best >= self.settings.match_threshold


def draw_overlay(frame: np.ndarray, hits: list[FaceHit], status: str) -> np.ndarray:
    out = frame.copy()
    for hit in hits:
        x, y, w, h = hit.box
        color = (40, 180, 40) if hit.is_owner else (40, 40, 220)
        label = f"{'ME' if hit.is_owner else 'OTHER'} {hit.similarity:.2f}"
        cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
        cv2.putText(out, label, (x, max(20, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    # Dark status bar so text stays readable on light camera frames
    cv2.rectangle(out, (0, 0), (out.shape[1], 40), (20, 20, 20), -1)
    cv2.putText(out, status, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return out
