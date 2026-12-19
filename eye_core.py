"""Frame-bound observations and temporary markers, independent of camera and UI."""

import base64
import math
import secrets
import time
from dataclasses import dataclass

import cv2
import numpy as np

KINDS = {"object": "认物", "suspect": "需复核", "closer": "请近看"}
HOLD = 12
SHARE = 600
FRESH = 30


def jpeg(frame):
    h, w = frame.shape[:2]
    ratio = min(1, 1280 / max(w, h))
    if ratio < 1:
        frame = cv2.resize(frame, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA)
    ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 88])
    if not ok:
        raise ValueError("未能编码画面。")
    return encoded.tobytes()


def small(frame):
    return cv2.cvtColor(cv2.resize(frame, (240, 160), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)


def coordinate(v):
    if type(v) not in (float, int) or not math.isfinite(v) or not 0 <= v <= 1000:
        raise ValueError("缺少有效位置，未标记。")
    return v / 1000


def changed(before, now, x, y):
    d = cv2.absdiff(before, now)
    u, v = round(x * 239), round(y * 159)
    area = d[max(v - 15, 0) : v + 16, max(u - 19, 0) : u + 20]
    return np.mean(d > 38) > 0.16 or np.mean(area > 38) > 0.19


def crop(frame, x, y):
    h, w = frame.shape[:2]
    half = max(1, min(w, h) // 6)
    u = max(0, min(round(x * w) - half, w - 2 * half))
    v = max(0, min(round(y * h) - half, h - 2 * half))
    return frame[v : v + 2 * half, u : u + 2 * half].copy()


@dataclass
class Frame:
    id: str
    sample: np.ndarray
    at: float
    epoch: int


@dataclass
class Marker:
    anchor: Frame
    x: float
    y: float
    kind: str
    label: str
    note: str
    source: str
    until: float


class Scene:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.epoch = 0
        self.reset()

    def reset(self):
        self.image = self.sample = None
        self.live = False
        self.shared_until = 0
        self.last = -1
        self.clear()

    def clear(self):
        self.epoch += 1
        self.marker = None
        self.token = None
        self.reason = ""

    def revoke(self):
        self.shared_until = 0
        self.clear()

    def put(self, image, live):
        if image is None or image.size == 0:
            return
        if self.image is not None and (self.image.shape != image.shape or live != self.live):
            self.reset()
        self.image = image
        self.sample = small(image)
        self.last = self.clock()
        self.live = live
        self.tick()

    def tick(self):
        now = self.clock()
        if self.shared_until and now >= self.shared_until:
            self.revoke()
            self.reason = "授权到期，已停止共享。"
        if self.live and now - self.last > 1.5:
            self.reset()
            self.reason = "摄像头画面中断，已撤回标记和共享。"
        m = self.marker
        if m and (now >= m.until or changed(m.anchor.sample, self.sample, m.x, m.y)):
            self.clear()
            self.reason = "标记已到期。" if now >= m.until else "画面有变化，已撤回标记，请重新观察。"

    def snap(self):
        self.tick()
        if self.image is None:
            raise ValueError("请先打开摄像头或导入照片。")
        return Frame(secrets.token_hex(12), self.sample.copy(), self.clock(), self.epoch)

    def mark(self, anchor, x, y, kind, label, note, source):
        self.tick()
        if (
            not anchor
            or self.image is None
            or anchor.epoch != self.epoch
            or self.clock() - anchor.at > (120 if source == "本机估计" else FRESH)
        ):
            raise ValueError("这帧已经失效，请重新观察。")
        x, y = coordinate(x), coordinate(y)
        if kind not in KINDS:
            raise ValueError("未知标记类型。")
        if changed(anchor.sample, self.sample, x, y):
            raise ValueError("画面变了，请重新观察。")
        self.clear()
        self.marker = Marker(
            anchor, x, y, kind, str(label)[:45], str(note)[:220], source, self.clock() + HOLD
        )
        return self.marker

    def remote(self, request):
        self.tick()
        op = request.get("op")
        if not self.shared_until or self.image is None:
            raise ValueError("请在现场助手中打开画面并授权共享。")
        if op == "clear":
            self.clear()
            return {"status": "已撤回标记"}
        if op == "look":
            self.token = self.snap()
            return dict(
                frame_id=self.token.id,
                kind="camera" if self.live else "still",
                expires_seconds=FRESH,
                jpeg=base64.b64encode(jpeg(self.image)).decode(),
            )
        if op not in ("point", "closer"):
            raise ValueError("不支持该操作。")
        if self.token is None or self.token.id != request.get("frame_id"):
            raise ValueError("请先读取最新画面。")
        m = self.mark(
            self.token,
            request["x"],
            request["y"],
            "closer" if op == "closer" else request["kind"],
            request["label"],
            request.get("note", ""),
            "助手提示",
        )
        result = dict(status="画面已标记", seconds=HOLD, kind=m.kind)
        if op == "closer":
            result["jpeg"] = base64.b64encode(jpeg(crop(self.image, m.x, m.y))).decode()
            result["status"] = "原帧局部裁切，若需更多细节请用户移近后重新观察"
        return result
