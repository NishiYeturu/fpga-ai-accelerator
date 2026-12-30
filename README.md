# FPGA AI accelerator and signal analyzer

A 4×4 systolic array on a Digilent Basys 3 runs two applications. It reads handwritten digits and classifies electrical waveforms. The latest scope design also flags five kinds of signal faults, including a missing pulse and a shifted edge.

**[Explore the scope](scope/README.md)** · **[Read the SystemVerilog](scope/rtl/grid4.sv)** · **[Inspect the digit classifier](digits/OnBoard/README.md)** · **[Review verification](scope/verification/README.md)**

![Scope preview showing a short spike in the fourth cycle of a sine wave, with the error at each sample below](scope/anomaly_preview.png)

*CPU preview of an injected spike. The lower trace compares each sample with the median at the same point in other cycles.*

## Results

| Test | Result | How it was measured |
| --- | --- | --- |
| Digit recognition | **354/360 correct** (98.33%) | Basys 3 running the quantized model on held-out digits. All 3,600 raw scores matched the integer reference. |
| Digit inference | **1,656 clocks** (16.56 µs at 100 MHz) | FPGA core counter, excluding UART and host processing. A single compact request took 1.97 ms round trip, median of 15 trials. |
| Scope implementation | **100 MHz** with +1.248 ns setup and +0.015 ns hold slack | Vivado 2025.2 post-route timing for the Artix-7 XC7A35T. The full scope used 17 DSPs, 1,100 LUTs and 2.5 block RAM tiles. |
| Fault classifier | **2,397/2,400 correct** on synthetic data | Held-out traces with known periods. All three errors were clipped signals classified as normal. See the [confusion matrices](scope/fault_results.txt). |
| Two-model scope verification | **25,600 samples and 450 scores matched** | [Post-synthesis simulation](scope/verification/netlist_results.txt) checked the serial interface and both model banks. |

The digit results came from a physical board. The new fault detector still needs validation on external circuits. Its current design assumes a known, stable period, and UART transfers leave gaps between captures.

## Run the demo without a board

Use Python 3.10 or later with Tk. The viewer and offline tests use the standard library.

```sh
git clone https://github.com/NishiYeturu/fpga-ai-accelerator.git
cd fpga-ai-accelerator/scope
python scope.py --self-test
python scope.py
```

Choose **Anomalies → Missing pulse** and move the event from cycle 3 to cycle 6. The highlighted interval moves with the missing pulse. Try **Clipping** next. The peaks flatten, yet the cycle error stays near zero because every cycle is distorted in the same way. The classifier uses both the shape of a cycle and the differences between cycles.

## How the hardware works

Each [processing element](scope/rtl/pe.sv) multiplies two signed 8-bit inputs and adds the product to a local 32-bit accumulator. It passes one operand right and the other down. Sixteen elements share data across the array. The [controller](scope/rtl/digit_engine.sv) schedules tiles, adds biases, rescales activations and selects the largest output score.

The digit design stores its weights on the FPGA. The laptop sends 64 grayscale pixels in one request. The earlier implementation needed 40 exchanges for a drawing.

The scope design uses the same arithmetic with two sets of weights. The board captures 512 samples. Python prepares 64 inputs, and the FPGA runs the selected model. The fault model receives measurements derived from the samples and expected period. The selected test name stays out of the model input. Python also computes the [FFT](scope/spectrum.md) and draws the display.

## Build for the Basys 3

Each design has its own top module and constraints. From a Vivado shell, run the following in **one** design directory such as `scope`, `accelerator` or `digits/OnBoard`.

```sh
vivado -mode batch -source build.tcl
```

Use the generated bitstream in the timestamped build folder. For the [scope walkthrough](scope/README.md), use the USB programming port and leave the analog input disconnected. The unprotected XADC input has a nominal 0–1 V range in this design. The serial host uses Windows and a 1 Mbaud USB UART.

## Repository guide

| Directory | Contents |
| --- | --- |
| [scope](scope/) | Current scope, trigger buffer, UART decoder, spectrum view, neural networks and test generators |
| [accelerator](accelerator/) | Standalone matrix engine, host benchmark and [USB latency trials](accelerator/latency_trials.csv) |
| [digits/OnBoard](digits/OnBoard/) | Two-layer digit inference, ROM export and board checks |
| [digits/Compare](digits/Compare/) | Training and augmentation, with [handwriting evaluation](digits/Handwriting/) and the [original model](digits/Digits/) |
| [stages](stages/) | Half adder, signed multiplier, MAC, processing elements, 2×2 array, UART and tiled matrix multiplication |
| [history](history/) | Earlier versions of the scope, hardware triggering and FFT display |
| [experiments/Gestures](experiments/Gestures/) | Separate gesture-control prototype |

### Data credit

Digit examples are derived from E. Alpaydin and C. Kaynak, [Optical Recognition of Handwritten Digits](https://doi.org/10.24432/C50P49), UCI Machine Learning Repository (1998), under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The project split the scikit-learn subset, augmented training examples and added reference scores. Personal drawings and local captures are excluded.
