# Step 18 · Test the serial link at 1,000,000 baud

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


The 4 × 4 compute array still runs at 100 MHz. This experiment changes how quickly the laptop and the Basys 3 send bytes to each other. Keep the COM port latency timer at 2 ms. The Windows script sets the baud rate when it opens the port.

## Run the test

1. If you downloaded the ZIP, extract it and keep its files together.
2. Connect the board with the same USB data cable. Close any serial monitor using the port. Open Vivado Hardware Manager and use **Open Target → Auto Connect** if needed.
3. Right-click **xc7a35t_0 → Program Device**. Select **basys3_grid_1m.bit** from this folder. Leave the probes field empty and click **Program**.
4. Tap and release the black **Up** button. Leave all buttons released during the test.
5. Double-click **run_fast.cmd** in this folder. The launcher uses the bundled Vivado 2025.2 Python or a Windows Python on PATH.

Expect **PASS - all 15 matrix products matched Python.** A successful run creates a new grid1m CSV next to the script. Save the two median times and both speedup ratios. A ratio above 1 means the fast version finished sooner. Each ratio divides the Step 17 median by the new median for the same size.

## What the previous measurements showed

| Product | 16 ms timer | 2 ms timer | Time saved per product | Latency reduction |
|---|---:|---:|---:|---:|
| 4 × 4 | 16.0328 ms | 10.0136 ms | 6.0192 ms | 37.5% |
| 8 × 8 | 47.994 ms | 35.934 ms | 12.060 ms | 25.1% |

These are medians of five timed trials at 115,200 baud. The raw samples are in **latency_trials.csv**. The Step 17 ranges were 9.9322–10.0413 ms and 34.0572–36.0462 ms, respectively. Each new sample was faster than every previous sample of the same size. The earlier 12.64× and 28.48× figures used a different baseline, a single Step 15 run with a smaller array and more requests.

## Why try a faster link?

The host sends one request and waits for the reply. Each serial byte occupies ten bit periods with 8N1 framing. Time on the wire in seconds is the total number of bytes times ten divided by the baud rate.

| Product | Request + reply | Wire time at 115,200 | Wire time at 1,000,000 |
|---|---:|---:|---:|
| 4 × 4 | 34 + 66 bytes | 8.68 ms | 1.00 ms |
| 8 × 8 | 130 + 258 bytes | 33.68 ms | 3.88 ms |

These calculated lower bounds exclude USB scheduling, driver buffering, computation and Python work. At the previous speed, serializing the bytes alone took about 94% of the measured 8 × 8 time. The rate change shortens that part of the workload. The benchmark measures the effect on the whole operation.

## What stays the same

- The board uses the same 16 processing elements, signed INT8 inputs, signed 32-bit sums and tile order. Both sizes use a single request per product. The FPGA performs all multiply-accumulate operations.
- The 100 MHz oscillator supplies exactly 100 clocks per serial bit at 1,000,000 baud. The top module sets this on both the receiver and transmitter. The incomplete-packet timeout remains 888,832 clocks, about 8.89 ms.
- Python checks three sanity products, then performs one warm-up and five timed products per matrix size. The timed interval covers packet creation, communication and reply decoding. The comparison against Python runs outside the timed interval.

## Troubleshooting

- If there is no reply, confirm that the selected file ends in **_1m.bit** and use **run_fast.cmd**. Tap and release Up before retrying. The earlier launcher and the new bitstream use different baud rates.
- Run `.\run_fast.cmd --list` in Windows PowerShell from this folder to list ports without sending anything. If several ports appear, identify the Basys 3 and use, for example, `.\run_fast.cmd --port COM3`.
- To return to Step 17, reload **basys3_grid.bit** and use **run_grid.cmd** from the original Grid4 folder. This package leaves those files unchanged.

## Inspect or rebuild

The top module is **basys3_grid**. Use the eight SystemVerilog files under **rtl**, the XDC in **constraints**, and part **xc7a35tcpg236-1**. To rebuild in a fresh Vivado shell from this directory, run `vivado -mode batch -source build.tcl`. A new build directory holds the output.

The supplied Vivado 2025.2 build used 1,013 LUTs, 1,829 slice registers and 16 DSP blocks. The 100 MHz design met timing with 2.561 ns worst setup slack and 0.104 ns worst hold slack. All 2,709 routable nets were routed.

For offline host tests, run `python -B -m unittest -v test_benchmark`. For optional RTL simulation in WSL, enter **verification** with Icarus Verilog and cocotb 2 available, then run `make`. These tests do not measure physical USB latency.

Hardware reference — [FTDI FT2232H datasheet](https://www.ftdichip.com/wp-content/uploads/2020/07/DS_FT2232H.pdf).
