# SPDX-License-Identifier: AGPL-3.0-or-later
"""Linux x86-64 V4L2 loopback output using bounded MMAP buffers."""
import fcntl
import mmap
import os
import struct
import cv2
import pipewire_camera

OUTPUT, MMAP = 2, 1
S_FMT, S_PARM = 0xc0d05605, 0xc0cc5616
REQBUFS, QUERYBUF = 0xc0145608, 0xc0585609
QBUF, DQBUF = 0xc058560f, 0xc0585611
STREAMON, STREAMOFF = 0x40045612, 0x40045613


class VirtualCamera:
    def _ctl(self, request, layout, *values):
        # Linux _IOC_SIZE gives the native structure size, including padding.
        data = bytearray((request >> 16) & 0x3fff)
        struct.pack_into(layout, data, 0, *values)
        fcntl.ioctl(self.fd, request, data)
        return data

    def __init__(self, width, height, fps, device):
        self.device = device
        self.publisher = None
        self.buffers = []
        self.queued = 0
        self.size = width * height * 2
        self.fd = os.open(device, os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
        try:
            fmt = self._ctl(S_FMT, "I4xII4sI", OUTPUT, width, height, b"YUYV", 1)
            if struct.unpack_from("II4s", fmt, 8) != (width, height, b"YUYV"):
                raise RuntimeError("Virtual camera does not accept requested YUYV format")
            self._ctl(S_PARM, "I8xII", OUTPUT, 1, max(1, round(fps)))
            req = self._ctl(REQBUFS, "III", 4, OUTPUT, MMAP)
            count = struct.unpack_from("I", req)[0]
            if not 2 <= count <= 4:
                raise RuntimeError("Unexpected loopback buffer count, close other camera apps")
            for i in range(count):
                buf = self._ctl(QUERYBUF, "II52xI", i, OUTPUT, MMAP)
                offset, length = struct.unpack_from("QI", buf, 64)
                if length < self.size:
                    raise RuntimeError("Loopback buffer too small")
                self.buffers.append(mmap.mmap(self.fd, length, offset=offset))
        except BaseException:
            self.close()
            raise

    def send(self, bgr):
        index = self.queued
        if index == len(self.buffers):
            try:
                buf = self._ctl(DQBUF, "II52xI", 0, OUTPUT, MMAP)
            except BlockingIOError:
                return
            index = struct.unpack_from("I", buf)[0]
        self.buffers[index][:self.size] = cv2.cvtColor(bgr, cv2.COLOR_BGR2YUV_YUY2).tobytes()
        self._ctl(QBUF, "IIIII40xI", index, OUTPUT, self.size, 0, 1, MMAP)
        if not self.queued:
            self._ctl(STREAMON, "I", OUTPUT)
            self.publisher = pipewire_camera.publish(self.device)
        self.queued = min(self.queued + 1, len(self.buffers))

    def close(self):
        if self.fd is None:
            return
        try:
            pipewire_camera.close(self.publisher)
            if self.queued:
                self._ctl(STREAMOFF, "I", OUTPUT)
        finally:
            for buf in self.buffers:
                buf.close()
            os.close(self.fd)
            self.fd = None
