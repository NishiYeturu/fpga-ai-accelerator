# Signal scope with anomaly detection for Basys 3

> **Board setup.** For hardware, run `vivado -mode batch -source build.tcl` from this directory in a Vivado shell. The software preview works without a build.


Use just the board and a Micro-USB data cable. The Anomalies tab opens with a sine wave containing a spike. The upper trace shows the capture. The lower trace compares each sample with the median at the same point across all eight cycles. The shaded region marks samples 232–234 in the default test.

![CPU preview of a spike in the fourth cycle](anomaly_preview.png)

## Run the scope on Windows

1. Close any earlier scope or classifier using the serial port. Extract the whole folder if you downloaded the archive. Leave all headers, including JXADC, empty.
2. Connect the board at **PROG** and switch it on. In Vivado Hardware Manager, choose **Open Target → Auto Connect**. Right-click **xc7a35t_0 → Program Device**. Select **basys3_ai.bit** in the new build folder, leave the probes field empty and click **Program**. Tap the board's **Up** button once. This loads the new design over JTAG and leaves flash unchanged. Repeat after a power cycle.
3. Double-click **start.cmd**. You can use the CPU preview by itself. For the board, click **Connect FPGA**. The app checks both neural networks, trigger memory, UART RX and the FFT. The previous scope bitstream lacks the new commands.
4. Confirm **FPGA** and your COM port at the top. In **Anomalies** expect **Spike**, **FPGA · 1656 clocks**, and **LD15 + LD1** lit. LD15 means that the FPGA has a result. The second LED identifies the winning class. Hold **Down** to see the last cycle count in binary. The LEDs retain the most recent inference until reset or another inference.
5. Try **Clean sine**, then **Missing pulse**. Move **Event position** from cycle 3 to cycle 6. The shaded region should move while the diagnosis stays the same. Try **Blind test** to hide a randomly selected test, then click **Reveal input**. **Hold on fault** pauses after a fault prediction. **Run** resumes and **Single** grabs one record.

The launcher uses the bundled Vivado 2025.2 Python at its configured Windows path or falls back to Python 3.10+ with Tk on PATH. The viewer requires no extra Python packages. With the viewer closed, double-click **test.cmd** for a printed board check. If Windows reports a busy port, close other serial clients. If the board times out, check the bitstream and cable, tap **Up** and reconnect. With more than one board, specify the port from PowerShell, for example `.\start.cmd --port COM3`.

## What to look for

| Test signal | Model result | LED with LD15 | What to check |
| --- | --- | --- | --- |
| Clean sine or clean square | Normal | LD0 | A flat error trace |
| Spike | Spike | LD1 | Three samples jump near the top of the scale |
| Missing pulse | Missing pulse | LD2 | A high pulse is absent for 32 samples |
| Excess noise | Excess noise | LD3 | A band of errors across the record. Try the four noise patterns. |
| Clipping | Clipping | LD4 | Flattened peaks in every cycle. The error trace can be zero because the distortion repeats. |
| Timing shift | Timing shift | LD5 | One square pulse is delayed ten samples, or 52 µs. The two error peaks have opposite signs. |

Each internal test is a digital sequence of 512 codes, with 64 samples per cycle at 192.31 kS/s. Displayed volts are nominal equivalents. These tests do not put a signal on a pin. The dashed trace shows the median cycle where it differs from the capture. The graph highlights local differences above 19% of the median cycle's swing for isolated faults. For clipping it marks flat regions near the extremes. These overlays help locate events after classification. They are separate from the network's decision.

**Export CSV** saves a snapshot with 512 rows. It includes time from the first sample, raw 12-bit code, nominal voltage, cycle median, signed error, marked samples, acquisition settings, backend, prediction, inference clocks and six uncalibrated scores. It refuses to overwrite a file. Exporting a blind test saves its true input as well.

The [waveform and trigger guide](trigger.md) covers the live UART line and edge triggers. The [spectrum guide](spectrum.md) covers the laptop FFT. Switching between those two tabs reuses the same capture when paused. Entering or leaving Anomalies requests a new record with its own settings.

## What runs where

1. The FPGA generates the requested test pattern or captures an external input. It sends 512 samples to the PC over 1 Mbaud UART.
2. Python computes 64 integer features from those samples and the expected period. They describe the cycle shape, error sizes, durations and the strongest positive and negative differences in 16 consecutive blocks.
3. The FPGA receives only the feature vector for inference. Its 4×4 multiply-accumulate array runs a 64-input, 32-hidden-unit network with six active outputs. The same hardware uses a separate weight bank for the [waveform classifier](training.md). The anomaly network receives no selected fault, variation or expected label.
4. Python compares all ten returned words, including four padding words, with the frozen integer model. A mismatch stops the capture. In preview Python does both generation and inference.

At 100 MHz, 1,656 clocks equal 16.56 µs for inference alone. This excludes capture, USB, preprocessing, verification and drawing. Acquisitions have gaps. A brief fault between records can be missed.

## Limits and external signals

This is a supervised classifier for five kinds of faults on periodic signals. Other problems can be assigned a familiar label. **Normal** does not guarantee that a circuit is healthy. The model assumes a known integer number of samples per cycle. Drift, a wrong period, legitimate changes in pulse width or multiple simultaneous faults can mislead it.

Leave **External · XADC** off for these exercises. The optional external mode is experimental and has not been verified on a physical signal. It uses the bare unipolar VAUX6 input, with nominal 0–1 V measurement range and no added attenuation, isolation, input protection or anti-alias filtering. Never connect mains, negative voltages, 3.3 V or 5 V directly. A floating input can give meaningless results. Use only a suitably conditioned, verified low-voltage signal.

Anomalies uses 192.31 kS/s and accepts an expected period of 32–96 samples. The control shows the corresponding frequency. A median cycle with under 200 codes of swing gives **No result**. This guard cannot detect every unsuitable signal.

## Training and checks

The model was trained on 6,600 generated traces, balanced across six labels. Both layers were trained with Adam, then quantized for integer inference. All training periods were even, from 32 to 96 samples. Tests use separate random seeds and odd periods from 33 to 95. The stress set includes smaller faults, milder clipping and more background noise.

| Synthetic evaluation | Correct | After removing repeated feature vectors and any seen in prior sets |
| --- | --- | --- |
| Standard | 2,397 / 2,400 | 2,079 / 2,081 |
| Stress | 2,353 / 2,400 | 2,139 / 2,186 |

All three standard misses were clipping classified as normal. The [confusion matrices](fault_results.txt) include all classes. These numbers measure synthetic data with known periods. They do not establish real-world accuracy.

* Run `.\start.cmd --self-test` for offline Python checks. Run `python -B verification/check_viewer.py` on a desktop with Tk to exercise the controls and CSV exports with a simulated board.
* To reproduce training with NumPy installed, run `python -B train_fault.py --out fresh_model` from this folder. Pick a new directory. The supplied JSON and both memory files reproduced byte for byte on this system. Changed weights require matching host and FPGA files and a fresh bitstream.
* To rebuild with Vivado on PATH, run `vivado -mode batch -source build.tcl`. The script writes a new timestamped build directory. The design targets xc7a35tcpg236-1 and met 100 MHz in Vivado 2025.2 with +1.248 ns setup and +0.015 ns hold slack. All 2,633 routable nets were routed. Utilization was 1,100 LUTs, 1,303 registers, 17 DSPs, 2.5 block RAM tiles and one XADC. DRC reported DSP pipeline advisories.
* The [verification notes](verification/README.md) cover all 18 post-synthesis simulation groups, 25,600 sample comparisons and 450 raw score comparisons. The optional XSim bench compiled but failed at elaboration. The reported simulation used an independent clock-edge simulator for the synthesized design. The new bitstream still needs a physical board check.
