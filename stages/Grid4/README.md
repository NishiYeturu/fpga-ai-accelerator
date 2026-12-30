# Step 16 · A 4 × 4 array with one USB round trip per product

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


## Run the benchmark

1. If you downloaded the ZIP, choose **Extract All**. The existing MatrixTiles project can stay where it is.
2. Open Vivado Hardware Manager and use **Open Target → Auto Connect** if needed. Right-click **xc7a35t_0 → Program Device**. Select **basys3_grid.bit** from this folder, leave the probes file empty and choose **Program**.
3. Tap and release **Up** on the Basys 3. The switches have no effect. Close any serial monitor using the same COM port.
4. Double-click **run_grid.cmd** in Windows. The launcher uses the Python included with Vivado 2025.2 or Python on PATH. No external Python packages are required.
5. Look for **PASS - all 15 matrix products matched Python.** The launcher saves a timestamped CSV beside itself. The two rows contain the old measurement, five new samples, the new median and the ratio of old time to new median.

The checks cover mixed signs, an 8 × 8 input producing sums up to 131,072, and an identity product. The benchmark then uses the same two inputs as Step 15. It runs one warm-up and five timed products per size. Timing includes packing, the USB serial exchange and result unpacking. The numerical reference and comparison happen outside that timer.

If the program reports no reply, check that **basys3_grid.bit** is loaded and Up has been released. If necessary, open PowerShell in this folder and use `.\run_grid.cmd --list` to check candidate ports. With multiple boards, choose the correct one using, for example, `.\run_grid.cmd --port COM3`.

## Read the results

| Workload | Step 15 time | Step 15 calls | Average per call | New calls | New UART time alone |
|---|---:|---:|---:|---:|---:|
| 4 × 4 | 126.6 ms | 8 | 15.83 ms | 1 | 8.68 ms |
| 8 × 8 | 1,023.5 ms | 64 | 15.99 ms | 1 | 33.68 ms |

The old times are single measurements from your Step 15 run. The last column is a calculated lower bound for this request-then-reply protocol. At 115200 baud and ten serial bits per byte, 100 bytes take about 8.68 ms and 388 bytes take 33.68 ms. A real run includes extra delays.

An old call used just 28 bytes, about 2.43 ms of wire time. The difference between that and roughly 16 ms includes waiting for the host, USB bridge, driver and software. These measurements cannot separate those costs. Reducing the number of exchanges targets that repeated wait.

Use the speedup column as a first comparison. There are two changes at once, a larger compute grid and a different transfer protocol. The reported ratio describes the complete system. To isolate a change in compute time, compare clock cycles inside the FPGA with a fixed workload.

## How the matrix moves

- **grid4.sv** instantiates 16 signed multiply-accumulate processing elements. Each keeps one running sum while values of A move right and values of B move down.
- **grid_feeder.sv** selects four rows and four columns. Lane p starts p cycles late. Matching entries reach PE (r, c) on the same advance. Its last product arrives on advance K + r + c, using zero-based row and column numbers and one-based advances.
- **grid_controller.sv** retains the two input matrices until the entire output is sent. A 4 × 4 product takes 10 array advances. For 8 × 8, the array computes four quadrants in turn. Each quadrant uses the full inner length of eight, so each takes 14 advances. The controller computes the next quadrant while the transmitter sends the previous quadrant's final byte. These counts exclude preparation, result capture and communication.
- **benchmark.py** checks the packet, puts the quadrants in position and compares with independent Python dot products. All the matrix multiplication and accumulation now happen on the FPGA. The LEDs show the low bytes of the first two outputs in row zero. Hold Down for row one. After the last 8 × 8 example the two LED words should be AE46 and 31C2 in hex.

## Packet layout

Both directions use 115200 baud, eight data bits, no parity and one stop bit. Use one request at a time. Each packet ends with the XOR of its payload bytes, excluding the header. An incomplete request is discarded after about 8.9 ms of silence. A bad request checksum produces no reply.

| Size | Request header | A then B, row-major signed bytes | Response header | Signed little-endian 32-bit words |
|---|---|---:|---|---:|
| 4 × 4 | A4 | 32 bytes | 54 | 16 |
| 8 × 8 | A8 | 128 bytes | 58 | 64 |

Headers are hexadecimal. The 8 × 8 response carries four 4 × 4 tiles in top-left, top-right, bottom-left, bottom-right order. Each tile uses row-major order.

## Build and verify independently

For a new Vivado project choose **xc7a35tcpg236-1**, add all eight SystemVerilog files from **rtl**, include **constraints/basys3_grid.xdc**, and set **basys3_grid** as top. Alternatively, start Vivado in batch mode from this directory with `vivado -mode batch -source build.tcl`. It creates a fresh output directory and leaves the included bitstream intact.

The supplied Vivado 2025.2 build used 1,023 LUTs, 1,832 slice registers and 16 DSP48E1 blocks. At 100 MHz the routed design met the specified constraints with 2.331 ns worst setup slack and 0.071 ns worst hold slack.

Use `python -B -m unittest -v test_benchmark` for offline host tests. To run the included RTL test with Icarus Verilog and cocotb 2, enter **verification** in your WSL environment and run `make`. The simulation uses 16 clocks per bit for faster tests while the board uses 868.
