# SPDX-License-Identifier: AGPL-3.0-or-later
import json
from features import MIC
import subprocess
from PySide6.QtCore import QProcess, Qt
from PySide6.QtWidgets import QWidget,QVBoxLayout,QLabel,QPushButton,QSlider,QComboBox


class MicPanel(QWidget):
    def __init__(self):
        super().__init__()
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self.read)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.error)
        layout = QVBoxLayout(self)
        layout.setSpacing(14)
        layout.addWidget(QLabel("输入麦克风"))
        self.device = QComboBox()
        layout.addWidget(self.device)
        self.refresh = QPushButton("刷新音频设备")
        self.refresh.clicked.connect(self.devices)
        layout.addWidget(self.refresh)
        self.level = QLabel()
        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(1,100)
        self.slider.valueChanged.connect(lambda v:self.level.setText(f"降噪强度    {v}%"))
        self.slider.setValue(85)
        layout.addWidget(self.level)
        layout.addWidget(self.slider)
        note = QLabel("NPU 频谱降噪  ·  48 kHz 单声道\n适用于风扇、空调等持续底噪。开启后，在会议软件里选择 NPU Mic。\n\n可单独使用，不会打开摄像头。")
        note.setWordWrap(True)
        note.setObjectName("sub")
        layout.addWidget(note)
        self.state = QLabel("麦克风未启动")
        self.state.setWordWrap(True)
        layout.addWidget(self.state)
        layout.addStretch()
        self.button = QPushButton("开启降噪麦克风")
        self.button.setObjectName("go")
        self.button.clicked.connect(self.toggle)
        layout.addWidget(self.button)
        if MIC:
            self.devices()
        else:
            self.state.setText("需要 AMD NPU 工具链、pactl 和 parec。请查看安装说明。")
            for control in (self.slider,self.device,self.refresh,self.button):
                control.setEnabled(False)

    def devices(self):
        old = self.device.currentData()
        self.device.clear()
        try:
            result = subprocess.check_output(["pactl","-f","json","list","sources"],timeout=2)
            for item in json.loads(result):
                if not item["name"].endswith(".monitor") and item["name"]!="npu_kit_mic":
                    self.device.addItem(item["description"],item["name"])
        except (OSError,ValueError,subprocess.SubprocessError):
            self.state.setText("无法连接 PipeWire 音频服务")
        self.device.addItem("模拟底噪 · 不打开麦克风","demo")
        index = self.device.findData(old) if old else 0
        self.device.setCurrentIndex(index if index >= 0 else self.device.findData("demo"))

    def toggle(self):
        if self.process.state() != QProcess.NotRunning:
            self.button.setEnabled(False)
            self.process.terminate()
            return
        self.last = ""
        for control in (self.slider,self.device,self.refresh):
            control.setEnabled(False)
        self.button.setText("停止降噪麦克风")
        self.state.setText("正在加载 NPU…")
        self.process.start("./npu-kit",["mic",self.device.currentData(),str(self.slider.value())])

    def read(self):
        msg = bytes(self.process.readAllStandardOutput()).decode(errors="replace").strip()
        if msg:
            self.last = msg.splitlines()[-1][:160]
            self.state.setText(self.last)

    def error(self, code):
        if code == QProcess.FailedToStart:
            self.last = self.process.errorString()
            self.finished(1)

    def finished(self, code):
        self.state.setText("麦克风已停止" if not code else self.last or "降噪进程已退出")
        self.button.setText("开启降噪麦克风")
        for control in (self.slider,self.device,self.refresh,self.button):
            control.setEnabled(True)

    def shutdown(self):
        if self.process.state() != QProcess.NotRunning:
            self.process.terminate()
            if not self.process.waitForFinished(3000):
                self.process.kill()
                self.process.waitForFinished(1000)
