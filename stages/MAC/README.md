# Basys 3 • A signed multiply-accumulate circuit

> **Build from source.** Run `vivado -mode batch -source build.tcl` in [this design directory](./build.tcl) and select the bitstream from the new `build_*` folder. The original demo instructions below describe a package with a prebuilt bitstream. This repository contains the sources.


This lesson adds memory to the multiplier. The 32-bit sum updates once per accepted center press. The switch values alone no longer change the LEDs.

## 1. Load the demo

1. Extract the ZIP. Connect a **Basys 3** through its PROG port and turn it on. Leave all five black push buttons released.
2. In Vivado, open **Hardware Manager**. If necessary, use **Open Target → Auto Connect**.
3. Right-click **xc7a35t_0 → Program Device**. Browse to the extracted **basys3_mac.bit**. Check the file name, since Vivado may remember the previous multiplier.
4. Leave the debug probes field empty and click **Program**. This programs the FPGA through JTAG. It leaves the boot flash unchanged.
5. All 16 user LEDs should start dark. The seven-segment display is unused. The POWER and DONE indicators are separate from the 16 result LEDs.

## 2. Learn the controls

| Control | Purpose |
|---|---|
| SW7 through SW0, right eight | A, an 8-bit signed number. SW0 has weight 1. SW7 has weight −128. |
| SW15 through SW8, left eight | B, an 8-bit signed number. SW8 has weight 1. SW15 has weight −128. |
| Black upper button, BTNU | Clear the accumulator. This takes priority over addition. |
| Black center button, BTNC | Add A × B once. Fully release before the next press. |
| Black lower button, BTND | Hold to see bits 31 through 16. Release to see bits 15 through 0. |

Set the switches before pressing center. Hold them steady until you release it. Use normal deliberate presses and releases longer than 10 ms. The small red PROG button reloads the FPGA configuration and is separate from the black control buttons.

## 3. Run the first experiment

Use the printed switch and LED numbers. SW0 and LD0 are at the far right.

| Action, in order | Stored sum | Expected lit LEDs |
|---|---:|---|
| Tap up. Raise only SW0, SW1, SW10. | 0 | None |
| Hold center for one second, then release. | 12 | LD3, LD2 |
| Press center again and release. | 24 | LD4, LD3 |
| Lower every switch and press center. | 24 | LD4, LD3 |
| Tap up to clear. | 0 | None |

The first press calculates 0 + 3 × 4. The second calculates 12 + 3 × 4. The third adds zero. That third result is a useful check that the circuit stores its previous value.

### Try a negative product

Clear with up. Raise only SW7 and SW8. Press center once. The sum is −128. The low half reads FF80 in hexadecimal, so LD7 through LD15 should light. Hold down to see FFFF, with all 16 LEDs on. These are the two halves of FFFFFF80 in two's complement.

### See all 32 bits

Clear again. Raise only SW7 and SW15. Each press adds (−128) × (−128) = 16,384.

| Center presses | Low half in hex | Low LEDs | High half while holding down |
|---:|---|---|---|
| 1 | 4000 | LD14 | 0000 |
| 2 | 8000 | LD15 | 0000 |
| 3 | C000 | LD15 and LD14 | 0000 |
| 4 | 0000 | None | 0001, LD0 only |

The fourth press reaches 65,536. Its one set bit is bit 16. The accumulator wraps modulo 2³² if the full 32-bit range is exceeded.

## 4. Read the design

Start in **rtl/basys3_mac.sv** and follow the numbered sections.

1. **Synchronize.** A physical button can change near a clock edge. Two flip-flops per input reduce the chance that an unsettled value reaches the logic. The switches are synchronized per bit, so set them before each press.
2. **Debounce.** Mechanical contacts can make several quick transitions. **rtl/button_filter.sv** waits for 1,000,000 consecutive disagreeing samples before accepting a change. At 100 MHz, each clock period is 10 ns and the waiting time is 10 ms. This applies to releases too.
3. **Detect the rising edge.** The expression `center && !previous_center` is high for one clock per debounced press. It becomes a clock enable. All registers use the 100 MHz oscillator.
4. **Accumulate.** **rtl/mac.sv** is a standalone reference core. It sign-extends the 16-bit product to 32 bits before adding it. Reset wins over enable. A disabled cycle retains the stored sum.
5. **Display.** The lower button selects which 16 of the 32 bits drive the LEDs. It has no effect on the stored value.

## 5. Build it yourself in Vivado 2025.2

1. Create a separate RTL project called **basys3_mac** for part **xc7a35tcpg236-1**.
2. Add all three SystemVerilog files in **rtl** as design sources. Add **constraints/basys3_mac.xdc** as the single constraints file. Use **Copy sources into project** if you want a self-contained copy.
3. In Design Sources, check that **basys3_mac** is the top module. Keep DEBOUNCE_CYCLES at 1,000,000 for hardware.
4. Generate the bitstream. Allow Vivado to run synthesis and implementation. Look at the utilization and timing summary.
5. Program the board with your newly generated bitstream and repeat the experiments.

To reuse an existing MAC core, first compare its module name, widths, signed operands, reset priority, enable behavior and port names with **rtl/mac.sv**. Use one definition of the mac module and include any multiplier or accumulator dependencies it needs. A pipelined core may require different control timing.

## 6. Verify with cocotb in WSL

Use the standalone **verification** folder with Icarus Verilog and cocotb 2.x. In your Ubuntu terminal, activate your project environment, change into the extracted verification folder, and run `make`. For example, if you extracted the folder directly into C:/FPGA/basys3_mac_demo, run

```bash
source ~/projects/fpga-ai-accelerator/.venv313/bin/activate
cd /mnt/c/FPGA/basys3_mac_demo/verification
make
```

The Makefile overrides the debounce time to four samples for simulation only. The test drives the board inputs, checks both LED halves, injects contact bounce, tests held buttons and reset priority, then checks 128 random signed operations. The Python file and Makefile are for WSL, so keep them out of Vivado Design Sources.

## Reference build and verification

The supplied bitstream was built in Vivado 2025.2 for the Basys 3. The implementation used 35 slice LUTs, 103 slice registers, one DSP48E1 block, and 36 I/O pins. All 209 routable nets were routed. With the board clock constrained to 10 ns, worst setup slack was +4.541 ns and worst hold slack was +0.122 ns. The external switches, buttons, and LEDs are asynchronous to that clock. Your results can change slightly with project settings.

A separate logic check evaluated the synthesized circuit with a behavioral DSP model. With the hardware debounce interval it checked the first press threshold and a held input. With the four-sample setting it matched the 413 expected LED readings in the included stimulus sequence. These checks do not cover real mechanical bounce, metastability, or physical wiring. The cocotb runner itself has not been run in WSL.

Pin assignments follow [Digilent's Basys 3 master constraints](https://github.com/Digilent/digilent-xdc/blob/master/Basys-3-Master.xdc).
