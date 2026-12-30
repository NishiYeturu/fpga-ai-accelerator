# Step 15 · Use a 2 × 2 array for larger matrices

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


## Run it

1. Keep the Step 14 matrix bitstream loaded. If you power-cycled the board or see the old counting demo, program **basys3_link.bit** in Vivado Hardware Manager. This is the same bitstream as Step 14.
2. Open the extracted folder in Windows. Close any serial monitor using the Basys 3 port and release Up. There are no switch settings.
3. Double-click **run_tiles.cmd**. It runs a 4 × 4 example and a repeatable signed 8 × 8 example. Each result is checked against separate full-length dot products in Python.

Expected final line

```text
PASS - all results matched Python across 72 FPGA requests.
```

The board LEDs keep the last **partial** 2 × 2 product, one byte per value. The terminal displays both complete matrices.

## Follow one number

A tile is a small rectangular block of a matrix. The hardware accepts two 2 × 2 tiles per request. To multiply a pair of 4 × 4 matrices, Python divides the output into four tiles. Each output tile needs two FPGA products, which Python adds element by element.

For the first output, the top row of A is (2, 4, 1, 2) and the first column of B is (1, 5, 2, 0).

| Where the work happens | Computation | Result |
|---|---|---:|
| FPGA, first request | 2 × 1 + 4 × 5 | 22 |
| FPGA, second request | 1 × 2 + 2 × 0 | 2 |
| Python, combine | 22 + 2 | 24 |

Each request produces four results in parallel. The top-left tile of the output is the sum of these two replies.

| Output position | First reply | Second reply | Combined |
|---|---:|---:|---:|
| Top left | 22 | 2 | 24 |
| Top right | 34 | 4 | 38 |
| Bottom left | 46 | 6 | 52 |
| Bottom right | 74 | 8 | 82 |

The full 4 × 4 result is

```text
 24   38    5    4
 52   82   15    6
 -1    7    1    1
  9    5    2    0
```

## Why the request count grows

| Problem | Output tiles | FPGA products per tile | Total requests |
|---|---:|---:|---:|
| 2 × 2 | 1 | 1 | 1 |
| 4 × 4 | 4 | 2 | 8 |
| 8 × 8 | 16 | 4 | 64 |

In **tiles.py**, follow the three loops in **tiled_matmul**. The first two choose the output row pair and column pair. The last one walks across the shared dimension two numbers at a time. Python sends the two input tiles, checks the reply and adds the four partial sums to the corresponding output entries. The independent reference is used only to check the completed result.

Each transfer sends 10 bytes and receives 18 over UART at 115200 baud. The printed elapsed time includes communication, scheduling and combining replies. It excludes the reference calculation and printing. It measures the whole operation from the host's perspective, so it does not measure the speed of the four FPGA compute cycles alone.

## Experiment with your own matrices

The included **example.json** multiplies a 3 × 3 matrix by a 3 × 2 matrix. Click the folder's address bar in File Explorer, type **powershell** and press Enter. Then run

```powershell
.\run_tiles.cmd --input example.json
```

The three rows should be (7, −1), (16, −1) and (1, −1). Change A and B to test your own numbers. Each row of a given matrix must have equal length, and A's column count must equal B's row count. Use integers from −128 through 127. Missing lanes at an odd edge get zeros. Python discards padded output cells.

## Troubleshooting and files

- Run `.\run_tiles.cmd --list` to list candidate ports without opening them. With multiple devices, use `.\run_tiles.cmd --port COM3` if COM3 is your Basys 3.
- If the board echoes data or times out, confirm that **basys3_link.bit** is loaded, tap and release Up, then retry. The Step 13 echo design cannot compute a matrix product.
- **windows_uart.py** keeps one Windows serial connection open during the run. **matrix.py** supplies the packet format from Step 14. The launcher tries Vivado 2025.2's Python first and falls back to Python on PATH.
- To run six software tests without a board, use `python -B -m unittest -v test_tiles` from this folder with Python 3. These tests use a simulated serial endpoint and are separate from the board test.
- For a Vivado rebuild, add the eight SystemVerilog design sources from **rtl** and the XDC from **constraints** in a new xc7a35tcpg236-1 project. Set **basys3_link** as top. The **verification** folder contains the Step 14 serial protocol test for Icarus and cocotb 2.
