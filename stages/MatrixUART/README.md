# Step 14 · Multiply two matrices over USB

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


This design connects the working UART and the four processing elements of the 2 × 2 systolic array. Python supplies the numbers, the Basys 3 computes the four sums, and Python checks each answer independently.

## Run the board test

1. If using the ZIP, choose **Extract All** first. Keep the extracted files together.
2. Keep the Basys 3 connected with the same USB cable. In Vivado Hardware Manager, use **Open Target → Auto Connect** if disconnected. Right-click **xc7a35t_0 → Program Device**. Select **basys3_link.bit**, clear any probes file, and click **Program**.
3. Tap and release the black **Up** button. No switch settings are required.
4. Double-click **run_matrix.cmd** in Windows. Leave the buttons released during the run. It uses the Python interpreter bundled with Vivado 2025.2 if available or Python on PATH. It needs no extra Python packages.

The launcher checks 12 products. It starts with identity, a large positive sum and mixed signs, continues with eight repeatable random examples, then leaves your original example on the board. Look for these last two lines.

```text
Original   FPGA = [[22, 34], [46, 74]]
PASS - all 12 matrix products matched Python.
```

After the last calculation, use the LEDs to check what the board kept.

| View | Left byte | Right byte | Lit LEDs |
|---|---:|---:|---|
| Buttons released | 22 | 34 | LD12, LD10, LD9, LD5, LD1 |
| Hold Down | 46 | 74 | LD13, LD11, LD10, LD9, LD6, LD3, LD1 |

Up clears the sums and discards any partial packet. Release Up before sending another request. You can run the test again without resetting. Programming through JTAG temporarily replaces the echo design. The previous bitstreams remain available.

## Try different numbers

Open the extracted folder in File Explorer. Type **powershell** in its address bar and press Enter. In that window run this command.

```powershell
./run_matrix.cmd -2 4 6 -8 1 -3 -5 7
```

The first four integers form A, one row after another. The last four form B. Each must be between −128 and 127.

| Matrix | First row | Second row |
|---|---|---|
| A | −2, 4 | 6, −8 |
| B | 1, −3 | −5, 7 |
| A × B | −22, 34 | 46, −74 |

The bottom-right PE computes 6 × (−3) + (−8) × 7 = −74. The Python result uses all 32 bits. Each group of eight LEDs shows only the low byte. For example, −74 looks like 182 on unsigned LEDs. In the wide test, two products of (−128) × (−128) add up to 32,768. The low byte is zero, so the LEDs alone would miss that result.

## Follow one request through the hardware

1. **matrix.py** packs eight signed input bytes. The original example sends `A5 02 04 06 08 01 03 05 07 08` in hexadecimal.
2. **uart_rx.sv** reconstructs bytes from the serial wire. **matrix_link.sv** looks for A5, collects eight bytes, then checks the XOR of those eight bytes. An A5 inside the payload is ordinary data.
3. The link controller loads A top, A bottom, B top and B bottom in four clock cycles. It pulses run once. These signals replace the four Left presses and one Right press from the switch demo.
4. **matrix_sequencer.sv** clears the sums and staggers the inputs over four advances. **systolic_array.sv** connects four PEs. Each keeps its own sum. The final advance lets the last product reach the bottom-right PE. The sequencer signals done once that sum is stored.
5. The link controller takes a snapshot. **uart_tx.sv** sends 5A, then c00, c01, c10 and c11 as four signed little-endian 32-bit values, then the XOR of the 16 result bytes. The original result is `5A 16 00 00 00 22 00 00 00 2E 00 00 00 4A 00 00 00 50` in hex.
6. Python verifies the header, length, checksum and every result against its own row-by-column calculation. A mismatch prints the inputs, expected answer and received answer.

The board accepts one request at a time. Wait for the full response before sending the next. There are 10 request bytes and 18 response bytes. At 115200 baud with 8N1 framing, the wire alone takes about 2.43 ms per exchange. Four advances at 100 MHz take 40 ns. That figure excludes loading, clearing, serial communication and PC overhead.

## If something goes wrong

- **The board echoes the request** — Load basys3_link.bit. The previous UART test returned the request unchanged.
- **No reply** — Release Up, close any serial monitor, verify the COM port, tap Up and retry. A bad request checksum or an incomplete request followed by about 8.9 ms of silence is discarded. XOR catches some transmission errors but can miss multiple changes.
- **Several ports** — Run `./run_matrix.cmd --list` in the same PowerShell window. If your Basys 3 is on COM3, use `./run_matrix.cmd --port COM3`. Use a single FTDI development board for automatic detection.

## Optional rebuild and simulation

In a new Vivado RTL project select xc7a35tcpg236-1. Add all eight SystemVerilog files in rtl as Design Sources and constraints/basys3_link.xdc as a constraint file. Set basys3_link as top, then generate a bitstream. The folder contains its own sequencer with a done output. Keep the previous projects separate to avoid duplicate modules.

For optional RTL simulation, activate your WSL environment with Icarus Verilog and cocotb 2.x, enter the extracted verification folder and run `make`. The test accelerates serial traffic to 16 clocks per bit for simulation. The physical bitstream uses 868 clocks per bit.
