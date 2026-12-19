"""Projection import adapters. All screens consume the same mm-coordinate board."""

from hashlib import sha256
from pathlib import Path

from board import Board, Pad, Part, bounds, rectangle, rotate
from easyeda import read_easy


def candidates(file):
    f = Path(file)
    if f.suffix.lower() not in (".eprj3",) and not f.is_dir():
        return [f]
    root = f if f.is_dir() else f.parent
    boards = sorted((root / "pcb").glob("*.epcb2")) or sorted(root.glob("*.epcb2"))
    if not boards:
        raise ValueError("未找到 pcb 文件夹下的 .epcb2。请保留完整工程文件夹。")
    return boards


def load(file, choose=None):
    f = Path(file)
    if f.stat().st_size > 100 * 1024 * 1024:
        raise ValueError("板图大于 100 MB，建议先拆分工程。")
    data = f.read_bytes()
    if f.suffix.lower() == ".kicad_pcb":
        b = kicad(data.decode("utf-8-sig"), f.stem)
    elif f.suffix.lower() == ".epro2":
        import zipfile

        with zipfile.ZipFile(f) as archive:
            files = [a for a in archive.infolist() if a.filename.lower().endswith(".epru")]
            if len(files) != 1 or files[0].file_size > 100 * 1024 * 1024:
                raise ValueError("未找到单一、可读的 epru 工程。")
            b = read_easy(archive.read(files[0]).decode("utf-8-sig"), f.stem, choose)
    else:
        b = read_easy(data.decode("utf-8-sig"), f.stem, choose)
    b.fingerprint = sha256(data + b.name.encode("utf-8")).hexdigest()
    return b


def kicad(text, name):
    from kiutils.board import Board as File
    from kiutils.board import sexpr
    from kiutils.items.brditems import Segment, Via

    tree = sexpr.parse_sexp(text)
    b = File.from_sexpr(tree)
    # kiutils 1.4.x drops the KiCad dnp flag during conversion.
    footprints = [row for row in tree if isinstance(row, list) and row[0] in ("footprint", "module")]
    if len(footprints) != len(b.footprints):
        raise ValueError("无法对应原始封装，请检查 KiCad 文件版本。")
    edges = []
    for e in b.graphicItems:
        if getattr(e, "layer", "") != "Edge.Cuts":
            continue
        if type(e).__name__ == "GrRect":
            x, y = e.start.X, e.start.Y
            u, v = e.end.X, e.end.Y
            edges.append([(x, y), (u, y), (u, v), (x, v), (x, y)])
        elif type(e).__name__ == "GrLine":
            edges.append([(e.start.X, e.start.Y), (e.end.X, e.end.Y)])
        else:
            raise ValueError("目前支持直线和矩形组成的 KiCad 板框。")
    left, top, right, bottom = bounds(edges)

    def xy(p):
        return p.X - left, p.Y - top

    out = Board(
        name, right - left, bottom - top, [[(x - left, y - top) for x, y in line] for line in edges]
    )
    for f, raw in zip(b.footprints, footprints):
        if f.position is None or f.layer not in ("F.Cu", "B.Cu"):
            continue
        props = {k.lower(): str(v) for k, v in f.properties.items()}
        for g in f.graphicItems:
            if hasattr(g, "type") and hasattr(g, "text"):
                props.setdefault(g.type, g.text)
        ref = props.get("reference")
        if not ref or ref == "REF**":
            continue
        side = "top" if f.layer == "F.Cu" else "bottom"
        dnp = any(isinstance(row, list) and row[0] == "attr" and "dnp" in row for row in raw)
        part = Part(
            ref,
            props.get("value", ""),
            f.entryName or "",
            props.get("lcsc", ""),
            xy(f.position),
            -(f.position.angle or 0),
            side,
            loaded=not (f.attributes.excludeFromPosFiles or f.attributes.excludeFromBom or dnp),
            mpn=props.get("mpn", ""),
        )
        for pad in f.pads:
            a = pad.position
            u, v = rotate(a.X, a.Y, part.angle)
            loc = (part.center[0] + u, part.center[1] + v)
            part.pads.append(
                Pad(
                    str(pad.number),
                    pad.net.name if pad.net else "",
                    loc,
                    rectangle(*loc, pad.size.X, pad.size.Y, -(a.angle or 0)),
                    ref,
                    side,
                )
            )
        out.parts.append(part)
    names = {n.number: n.name for n in b.nets}
    ignored = 0
    for item in b.traceItems:
        net = names.get(item.net)
        if not net:
            continue
        if isinstance(item, Segment):
            side = {"F.Cu": "top", "B.Cu": "bottom"}.get(item.layer, "inner")
            out.nets[net].lines.append((side, [xy(item.start), xy(item.end)]))
        elif isinstance(item, Via):
            out.nets[net].vias.append(xy(item.position))
        else:
            ignored += 1
    if ignored:
        out.warnings.append(f"未显示 {ignored} 条弧线。")
    if b.zones:
        out.warnings.append("不显示覆铜区域。")
    return out.finish()
