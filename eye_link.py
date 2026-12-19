"""Current-user local IPC. No HTTP server, no remote camera activation."""

import json

from PySide6.QtCore import QTimer
from PySide6.QtNetwork import QLocalServer, QLocalSocket

NAME = "DeskMate-Eye-v1"


class EyeLink:
    def __init__(self, owner, handler):
        self.server = QLocalServer(owner)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self.accept)
        self.handler = handler
        self.clients = set()

    def start(self):
        if not self.server.listen(NAME):
            raise ValueError("无法打开助手接口，请检查是否已在另一窗口授权。")

    def stop(self):
        self.server.close()
        for c in list(self.clients):
            c.abort()

    def accept(self):
        while self.server.hasPendingConnections():
            c = self.server.nextPendingConnection()
            self.clients.add(c)
            c.setReadBufferSize(8193)
            c.readyRead.connect(lambda c=c: self.receive(c))
            c.disconnected.connect(lambda c=c: self.drop(c))
            timeout = QTimer(c)
            timeout.setSingleShot(True)
            timeout.timeout.connect(c.abort)
            timeout.start(3500)
            if c.bytesAvailable():
                self.receive(c)

    def drop(self, c):
        self.clients.discard(c)
        c.deleteLater()

    def receive(self, c):
        if c not in self.clients:
            return
        if c.bytesAvailable() > 8192:
            c.abort()
            return
        if not c.canReadLine():
            return
        try:
            req = json.loads(bytes(c.readLine()))
            response = self.handler(req)
        except ValueError as e:
            response = {"error": str(e)[:180]}
        except Exception:
            response = {"error": "无法处理请求。"}
        c.write(json.dumps(response, ensure_ascii=False).encode() + b"\n")
        c.disconnectFromServer()


def call(req):
    c = QLocalSocket()
    c.connectToServer(NAME)
    if not c.waitForConnected(1600):
        raise ValueError("请在 DeskMate 的「现场助手」里打开画面并点击「授权助手」。")
    c.write(json.dumps(req, ensure_ascii=False).encode() + b"\n")
    c.flush()
    data = bytearray()
    while not data.endswith(b"\n"):
        if not c.bytesAvailable() and not c.waitForReadyRead(3500) and not c.bytesAvailable():
            raise ValueError("助手连接已结束，请检查授权。")
        data.extend(c.readAll().data())
        if len(data) > 4_000_000:
            raise ValueError("返回画面过大。")
    result = json.loads(data)
    if result.get("error"):
        raise ValueError(result["error"])
    return result
