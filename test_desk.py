import json
import math
import os
import tempfile
import unittest
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest

from app import SAMPLE, Desk, QApplication
from easyeda import read_easy
from loader import kicad, load
from projection import transform, valid_quad


def bottom_board():
    rows = []

    def add(t, key, **data):
        rows.append(json.dumps(dict(type=t, id=key)) + "||" + json.dumps(data) + "|")

    add("DOCHEAD", "0", docType="FOOTPRINT", uuid="fp")
    add("META", "META", title="test")
    add("PAD", "a", centerX=15, centerY=10, num="1", defaultPad={"width": 5, "height": 10})
    add("DOCHEAD", "1", docType="PCB", uuid="pcb")
    add("POLY", "edge", layerId=11, path=["R", 0, 500, 1000, 500, 0])
    add(
        "COMPONENT",
        "p",
        x=100,
        y=200,
        angle=90,
        layerId=2,
        attrs={"Designator": "R7", "Footprint": "fp", "Value": "1k"},
    )
    add("PAD_NET", json.dumps(["PAD_NET", "p", "1"]), padNet="SIG")
    add("LINE", "l", startX=110, startY=215, endX=300, endY=300, layerId=2, netName="SIG")
    return read_easy("\n".join(rows), "mirror")


class DesignTests(unittest.TestCase):
    def test_mirror_before_rotation(self):
        b = bottom_board()
        self.assertEqual(len(b.groups("bottom")), 1)
        n = b.nets["SIG"]
        self.assertLess(math.dist(n.pads[0].center, n.lines[0][1][0]), 1e-8)
        self.assertAlmostEqual(b.width, 25.4)

    def test_empty_net_is_not_a_route(self):
        b = load(SAMPLE)
        self.assertEqual((b.width, b.height), (100, 60))
        self.assertEqual([len(g) for g in b.groups("top")], [2, 6])
        self.assertEqual(len(b.nets["SIGNAL"].lines), 16)
        self.assertEqual(len(b.nets["GND"].pads), 8)
        self.assertFalse(b.nets["GND"].lines)

    def test_dnp(self):
        b = kicad(SAMPLE.read_text("utf-8").replace("(attr smd)", "(attr smd dnp)", 1), "test")
        self.assertEqual(sum(p.loaded for p in b.parts), 7)

    def test_bad_board_rejected(self):
        with self.assertRaises(ValueError):
            read_easy("not a design", "bad")
        with self.assertRaises(ValueError):
            kicad(SAMPLE.read_text("utf-8").replace("Edge.Cuts", "Dwgs.User"), "bad")

    def test_invalid_quad(self):
        for q in (
            [[0, 0], [1, 1], [0, 1], [1, 0]],
            [[0, 0]] * 4,
            None,
            [[0, 0], [1, 0], [1, 1], [0, 2]],
        ):
            self.assertFalse(valid_quad(q))


class DeskTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Desk(self.tmp.name)
        self.w.show()
        self.w.open(SAMPLE)
        self.app.processEvents()

    def tearDown(self):
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()

    def test_transform(self):
        w = self.w
        w.quad = [[0.12, 0.12], [0.69, 0.2], [0.98, 0.8], [0.2, 0.94]]
        self.assertTrue(valid_quad(w.quad))
        for w.rotation in range(4):
            for w.side in ("top", "bottom"):
                t = transform(w)
                for i, xy in enumerate(((0, 0), (100, 0), (100, 60), (0, 60))):
                    ix = i if w.side == "top" else [1, 0, 3, 2][i]
                    u, v = w.quad[(ix + w.rotation) % 4]
                    actual = t.map(QPointF(*xy)).toTuple()
                    self.assertLess(math.dist(actual, (u * w.res[0], v * w.res[1])), 1e-6)

    def test_calibration_and_black(self):
        w = self.w
        w.toggle_output()
        self.assertTrue(w.calibrating)
        QTest.keyClick(w.output, Qt.Key_Space)
        self.assertFalse(w.done)
        old = w.quad[0][0]
        QTest.keyClick(w.output, Qt.Key_Right)
        self.assertAlmostEqual(w.quad[0][0] - old, 1 / w.res[0])
        QTest.keyClick(w.output, Qt.Key_Return)
        self.assertTrue(w.checked)
        QTest.keyClick(w.output, Qt.Key_B)
        self.assertTrue(w.black)
        im = w.output.grab().toImage()
        for y in range(0, im.height(), 3):
            for x in range(0, im.width(), 3):
                self.assertEqual(im.pixelColor(x, y).name(), "#000000")
        QTest.keyClick(w.output, Qt.Key_Escape)
        self.assertIsNone(w.output)
        w.open(SAMPLE)
        self.assertAlmostEqual(w.quad[0][0] - old, 1 / w.res[0])
        w.toggle_output()
        self.assertTrue(w.calibrating)
        self.assertFalse(w.checked)

    def test_history_per_copy_and_tray(self):
        w = self.w
        w.page.setValue(2)
        w.assign([0, 2])
        w.step(1)
        self.assertFalse(w.done)
        w.advance()
        self.assertEqual(w.done, {"R13"})
        self.assertEqual(w.location(), "料盘 2  ·  第 1 行 第 3 列")
        w.boardno.setValue(2)
        self.assertFalse(w.done)
        w.boardno.setValue(1)
        self.assertEqual(w.done, {"R13"})
        w.open(SAMPLE)
        w.pick(2)
        self.assertEqual(w.cell(), [0, 2])
        w.revert()
        self.assertFalse(w.done)
        self.assertEqual(w.current.ref, "R13")
        self.assertEqual(len(list(Path(self.tmp.name).glob("*.json"))), 1)

    def test_search_and_stop_at_end(self):
        w = self.w
        w.search.setText("R18")
        w.select_row(1)
        self.assertEqual(w.current.ref, "R18")
        for _ in range(10):
            w.advance()
        self.assertEqual(len(w.history), 8)
        self.assertFalse(w.finish.isEnabled())

    def test_net_mode_never_completes(self):
        w = self.w
        w.mode(True)
        w.select_row(w.networks.index("GND"))
        w.advance()
        self.assertFalse(w.done)
        self.assertIn("不推测", w.loc.text())
        self.assertFalse(w.preview.grab().isNull())
        w.sidebox.setCurrentIndex(1)
        self.assertFalse(w.parts)
        self.assertTrue(w.net_mode)
        self.assertFalse(w.preview.grab().isNull())


if __name__ == "__main__":
    unittest.main()
