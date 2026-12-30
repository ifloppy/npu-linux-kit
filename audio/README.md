# NPU Mic

This fork adds an experimental 48 kHz mono S16LE source via PipeWire Pulse and module-pipe-source. Run `npu-kit gui` and select the microphone tab, or use `npu-kit mic-test` for a synthetic XRT and attenuation test. No physical input is opened by the test.

The XDNA kernel in suppress.cc computes a frequency-smoothed, asymmetric attack/release spectral gate and filters the complex spectrum. The host tracks noise power and performs the FFT and overlap-add. This is designed for steady background noise. It does not include speaker isolation or acoustic echo cancellation.
