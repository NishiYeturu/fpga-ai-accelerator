# Step 13 · Make the Basys 3 echo eight bytes

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


This exercise tests both directions of the USB serial link. Python sends the same eight numbers you used in your matrix example. The FPGA returns each byte unchanged. It will be easier to debug matrix calculations once you know the link works.

## Run it in Windows

1. If you downloaded the ZIP, choose **Extract All**. Keep the files together. Use the same USB data cable as before. Close any serial terminal that has the board's COM port open.
2. With the board on, open Vivado Hardware Manager. If needed, choose **Open Target → Auto Connect**. Right-click **xc7a35t_0 → Program Device**. Choose **basys3_uart.bit**, leave the debug probes file empty and click **Program**. This temporarily replaces the active matrix demo. It leaves the old source and the flash memory alone.
3. Tap and release the black **Up** button. The 16 user LEDs should be off. The switches have no effect on this design.
4. Double-click **run_echo.cmd** in the same folder. It starts Python, finds the active FTDI channel B serial port and tests the round trip. Use one connected FTDI development board for automatic detection. The launcher uses Vivado 2025.2's bundled Python if available, then falls back to Python on PATH. No pip install is required.

Expected output after the port details

```text
Sent      02 04 06 08 01 03 05 07
Received  02 04 06 08 01 03 05 07
PASS - all 8 bytes matched.
```

## Read the board

| LEDs | What they show | After one test from reset |
|---|---|---|
| LD15 through LD8 | Number of valid bytes received, modulo 256 | 8, so LD11 is on |
| LD7 through LD0 | Last valid byte received | 7, so LD2, LD1 and LD0 are on |

Run the launcher again without resetting. The count becomes 16 and LD12 replaces LD11. The last byte stays 7. Tap Up to clear both fields. To return to the matrix exercise, program the original basys3_array.bit again.

## How the data travels

The same J4 micro-USB connector carries your programming connection and a separate serial channel. Windows exposes the serial channel as a COM port. The board's USB bridge sends serial bits to FPGA pin B18. The FPGA echoes them through pin A18.

The link runs at 115200 baud with eight data bits, no parity and one stop bit. A byte starts with a low bit. The next eight bits carry the value, least significant bit first. A high stop bit completes the frame. At 100 MHz each bit lasts about 868 board clocks. A complete ten-bit frame takes about 86.8 microseconds.

Start with **check_echo.py** to see the payload and comparison. In **rtl/uart_rx.sv**, the receiver checks the start bit near its midpoint and samples data one bit apart. A valid stop bit creates one pulse. In **rtl/basys3_uart.sv**, that pulse updates both LED fields and queues the byte. **rtl/uart_tx.sv** shifts the response out. The short burst has a single waiting byte in addition to the one being transmitted. For a sustained stream with clock drift, add flow control or a deeper FIFO.

## Troubleshooting

- **No ports found** — Check the USB connection and Device Manager under Ports. A USB Serial Port should appear. You can run ` .\run_echo.cmd --list ` in Windows PowerShell from this directory to list matching ports without opening one.
- **Several devices** — Confirm which port belongs to the Basys 3. For example, run ` .\run_echo.cmd --port COM3 ` if the board is on COM3.
- **Port busy** — Close serial monitors that are using that port. You can leave Vivado Hardware Manager open.
- **No reply** — Verify that you programmed basys3_uart.bit, release Up and retry. If the byte count changes, the receive path is working. If the count stays at zero, first check the selected bitstream and COM port.

## Rebuild or simulate

For an independent Vivado project target **xc7a35tcpg236-1**, add all three files in rtl as design sources, add constraints/basys3_uart.xdc, set **basys3_uart** as top and generate the bitstream. Keep the matrix demo in its own project.

For optional RTL simulation, activate the WSL environment with Icarus Verilog and cocotb 2.x. Open the extracted verification directory and run `make`. This test works without a physical board.

Board references — [Digilent Basys 3 reference manual, section 5](https://digilent.com/reference/_media/reference/programmable-logic/basys-3/basys3_rm.pdf) and [Digilent master pin constraints](https://github.com/Digilent/digilent-xdc/blob/master/Basys-3-Master.xdc).
