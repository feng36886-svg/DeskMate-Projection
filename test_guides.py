import os
import tempfile
import unittest
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtCore import QPointF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app import SAMPLE, Desk
from guide import DEMO
from guide_data import Step, read_plan, svg
from projection import transform


class Guides(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Desk(self.tmp.name)
        self.w.show()

    def tearDown(self):
        if self.w.guide:
            self.w.guide.dirty = False
            self.w.guide.close()
        self.w.close()
        self.w.deleteLater()
        self.app.processEvents()
        self.tmp.cleanup()

    def test_svg_and_portable_file(self):
        b = read_plan(DEMO)
        self.assertEqual(len(b.steps), 4)
        self.assertAlmostEqual(b.steps[0].target[0], 0.666)
        self.assertAlmostEqual(b.steps[0].source[0], 0.224)
        out = Path(self.tmp.name) / "新手.dguide"
        b.save(out)
        c = read_plan(out)
        self.assertEqual(c.steps, b.steps)
        self.assertEqual(c.fingerprint, b.fingerprint)
        self.assertNotIn(str(DEMO.parent), out.read_text("utf-8"))

    def test_invalid_marks(self):
        for box in ([-1, 0, 1, 1], [0, 0, 0, 1], [0, 1, 1, 1], ["x", 0, 1, 1], [0, 0, 1, float("nan")]):
            with self.assertRaises(ValueError):
                Step.from_dict({"target": box})
        with self.assertRaises(ValueError):
            svg(b'<svg xmlns="http://www.w3.org/2000/svg"><image href="example.png"/></svg>')

    def test_transformed_svg(self):
        _, steps = svg(
            b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="10 10 100 100"><g transform="translate(20 10)"><rect x="10" y="20" width="20" height="20" data-step="A"/></g></svg>'
        )
        self.assertEqual(steps[0].target, [0.2, 0.2, 0.4, 0.4])

    def test_pdf(self):
        b = read_plan(DEMO.parent.parent / "output" / "pdf" / "ArrowKeys.pdf")
        self.assertGreater(b.height, b.width)
        self.assertIsNone(b.steps[0].target)

    def test_author(self):
        self.w.open(DEMO.parent.parent / "docs" / "placement.png")
        g = self.w.guide
        self.app.processEvents()
        ed = g.editor
        self.assertFalse(g.done.isEnabled())
        a = ed.area()

        def pos(x, y):
            return QPointF(a.left() + x * a.width(), a.top() + y * a.height()).toPoint()

        g.choose_tool("source")
        QTest.mousePress(ed, Qt.LeftButton, pos=pos(0.1, 0.2))
        QTest.mouseRelease(ed, Qt.LeftButton, pos=pos(0.3, 0.4))
        self.assertAlmostEqual(g.active.source[0], 0.1, delta=0.005)
        self.assertEqual(g.tool, "target")
        QTest.mouseClick(ed, Qt.LeftButton, pos=pos(0.7, 0.8))
        self.assertTrue(g.done.isEnabled())
        g.add()
        self.assertIsNone(g.active.target)
        g.reorder(-1)
        self.assertEqual(g.idx, 0)
        self.assertIsNone(g.active.target)
        g.path = Path(self.tmp.name) / "test.dguide"
        self.assertTrue(g.save())
        self.assertIsNotNone(read_plan(g.path).steps[1].target)

    def test_run_and_return(self):
        self.w.open(SAMPLE)
        self.w.open(DEMO)
        g = self.w.guide
        g.toggle_output()
        self.app.processEvents()
        self.assertTrue(g.calibrating)
        QTest.keyClick(g.output, Qt.Key_Space)
        self.assertEqual(g.idx, 0)
        g.move_point(0.14, 0.16)
        g.confirm()
        out = g.output.grab().toImage()
        b = g.board
        t = transform(g)
        x, y = g.active.target[:2]
        q = t.map(QPointF(x * b.width, y * b.height)).toPoint()
        self.assertGreater(out.pixelColor(q).red(), 180)
        self.assertEqual(out.pixelColor(out.width() // 2, int(0.73 * out.height())).name(), "#000000")
        for i in range(4):
            QTest.keyClick(g.output, Qt.Key_Space)
        self.assertTrue(g.finished)
        g.advance()
        self.assertEqual(g.idx, 0)
        g.close()
        self.app.processEvents()
        self.assertTrue(self.w.isVisible())
        self.assertIsNone(self.w.guide)
        self.assertEqual(self.w.current.ref, "R12")
