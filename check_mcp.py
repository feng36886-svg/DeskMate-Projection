"""Exercise stdio → local IPC → synthetic view, without opening a webcam."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys


def host():
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    import time
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    from app import Desk
    import tempfile

    app = QApplication([])
    with tempfile.TemporaryDirectory() as tmp:
        w = Desk(tmp)
        w.open_eye()
        eye = w.eye
        img = QImage(800, 600, QImage.Format_RGB32)
        img.fill(0xFF126476)
        eye.load_still(img)
        eye.link.start()
        eye.scene.shared_until = time.monotonic() + 25
        QTimer.singleShot(26000, app.quit)
        print("ready", flush=True)
        app.exec()


async def client():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=[str(Path(__file__).with_name("eye_mcp.py"))]
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as s:
        await s.initialize()
        tools = (await s.list_tools()).tools
        print("tools", [t.name for t in tools])
        assert len(tools) == 4
        view = await s.call_tool("desk_look", {})
        assert not view.isError, view.content[0].text
        assert view.content[1].type == "image"
        frame = json.loads(view.content[0].text)
        args = dict(frame_id=frame["frame_id"], x=500, y=500, label="check", note="inspect")
        mark = await s.call_tool("desk_point", args)
        assert not mark.isError, mark.content[0].text
        assert (await s.call_tool("desk_point", args)).isError
        view = await s.call_tool("desk_look", {})
        args["frame_id"] = json.loads(view.content[0].text)["frame_id"]
        detail = await s.call_tool("desk_closer", args)
        assert not detail.isError and detail.content[1].type == "image"
        assert not (await s.call_tool("desk_clear", {})).isError
        print("MCP integration OK")


if __name__ == "__main__":
    if "--host" in sys.argv:
        host()
    else:
        proc = subprocess.Popen(
            [sys.executable, __file__, "--host"],
            stdout=subprocess.PIPE,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        try:
            if proc.stdout.readline().strip() != "ready":
                raise RuntimeError("Test host not ready")
            asyncio.run(client())
        finally:
            proc.terminate()
            proc.wait()
