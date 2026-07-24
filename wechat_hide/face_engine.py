from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from .config import DETECT_MODEL, OWNER_PROFILE, Settings
from .models import ensure_models

# Keep 32x32 — smaller & faster while staying compatible enough after re-enroll tip.
# Existing owner.json (v2, 64x64) is auto-detected; if dim mismatches, user re-enrolls.
_PATCH = 32


@dataclass
class FaceHit:
    box: tuple[int, int, int, int]  # x, y, w, h in original frame coords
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
    """Build embedding from YuNet box + 5 landmarks (on the frame passed in)."""
    x, y, w, h = [int(v) for v in row[:4]]
    fh, fw = frame.shape[:2]
    x = max(0, x)
    y = max(0, y)
    w = max(1, min(w, fw - x))
    h = max(1, min(h, fh - y))

    lms = row[4:14].reshape(5, 2).astype(np.float32)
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

    feat = np.concatenate([gray.flatten(), norm.flatten()])
    feat = feat.astype(np.float32)
    feat /= max(float(np.linalg.norm(feat)), 1e-9)
    return (x, y, w, h), feat


class FaceEngine:
    """YuNet detector + lightweight owner matching (speed-tuned)."""

    def __init__(self, settings: Settings):
        ensure_models()
        self.settings = settings
        self._owner_embeddings: list[np.ndarray] = []
        self._owner_proto: Optional[np.ndarray] = None
        self._detector: Optional[cv2.FaceDetectorYN] = None
        self._input_size = (0, 0)
        self._load_owner()

    def _make_detector(self, width: int, height: int) -> cv2.FaceDetectorYN:
        return cv2.FaceDetectorYN.create(
            str(DETECT_MODEL),
            "",
            (width, height),
            score_threshold=0.65,
            nms_threshold=0.3,
            top_k=20,  # faces we care about; 5000 was wasting time
        )

    def _ensure_detector(self, width: int, height: int) -> cv2.FaceDetectorYN:
        size = (width, height)
        if self._detector is None or self._input_size != size:
            self._input_size = size
            self._detector = self._make_detector(width, height)
        return self._detector

    def _rebuild_proto(self) -> None:
        if not self._owner_embeddings:
            self._owner_proto = None
            return
        # One averaged prototype → O(1) match instead of O(N samples)
        proto = np.mean(np.stack(self._owner_embeddings, axis=0), axis=0)
        proto = proto.astype(np.float32)
        proto /= max(float(np.linalg.norm(proto)), 1e-9)
        self._owner_proto = proto

    def _load_owner(self) -> None:
        if not OWNER_PROFILE.exists():
            self._owner_embeddings = []
            self._owner_proto = None
            return
        data = json.loads(OWNER_PROFILE.read_text(encoding="utf-8"))
        self._owner_embeddings = [np.asarray(v, dtype=np.float32) for v in data.get("embeddings", [])]
        self._rebuild_proto()

    @property
    def has_owner(self) -> bool:
        return self._owner_proto is not None

    def save_owner(self, embeddings: list[np.ndarray], path: Path = OWNER_PROFILE) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "embeddings": [e.astype(float).tolist() for e in embeddings],
            "count": len(embeddings),
            "version": 3,
        }
        path.write_text(json.dumps(payload), encoding="utf-8")
        self._owner_embeddings = embeddings
        self._rebuild_proto()

    def detect(self, frame: np.ndarray) -> list[FaceHit]:
        h, w = frame.shape[:2]
        target_w = max(160, int(self.settings.detect_width))
        if w > target_w:
            scale = target_w / float(w)
            small = cv2.resize(
                frame,
                (target_w, max(1, int(h * scale))),
                interpolation=cv2.INTER_AREA,
            )
        else:
            scale = 1.0
            small = frame

        sh, sw = small.shape[:2]
        detector = self._ensure_detector(sw, sh)
        _, faces = detector.detect(small)
        if faces is None or len(faces) == 0:
            return []

        inv = 1.0 / scale
        # Multi-face: skip expensive identity matching — always treat as "others present"
        need_match = len(faces) == 1 and self._owner_proto is not None

        hits: list[FaceHit] = []
        for row in faces:
            box_s, embedding = _embedding_from_row(small, row)
            sx, sy, sw_, sh_ = box_s
            box = (int(sx * inv), int(sy * inv), int(sw_ * inv), int(sh_ * inv))
            score = float(row[-1])

            if need_match:
                similarity, is_owner = self._match_owner(embedding)
            else:
                # 0 faces handled above; 2+ → not owner for policy (guard uses count)
                similarity, is_owner = 0.0, False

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
        if self._owner_proto is None:
            return 0.0, False
        # Dim mismatch (old 64x64 profile vs new 32x32) → force re-enroll
        if embedding.shape != self._owner_proto.shape:
            return 0.0, False
        sim = _cosine(embedding, self._owner_proto)
        return sim, sim >= self.settings.match_threshold


def draw_overlay(frame: np.ndarray, hits: list[FaceHit], status: str) -> np.ndarray:
    out = frame
    for hit in hits:
        x, y, w, h = hit.box
        color = (40, 180, 40) if hit.is_owner else (40, 40, 220)
        label = f"{'ME' if hit.is_owner else 'OTHER'} {hit.similarity:.2f}"
        cv2.rectangle(out, (x, y), (x + w, y + h), color, 2)
        cv2.putText(out, label, (x, max(20, y - 8)), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)
    cv2.rectangle(out, (0, 0), (out.shape[1], 40), (20, 20, 20), -1)
    cv2.putText(out, status, (12, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
    return out
