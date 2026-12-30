# Basys 3 signal scope

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


This version adds a hardware edge trigger and uses the existing USB serial link as a real digital input. You can try every exercise below with only the Basys 3 and its USB data cable. Leave JXADC and the other headers empty.

## First capture on Windows

1. Close earlier scope and digit classifier windows so they release the serial port. If you downloaded the archive, extract it first.
2. Power the Basys 3 through its PROG Micro-USB connector. In Vivado Hardware Manager, open the target, right-click **xc7a35t_0** and choose **Program Device**. Select `basys3_trigger.bit` beside this guide. Leave the probes field blank. Click **Program** and tap the board's **Up** button once. This loads the FPGA over JTAG and leaves flash untouched.
3. Double-click `start.cmd`. **CPU preview** simulates the signal. Click **Connect FPGA**. The app checks four waveforms, the neural network, both pulse edges, timeout behavior and two incoming bytes. This release also verifies the sine and square spectra on the laptop. After a successful connection the header should show **FPGA** and the port, for example **COM3**.
4. Change **Input** to **UART · RX**. **Sent** and **Decoded** should both read **0x55**. Change **Send byte** to **0x41**, then click **Single** to capture once and hold. Expect **ASCII A** and **Match**.
5. Choose **Full** under **Time window**. Change **Pre-trigger history** from 25% to 75%. The amber start marker moves right, revealing extra history. Each change to the capture settings takes a fresh trace even while paused.

![Simulated UART trace in the desktop viewer](trigger_preview.png)

## How to read the bits

The laptop sends a test byte through the USB-to-UART bridge. The FPGA samples its synchronized RX line at 10 million samples per second. The first eligible high-to-low transition marks the start bit at time zero. Each 1 Mbaud bit lasts 1 µs and contains ten samples. Python votes on the three samples nearest each center, checks the start and stop bits and reconstructs the byte. ADC voltage measurements and neural classification are disabled in this mode.

For **0x41**, D0 and D6 are high. Their weights are 1 and 64, which add to 65, the ASCII code for **A**. UART sends the least significant bit first. Five preceding 0xFF frames give the FPGA enough history to fill the buffer. Their short low start bits are visible in the full view.

The FPGA sends all 512 samples back after each acquisition. There is dead time while it sends the record and the laptop requests the next one. This is a triggered snapshot of the board's RX pin. It measures digital transitions, with no access to analog voltage or USB bus waveforms.

## Try the trigger

Select **Waveform** at the top. Choose **Demo · Late pulse**, **192.31 kS/s**, **50%** history and **Rising**. The generator holds the signal low for 700 samples, then high for 12 samples. With only 512 memory locations, the oldest entries have already been overwritten when the pulse arrives. The FPGA keeps 256 earlier samples, the trigger sample and 255 subsequent samples. The expected pulse width is 12 × 5.2 µs = **62.4 µs**.

* Switch to **Falling**. The pulse should end at time zero.
* Click near 0.9 V, above the pulse. **TIMEOUT** means there was no matching edge by sample 1023. The board returns the last 512 samples and the time axis now starts from the oldest sample. Click **Auto level** to set the threshold from the last trace.
* Choose a periodic demo to use the waveform classifier. The PC estimates the period and normalizes the signal. While connected, the FPGA scores the four shapes with the integer neural network. The LEDs retain the most recent model result when switching to UART or pulse mode.
* **Export CSV** saves the whole record. The `time_s` column counts from the first sample. The `trigger_time_s` column is negative before a hit and empty on a timeout. For UART, read `logic`, `sent_byte` and `uart_byte`. The two byte fields use decimal values. Voltage columns stay empty for logic.

## Connection and safety

The launcher uses Vivado 2025.2's bundled Python when installed in the default AMDDesignTools location. Otherwise it uses Python 3.10+ with Tk on PATH. Normal operation requires no pip installs. Double-click `test.cmd` with the viewer closed for a printed board check. If several boards appear, use `start.cmd --port COM3` with the correct channel B port. If a check fails, confirm the new bitstream, use a direct USB data connection, tap Up and reconnect. A delay in the serial stimulus can cause a timeout or a byte mismatch.

**Keep analog input disconnected during these tests.** External mode uses the bare JXADC VAUX6 pair in unipolar mode, nominally 0–1 V. This design adds no input protection, attenuation, isolation or anti-alias filter. Never connect mains, negative voltages, 3.3 V or 5 V directly. Demo voltages are scaled digital codes. The displayed digital RX level does not specify a permissible analog input.

## Build and verification

From a PowerShell prompt in this folder, run `.\start.cmd --self-test` for offline tests. With Vivado on PATH, `vivado -mode batch -source build.tcl` rebuilds in a timestamped folder. The top module is `basys3_scope`. The included bitstream targets xc7a35tcpg236-1. The build checks setup and hold before writing the bitstream.

| Check | Included build |
| --- | --- |
| Vivado 2025.2 at 100 MHz | +1.269 ns worst setup slack, +0.036 ns worst hold slack |
| Routing | 2,741 of 2,741 routable nets routed |
| Resources | 1,152 LUTs, 1,268 flip-flops, 1.5 block RAM tiles, 17 DSPs and one XADC |
| DRC | DSP pipeline advisories, no errors |
| Post-synthesis simulation | 9,728 of 9,728 samples matched across 19 captures |

The [verification notes](verification/README.md) cover simulated serial timings, the synthetic ADC, test logs and reproduction steps. XSim failed during elaboration, so the recorded tests used an independent clock-edge simulator for the synthesized logic. The [model notes](training.md) describe the waveform classifier. The earlier board session demonstrated UART RX and a triggered pulse. The analog input still requires a separate hardware check.
