"""Portable, local instructions. Coordinates refer to the full registered image, in [0, 1]."""

import base64
import json
import math
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path
from xml.etree import ElementTree as xml

from defusedxml import ElementTree as safe_xml
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, QSaveFile, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter
from PySide6.QtSvg import QSvgRenderer

TYPES = {".svg", ".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".dguide"}
FILTER = "图纸与说明书 (" + " ".join("*" + ext for ext in sorted(TYPES)) + ")"
LIMIT = 500


@dataclass
class Step:
    name: str = ""
    action: str = ""
    check: str = ""
    source: list | None = None
    target: list | None = None

    @classmethod
    def from_dict(cls, fields):
        if not isinstance(fields, dict):
            raise ValueError("步骤应为对象。")
        s = cls(**fields)
        if not all(isinstance(t, str) and len(t) <= 200 for t in (s.name, s.action, s.check)):
            raise ValueError("每个文字字段最多 200 字。")
        for r in (s.source, s.target):
            if r is None:
                continue
            if (
                not isinstance(r, list)
                or len(r) != 4
                or not all(type(v) in (int, float) and 0 <= v <= 1 for v in r)
                or r[0] >= r[2]
                or r[1] >= r[3]
            ):
                raise ValueError("标记框超出图纸或尺寸无效。")
        return s


@dataclass
class Plan:
    name: str
    image: QImage
    steps: list
    fingerprint: str

    @property
    def width(self):
        return self.image.width()

    @property
    def height(self):
        return self.image.height()

    @property
    def outline(self):
        w, h = self.width, self.height
        return [[(0, 0), (w, 0), (w, h), (0, h), (0, 0)]]

    def save(self, path):
        if not self.steps or len(self.steps) > LIMIT:
            raise ValueError("至少保留一个步骤。")
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.WriteOnly)
        if not self.image.save(buf, "PNG"):
            raise ValueError("底图编码失败。")
        buf.close()
        payload = json.dumps(
            dict(
                format="deskmate.guide/1",
                name=self.name,
                png=base64.b64encode(data.data()).decode("ascii"),
                steps=[asdict(s) for s in self.steps],
            ),
            ensure_ascii=False,
        ).encode("utf-8")
        if len(payload) > 64 * 1024 * 1024:
            raise ValueError("文件过大，请缩小底图。")
        file = QSaveFile(str(path))
        if (
            not file.open(QIODevice.WriteOnly)
            or file.write(payload) != len(payload)
            or not file.commit()
        ):
            raise OSError("未能写入说明书，请检查目录权限。")


def raster(data):
    buf = QBuffer()
    buf.setData(data)
    buf.open(QIODevice.ReadOnly)
    reader = QImageReader(buf)
    reader.setAutoTransform(True)
    size = reader.size()
    if (
        not size.isValid()
        or size.width() * size.height() > 64000000
        or reader.format().data() not in (b"png", b"jpeg", b"bmp", b"webp")
    ):
        raise ValueError("请用常规图像格式，原图不超过 6400 万像素。")
    if max(size.width(), size.height()) > 3200:
        reader.setScaledSize(size.scaled(3200, 3200, Qt.KeepAspectRatio))
    return reader.read()


def svg(data):
    if len(data) > 12 * 1024 * 1024:
        raise ValueError("请将大型 SVG 导出为 PNG 再导入。")
    root = safe_xml.fromstring(data, forbid_dtd=True)
    labels = {}
    ids = set()
    for el in root.iter():
        tag = el.tag.split("}")[-1]
        if tag in {"script", "foreignObject", "image", "animate", "animateTransform", "set", "filter"}:
            raise ValueError("仅支持静态矢量图，请将含嵌入图片、滤镜或脚本的文件先导出为 PNG。")
        if any(k.split("}")[-1] == "href" and not v.startswith("#") for k, v in el.attrib.items()):
            raise ValueError("不加载 SVG 外部资源。")
        ident = el.get("id", "")
        if ident:
            if ident in ids:
                raise ValueError("图中存在重复的对象 ID。")
            ids.add(ident)
        label = el.get("data-step") or el.get("{http://www.inkscape.org/namespaces/inkscape}label")
        if label and tag in ("rect", "circle", "ellipse", "path", "polygon", "g", "use"):
            if not ident:
                ident = f"desk-auto-{len(labels)}"
                if ident in ids:
                    raise ValueError("对象编号冲突。")
                el.set("id", ident)
                ids.add(ident)
            labels[ident] = (label, el)
    if len(labels) > LIMIT:
        raise ValueError("标注超过 500 个，请拆分图纸。")
    # Keep SVG as the default namespace for Qt SVG.
    xml.register_namespace("", "http://www.w3.org/2000/svg")
    xml.register_namespace("xlink", "http://www.w3.org/1999/xlink")
    r = QSvgRenderer()
    r.setAnimationEnabled(False)
    if not r.load(QByteArray(xml.tostring(root, encoding="utf-8"))):
        raise ValueError("无法绘制 SVG。")
    view = r.viewBoxF()
    if not view.isValid() or not all(math.isfinite(v) for v in view.getRect()):
        raise ValueError("缺少有效的 SVG 画布。")
    scale = 2600 / max(view.width(), view.height())
    size = QSize(round(view.width() * scale), round(view.height() * scale))
    image = QImage(size, QImage.Format_RGB32)
    if image.isNull():
        raise ValueError("SVG 比例异常。")
    image.fill(Qt.white)
    r.setAspectRatioMode(Qt.IgnoreAspectRatio)
    painter = QPainter(image)
    try:
        r.render(painter, QRectF(0, 0, size.width(), size.height()))
    finally:
        painter.end()

    def box(ident):
        if not ident or not r.elementExists(ident):
            return None
        bounds = r.transformForElement(ident).mapRect(r.boundsOnElement(ident))
        if not bounds.isValid() or not view.contains(bounds):
            return None
        return [
            (bounds.left() - view.left()) / view.width(),
            (bounds.top() - view.top()) / view.height(),
            (bounds.right() - view.left()) / view.width(),
            (bounds.bottom() - view.top()) / view.height(),
        ]

    steps = []
    for ident, (name, el) in labels.items():
        src = el.get("data-from", "").lstrip("#")
        if src and box(src) is None:
            raise ValueError(f"{name} 的取件标记无效，请检查 data-from。")
        steps.append(
            Step(
                name[:200],
                el.get("data-action", "")[:200],
                el.get("data-check", "")[:200],
                box(src),
                box(ident),
            )
        )
    return image, steps


def read_plan(path, choose_page=None):
    f = Path(path)
    ext = f.suffix.lower()
    if f.stat().st_size > 64 * 1024 * 1024:
        raise ValueError("设计文件最大 64 MB。")
    data = f.read_bytes()
    name = f.stem[:150]
    steps = []
    if ext == ".dguide":
        pkg = json.loads(data)
        if pkg.get("format") != "deskmate.guide/1":
            raise ValueError("无法识别说明书版本。")
        if not isinstance(pkg.get("steps"), list) or not 1 <= len(pkg["steps"]) <= LIMIT:
            raise ValueError("每份说明书需有 1 到 500 个步骤。")
        steps = [Step.from_dict(item) for item in pkg["steps"]]
        name = str(pkg.get("name", name))[:150]
        image = raster(base64.b64decode(pkg["png"], validate=True))
    elif ext == ".svg":
        image, steps = svg(data)
    elif ext == ".pdf":
        import pypdfium2 as pdf

        with pdf.PdfDocument(data) as doc:
            if not len(doc):
                raise ValueError("PDF 中没有可用页面。")
            index = choose_page(len(doc)) if len(doc) > 1 and choose_page else 0
            if index is None:
                return None
            page = doc[index]
            name += f" · 第 {index + 1} 页"
            bitmap = page.render(
                scale=2600 / max(page.get_size()),
                rev_byteorder=True,
                force_bitmap_format=pdf.raw.FPDFBitmap_BGR,
            )
            image = QImage(
                bytes(bitmap.buffer), bitmap.width, bitmap.height, bitmap.stride, QImage.Format_RGB888
            ).copy()
    elif ext in TYPES:
        image = raster(data)
    else:
        raise ValueError("请导入图纸、照片或已保存的说明书。")
    if image.isNull() or min(image.width(), image.height()) < 8:
        raise ValueError("底图读取失败或尺寸过小。")
    canonical = image.convertToFormat(QImage.Format_RGBA8888)
    fingerprint = sha256(
        f"{image.width()}x{image.height()}".encode() + canonical.constBits().tobytes()
    ).hexdigest()
    return Plan(name, canonical, steps or [Step()], fingerprint)
