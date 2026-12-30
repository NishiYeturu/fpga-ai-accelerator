# Basys 3 signed multiplier

This design targets the Digilent Basys 3 with the XC7A35T-1CPG236C. A signed 8-bit value on the right eight switches multiplies a signed 8-bit value on the left eight. The 16 LEDs show the full two's-complement result. SW0 and LD0 are on the far right.

Run `vivado -mode batch -source build.tcl` here to generate multiplier.bit in a new build directory.

## Try the hardware

1. Extract the ZIP. Power up the Basys 3 using its PROG port.
2. In Vivado, open Hardware Manager. If needed, select Open Target → Auto Connect.
3. Right-click xc7a35t_0 and choose Program Device. Select the extracted file `multiplier.bit` manually. Leave the probes field empty and click Program. Use the FPGA device only. The flash memory can keep its factory demo.
4. Turn all switches down before each row. Raise only the listed switches. Read the LEDs once the switches have settled.

| Switches up | a × b | Product | Hex | LEDs lit |
| --- | --- | --- | --- | --- |
| None | 0 × 0 | 0 | 0000 | None |
| SW0, SW1, SW10 | 3 × 4 | 12 | 000C | LD2, LD3 |
| SW7, SW8 | −128 × 1 | −128 | FF80 | LD7 through LD15 |
| SW7, SW15 | −128 × −128 | 16384 | 4000 | LD14 |
| All 16 | −1 × −1 | 1 | 0001 | LD0 |

SW7 and SW15 each have weight −128 in their own byte. The other seven switches in each byte have weights 1, 2, 4, 8, 16, 32 and 64. To read a negative product, take the unsigned LED value and subtract 65536 when LD15 is on.

## Rebuild in Vivado 2025.2

1. Create a separate RTL project named `basys3_multiplier` for `xc7a35tcpg236-1`.
2. Add one SystemVerilog design source. Use the supplied `multiplier.sv` or your own module with the same ports. The top is `multiplier`. Inputs `a[7:0]` and `b[7:0]` and output `product[15:0]` are signed.
3. Add `basys3_multiplier.xdc` under Constraints. There is no clock because this is a purely combinational circuit.
4. Select Generate Bitstream. Allow synthesis and implementation to run. Use your project's new bitstream in Hardware Manager to test your own build.

The supplied bitstream was built from the included reference source and constraints. Programming over JTAG replaces the currently running circuit until the next reconfiguration or power cycle.

Digilent's pin map is at https://github.com/Digilent/digilent-xdc/blob/master/Basys-3-Master.xdc
