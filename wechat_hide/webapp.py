from __future__ import annotations

import json
import threading
import time
import webbrowser
from dataclasses import dataclass, field
from enum import Enum, auto
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional
from urllib.parse import urlparse

import cv2
import numpy as np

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


HTML_PAGE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>WeChat Hide</title>
<style>
  :root {
    --bg: #f5f5f7;
    --card: #ffffff;
    --text: #1d1d1f;
    --muted: #6e6e73;
    --line: #d2d2d7;
    --accent: #0071e3;
    --ok: #1a7f37;
    --bad: #d1242f;
    --warn: #b54708;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    font-family: -apple-system, BlinkMacSystemFont, "SF Pro Text", "PingFang SC", sans-serif;
    background: var(--bg);
    color: var(--text);
  }
  .wrap {
    max-width: 1100px;
    margin: 0 auto;
    padding: 24px 20px 40px;
  }
  h1 { font-size: 28px; margin: 0 0 6px; letter-spacing: -0.02em; }
  .sub { color: var(--muted); margin-bottom: 16px; }
  .banner {
    display: none;
    margin: 0 0 16px;
    padding: 14px 16px;
    border-radius: 14px;
    border: 1px solid transparent;
    font-size: 16px;
    font-weight: 650;
    line-height: 1.45;
  }
  .banner.show { display: block; }
  .banner.info {
    background: #e8f2ff;
    border-color: #b3d4ff;
    color: #0b4ea2;
  }
  .banner.success {
    background: #eaf8ee;
    border-color: #9ad7ad;
    color: var(--ok);
  }
  .banner.warn {
    background: #fff6e8;
    border-color: #f0c48a;
    color: var(--warn);
  }
  .banner .subline {
    display: block;
    margin-top: 4px;
    font-size: 14px;
    font-weight: 500;
    opacity: 0.9;
  }
  .grid {
    display: grid;
    grid-template-columns: 1.6fr 0.9fr;
    gap: 16px;
  }
  @media (max-width: 900px) {
    .grid { grid-template-columns: 1fr; }
  }
  .card {
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: 16px;
    padding: 16px;
  }
  .preview {
    width: 100%;
    min-height: 420px;
    background: #111;
    border-radius: 12px;
    object-fit: contain;
    display: block;
  }
  .badge {
    display: inline-block;
    padding: 4px 10px;
    border-radius: 999px;
    background: #eee;
    color: var(--muted);
    font-size: 13px;
    font-weight: 600;
  }
  .badge.on { background: #e8f8ee; color: var(--ok); }
  .badge.lock { background: #fdecec; color: var(--bad); }
  .status-row { margin: 8px 0; font-size: 15px; }
  .status-row b { font-weight: 600; }
  button {
    width: 100%;
    margin: 6px 0;
    border: 1px solid var(--line);
    background: #fbfbfd;
    color: var(--text);
    border-radius: 12px;
    padding: 12px 14px;
    font-size: 15px;
    cursor: pointer;
  }
  button.primary {
    background: var(--accent);
    border-color: var(--accent);
    color: #fff;
    font-weight: 600;
  }
  button.guard-cta {
    background: var(--ok);
    border-color: var(--ok);
    color: #fff;
    font-weight: 700;
    font-size: 16px;
    padding: 14px 14px;
    animation: pulse 1.4s ease-in-out infinite;
  }
  @keyframes pulse {
    0%, 100% { transform: scale(1); box-shadow: 0 0 0 0 rgba(26,127,55,0.35); }
    50% { transform: scale(1.02); box-shadow: 0 0 0 8px rgba(26,127,55,0); }
  }
  button:disabled { opacity: 0.5; cursor: not-allowed; animation: none; }
  .divider { height: 1px; background: var(--line); margin: 14px 0; }
  #log {
    height: 220px;
    overflow: auto;
    background: #fafafa;
    border: 1px solid var(--line);
    border-radius: 12px;
    padding: 10px 12px;
    font: 12px/1.45 ui-monospace, Menlo, monospace;
    white-space: pre-wrap;
  }
  .tip { margin-top: 14px; color: var(--muted); font-size: 13px; }
</style>
</head>
<body>
  <div class="wrap">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;">
      <div>
        <h1>WeChat Hide</h1>
        <div class="sub">仅本人时可用微信 · 检测到其他人脸时自动隐藏</div>
      </div>
      <span id="badge" class="badge">待命</span>
    </div>

    <div id="banner" class="banner"></div>

    <div class="grid">
      <div class="card">
        <img id="preview" class="preview" src="/video" alt="camera preview" />
      </div>
      <div class="card">
        <div class="status-row"><b>本人：</b><span id="owner">—</span></div>
        <div class="status-row"><b>微信：</b><span id="wechat">—</span></div>
        <div class="status-row"><b>人脸：</b><span id="faces">—</span></div>
        <div class="status-row"><b>锁定：</b><span id="lock">—</span></div>
        <div class="status-row"><b>摄像头：</b><span id="camera">—</span></div>

        <button class="primary" id="btn-enroll" onclick="api('enroll')">录入本人人脸</button>
        <button id="btn-guard" onclick="api('guard')">开始守护</button>
        <button onclick="api('test_lock')">测试锁定微信</button>
        <div class="divider"></div>
        <button onclick="api('doctor')">环境检查</button>
        <button onclick="api('open_settings')">打开系统权限设置</button>

        <div style="margin-top:14px;color:var(--muted);font-size:13px;">日志</div>
        <div id="log"></div>
      </div>
    </div>
    <div class="tip">若黑屏：系统设置 → 隐私与安全性 → 摄像头 → 勾选「终端」，然后刷新本页。</div>
  </div>
<script>
let lastFlash = '';
function showBanner(text, type, subline) {
  const el = document.getElementById('banner');
  if (!text) {
    el.className = 'banner';
    el.innerHTML = '';
    return;
  }
  el.className = 'banner show ' + (type || 'info');
  el.innerHTML = text + (subline ? ('<span class="subline">' + subline + '</span>') : '');
}
async function api(action) {
  const res = await fetch('/api/' + action, { method: 'POST' });
  const data = await res.json();
  if (data.message) alert(data.message);
  refresh();
}
function setBadge(text, cls) {
  const el = document.getElementById('badge');
  el.textContent = text;
  el.className = 'badge' + (cls ? (' ' + cls) : '');
}
async function refresh() {
  const res = await fetch('/api/status');
  const s = await res.json();
  document.getElementById('owner').textContent = s.owner;
  document.getElementById('wechat').textContent = s.wechat;
  document.getElementById('faces').textContent = s.faces;
  document.getElementById('lock').textContent = s.lock;
  document.getElementById('camera').textContent = s.camera;
  document.getElementById('log').textContent = (s.logs || []).join('\\n');
  document.getElementById('btn-enroll').disabled = s.mode === 'ENROLL' || s.mode === 'GUARD';

  const guardBtn = document.getElementById('btn-guard');
  const guarding = s.mode === 'GUARD';
  const enrolled = s.owner === '已录入';
  guardBtn.textContent = guarding ? '停止守护' : '开始守护';
  guardBtn.className = (!guarding && enrolled) ? 'guard-cta' : (guarding ? '' : '');

  if (s.mode === 'GUARD') setBadge(s.lock === 'LOCKED' ? '已锁定' : '守护中', s.lock === 'LOCKED' ? 'lock' : 'on');
  else if (s.mode === 'ENROLL') setBadge('录入中', '');
  else setBadge('待命', '');

  // One-shot flash (e.g. enroll success)
  if (s.flash && s.flash !== lastFlash) {
    lastFlash = s.flash;
    showBanner(s.flash, 'success', '请点击下方绿色按钮「开始守护」');
  } else if (guarding) {
    showBanner('守护运行中', 'success', '检测到其他人脸或离开摄像头时，将自动隐藏微信');
  } else if (s.mode === 'ENROLL') {
    showBanner('正在录入人脸…', 'info', '请正对摄像头，保持光线充足');
  } else if (!enrolled) {
    showBanner('欢迎使用 WeChat Hide', 'warn', '请先点击「录入本人人脸」，完成后点击「开始守护」');
  } else {
    showBanner('人脸已就绪，请开始守护', 'info', '点击下方绿色按钮「开始守护」后才会自动隐藏微信');
  }
}
setInterval(refresh, 800);
refresh();
</script>
</body>
</html>
"""


@dataclass
class AppState:
    settings: Settings
    mode: AppMode = AppMode.IDLE
    engine: Optional[FaceEngine] = None
    controller: Optional[WeChatController] = None
    cap: Optional[cv2.VideoCapture] = None
    camera_ok: bool = False
    camera_error: str = ""
    faces: int = 0
    enroll_embeddings: list = field(default_factory=list)
    enroll_target: int = 12
    last_enroll_ts: float = 0.0
    pending: Optional[GuardState] = None
    pending_count: int = 0
    applied: GuardState = GuardState.UNKNOWN
    absent_since: Optional[float] = None
    frame_jpeg: bytes = b""
    frame_lock: threading.Lock = field(default_factory=threading.Lock)
    logs: list[str] = field(default_factory=list)
    stop: threading.Event = field(default_factory=threading.Event)
    alert: str = ""
    flash: str = ""  # one-shot prominent banner text for UI

    def log(self, msg: str) -> None:
        stamp = time.strftime("%H:%M:%S")
        self.logs.append(f"[{stamp}] {msg}")
        self.logs = self.logs[-200:]


STATE: Optional[AppState] = None


def _placeholder_jpeg(text: str) -> bytes:
    img = np.full((480, 640, 3), 30, dtype=np.uint8)
    y0 = 180
    for i, line in enumerate(text.split("\n")):
        cv2.putText(img, line, (40, y0 + i * 36), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (240, 240, 240), 2)
    ok, buf = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 80])
    return buf.tobytes() if ok else b""


def _set_frame(state: AppState, bgr) -> None:
    # Downscale preview before JPEG — big win for MJPEG streaming
    h, w = bgr.shape[:2]
    max_w = max(320, int(state.settings.preview_width))
    if w > max_w:
        scale = max_w / float(w)
        bgr = cv2.resize(bgr, (max_w, max(1, int(h * scale))), interpolation=cv2.INTER_AREA)
    ok, buf = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 55])
    if not ok:
        return
    with state.frame_lock:
        state.frame_jpeg = buf.tobytes()


def _bootstrap(state: AppState) -> None:
    try:
        ensure_models()
        state.engine = FaceEngine(state.settings)
        state.controller = create_controller(state.settings.wechat_names)
        try:
            state.cap = open_camera(state.settings.camera_index)
            state.camera_ok = True
            state.log("摄像头已打开")
            _set_frame(state, np.full((480, 640, 3), 40, np.uint8))
        except Exception as exc:
            state.camera_ok = False
            state.camera_error = str(exc)
            state.log(f"摄像头失败: {exc}")
            with state.frame_lock:
                state.frame_jpeg = _placeholder_jpeg(
                    "Camera permission needed\nSystem Settings > Privacy > Camera\nEnable Terminal, then refresh"
                )
    except Exception as exc:
        state.log(f"启动失败: {exc}")
        with state.frame_lock:
            state.frame_jpeg = _placeholder_jpeg(f"Boot failed\n{exc}")


def _loop(state: AppState) -> None:
    while not state.stop.is_set():
        try:
            if state.cap is None or state.engine is None:
                time.sleep(0.2)
                continue
            ok, frame = state.cap.read()
            if not ok or frame is None:
                time.sleep(0.01)
                continue
            # Drop buffered stale frames so absence is detected sooner
            for _ in range(2):
                peeked, nxt = state.cap.read()
                if peeked and nxt is not None:
                    frame = nxt
                else:
                    break
            frame = cv2.flip(frame, 1)
            hits = state.engine.detect(frame)
            state.faces = len(hits)

            status = "IDLE"
            if state.mode == AppMode.ENROLL:
                status = f"ENROLL {len(state.enroll_embeddings)}/{state.enroll_target}"
                _handle_enroll(state, hits)
            elif state.mode == AppMode.GUARD:
                status = f"GUARD {state.applied.value}"
                _handle_guard(state, hits)

            _set_frame(state, draw_overlay(frame, hits, status))
        except Exception as exc:
            state.log(f"画面错误: {exc}")
            time.sleep(0.05)
            continue
        # Pace loop; detection already downscaled so keep interval small
        time.sleep(max(0.01, state.settings.frame_interval_ms / 1000.0))


def _handle_enroll(state: AppState, hits) -> None:
    if len(state.enroll_embeddings) >= state.enroll_target:
        return
    now = time.time()
    if not hits or (now - state.last_enroll_ts) < 0.35:
        return
    best = max(hits, key=lambda h: h.box[2] * h.box[3])
    state.enroll_embeddings.append(best.embedding.copy())
    state.last_enroll_ts = now
    n = len(state.enroll_embeddings)
    state.log(f"已采集样本 {n}/{state.enroll_target}")
    if n >= state.enroll_target and state.engine is not None:
        state.engine.save_owner(state.enroll_embeddings)
        state.mode = AppMode.IDLE
        state.enroll_embeddings = []
        state.flash = "人脸录入成功！"
        state.alert = "人脸录入成功！请点击「开始守护」。"
        state.log("录入完成，请点击开始守护")


def _handle_guard(state: AppState, hits) -> None:
    if state.controller is None:
        return
    decision = decide(hits)
    now = time.time()
    absent_timeout = False
    if decision == GuardState.UNKNOWN:
        if state.absent_since is None:
            state.absent_since = now
        elif now - state.absent_since >= state.settings.absent_lock_seconds:
            decision = GuardState.LOCKED
            absent_timeout = True
    else:
        state.absent_since = None

    # Leaving the camera: lock as soon as absence timeout hits (don't wait debounce)
    if absent_timeout and state.applied != GuardState.LOCKED:
        try:
            state.controller.lock()
            state.applied = GuardState.LOCKED
            state.pending = GuardState.LOCKED
            state.pending_count = state.settings.debounce_frames
            state.log("本人离开摄像头 → 已锁定微信")
        except RuntimeError as exc:
            state.log(f"微信控制失败: {exc}")
        return

    if decision == state.pending:
        state.pending_count += 1
    else:
        state.pending = decision
        state.pending_count = 1

    if (
        state.pending in (GuardState.LOCKED, GuardState.UNLOCKED)
        and state.pending_count >= state.settings.debounce_frames
        and state.pending != state.applied
    ):
        try:
            if state.pending == GuardState.LOCKED:
                state.controller.lock()
                state.applied = GuardState.LOCKED
                state.log("检测到其他人脸 → 已锁定微信")
            else:
                state.controller.unlock()
                state.applied = GuardState.UNLOCKED
                state.log("仅检测到本人 → 已解锁微信")
        except RuntimeError as exc:
            state.log(f"微信控制失败: {exc}")


def _status(state: AppState) -> dict:
    owner = "已录入" if state.engine and state.engine.has_owner else "未录入"
    if state.controller and state.controller.is_running():
        wechat = "已锁定" if state.controller.locked else "运行中"
    else:
        wechat = "未运行"
    camera = "正常" if state.camera_ok else f"不可用（{state.camera_error[:80]}）"
    alert = state.alert
    state.alert = ""
    flash = state.flash
    state.flash = ""
    return {
        "mode": state.mode.name,
        "owner": owner,
        "wechat": wechat,
        "faces": str(state.faces),
        "lock": state.applied.value if state.mode == AppMode.GUARD else ("LOCKED" if state.controller and state.controller.locked else "—"),
        "camera": camera,
        "logs": state.logs[-40:],
        "message": alert,
        "flash": flash,
    }


def _handle_action(state: AppState, action: str) -> dict:
    if action == "enroll":
        if state.mode == AppMode.GUARD:
            return {"ok": False, "message": "请先停止守护再录入"}
        if not state.camera_ok:
            return {"ok": False, "message": "摄像头不可用，请先给终端授权摄像头"}
        if state.engine is None:
            return {"ok": False, "message": "引擎未就绪"}
        state.enroll_embeddings = []
        state.last_enroll_ts = 0.0
        state.mode = AppMode.ENROLL
        state.log("录入开始：请正对摄像头")
        return {"ok": True, "message": "开始录入，请正对摄像头"}

    if action == "guard":
        if state.mode == AppMode.GUARD:
            state.mode = AppMode.IDLE
            if state.controller:
                try:
                    state.controller.unlock()
                except Exception:
                    pass
            state.applied = GuardState.UNKNOWN
            state.log("守护已停止")
            return {"ok": True, "message": "已停止守护"}
        if state.mode == AppMode.ENROLL:
            return {"ok": False, "message": "录入进行中"}
        if not state.engine or not state.engine.has_owner:
            return {"ok": False, "message": "请先录入本人人脸"}
        if not state.camera_ok:
            return {"ok": False, "message": "摄像头不可用"}
        state.mode = AppMode.GUARD
        state.pending = None
        state.pending_count = 0
        state.applied = GuardState.UNKNOWN
        state.absent_since = None
        state.log("守护已启动")
        return {"ok": True, "message": "守护已启动"}

    if action == "test_lock":
        if not state.controller:
            return {"ok": False, "message": "控制器未就绪"}
        if state.mode != AppMode.IDLE:
            return {"ok": False, "message": "请先停止当前操作"}
        if not state.controller.is_running():
            return {"ok": False, "message": "请先打开微信"}

        def worker() -> None:
            try:
                state.log("测试：锁定微信…")
                state.controller.lock()
                time.sleep(2.5)
                state.log("测试：恢复微信…")
                state.controller.unlock()
                state.log("测试完成")
            except Exception as exc:
                state.log(f"测试失败: {exc}")

        threading.Thread(target=worker, daemon=True).start()
        return {"ok": True, "message": "已开始测试锁定（约 2.5 秒）"}

    if action == "doctor":
        report = diagnose()
        access = {True: "可用", False: "可能未授权", None: "未知"}[report.accessibility_ok]
        msg = (
            f"微信 App: {report.wechat_app_path or '未找到'}\n"
            f"微信进程: {report.wechat_process or '未运行'}\n"
            f"辅助功能: {access}\n"
            f"摄像头: {'正常' if state.camera_ok else '不可用'}"
        )
        state.log("环境检查完成")
        return {"ok": True, "message": msg}

    if action == "open_settings":
        open_privacy_settings()
        state.log("已打开系统隐私设置")
        return {"ok": True, "message": "已打开系统设置，请勾选摄像头权限后刷新页面"}

    return {"ok": False, "message": f"未知操作: {action}"}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt: str, *args) -> None:  # quieter
        return

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        assert STATE is not None
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._send(200, HTML_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        if path == "/api/status":
            payload = json.dumps(_status(STATE), ensure_ascii=False).encode("utf-8")
            self._send(200, payload, "application/json; charset=utf-8")
            return
        if path == "/video":
            self.send_response(200)
            self.send_header("Age", "0")
            self.send_header("Cache-Control", "no-cache, private")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=frame")
            self.end_headers()
            try:
                while not STATE.stop.is_set():
                    with STATE.frame_lock:
                        jpg = STATE.frame_jpeg
                    if not jpg:
                        time.sleep(0.05)
                        continue
                    self.wfile.write(b"--frame\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                    self.wfile.flush()
                    time.sleep(0.04)
            except (BrokenPipeError, ConnectionResetError):
                return
            return
        self._send(404, b"not found", "text/plain")

    def do_POST(self) -> None:  # noqa: N802
        assert STATE is not None
        path = urlparse(self.path).path
        if path.startswith("/api/"):
            action = path[len("/api/") :]
            result = _handle_action(STATE, action)
            body = json.dumps(result, ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        self._send(404, b"not found", "text/plain")


def _shutdown(state: AppState, server: ThreadingHTTPServer | None = None) -> None:
    state.stop.set()
    if state.mode == AppMode.GUARD and state.controller:
        try:
            state.controller.unlock()
        except Exception:
            pass
    if state.cap is not None:
        try:
            state.cap.release()
        except Exception:
            pass
        state.cap = None
    if server is not None:
        try:
            server.shutdown()
        except Exception:
            pass


def _pick_port(host: str, preferred: int) -> int:
    import socket

    for port in range(preferred, preferred + 30):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                sock.bind((host, port))
                return port
            except OSError:
                continue
    raise RuntimeError(f"找不到可用端口（从 {preferred} 起）")


def _start_backend(host: str, port: int) -> tuple[AppState, ThreadingHTTPServer, str]:
    global STATE
    settings = Settings.load()
    state = AppState(settings=settings)
    with state.frame_lock:
        state.frame_jpeg = _placeholder_jpeg("Starting...")
    STATE = state

    _bootstrap(state)
    threading.Thread(target=_loop, args=(state,), daemon=True).start()

    port = _pick_port(host, port)
    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://{host}:{port}/"
    return state, server, url


def run_gui(host: str = "127.0.0.1", port: int = 8765, *, desktop: bool = True) -> int:
    """Launch UI. desktop=True opens a native window (closes app when window closes)."""
    state, server, url = _start_backend(host, port)
    print(f"WeChat Hide 已启动: {url}")

    if desktop:
        try:
            import webview
        except ImportError as exc:
            raise RuntimeError(
                "缺少 pywebview。请运行: pip install pywebview\n"
                f"或改用浏览器模式: python -m wechat_hide gui --browser\n原始错误: {exc}"
            ) from exc

        print("已打开独立窗口。关闭窗口即可退出程序。", flush=True)

        def on_closed() -> None:
            _shutdown(state, server)

        try:
            window = webview.create_window(
                "WeChat Hide",
                url,
                width=1120,
                height=760,
                min_size=(900, 600),
            )
            try:
                window.events.closed += on_closed
            except Exception:
                pass
            webview.start()
        except Exception as exc:
            print(f"独立窗口启动失败: {exc}", flush=True)
            print("回退到浏览器模式…", flush=True)
            try:
                webbrowser.open(url)
            except Exception:
                pass
            print(f"请在浏览器打开: {url}", flush=True)
            print("结束请按 Ctrl+C", flush=True)
            try:
                while not state.stop.is_set():
                    time.sleep(0.5)
            except KeyboardInterrupt:
                print("\n正在退出…", flush=True)
        finally:
            _shutdown(state, server)
        return 0

    # Browser fallback: keep process alive until Ctrl+C
    print("浏览器模式：关闭浏览器不会退出程序，请在终端按 Ctrl+C 结束。")
    try:
        webbrowser.open(url)
    except Exception:
        pass
    try:
        while not state.stop.is_set():
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\n正在退出…")
    finally:
        _shutdown(state, server)
    return 0
