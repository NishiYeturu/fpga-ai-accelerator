# Signal scope for the Basys 3

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


Use the existing 4 × 4 INT8 array to recognize sine, square, triangle and sawtooth waves. The built-in tests run with only the USB programming cable. A physical analog signal is optional and requires a suitable input circuit.

![Viewer in CPU preview mode](scope_preview.png)

## First run on Windows

1. Extract the ZIP if you downloaded it. Keep the files together. Open **start.cmd** to see the CPU preview. It uses the Python bundled with Vivado 2025.2, or a Windows Python 3.10+ installation with Tk. No packages are needed for the viewer.
2. Choose each demo under **Input**. The app estimates the period from the samples. At the default 192.31 kS/s, the sine demo should read about 3.005 kHz and 0.586 V peak to peak. Demo voltages represent digital codes. No voltage is applied to a pin.
3. To test hardware, leave the analog header empty. Close other programs using the board's serial port. In Vivado Hardware Manager choose **Open Target → Auto Connect**. Right-click **xc7a35t_0**, choose **Program Device**, select **basys3_scope.bit** and leave probes blank. Program the FPGA and tap the black Up button. This changes the active design until power-off or another JTAG download. It leaves the flash untouched.
4. Click **Connect FPGA**. The viewer checks 2,048 samples and all 40 neural scores before showing the COM port. Check that the heading shows **FPGA** and the actual COM port. If it still shows **CPU preview**, the board is not in use. The optional **test.cmd** runs the same USB checks in a console when the viewer is disconnected.
5. Select **Demo · Triangle**. A triangle and LED 2 should appear. Try the other shapes. LED 0 corresponds to sine, LED 1 to square and LED 3 to sawtooth. LD15 indicates a prior valid inference. The LEDs keep their last prediction when the host skips an unclassifiable record. Holding Down shows the last inference cycle count in binary.

If several boards are connected, use `start.cmd --list` from the project folder in PowerShell or Command Prompt to identify the port. In PowerShell use `.\start.cmd --port COM3` with your actual port number. The serial link runs at 1,000,000 baud, 8N1. Reload the previous digit bitstream before using the old digit demo.

## Read the trace

| Control | Effect |
|---|---|
| Pause / Run or Space | Freeze the display or request repeated captures. There are gaps between records. |
| Single | Fetch one new record and hold it. |
| Sample rate | Change the time between samples. Internal demos always repeat every 64 retained samples, so their displayed frequency changes too. External signals have their own frequency. |
| Time per division | Zoom horizontally within the current capture. Choose Full to see the first through last samples. The horizontal axis starts at the left edge of the viewport. |
| Voltage per division | Zoom vertically around the record mean. Increasing magnification can hide the peaks. |
| Trigger edge | Align the selected crossing about two divisions from the left. Click or drag on the trace to set a level. Auto level restores the midpoint. |
| Hover | Show the time and nominal voltage of the closest displayed sample. |
| Export CSV | Save all 512 codes with times, nominal volts, source, backend, measurements and model result. A new file name preserves earlier captures. |

**TRIG** means the viewer found a crossing with enough surrounding data. **FREE** means it shows the beginning of the record. Triggering shifts the display after acquisition. The FPGA captures on request. Measurements always use the full record. Time per division changes the view only.

**Scatter** estimates how much the cycles differ after aligning and resampling them. It is the RMS residual divided by the robust peak-to-peak span. Noise, jitter and imperfect edge alignment can all raise it. Amber flags above 8% are a visual cue. **NEAR RAIL** flags samples within two counts of either limit. Neither indicator diagnoses a particular fault.

## What happens to a signal

1. **Acquisition.** The FPGA stores 512 consecutive retained 12-bit samples in block RAM. It either generates a digital pattern or reads VAUX6. The host downloads the record over serial.
2. **Measurement.** Python estimates period from crossings at 35%, 50% and 65% of the central voltage span. It fits the crossing times against cycle number on both slopes and takes the median of consistent estimates. It reports frequency, period, measured peak to peak, total RMS including DC, and mean.
3. **Preprocessing.** The host aligns complete periods, resamples them to 64 samples, averages and maps the central amplitude span to integers 0–16. Only the resulting waveform enters the classifier. The input selection and frequency are never passed to the neural engine. It skips weak, irregular or insufficiently sampled waveforms.
4. **Inference.** The FPGA executes 32 signed, phase-shifted harmonic filters, a quantized activation and the learned output layer on the earlier digit engine with new ROM contents. It chooses the largest score. Four outputs are active and six are unused. The 1,656 cycles at 100 MHz (16.56 µs) cover inference alone. Capture, serial transfer, host processing and rendering take additional time.

For external signals, aim for at least three full cycles with 32–140 samples per period. Pick a rate high enough to preserve the waveform's harmonics. Low swing below about 10 mV, too few crossings, fewer than 16 samples per period or inconsistent cycles can produce **Unclassified**. A stable unfamiliar waveform may still receive one of the four labels. The classifier is experimental.

## External input limits

**Leave JXADC disconnected for the first test.** The board has no protected oscilloscope probe input. The configured XADC has a nominal unipolar differential full scale of **0–1 V**. Never connect a 3.3 V or 5 V logic line, a negative-going waveform, a power rail, mains, or an unknown source directly. Do not use this board to probe hazardous voltages. Digital test results cannot validate the analog input.

External mode selects the dedicated VAUX6 pair on JXADC. Before using it, verify the source, attenuation, buffering, bias, common-mode limits, protection, grounding and anti-alias filtering with appropriate equipment. A floating input has no useful interpretation. The nominal conversion is code / 4096 volts at unity gain. There is no calibration or probe compensation.

The design uses a nominal 20 MHz ADC clock, 26 clocks per conversion and retained-sample strides of 1, 4, 16, 64 or 256. The top rate is approximately 769.23 kS/s. Lower rates discard samples. They do not filter out higher frequencies. Aliasing can give a convincing but false reading. The maximum sample rate is not a measured analog bandwidth.

## Verification and reproduction

- In PowerShell, run `.\start.cmd --self-test` to check the host without opening a port. This includes 800 synthetic 512-sample captures with random frequency, phase, gain, bias, light noise and square-wave duty. The included run got 800/800 shapes with a maximum absolute relative period error of 0.273% or less. This describes the generated tests only.
- See [training.md](training.md) for the model and held-out tests and [verification/README.md](verification/README.md) for FPGA simulation. The synthesized-primitive checker verified digital UART traffic and used a stub for the ADC. XSim compiled the RTL with xvlog but its generated-C compiler failed. The physical board and external analog signal path have not been validated in this build session.
- From this folder in a Vivado 2025.2 shell, run `vivado -mode batch -source build.tcl`. A fresh timestamped folder contains the bitstream, reports and checkpoints. The target is xc7a35tcpg236-1. The packaged build met 100 MHz timing with +0.696 ns setup and +0.032 ns hold slack. All 2,362 routable nets routed. Usage was 896 LUTs, 1,214 flip-flops, 17 DSPs, 1.5 block RAM tiles and one XADC. DRC reported one DPIP-1 and 17 DPOP-2 pipeline advisories and no critical warnings or errors.

## Packet format

All commands are stop-and-wait. Every frame ends with the XOR of all preceding bytes. Integers are little-endian. Header bytes below are hexadecimal.

| Operation | Request | Reply |
|---|---|---|
| Capture | C5, source ID, rate ID, XOR | 5C, source ID, rate ID, 512 unsigned 16-bit codes, XOR |
| Inference | E1, 64 normalized bytes, XOR | 61, 16-bit cycle count, label, 10 signed 32-bit scores, XOR |

Source 0 selects XADC. Sources 1–4 select sine, square, triangle and rising sawtooth. Rate IDs 0–4 select strides of 1 through 256 by powers of four. Malformed requests are discarded.

## Hardware references

- [Digilent Basys 3 schematic](https://digilent.com/reference/_media/reference/programmable-logic/basys-3/basys-3_sch.pdf)
- [Digilent master pin constraints](https://github.com/Digilent/digilent-xdc/blob/master/Basys-3-Master.xdc)
- [AMD UG480 analog input range](https://docs.amd.com/r/en-US/ug480_7Series_XADC/Analog-Inputs) and [ADC transfer function](https://docs.amd.com/r/en-US/ug480_7Series_XADC/ADC-Transfer-Functions)
- [AMD UG480 continuous sampling](https://docs.amd.com/r/en-US/ug480_7Series_XADC/Continuous-Sampling)
