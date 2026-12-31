# SPDX-License-Identifier: AGPL-3.0-or-later
"""KDE tray control for the same capture workers as the settings panel."""
from pathlib import Path
import os
from features import MIC
from PySide6.QtCore import QProcess, QStandardPaths, Qt, QTimer, QLockFile
from PySide6.QtGui import QIcon, QPainter, QColor, QPixmap, QPen
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon


def icon(video, audio):
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(QPen(QColor("#c6d5df"), 3))
    p.setBrush(QColor("#152337"))
    p.drawRoundedRect(4, 10, 56, 44, 12, 12)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#49ebc3" if video else "#9aabba"))
    p.drawEllipse(10, 21, 22, 22)
    p.setBrush(QColor("#152337"))
    p.drawEllipse(16, 27, 10, 10)
    p.setBrush(QColor("#ffb545" if audio else "#9aabba"))
    for x, h in [(37, 12), (43, 26), (49, 18)]:
        p.drawRoundedRect(x, 32-h//2, 4, h, 2, 2)
    p.end()
    return QIcon(pix)


class Tray:
    def __init__(self, window):
        self.w = w = window
        self.item = QSystemTrayIcon(w)
        self.menu = m = QMenu()
        self.item.setContextMenu(m)
        self.item.activated.connect(self.activate)
        self.video = m.addAction("虚拟摄像头")
        self.meeting_browser = m.addAction("Firefox 会议窗口", self.open_meeting)
        self.browser = m.addAction("Firefox 本地测试", self.browser_test)
        self.share = m.addAction("会议画面窗口")
        self.share.triggered.connect(self.toggle_share)
        self.share.setCheckable(True)
        self.audio = m.addAction("降噪麦克风")
        for a in (self.video,self.audio):
            a.setCheckable(True)
        self.video.triggered.connect(self.set_video)
        self.audio.triggered.connect(self.set_audio)
        self.both = m.addAction("全部开启",self.start_all)
        self.stop = m.addAction("全部关闭",self.stop_all)
        m.addSeparator()
        self.inputs = []
        for title, combo in (("视频源",w.device),("麦克风输入",w.mic.device),("画面效果",w.mode)):
            sub = m.addMenu(title)
            self.inputs.append((sub,combo))
            self.populate(sub,combo)
            combo.currentIndexChanged.connect(self.sync)
        self.refresh = m.addAction("刷新设备", self.refresh_inputs)
        self.gaze = m.addAction("视线校正")
        self.gaze.setCheckable(True)
        self.gaze.triggered.connect(w.contact.setChecked)
        w.contact.toggled.connect(self.sync)
        m.addSeparator()
        m.addAction("打开控制面板",self.show)
        self.auto = m.addAction("登录时仅启动托盘")
        self.auto.setCheckable(True)
        self.path = Path(QStandardPaths.writableLocation(QStandardPaths.ConfigLocation)) / "autostart/npu-linux-kit-tray.desktop"
        self.auto.setChecked(self.path.exists())
        self.auto.triggered.connect(self.autostart)
        m.addAction("停止并退出",self.quit)
        w.mic.process.stateChanged.connect(self.sync)
        w.mic.process.finished.connect(self.mic_done)
        w.mic.process.errorOccurred.connect(self.sync)
        w.refresh.clicked.connect(self.rebuild)
        w.mic.refresh.clicked.connect(self.rebuild)
        m.aboutToShow.connect(self.sync)
        self.sync()
        self.item.show()

    def populate(self,menu,combo):
        menu.clear()
        for i in range(combo.count()):
            a=menu.addAction(combo.itemText(i))
            a.setCheckable(True)
            a.triggered.connect(lambda checked=False,c=combo,n=i:c.setCurrentIndex(n))

    def rebuild(self):
        for menu,combo in self.inputs:
            self.populate(menu,combo)
        self.sync()

    def refresh_inputs(self):
        if self.w.device.isEnabled():
            self.w.devices()
        if self.w.mic.device.isEnabled():
            self.w.mic.devices()
        self.rebuild()

    def sync(self,*_):
        w=self.w
        stream=w.stream
        video=bool(stream)
        audio=w.mic.process.state()!=QProcess.NotRunning
        label="虚拟摄像头" if not video or stream.output else "仅预览（点击停止）"
        self.video.setText(label)
        self.video.setChecked(video)
        self.meeting_browser.setEnabled(bool(stream and stream.output and w.go.isEnabled()))
        self.browser.setEnabled(bool(stream and stream.output and w.go.isEnabled()))
        self.share.setChecked(w.meeting.isVisible())
        self.share.setEnabled(w.go.isEnabled())
        self.audio.setChecked(audio)
        self.video.setEnabled(w.go.isEnabled())
        self.audio.setEnabled(w.mic.button.isEnabled())
        self.both.setEnabled(MIC and not (video and audio) and w.go.isEnabled() and w.mic.button.isEnabled())
        self.stop.setEnabled(video or audio)
        self.gaze.setChecked(w.contact.isChecked())
        for menu,combo in self.inputs:
            menu.setEnabled(combo.isEnabled())
            for i,a in enumerate(menu.actions()):
                a.setChecked(i==combo.currentIndex())
        self.refresh.setEnabled(not video or not audio)
        self.item.setIcon(icon(video,audio))
        cam=w.device.currentText() if video else "关"
        mic=w.mic.device.currentText() if audio else "关"
        self.item.setToolTip(f"NPU Camera\n{label} · {cam}\n麦克风 · {mic}")
        if not w.isVisible() and not w.quitting:
            w.save_settings()

    def open_meeting(self):
        launcher = Path(__file__).resolve().parents[1] / "npu-kit"
        ok, _ = QProcess.startDetached(str(launcher), ["meeting"])
        if not ok:
            self.notify("无法启动会议窗口，请在终端运行 npu-kit meeting")

    def browser_test(self):
        launcher = Path(__file__).resolve().parents[1] / "npu-kit"
        ok, _ = QProcess.startDetached(str(launcher), ["browser-test"])
        if not ok:
            self.notify("无法启动测试，请在终端运行 npu-kit browser-test")

    def set_video(self,on):
        w=self.w
        if bool(w.stream)!=on and w.go.isEnabled():
            if on:
                w.virtual.setChecked(True)
            w.toggle()
        self.sync()

    def toggle_share(self, on):
        w = self.w
        if not on:
            w.meeting.close()
            return
        w.meeting.show()
        w.timer.start()
        if w.stream:
            w.stream.preview = True
        else:
            w.virtual.setChecked(False)
            w.toggle()
        self.sync()

    def set_audio(self,on):
        mic=self.w.mic
        if (mic.process.state()!=QProcess.NotRunning)!=on and mic.button.isEnabled():
            mic.toggle()
        self.sync()

    def start_all(self):
        self.set_video(True)
        self.set_audio(True)

    def stop_all(self):
        self.set_audio(False)
        self.set_video(False)

    def notify(self,msg):
        self.item.showMessage("NPU Camera",msg,QSystemTrayIcon.Warning,5000)

    def mic_done(self,code):
        if code and not self.w.quitting:
            self.notify(self.w.mic.state.text())
        QTimer.singleShot(0,self.sync)

    def show(self):
        self.w.showNormal()
        self.w.raise_()
        self.w.activateWindow()

    def activate(self,reason):
        if reason==QSystemTrayIcon.Trigger:
            self.show()

    def autostart(self,on):
        try:
            if on:
                self.path.parent.mkdir(parents=True,exist_ok=True)
                self.path.write_text("[Desktop Entry]\nType=Application\nName=NPU Camera Tray\n"
                    f'Exec="{Path(__file__).resolve().parents[1]}/npu-kit" tray\nIcon=camera-web\nTerminal=false\n')
            else:
                self.path.unlink(missing_ok=True)
        except OSError as e:
            self.notify(str(e))
        self.auto.setChecked(self.path.exists())

    def quit(self):
        self.w.quitting=True
        self.w.close()


def run(window_class, hidden):
    app=QApplication.instance()
    app.setApplicationName("NPU Camera")
    app.setWindowIcon(icon(False,False))
    # Only allow another invocation to reveal the panel, never to open devices.
    name=os.path.join(QStandardPaths.writableLocation(QStandardPaths.RuntimeLocation),"npu-kit-panel")
    lock=QLockFile(name+".lock")
    if not lock.tryLock(0):
        if not hidden:
            client=QLocalSocket()
            client.connectToServer(name)
            if client.waitForConnected(1500):
                client.disconnectFromServer()
        return 0
    server=QLocalServer()
    server.setSocketOptions(QLocalServer.UserAccessOption)
    server.removeServer(name)
    if not server.listen(name):
        raise RuntimeError(server.errorString())
    w=window_class()
    if QSystemTrayIcon.isSystemTrayAvailable():
        app.setQuitOnLastWindowClosed(False)
        w.tray=Tray(w)
    def reveal():
        peer=server.nextPendingConnection()
        if peer:
            peer.close()
            peer.deleteLater()
        if w.tray:
            w.tray.show()
        else:
            w.showNormal()
    server.newConnection.connect(reveal)
    if not hidden or not w.tray:
        w.show()
    return app.exec()
