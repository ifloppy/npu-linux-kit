# SPDX-License-Identifier: AGPL-3.0-or-later
"""CPU-only GUI smoke test. Never request capture or open output devices."""
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["NPU_KIT_CPU_ONLY"] = "1"
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"camera"))

from gui import QApplication, Window
from gaze import Gaze
import numpy as np


def main():
    with tempfile.TemporaryDirectory() as config:
        os.environ["XDG_CONFIG_HOME"] = config
        app = QApplication([])
        window = Window()
        assert window.mode.currentData() == "cpu"
        assert not window.mic.button.isEnabled()
        window.device.setCurrentIndex(window.device.findData("demo"))
        assert window.device.currentData()=="demo"
        window.show()
        window.toggle()
        def wait(predicate):
            deadline=time.monotonic()+20
            while not predicate() and time.monotonic()<deadline:
                app.processEvents()
                time.sleep(.01)
            assert predicate(), window.status.text()
        try:
            wait(lambda: window.stream is None or "FPS" in window.status.text())
            assert window.stream and window.shown
            window.controls[0][1].setValue(12)
            assert window.stream.params[0]==12
        finally:
            window.close()
            wait(lambda:window.stream is None)
        from tray import Tray
        window.quitting = False
        window.tray = tray = Tray(window)
        assert window.device.currentData() == "demo"
        tray.share.trigger()
        try:
            wait(lambda: window.meeting.pixmap() and not window.meeting.pixmap().isNull())
            assert not window.stream.output and not window.isVisible()
            tray.show()
            window.close()
            assert window.meeting.isVisible() and window.stream
        finally:
            window.meeting.close()
            wait(lambda: window.stream is None)
            tray.item.hide()
        gaze = Gaze()
        try:
            frame=np.zeros((360,640,3),np.uint8)
            np.testing.assert_array_equal(gaze.apply(frame,60),frame)
        finally:
            gaze.close()
        print("CPU preview, settings, shutdown and gaze model OK")


if __name__=="__main__":
    main()
