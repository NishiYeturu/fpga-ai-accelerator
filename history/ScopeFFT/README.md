# Signal scope for Basys 3

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


The **Spectrum** tab shows one capture in two ways. The blue trace shows the signal over time. The bars show how much each frequency contributes. The orange bar marks the strongest AC component.

![Square-wave example in CPU preview](fft_square.png)

## Try it with just the laptop

1. Extract the folder if needed and open **start.cmd**. The viewer starts in **CPU preview** with a sine wave.
2. Keep **192.31 kS/s**, **Rectangular**, **Zoom** and **Linear**. The blue trace repeats eight times in 512 samples. The large orange peak should be at **3.005 kHz**.
3. Change **Input** to **Demo · Square**. The signal repeats just as often. Three new peaks appear in this view at **9.014**, **15.024** and **21.034 kHz**. These are the third, fifth and seventh harmonics. Together with the higher odd harmonics, they produce the flat tops and steep transitions.
4. Select **Demo · Triangle**. It also has odd harmonics, but the third harmonic shrinks to about one ninth of the first. Try **Demo · Sawtooth** to see even harmonics too.
5. Press **Pause** to freeze the record. Switch between **Waveform** and **Spectrum**, hover over a bar and try **Full** under **Frequency span**. View, window, span and scale changes reuse those same samples. Input, sample rate and trigger changes request a fresh capture.

## Try it with the board

The Basys 3 captures samples, handles the trigger and runs the existing waveform classifier. The laptop computes the FFT. The included **basys3_trigger.bit** is identical to the previous trigger release.

1. Connect the USB data cable at **PROG** and switch the board on. Leave JXADC and all other headers empty. If the scope design is already running, skip the next step.
2. After a power cycle, open Vivado Hardware Manager. Use **Open Target → Auto Connect**, right-click **xc7a35t_0**, choose **Program Device** and select **basys3_trigger.bit** in this folder. Leave the probes field blank. Click **Program** and tap the board's **Up** button once. This loads the FPGA over JTAG without changing the flash.
3. Disconnect any previous scope, terminal or digit classifier using the serial port. In this viewer, click **Connect FPGA**. The header should show **FPGA** and the COM port. The application sends digital test requests, verifies the trigger, UART and classifier, then checks two spectra using samples from the board.
4. Repeat the sine and square comparison. These demos use internal digital samples. All displayed volts are nominal equivalents. **UART · RX** reads the serial input as logic levels and automatically selects **Waveform**.

If Windows denies access to the COM port, close any other app using the port and retry. If a request times out, verify the loaded design and tap **Up**. With the viewer closed, open **test.cmd** for a printed board check. For a specific port, run `.\start.cmd --port COM3` from PowerShell in this folder.

Keep external analog signals disconnected for this exercise. The bare unipolar XADC input has a nominal 0–1 V range and lacks a protective probe circuit. Never connect mains, negative voltages, 3.3 V or 5 V directly.

## Read the numbers

The fast Fourier transform (FFT) splits 512 sample values into frequency components. Their spacing is the sample rate divided by 512. At the default rate, each step is 375.601 Hz. Eight cycles per record land in bin 8 at 3,004.808 Hz. The demo generator always uses 64 samples per cycle, so changing the rate also changes the demo frequency.

| Control or readout | Meaning |
| --- | --- |
| Peak bin | Center frequency of the highest AC bin over the full record. For a single pulse it does not imply a repetition rate. |
| Peak amplitude | One-sided peak voltage of that component. It differs from the waveform's peak-to-peak voltage. |
| DC offset | Average voltage of the original record, subtracted before the FFT. The chart hides bin 0. |
| Rectangular | Uses each sample equally. Good for the built-in periodic demos, which contain whole cycles. |
| Hann | Tapers both ends of the record. It reduces distant spectral leakage for a tone between bins while broadening the peak. |
| Linear / dB | Voltage amplitude or 20 log10 of the amplitude relative to 1 V peak. The plot stops at −100 dB. |
| Zoom / Full | Bins 0–64 or bins 0–256. The last bin is the Nyquist frequency, half the sample rate. |

Each record is transformed independently. The UART connection leaves gaps between acquisitions. The peak readout uses bin centers without interpolation. Frequencies above Nyquist can alias. The program scales by the sum of window weights and doubles positive-frequency amplitudes except Nyquist. This calibration is most accurate for isolated tones centered on FFT bins.

**Export FFT** writes all 257 bins as CSV, including values beyond the visible range. A blank dB entry means exactly zero amplitude. To save the corresponding raw capture, pause first, then use **Waveform → Export CSV**. Both actions preserve existing files.

## Source and verification

The launcher uses the bundled Vivado 2025.2 Python if available. Otherwise use Python 3.10 or later with Tk on PATH. No packages are required for the viewer, FFT or offline tests.

* **spectrum.py** implements the radix-2 FFT, amplitude scaling, board checks and CSV export.
* **spectrum_plot.py** draws the two plots and the bin cursor. **viewer.py** manages controls and acquisition.
* Run `.\start.cmd --self-test` for 30 offline tests, including comparison with a direct Fourier calculation for every bin. Run `python -B verification/check_viewer.py` on a Windows desktop with Tk to exercise a simulated board, the controls and exports.
* See [trigger and UART exercises](trigger.md), [waveform model](training.md) and [FPGA verification](verification/README.md) for the underlying design. No Vivado rebuild is necessary for this update.
