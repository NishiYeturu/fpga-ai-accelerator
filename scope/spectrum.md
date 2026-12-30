# Signal scope for Basys 3

The **Spectrum** tab shows one capture in two ways. The blue trace shows the signal over time. The bars show how much each frequency contributes. The orange bar marks the strongest AC component.

![Square-wave example in CPU preview](fft_square.png)

## Try it with just the laptop

1. Extract the folder if needed and open **start.cmd**. Select **Spectrum** to see a sine wave in **CPU preview**.
2. Keep **192.31 kS/s**, **Rectangular**, **Zoom** and **Linear**. The blue trace repeats eight times in 512 samples. The large orange peak should be at **3.005 kHz**.
3. Change **Input** to **Demo · Square**. The signal repeats just as often. Three new peaks appear in this view at **9.014**, **15.024** and **21.034 kHz**. These are the third, fifth and seventh harmonics. Together with the higher odd harmonics, they produce the flat tops and steep transitions.
4. Select **Demo · Triangle**. It also has odd harmonics, but the third harmonic shrinks to about one ninth of the first. Try **Demo · Sawtooth** to see even harmonics too.
5. Press **Pause** to freeze the record. Switch between **Waveform** and **Spectrum**, hover over a bar and try **Full** under **Frequency span**. View, window, span and scale changes reuse those same samples. Input, sample rate and trigger changes request a fresh capture.

For the FPGA demos, follow the [board setup](README.md) and click **Spectrum** after connecting.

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

