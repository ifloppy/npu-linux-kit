# SPDX-License-Identifier: AGPL-3.0-or-later
"""Qt camera controls. Capture, inference and virtual output run off the UI thread."""
import sys
from concurrent.futures import ThreadPoolExecutor
import subprocess
import time
from pathlib import Path
import cv2
import numpy as np
from PySide6.QtCore import Qt, QThread, Signal, QSettings, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QComboBox,
    QVBoxLayout, QHBoxLayout, QSlider, QCheckBox, QSizePolicy, QTabWidget)
from live import W, H, effect, bg
from ryzen_seg import RyzenSeg
from meter import Meter
from features import NPU, SEG
from mic_panel import MicPanel

MODES = [("背景虚化 · NPU 分割 256 + NPU 模糊", "ryzen"),
         ("背景虚化 · CPU 分割 + NPU 模糊", "blur"),
         ("背景虚化 · CPU", "cpu"), ("轮廓描边 · NPU", "edge"), ("原始画面", "raw")]


class MeetingView(QLabel):
    """Standalone, control-free video for a window share."""
    def __init__(self, owner):
        super().__init__(None)
        self.owner = owner
        self.setWindowTitle("NPU Camera · 会议画面")
        self.setStyleSheet("background: black")
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(320, 180)
        self.resize(960, 540)

    def closeEvent(self, event):
        super().closeEvent(event)
        self.clear()
        w = self.owner
        if w.stream and not w.stream.output and w.go.isEnabled():
            w.toggle()
        if not w.isVisible():
            w.timer.stop()
            if w.stream:
                w.stream.preview = False
                w.stream.latest = None
        if w.tray:
            QTimer.singleShot(0, w.tray.sync)


class Stream(QThread):
    error = Signal(str)
    stats = Signal(str)
    ready = Signal(str)
    metrics = Signal(str)

    def __init__(self, device, mode, output, settings):
        super().__init__()
        self.device, self.mode, self.output = device, mode, output
        self.params = settings
        self.latest = None
        self.preview = True
        self.worker = None
        self.mask = self.pending = self.pool = None
        self.index = 0
        self.gaze = None

    def process(self, frame):
        passes, every, mirror, _, strength = self.params
        if strength:
            if self.gaze is None:
                from gaze import Gaze
                self.gaze = Gaze()
            frame = self.gaze.apply(frame, strength)
        elif self.gaze:
            self.gaze.delta = None
            self.gaze.active = False
        if self.mode == "edge":
            out = self.edge(frame)
        elif self.mode == "raw":
            out = frame
        else:
            # Never queue stale frames. Have a mask for the first frame and then
            # let the previous mask cover the next inference in flight.
            if self.pending is not None and self.pending.done():
                self.mask = self.pending.result()
                self.pending = None
            if self.mask is None:
                self.mask = bg.modnet_mask(frame, W, H, self.seg)
            elif self.index % every == 0 and self.pending is None:
                self.pending = self.pool.submit(bg.modnet_mask, frame, W, H, self.seg)
            self.index += 1
            out = bg.composite(frame, W, H, self.mask, passes, self.mode != "cpu")
        return cv2.flip(out, 1) if mirror else out

    def run(self):
        cap = sink = None
        try:
            if self.output and not Path("/dev/video10").exists():
                raise RuntimeError("未找到 /dev/video10，请先加载 v4l2loopback。详见使用说明。")
            if self.mode == "ryzen":
                self.worker = RyzenSeg(256)
                if self.isInterruptionRequested():
                    return
                self.seg = ("ryzen", self.worker)
            elif self.mode in ("blur", "cpu"):
                self.seg = bg.load_seg(".local/modnet.onnx")
                if self.seg[0] != "onnx":
                    raise RuntimeError("MODNet 加载失败")
            elif self.mode == "edge":
                self.edge = effect("edge")
            self.pool = ThreadPoolExecutor(max_workers=1)
            self.process(np.zeros((H, W, 3), np.uint8))
            self.mask, self.index = None, 0
            if self.isInterruptionRequested():
                return
            target = self.params[3]
            negotiated = target
            if self.device != "demo":
                cap = cv2.VideoCapture(self.device, cv2.CAP_V4L2)
                if not cap.isOpened():
                    raise RuntimeError("无法打开摄像头，请检查连接和占用情况")
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, W)
                cap.set(cv2.CAP_PROP_FRAME_HEIGHT, H)
                cap.set(cv2.CAP_PROP_FPS, target)
                negotiated = cap.get(cv2.CAP_PROP_FPS) or target
                cap.set(cv2.CAP_PROP_BUFFERSIZE, 2)
            if self.output:
                from virtual_output import VirtualCamera
                sink = VirtualCamera(width=W, height=H, fps=min(target,negotiated), device="/dev/video10")
            self.ready.emit("虚拟摄像头输出中" if sink else "预览中")
            meter = Meter()
            t = time.monotonic()
            deadline = t
            count = 0
            while not self.isInterruptionRequested():
                start = time.monotonic()
                if cap is not None:
                    if target != self.params[3]:
                        target = self.params[3]
                        cap.set(cv2.CAP_PROP_FPS, target)
                        negotiated = cap.get(cv2.CAP_PROP_FPS) or target
                    ok, frame = cap.read()
                    if not ok:
                        raise RuntimeError("摄像头读取中断，请刷新设备")
                    if frame.shape[:2] != (H, W):
                        frame = cv2.resize(frame, (W, H))
                else:
                    frame = np.full((H, W, 3), (45, 32, 24), np.uint8)
                    for x in range(0, W, 64):
                        cv2.line(frame, (x, 0), (x, H), (86, 66, 54), 2)
                    cv2.circle(frame, (int(640+350*np.sin(start)), 360), 110, (190, 210, 48), -1)
                    cv2.putText(frame, "NPU Camera   /   TEST", (55, 650), 0, 1.3, (245, 245, 245), 2)
                out = self.process(frame)
                if sink:
                    sink.send(out)
                if self.preview:
                    self.latest = QImage(out.data, W, H, out.strides[0], QImage.Format_BGR888).copy()
                count += 1
                now = time.monotonic()
                if now-t >= 1:
                    info = f"720p  ·  {count/(now-t):.1f} FPS"
                    if cap is not None:
                        info += f"  ·  采集协商 {negotiated:.0f} FPS"
                    if self.params[4]:
                        info += "  ·  视线校正中" if self.gaze and self.gaze.active else "  ·  未校正"
                    self.stats.emit(info)
                    self.metrics.emit(meter.sample(self.worker.proc.pid if self.worker else None))
                    t, count = now, 0
                deadline = max(start, deadline) + 1/self.params[3]
                time.sleep(max(0, deadline - time.monotonic()))
        except Exception as exc:
            if not self.isInterruptionRequested():
                self.error.emit(str(exc)[:240])
        finally:
            if cap is not None:
                cap.release()
            if sink:
                sink.close()
            if self.pool:
                self.pool.shutdown(wait=True, cancel_futures=True)
            if self.worker:
                self.worker.close()
            if self.gaze:
                self.gaze.close()


class Window(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("NPU Camera")
        self.resize(1120, 780)
        self.store = QSettings("npu-linux-kit", "Camera")
        self.stream = None
        self.quitting = False
        self.tray = None
        self.meeting = MeetingView(self)
        self.setStyleSheet("""
        QWidget {background:#121820; color:#e7edf5; font:10.5pt "Noto Sans CJK SC";}
        QLabel#title {font-size:23px; font-weight:700;}
        QLabel#sub {color:#9baec3; font-size:13px;}
        QLabel#screen {background:#090e14; color:#8395a9; border-radius:14px;}
        QComboBox,QPushButton {background:#243141; padding:8px; border:1px solid #35465b; border-radius:7px;}
        QPushButton:hover,QComboBox:hover {border-color:#57dcca;}
        QComboBox:disabled,QPushButton:disabled,QLabel:disabled {color:#738398;}
        QPushButton#go {background:#64e3c3; color:#10251f; font-weight:700; padding:11px;}
        QCheckBox::indicator {width:15px; height:15px; border:1px solid #7691a2; border-radius:4px;}
        QCheckBox::indicator:checked {background:#64e3c3; border:2px solid #528978;}
        QSlider::groove:horizontal {height:5px; background:#344354; border-radius:2px;}
        QSlider::sub-page:horizontal {background:#64e3c3;}
        QSlider::handle:horizontal {width:15px; margin:-5px 0; border-radius:7px; background:#b0f1df;}
        """)
        root = QHBoxLayout(self)
        root.setContentsMargins(24,22,24,22)
        root.setSpacing(24)
        left = QVBoxLayout()
        root.addLayout(left, 1)
        title = QLabel("NPU Camera")
        title.setObjectName("title")
        left.addWidget(title)
        self.screen = QLabel("选择视频源后，点击「开始预览」")
        self.screen.setObjectName("screen")
        self.screen.setAlignment(Qt.AlignCenter)
        self.screen.setMinimumSize(420, 270)
        self.screen.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Expanding)
        left.addWidget(self.screen, 1)
        self.status = QLabel("就绪   ·   摄像头未启动")
        self.status.setWordWrap(True)
        self.status.setObjectName("sub")
        left.addWidget(self.status)
        panel = QWidget()
        panel.setMinimumWidth(330)
        root.addWidget(panel)
        tabs = QTabWidget()
        tabs.setFixedWidth(365)
        tabs.setStyleSheet("QTabBar::tab {border:0; padding:9px 23px; color:#93a9bd;} QTabBar::tab:selected {color:#64e3c3; border-bottom:2px solid #64e3c3;} QTabWidget::pane {border:0;}")
        self.mic = MicPanel()
        saved_mic = self.store.value("mic_device", "")
        if saved_mic:
            self.mic.device.setCurrentIndex(self.mic.device.findData(saved_mic) if self.mic.device.findData(saved_mic)>=0 else self.mic.device.findData("demo"))
        self.mic.slider.setValue(self.store.value("mic_strength",85,int))
        tabs.addTab(panel, "摄像头")
        tabs.addTab(self.mic, "麦克风")
        self.mic.process.started.connect(lambda: tabs.setTabText(1, "● 麦克风"))
        self.mic.process.finished.connect(lambda: tabs.setTabText(1, "麦克风"))
        root.removeWidget(panel)
        root.addWidget(tabs)
        right = QVBoxLayout(panel)
        right.setSpacing(8)
        row = QHBoxLayout()
        row.addWidget(QLabel("视频源"))
        row.addStretch()
        self.refresh = QPushButton("刷新")
        row.addWidget(self.refresh)
        right.addLayout(row)
        self.device = QComboBox()
        right.addWidget(self.device)
        self.devices()
        self.refresh.clicked.connect(self.devices)
        right.addWidget(QLabel("画面效果"))
        self.mode = QComboBox()
        for label, key in MODES:
            if key == "ryzen" and not SEG:
                continue
            if key in ("edge","blur") and not NPU:
                continue
            self.mode.addItem(label, key)
        self.mode.setCurrentIndex(max(0,self.mode.findData(self.store.value("mode","ryzen"))))
        right.addWidget(self.mode)
        self.controls = []
        for label, key, upper, default in [("虚化强度","passes",12,1),("分割间隔","interval",10,3)]:
            text = QLabel(label)
            slider = QSlider(Qt.Horizontal)
            slider.setRange(1,upper)
            slider.setValue(self.store.value(key,default,int))
            right.addWidget(text)
            right.addWidget(slider)
            self.controls.append((text,slider))
            slider.valueChanged.connect(self.update_params)
        limit = QHBoxLayout()
        limit.addWidget(QLabel("帧率上限"))
        self.fps = QComboBox()
        for value in (15, 20, 24, 30, 60):
            self.fps.addItem(f"{value} FPS",value)
        self.fps.setCurrentIndex(max(0,self.fps.findData(self.store.value("fps",30,int))))
        limit.addWidget(self.fps, 1)
        right.addLayout(limit)
        self.fps.currentIndexChanged.connect(self.update_params)
        self.contact = QCheckBox("视线校正 · CPU 实验功能")
        self.gaze_level = QSlider(Qt.Horizontal)
        self.gaze_level.setRange(1,100)
        self.gaze_level.setValue(self.store.value("gaze_level",55,int))
        self.gaze_level.setToolTip("仅微调双眼的注视方向，眨眼或大角度侧脸时跳过。")
        self.contact.setChecked(self.store.value("contact",False,bool))
        self.contact.toggled.connect(self.update_params)
        self.gaze_level.valueChanged.connect(self.update_params)
        right.addWidget(self.contact)
        right.addWidget(self.gaze_level)
        self.mirror = QCheckBox("水平镜像")
        self.mirror.setChecked(self.store.value("mirror",False,bool))
        self.mirror.toggled.connect(self.update_params)
        self.virtual = QCheckBox("输出到虚拟摄像头  /dev/video10")
        self.virtual.setToolTip('sudo modprobe v4l2loopback video_nr=10 card_label="NPU Camera" exclusive_caps=1 max_buffers=8')
        right.addWidget(self.mirror)
        right.addWidget(self.virtual)
        self.metrics = QLabel("CPU   —     ·     NPU   —")
        self.metrics.setToolTip("仅统计本程序。CPU 100% 表示一个逻辑核心。NPU 显示 XRT 任务完成速率，横线表示未读到计数。")
        self.metrics.setObjectName("sub")
        self.metrics.setMinimumHeight(52)
        right.addWidget(self.metrics)
        right.addStretch()
        self.go = QPushButton("开始预览")
        self.go.setObjectName("go")
        self.go.clicked.connect(self.toggle)
        right.addWidget(self.go)
        self.mode.currentIndexChanged.connect(self.update_params)
        self.update_params()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.paint_frame)
        self.timer.setInterval(12)

    def devices(self):
        old = self.device.currentData() or self.store.value("device", "")
        self.device.clear()
        cameras = subprocess.run(["./npu-kit","cameras"], capture_output=True, text=True)
        for line in cameras.stdout.splitlines():
            path, label = line.split(maxsplit=1)
            self.device.addItem(f"{label}  ·  {path}", path)
        self.device.addItem("动态测试图 · 不开启摄像头", "demo")
        index = self.device.findData(old) if old else 0
        self.device.setCurrentIndex(index if index >= 0 else self.device.findData("demo"))

    def update_params(self):
        passes, every = [s.value() for _,s in self.controls]
        self.controls[0][0].setText(f"虚化强度     {passes} / 12")
        self.controls[1][0].setText(f"人像分割     每 {every} 帧更新")
        for pair in self.controls:
            for w in pair:
                w.setEnabled(self.mode.currentData() not in ("edge","raw"))
        strength = self.gaze_level.value() if self.contact.isChecked() else 0
        self.gaze_level.setEnabled(self.contact.isChecked())
        self.contact.setText(f"视线校正 · CPU 实验功能   {strength}%")
        self.params = passes, every, self.mirror.isChecked(), self.fps.currentData(), strength
        if self.stream:
            self.stream.params = self.params

    def toggle(self):
        if self.stream:
            self.go.setEnabled(False)
            self.stream.requestInterruption()
            if self.tray:
                self.tray.sync()
            if self.stream.worker and self.stream.worker.proc.poll() is None:
                self.stream.worker.proc.terminate()
            return
        for w in (self.refresh,self.device,self.mode,self.virtual):
            w.setEnabled(False)
        self.fps.setEnabled(not self.virtual.isChecked())
        self.go.setText("停止")
        self.status.setText("正在加载处理模块…")
        self.failed = False
        self.stream = Stream(self.device.currentData(),self.mode.currentData(),
                             self.virtual.isChecked(),self.params)
        self.stream.ready.connect(self.status.setText)
        self.stream.metrics.connect(self.metrics.setText)
        self.stream.stats.connect(self.show_stats)
        self.stream.error.connect(self.show_error)
        self.stream.finished.connect(self.finished)
        self.stream.preview = self.isVisible() or self.meeting.isVisible()
        self.stream.start()
        if self.tray:
            self.tray.sync()

    def show_stats(self, stats):
        label = "虚拟输出" if self.virtual.isChecked() else "预览"
        self.status.setText(f"{label}    ·    {stats}    ·    {self.mode.currentText()}")

    def show_error(self, msg):
        self.failed = True
        self.status.setText(msg)
        if self.tray and not self.isVisible():
            self.tray.notify(msg)

    def paint_frame(self):
        if self.stream:
            image = self.stream.latest
            if image is not None and image is not getattr(self,"shown",None):
                self.shown = image
                pix = QPixmap.fromImage(image)
                for target in (self.screen, self.meeting):
                    if target.isVisible():
                        target.setPixmap(pix.scaled(target.size(), Qt.KeepAspectRatio,
                                                    Qt.SmoothTransformation))

    def finished(self):
        self.stream.wait()
        self.stream.deleteLater()
        self.stream = self.shown = None
        self.meeting.close()
        self.metrics.setText("CPU   —     ·     NPU   —")
        self.screen.setText("预览已停止")
        if not self.failed:
            self.status.setText("就绪   ·   摄像头未启动")
        self.go.setText("开始预览")
        for w in (self.refresh,self.device,self.mode,self.virtual,self.go,self.fps):
            w.setEnabled(True)
        if self.tray:
            self.tray.sync()
        if self.quitting:
            self.close()

    def showEvent(self, event):
        super().showEvent(event)
        self.timer.start()
        if self.stream:
            self.stream.preview = True

    def hideEvent(self, event):
        super().hideEvent(event)
        if self.meeting.isVisible():
            return
        self.timer.stop()
        if self.stream:
            self.stream.preview = False
            self.stream.latest = None
        self.shown = None
        self.screen.setText("选择视频源后，点击「开始预览」")

    def save_settings(self):
        if self.mic.device.currentData():
            self.store.setValue("mic_device",self.mic.device.currentData())
        self.store.setValue("mic_strength",self.mic.slider.value())
        self.store.setValue("contact", self.contact.isChecked())
        self.store.setValue("gaze_level", self.gaze_level.value())
        for key,val in zip(("passes","interval","mirror","fps"),self.params):
            self.store.setValue(key,val)
        self.store.setValue("mode",self.mode.currentData())
        if self.device.currentData():
            self.store.setValue("device",self.device.currentData())
        self.store.sync()

    def closeEvent(self, event):
        self.save_settings()
        if self.tray and not self.quitting:
            event.ignore()
            self.hide()
            if self.stream and not self.stream.output and not self.meeting.isVisible() and self.go.isEnabled():
                self.toggle()
            if (self.stream and self.stream.output) or self.tray.audio.isChecked():
                self.tray.item.showMessage("NPU Camera","虚拟输出仍在运行，右键托盘图标可全部关闭。")
            return
        self.quitting = True
        self.mic.shutdown()
        if self.stream:
            event.ignore()
            if self.go.isEnabled():
                self.toggle()
            return
        if self.tray:
            self.tray.item.hide()
            QApplication.quit()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    from tray import run
    sys.exit(run(Window, "--tray" in sys.argv))
