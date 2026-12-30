# Basys 3 • Follow one value through two processing elements

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


The previous circuit held one running sum. This circuit has two independent sums. A processing element (PE) keeps its sum and passes an input to its neighbor on each step. Try the three button presses below, then watch the two forwarding registers to see why the third press matters.

## 1. Load the demo

1. Extract the ZIP. Use a Digilent Basys 3 with an XC7A35T-1CPG236C. Plug into PROG, switch on and leave the black buttons released.
2. In Vivado open Hardware Manager. If disconnected, choose **Open Target → Auto Connect**.
3. Right-click **xc7a35t_0 → Program Device**. Browse to the extracted **basys3_pe_row.bit**. Check the filename because Vivado can remember your old MAC bitstream. Leave the probes file blank and program the device. JTAG changes the running circuit while leaving the board's flash intact.
4. The user LEDs start dark. Use the black buttons below the USB port. Give each button a normal press and full release. Set the switches before pressing center.

## 2. Read the front panel

| Control | Function |
|---|---|
| Up | Reset both sums and clear the pipeline |
| Center | Accept the switches and advance both PEs one step |
| Right | Advance once with no new input, completing a pending product |
| Down, held | Show the two A forwarding registers instead of sums. Release to return. |
| Left | Unused |

| Switch bank, left to right | Value |
|---|---|
| SW15…SW12 | Signed four-bit weight B0, −8 to 7 |
| SW11…SW8 | Signed four-bit weight B1, −8 to 7 |
| SW7…SW0 | Signed eight-bit activation A, −128 to 127 |

Each four-bit weight is extended to eight bits with its sign preserved. This lets all three values fit on the board. The row module itself accepts three full signed eight-bit inputs.

The LED strip is split in two. Read **LD15…LD8** as the left byte and **LD7…LD0** as the right byte. LD8 and LD0 each have weight 1 in their own bank. The normal view shows bits 7…0 of each sum. A signed number outside −128…127 can wrap on this display. The full-width row outputs are available in RTL simulation.

## 3. Get the first row of the matrix product

Compute **[2, 4] × [[1, 3], [5, 7]]**. First tap Up. For each center press, raise only the listed switches. Changing switches while idle leaves the sums unchanged.

| Step | Only switches up | Button | Left, right sums | Lit LEDs after release |
|---|---|---|---|---|
| 1 | 12, 9, 8, 1 | Center | 2, 0 | 9 |
| 2 | 14, 12, 10, 9, 8, 2 | Center | 22, 6 | 12, 10, 9, 2, 1 |
| 3 | Leave them alone | Right | 22, 34 | 12, 10, 9, 5, 1 |

For example, the second switch pattern has 0101 on the left, 0111 in the middle and 00000100 on the right. Those mean B0 = 5, B1 = 7, A = 4.

| Step | Left PE computes | Right PE computes | Hold Down to see A in the two registers |
|---|---|---|---|
| 1 | 2 × 1 = 2 | No valid input yet | 2, 0 |
| 2 | 2 + 4 × 5 = 22 | 2 × 3 = 6 | 4, 2 |
| 3 | Holds 22 | 6 + 4 × 7 = 34 | 0, 4 |

The result 6 on step 2 is the important clue. At a rising edge both PEs sample the values present before the edge. The right PE receives the **previous** A, so the row delays B1 by the same step. Pairing the old 2 with the new 7 would produce 14 and break the dot product.

Right injects an invalid entry, also called a bubble. The pending pair still advances. Try Right again and both sums should stay unchanged. Holding a button counts once. Keeping all buttons released stalls the row.

## 4. Try the other row

Tap Up. Repeat with activations 6 and 8. The weights are unchanged.

| Step | Only switches up | Button | Expected sums |
|---|---|---|---|
| 1 | 12, 9, 8, 2, 1 | Center | 6, 0 |
| 2 | 14, 12, 10, 9, 8, 3 | Center | 46, 18 |
| 3 | Any | Right | 46, 74 |

Both rows use the same two physical PEs at different times. The next architectural step is to provide the second row of PEs so both rows can be in flight together.

## 5. Build a separate Vivado project

1. Create a new RTL project called **basys3_pe_row** under C:/FPGA and select **xc7a35tcpg236-1**.
2. Add the five files in **rtl** as design sources and the file in **constraints** as your only XDC file. Select **Copy sources into project** so moving the Downloads folder later will not break the project.
3. Set **basys3_pe_row** as top. Leave DEBOUNCE_CYCLES at 1,000,000. At 100 MHz this filters a button for 10 ms.
4. Generate the bitstream and allow synthesis and implementation. Read the utilization and timing reports. Load your newly generated file through Hardware Manager and repeat the tests.

### How the code fits together

- **mac.sv** and **button_filter.sv** carry over from the previous standalone lesson.
- **pe.sv** adds operand and valid registers to the MAC. Only advance AND both valid signals permit addition. Reset clears the sum and forwarding state.
- **pe_row.sv** connects two PEs and registers B1 to align it with A. Watch the delayed inputs when reading this file. The B outputs have no lower row to drive yet.
- **basys3_pe_row.sv** synchronizes the physical inputs, debounces the buttons, generates enables and splits the LEDs. The oscillator is the only clock.
- **basys3_pe_row.xdc** assigns 37 physical pins and the 10 ns clock. Source pin map on [Digilent's official repository](https://github.com/Digilent/digilent-xdc/blob/master/Basys-3-Master.xdc).

This standalone example follows the PE port names from the earlier project. Keep your WSL project separate. To try its PE later, compare the ports, reset, advance and valid semantics, and include its dependencies. Use one definition per module.

## 6. Run the optional cocotb tests

Use your Ubuntu terminal with Icarus and cocotb 2.x. If you extracted directly into C:/FPGA/basys3_pe_row_demo, run

```bash
source ~/projects/fpga-ai-accelerator/.venv313/bin/activate
cd /mnt/c/FPGA/basys3_pe_row_demo/verification
make
make DUT=basys3_pe_row
```

The first command after changing folders tests both 32-bit sums, stalls, bubbles, signed limits and randomized operations. The second tests the manual board controls and LED views using a shortened four-sample debounce interval. Simulation files stay out of Vivado design sources.

## Reference results

The supplied Vivado 2025.2 build used two DSP48E1 blocks, 54 slice LUTs and 145 slice registers. All 249 routable nets were routed. Worst setup and hold slack were +4.143 ns and +0.156 ns at 100 MHz. Only the visible result bits need to survive synthesis in this board wrapper.

A separate functional check of the synthesized logic with modeled DSP registers and a four-cycle debounce matched 1,640 LED checks, including both rows, button chatter and 256 random steps. The supplied cocotb files were syntax-checked. The cocotb runner and the physical board have not been tested here.
