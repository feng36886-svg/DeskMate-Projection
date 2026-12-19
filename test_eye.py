import os
import time
import tempfile
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"
import numpy as np
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QImage
from eye_core import Scene
from app import Desk


class Frames(unittest.TestCase):
    def setUp(self):
        self.now = 12
        self.scene = Scene(lambda: self.now)
        self.img = np.zeros((320, 500, 3), dtype=np.uint8)
        self.scene.put(self.img, False)

    def test_expiration(self):
        s = self.scene
        with self.assertRaises(ValueError):
            s.remote({"op": "look"})
        s.shared_until = self.now + 600
        frame = s.remote({"op": "look"})
        self.now += 31
        with self.assertRaises(ValueError):
            s.remote(dict(op="closer", frame_id=frame["frame_id"], x=450, y=150, label="foo"))
        frame = s.remote({"op": "look"})
        r = s.remote(dict(op="closer", frame_id=frame["frame_id"], x=400, y=200, label="here"))
        self.assertIn("jpeg", r)
        self.assertAlmostEqual(s.marker.x, 0.4)
        self.now += 13
        s.tick()
        self.assertIsNone(s.marker)
        self.now += 600
        with self.assertRaises(ValueError):
            s.remote({"op": "look"})

    def test_bad_and_stale(self):
        s = self.scene
        anchor = s.snap()
        for v in [-1, 1001, None, float("nan"), True]:
            with self.assertRaises(ValueError):
                s.mark(anchor, v, 15, "object", "n", "", "test")
        self.img[110:210, 180:320] = 255
        s.put(self.img, False)
        with self.assertRaises(ValueError):
            s.mark(anchor, 500, 500, "object", "n", "", "test")
        old = s.snap()
        s.clear()
        with self.assertRaises(ValueError):
            s.mark(old, 500, 500, "object", "n", "", "test")

    def test_loss_and_movement(self):
        s = self.scene
        s.put(self.img, True)
        s.mark(s.snap(), 500, 500, "suspect", "a", "", "test")
        self.img[110:210, 180:320] = 255
        s.put(self.img, True)
        self.assertIsNone(s.marker)
        s.shared_until = self.now + 550
        self.now += 2
        s.tick()
        self.assertIsNone(s.image)
        self.assertFalse(s.shared_until)


class EyeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def test_pointer_boundaries(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = Desk(tmp)
            w.show()
            w.open_eye()
            eye = w.eye
            try:
                self.assertFalse(eye.share.isEnabled())
                img = QImage(500, 300, QImage.Format_RGB32)
                img.fill(0)
                eye.load_still(img)
                eye.toggle_output()
                self.app.processEvents()
                for x, y in ((0.15, 0.15), (0.85, 0.15), (0.85, 0.85), (0.15, 0.85)):
                    eye.click_at(x, y)
                self.assertTrue(eye.calibrating)
                eye.confirm()
                eye.click_at(0.04, 0.04)
                self.assertFalse(eye.projectable())
                eye.click_at(0.5, 0.5)
                self.assertTrue(eye.projectable())
                from projection import transform

                q = transform(eye).map(eye.to_plane(0.5, 0.5)).toPoint()
                self.assertGreater(eye.output.grab().toImage().pixelColor(q).red(), 200)
                eye.blank()
                self.assertIsNone(eye.scene.marker)
                self.assertFalse(eye.projectable())
                eye.blank()
                self.assertFalse(eye.projectable())
                eye.scene.shared_until = time.monotonic() + 10
                eye.load_still(img)
                self.assertFalse(eye.scene.shared_until)
                self.assertIsNone(eye.output)
            finally:
                eye.close()
                w.close()
