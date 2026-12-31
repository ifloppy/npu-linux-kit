# NPU Camera for Linux

[中文使用说明](使用说明.md) · [Upstream documentation](UPSTREAM.md) · [License](LICENSE)

Linux x86-64 桌面摄像头特效与虚拟麦克风。这个分支在 [Scottcjn/npu-linux-kit](https://github.com/Scottcjn/npu-linux-kit) 基础上加入了中文 Qt 控制面板、托盘、摄像头切换、可调背景虚化、视线校正和可选 AMD XDNA2 加速。启动面板或托盘不会自动开始采集。

## 安装 / Quick start

Install Git, curl, [uv](https://docs.astral.sh/uv/), v4l-utils, PortAudio and the Qt desktop runtime libraries (OpenGL, EGL, xkbcommon and XCB including xcb-cursor). Use a normal user account. Keep the checkout in place.

```bash
git clone https://github.com/ifloppy/npu-linux-kit.git
cd npu-linux-kit
./install.sh
./npu-kit gui
```

The default install uses a Python 3.12 virtual environment, CPU segmentation and blur, and optional CPU eye adjustment. Select the simulated video input to try it without a webcam. Use `./npu-kit tray` for background controls. The desktop entry and symlink in ~/.local/bin are optional (`--no-desktop`). To test without a display or camera, run `.venv/bin/python scripts/smoke.py`.

安装器会下载依赖、MODNet 和 MediaPipe 模型。模型和编译工具的下载地址与 SHA-256 见 [assets.tsv](scripts/assets.tsv)，请遵循各项目的许可。默认安装只提供 CPU 视频功能。选择动态测试图即可试用。升级前从托盘退出，执行 `git pull --ff-only` 后用原参数重跑安装器。

## AMD Ryzen AI / 可选 NPU

Tested locally on CachyOS with Ryzen AI 9 H 365 (XDNA2). Requires the amdxdna driver, read/write access to the accelerator, g++, unzip and a separately installed AMD Ryzen AI 1.9.0 Linux environment. AMD runtime binaries and compiled device caches are excluded. The installer expects this layout under /opt/ryzen-ai/1.9.0 or a custom root.

- xrt/bin/xrt-smi, xrt/lib and xrt/python with Python 3.12 pyxrt
- ryzenai/lib/libonnxruntime.so and ryzenai/include/onnxruntime/onnxruntime_cxx_api.h
- config/bf16.json and any required runtime dependencies

```bash
# export NPU_KIT_RYZEN_AI_ROOT=/path/to/runtime
./install.sh --npu
./npu-kit jobs
./npu-kit tray
```

首次编译可能需要数分钟。安装器会测试描边、模糊、音频降噪和 BF16 人像分割，并检查 XRT 任务计数。采集、解码、缩放、合成和视线校正仍使用 CPU。其他硬件尚未验证。可用 `NPU_KIT_CPU_ONLY=1 ./npu-kit gui` 临时关闭 NPU 选项。

## Virtual devices / 虚拟设备

- **NPU Camera** requires v4l2loopback for your running kernel and access to /dev/video10. After installing the module package, run `sudo bash scripts/setup-camera.sh` once per boot or append `--persist` for automatic module loading. Review any existing loopback configuration first. Start output in the tray before selecting the camera in another app.
- **NPU Mic** requires the NPU install, PipeWire with pipewire-pulse, pactl and parec. It creates a 48 kHz mono source using module-pipe-source while enabled. Choose a hardware input in the microphone tab. Run `./npu-kit mic-test` for a synthetic kernel test.
- 腾讯会议 Linux Flatpak 测试中虚拟摄像头黑屏，可尝试托盘的「会议画面窗口」配合窗口共享。详见[兼容性说明](使用说明.md#腾讯会议兼容性)。退出托盘会停止两路输出。

## Removal

Disable login startup from the tray, stop and quit, then remove the npu-kit symlink, npu-linux-kit.desktop from the user applications directory and the checkout. Optional settings live under ~/.config/npu-linux-kit. If you enabled persistence with the helper, remove only its npu-camera.conf files in /etc/modules-load.d and /etc/modprobe.d and reboot.

This fork retains the upstream AGPL-3.0-or-later license and [NOTICE](NOTICE). See [UPSTREAM.md](UPSTREAM.md) for the original project and its separate instructions.

### Firefox meetings

On Wayland, start virtual output and run `./npu-kit meeting` for a disposable, networked Firefox session with only the virtual camera and normal PulseAudio access. Paste the meeting URL in that window. This requires Firefox, bubblewrap, dbus-run-session and v4l-utils. For a network-isolated video test use `./npu-kit browser-test`. See [Firefox troubleshooting](使用说明.md#网页会议中摄像头消失) for the optional systemd hotplug helper.
