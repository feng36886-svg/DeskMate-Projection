"""Geometry in mm, relative to the top left of the outline. No inferred net connections."""

from __future__ import annotations

import math
import re
from collections import defaultdict
from dataclasses import dataclass, field


def rotate(x, y, angle):
    a = math.radians(angle)
    return x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a)


def rectangle(x, y, w, h, angle=0):
    return [
        (x + a, y + b)
        for a, b in (
            rotate(i * w / 2, j * h / 2, angle) for i, j in ((-1, -1), (1, -1), (1, 1), (-1, 1))
        )
    ]


def natural(s):
    return tuple((0, int(a)) if a.isdecimal() else (1, a.lower()) for a in re.split(r"(\d+)", s))


@dataclass
class Pad:
    number: str
    net: str
    center: tuple
    corners: list
    ref: str = ""
    side: str = "top"


@dataclass
class Part:
    ref: str
    value: str
    package: str
    code: str
    center: tuple
    angle: float
    side: str
    pads: list = field(default_factory=list)
    description: str = ""
    loaded: bool = True
    bin: str = ""
    mpn: str = ""

    @property
    def kind(self):
        return {
            "R": "电阻",
            "C": "电容",
            "L": "电感",
            "U": "集成电路",
            "D": "二极管",
            "Q": "晶体管",
            "SW": "开关",
            "Y": "晶振",
            "J": "连接器",
            "LED": "发光二极管",
            "F": "保险丝",
        }.get(re.sub(r"\d.*", "", self.ref).upper(), "器件")

    @property
    def key(self):
        # Unknown parts must not be grouped simply because their packages match.
        return (
            self.side,
            self.kind,
            self.code,
            self.mpn,
            self.value,
            self.package,
            self.ref if not (self.code or self.mpn or self.value) else "",
        )

    @property
    def box(self):
        pts = [
            rotate(x - self.center[0], y - self.center[1], -self.angle)
            for pad in self.pads
            for x, y in pad.corners
        ]
        if not pts:
            return []
        xx, yy = zip(*pts)
        return [
            (self.center[0] + a, self.center[1] + b)
            for a, b in (
                rotate(x, y, self.angle)
                for x, y in (
                    (min(xx), min(yy)),
                    (max(xx), min(yy)),
                    (max(xx), max(yy)),
                    (min(xx), max(yy)),
                )
            )
        ]


@dataclass
class Net:
    lines: list = field(default_factory=list)
    vias: list = field(default_factory=list)
    pads: list = field(default_factory=list)


@dataclass
class Board:
    name: str
    width: float
    height: float
    outline: list
    parts: list = field(default_factory=list)
    nets: dict = field(default_factory=lambda: defaultdict(Net))
    warnings: list = field(default_factory=list)
    fingerprint: str = ""

    def finish(self):
        if not all(math.isfinite(v) and 0.1 <= v <= 5000 for v in (self.width, self.height)):
            raise ValueError("板框尺寸超出范围。")
        seen = set()
        for p in self.parts:
            if not p.ref or p.ref in seen:
                raise ValueError("缺失或重复的位号，请检查源工程。")
            seen.add(p.ref)
            if not all(math.isfinite(v) for v in (*p.center, p.angle)):
                raise ValueError("无效器件坐标。")
            if not (0 <= p.center[0] <= self.width and 0 <= p.center[1] <= self.height):
                self.warnings.append(p.ref + " 中心超出板框，已跳过。")
                p.loaded = False
            for pad in p.pads:
                if pad.net:
                    self.nets[pad.net].pads.append(pad)
        if not self.parts and not self.nets:
            raise ValueError("该文件没有可用的元件或网络。")
        self.parts.sort(key=lambda p: natural(p.ref))
        return self

    def groups(self, side):
        grouped = defaultdict(list)
        for part in self.parts:
            if part.loaded and part.side == side:
                grouped[part.key].append(part)
        return list(grouped.values())


def bounds(paths):
    coords = [xy for line in paths for xy in line]
    if len(coords) < 3:
        raise ValueError("缺少可用板框，无法确定尺寸。请导入带板框的 PCB 工程。")
    xx, yy = zip(*coords)
    if not all(math.isfinite(n) for n in (*xx, *yy)):
        raise ValueError("板框坐标无效。")
    return min(xx), min(yy), max(xx), max(yy)
