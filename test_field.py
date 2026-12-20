import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ["QT_QPA_PLATFORM"] = "offscreen"
from PySide6.QtWidgets import QApplication

from app import Desk
from field_steps import Walkthrough


class Field(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.w = Desk(self.tmp.name)
        self.w.open_eye()
        self.s = self.w.eye
        self.app.processEvents()

    def tearDown(self):
        if self.w.eye:
            self.w.eye.close()
        self.w.close()
        self.app.processEvents()
        self.tmp.cleanup()

    def wait(self):
        deadline = time.monotonic() + 3
        while self.s.busy and time.monotonic() < deadline:
            self.app.processEvents()
            time.sleep(0.02)
        self.assertFalse(self.s.busy)

    def test_progressive_controls(self):
        s = self.s
        self.assertTrue(s.camera_btn.isVisible())
        self.assertFalse(s.share.isVisible())
        self.assertFalse(s.query.isVisible())
        self.assertFalse(s.device.isVisible())
        s.example()
        self.assertTrue(s.query.isVisible())
        self.assertFalse(s.clearbtn.isVisible())
        s.click_at(0.3, 0.4)
        self.assertTrue(s.clearbtn.isVisible())
        self.assertEqual(s.scene.marker.label, "选中位置")
        self.assertFalse(s.zoom.isNull())
        s.detach()
        self.assertFalse(s.query.text())
        self.assertTrue(s.zoom.isNull())
        self.assertFalse(s.share.isVisible())

    def test_no_visible_battery_no_mark(self):
        s = self.s
        s.example()
        s.query.setText("给吸尘器换电池")
        with patch.object(
            s.vision, "inspect", return_value=dict(x=240, y=280, visible=False, action="不可信操作")
        ):
            s.begin_task()
            self.wait()
        self.assertIsNone(s.scene.marker)
        self.assertFalse(s.walk.history)
        self.assertIn("铭牌", s.message.text())
        self.assertNotIn("不可信", s.message.text())
        self.assertTrue(s.continue_btn.isVisible())
        self.assertFalse(s.actions.isVisible())
        with patch.object(
            s.vision, "inspect", return_value={"visible": True, "x": 400, "y": 300, "label": "铭牌"}
        ):
            s.load_photo(Path(__file__).parent / "docs" / "guide.png", continue_walk=True)
            self.wait()
        self.assertEqual(len(s.walk.history), 1)
        s.withdraw()
        self.assertIsNone(s.scene.marker)
        self.assertTrue(s.continue_btn.isVisible())
        s.end_task()
        self.assertIsNone(s.walk)
        self.assertTrue(s.actions.isVisible())

    def test_discard_reply_after_new_image(self):
        s = self.s
        s.example()
        anchor = s.scene.snap()
        s.load_photo(Path(__file__).parent / "docs" / "guide.png")
        s.result(anchor, dict(observation="stale", x=400, y=440), None)
        self.assertIsNone(s.scene.marker)
        self.assertNotIn("stale", s.message.text())

    def test_camera_corner_correction(self):
        s = self.s
        s.example()
        s.calibrate()
        s.click_at(0.1, 0.2)
        self.assertTrue(s.undo_pick.isVisible())
        s.undo_corner()
        self.assertFalse(s.picks)
        self.assertFalse(s.undo_pick.isVisible())

    def test_device_check_stops_before_disassembly(self):
        plan = Walkthrough("吸尘器换电池")
        for i in range(3):
            t = plan.explain(dict(x=500, y=600, visible=True, action="unsafe"))
            self.assertNotIn("unsafe", t)
        self.assertTrue(plan.finished())
        self.assertFalse(plan.has_target(dict(x=2, y=2, visible=True)))
