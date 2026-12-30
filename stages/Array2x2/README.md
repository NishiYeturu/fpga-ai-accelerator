# Step 11 · Run a 2 × 2 systolic array on the Basys 3

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


Four processing elements (PEs) each compute one entry of C = A × B. Each PE keeps its own running sum, sends A to the right, and sends B down. The controller delays the second row of A and the second column of B by one step so the matching numbers meet at each PE.

## Try it on the board

1. Extract the entire ZIP. In Vivado Hardware Manager, open the target and select **Auto Connect** if needed. Right-click **xc7a35t_0** and choose **Program Device**. Select the included **basys3_array.bit**, leave the probes file empty and click **Program**. This loads a temporary design. You can reload the previous row bitstream later.
2. Keep all switches down for this example. Tap **Up** in the five-button cluster. This clears all sums and loads the two preset matrices. Use the black buttons, leaving the red PROG button alone.
3. Tap **Center** once per step. Pause between taps. Holding Center still counts as one step. Read the top row normally. Hold **Down** to read the bottom row, then release it to return to the top.
4. After step three, keep **Down** held as you tap **Center** once more. Watch the right-hand LEDs change from 18 to 74. The top row already finished on step three. Further taps have no effect until a reset, run or load.
5. Tap **Up**, release, then tap **Right** once. This time both rows should immediately match step four. Right clears just the sums and pipeline, then performs all four advances using the stored matrices.

## Read the LEDs

LD15 through LD8 show the left entry. LD7 through LD0 show the right entry. In each group the LED weights from left to right are 128, 64, 32, 16, 8, 4, 2, 1. For example, LD12, LD10 and LD9 represent 16 + 4 + 2 = 22. The full core produces signed 32-bit sums. The board displays only the low eight bits of each, so values outside the signed byte range wrap on the display. For a negative signed byte, subtract 256 from its unsigned value.

| Center taps | Top row | Bottom row | Top LEDs in hex | Bottom LEDs in hex |
|---|---|---|---|---|
| 0 | 0, 0 | 0, 0 | 0000 | 0000 |
| 1 | 2, 0 | 0, 0 | 0200 | 0000 |
| 2 | 22, 6 | 6, 0 | 1606 | 0600 |
| 3 | 22, 34 | 46, 18 | 1622 | 2E12 |
| 4 | 22, 34 | 46, 74 | 1622 | 2E4A |

At the finish, the top row lights LD12, LD10, LD9, LD5 and LD1. The bottom row lights LD13, LD11, LD10, LD9, LD6, LD3 and LD1.

## Where the four numbers come from

The rows of A are (2, 4) and (6, 8). The rows of B are (1, 3) and (5, 7). Each output is a row of A multiplied element by element with a column of B, then added up.

| PE | Calculation | Result |
|---|---|---|
| Top left | 2 × 1 + 4 × 5 | 22 |
| Top right | 2 × 3 + 4 × 7 | 34 |
| Bottom left | 6 × 1 + 8 × 5 | 46 |
| Bottom right | 6 × 3 + 8 × 7 | 74 |

No new numbers enter on step four. The last two values already inside the array, 8 and 7, reach the bottom-right PE. It adds 56 to 18. That last step is called draining the pipeline. In automatic mode the 100 MHz clock advances the mesh four times in 40 ns, excluding reset, loading and button filtering.

## Try your own input

Test with B equal to the identity matrix. You should get A back unchanged. Tap Up once, then follow the table in order. For each row set **only** the listed switches high, let them settle, then press and release **Left** once. While you hold Left the LEDs mirror the switch positions. Each press captures one row. Avoid tapping Up, Right or Center between loads.

| Load | Row | Values | Switches up |
|---|---|---|---|
| 1 | A top | 2, 4 | SW9, SW2 |
| 2 | A bottom | 6, 8 | SW10, SW9, SW3 |
| 3 | B top | 1, 0 | SW8 |
| 4 | B bottom | 0, 1 | SW0 |

Tap Right. Expect the top row (2, 4) and the bottom row (6, 8). To enter other signed values, use SW15 through SW8 for the left number and SW7 through SW0 for the right. Encode each as an eight-bit two's complement number. Up restores the presets if you lose your place.

## Rebuild or inspect the design

Use a new Vivado RTL project targeting xc7a35tcpg236-1. Add all six SystemVerilog files in the rtl folder as Design Sources and the XDC in constraints as a constraint file. Set basys3_array as top. Generate Bitstream. This project is self-contained. Keep earlier copies of pe, mac or the old constraints in their original project to avoid duplicate definitions or conflicting pin assignments.

Start with matrix_sequencer.sv for the four input phases and systolic_array.sv for the connections. The board wrapper handles the controls. The button filters use a 10 ms stable interval on the board.

## Optional simulation in WSL

In a shell with Icarus Verilog, GNU Make and cocotb 2 installed, activate your existing environment and change to the extracted verification directory. Run each command there.

```sh
make DUT=systolic_array
make DUT=basys3_array
```

The core test reads full sums. The board test checks the LED display and shortens button filtering for simulation. Preserve the folder layout so the Makefile can find the RTL.

