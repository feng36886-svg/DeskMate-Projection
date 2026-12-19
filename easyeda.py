"""EasyEDA Pro plain text records. File coordinates are mil, with positive Y up."""

import json
import math
from collections import defaultdict

from board import Board, Pad, Part, bounds, rectangle, rotate

MM = 0.0254


def records(text):
    # A later deletion is a tombstone, not an empty drawing.
    docs = {}
    section = None
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            a, body = line.rstrip().split("||", 1)
            head = json.loads(a)
            body = body.removesuffix("|")
            row = json.loads(body) if body else None
        except (ValueError, TypeError):
            raise ValueError(f"第 {n} 行不是可读的嘉立创专业版记录。")
        kind = head["type"]
        if kind == "DOCHEAD":
            section = (row.get("docType"), row.get("uuid", str(n)))
            docs.setdefault(section, {})
            continue
        if section is None:
            continue
        key = (kind, head.get("id", str(n)))
        if row is None:
            docs[section].pop(key, None)
        else:
            docs[section][key] = row
    return docs


def curve(a, b, degrees):
    if abs(degrees) < 0.001:
        return [b]
    if abs(degrees) >= 360:
        raise ValueError("无法确定圆弧方向。")
    theta = math.radians(degrees)
    delta = 2 * math.tan(theta / 2)
    cx = (a[0] + b[0]) / 2 - (b[1] - a[1]) / delta
    cy = (a[1] + b[1]) / 2 + (b[0] - a[0]) / delta
    steps = max(3, math.ceil(abs(degrees) / 3))
    return [
        (cx + x, cy + y)
        for x, y in (rotate(a[0] - cx, a[1] - cy, degrees * i / steps) for i in range(1, steps))
    ] + [b]


def outline_path(path):
    if not path:
        return []
    if path[0] == "R":
        _, x, y, w, h, *rest = path
        if rest and rest[0] != 0:
            raise ValueError("旋转矩形板框请先转换为线段。")
        return [(x, y), (x + w, y), (x + w, y - h), (x, y - h), (x, y)]
    if path[0] == "CIRCLE":
        _, x, y, r = path[:4]
        return [(x + a, y + b) for a, b in [rotate(r, 0, i * 3) for i in range(121)]]
    if not isinstance(path[0], (float, int)):
        raise ValueError("暂不支持此种板框路径。")
    pts = [tuple(path[:2])]
    i = 2
    while i < len(path):
        if path[i] == "L":
            i += 1
        elif path[i] in ("ARC", "CARC"):
            pts.extend(curve(pts[-1], tuple(path[i + 2 : i + 4]), path[i + 1]))
            i += 4
        elif path[i] == "Z":
            pts.append(pts[0])
            i += 1
        elif isinstance(path[i], (int, float)):
            pts.append((path[i], path[i + 1]))
            i += 2
        else:
            raise ValueError("暂不支持板框命令 " + str(path[i]))
    return pts


def read_easy(text, name, choose=None):
    docs = records(text)
    boards = [
        d
        for (kind, _), d in docs.items()
        if kind == "PCB" and any(t in ("COMPONENT", "LINE", "PAD") for t, k in d)
    ]
    if len(boards) > 1 and choose:
        labels = [
            str(d.get(("META", "META"), {}).get("title", "PCB"))
            + " · "
            + str(sum(t == "COMPONENT" for t, k in d))
            + " 个元件"
            for d in boards
        ]
        idx = choose(labels)
        boards = [boards[idx]]
        name += " · " + labels[idx]
    if len(boards) != 1:
        raise ValueError("请从工程的 pcb 文件夹选择单个 .epcb2 文件。")
    pcb = boards[0]
    outlines = []
    attrib = defaultdict(dict)
    padnets = {}
    routes = []
    warnings = []
    for (kind, key), r in pcb.items():
        layer = r.get("layerId")
        if kind == "ATTR":
            attrib[r.get("parentId")][r["key"]] = r.get("value")
        if kind == "PAD_NET":
            parts = json.loads(key)
            padnets[tuple(parts[1:3])] = r.get("padNet") or ""
        if kind == "POLY" and (layer == 11 or r.get("polyType") == "BOARD_OUTLINE"):
            outlines.append(outline_path(r["path"]))
            if r["path"][0] == "R" and any(r["path"][6:]):
                warnings.append("圆角矩形按外接矩形对齐。")
        if kind in ("LINE", "ARC"):
            a = (r["startX"], r["startY"])
            b = (r["endX"], r["endY"])
            if kind == "ARC" and "angle" not in r:
                if layer == 11:
                    raise ValueError("板框圆弧信息不全。")
                warnings.append("存在未解析的弧线。")
                continue
            line = [a] + curve(a, b, r.get("angle", 0))
            if layer == 11:
                outlines.append(line)
            elif r.get("netName"):
                routes.append((r["netName"], layer, line))
    left, bottom, right, top = bounds(outlines)

    def xy(x, y):
        return ((x - left) * MM, (top - y) * MM)

    board = Board(
        name,
        (right - left) * MM,
        (top - bottom) * MM,
        [[xy(*p) for p in path] for path in outlines],
        warnings=warnings,
    )
    for net, layer, line in routes:
        side = {1: "top", 2: "bottom"}.get(layer, "inner")
        board.nets[net].lines.append((side, [xy(*p) for p in line]))

    def meta(section, uuid):
        return docs.get((section, uuid), {}).get(("META", "META"), {})

    def pad(r, ref="", origin=(0, 0), angle=0, mirror=False, net="", side="top"):
        # A bottom footprint flips local Y before rotation in file space.
        # Viewing the underside is a separate transform in projection.py.
        dx, dy = rotate(r["centerX"], (-1 if mirror else 1) * r["centerY"], angle)
        center = xy(origin[0] + dx, origin[1] + dy)
        shape = r.get("defaultPad") or {}
        w, h = shape.get("width") or 0, shape.get("height") or 0
        if w <= 0 or h <= 0:
            board.warnings.append("存在无法读取外形的焊盘，仅显示中心。")
        corners = rectangle(
            *center, w * MM, h * MM, -angle + (1 if mirror else -1) * r.get("padAngle", 0)
        )
        return Pad(str(r.get("num", "")), net, center, corners, ref, side)

    for (kind, key), r in pcb.items():
        net = r.get("netName")
        if kind == "VIA" and net:
            board.nets[net].vias.append(xy(r["centerX"], r["centerY"]))
        if kind == "PAD" and net:
            board.nets[net].pads.append(pad(r, net=net))
        if kind != "COMPONENT":
            continue
        a = {**(r.get("attrs") or {}), **attrib[key]}
        dev = meta("DEVICE", a.get("Device"))
        attrs = {**(dev.get("attributes") or {}), **a}
        fp = attrs.get("Footprint")
        ref = a.get("Designator")
        if not ref or ref.endswith("?"):
            warnings.append("有未标位号的封装，未列入贴装。")
            continue
        side = {1: "top", 2: "bottom"}.get(r.get("layerId"))
        if not side:
            continue
        package = meta("FOOTPRINT", fp).get("title") or attrs.get("Supplier Footprint") or ""
        value = attrs.get("Value") or attrs.get("Manufacturer Part") or ""
        code = attrs.get("Supplier Part") or ""
        part = Part(
            str(ref),
            str(value),
            str(package),
            str(code),
            xy(r["x"], r["y"]),
            -r.get("angle", 0),
            side,
            description=str(attrs.get("LCSC Part Name") or attrs.get("Type") or ""),
            loaded=str(attrs.get("Add into BOM", "yes")).lower() != "no"
            and str(attrs.get("DNP", "no")).lower() not in ("yes", "true", "1"),
            mpn=str(attrs.get("Manufacturer Part") or ""),
        )
        for (t, _), p in docs.get(("FOOTPRINT", fp), {}).items():
            if t != "PAD":
                continue
            native = padnets.get((key, str(p.get("num", ""))), "")
            part.pads.append(
                pad(p, ref, (r["x"], r["y"]), r.get("angle", 0), side == "bottom", native, side)
            )
        if not part.pads:
            warnings.append("部分器件缺少封装焊盘，仅标出位号中心。")
        board.parts.append(part)
    if any(t == "POUR" for t, _ in pcb):
        warnings.append("不显示覆铜区域。")
    board.warnings = list(dict.fromkeys(warnings))
    return board.finish()
