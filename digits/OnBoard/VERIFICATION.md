# Verification record

## Vivado 2025.2 build

The bitstream targets the Basys 3 (xc7a35tcpg236-1). The implementation passed its 100 MHz timing constraints. The serial and button inputs use synchronizers. Timing numbers describe the synchronous design and exclude external USB delays.

| Post-route check | Result |
|---|---:|
| Worst setup slack | +1.530 ns |
| Worst hold slack | +0.039 ns |
| Routing errors | 0 |
| Slice LUTs | 1,899 |
| Flip-flops | 3,100 |
| DSP48E1 blocks | 17 |
| Block RAM tiles | 1 |

Vivado flagged one DPIP-1 and 17 DPOP-2 warnings about optional additional DSP pipelining. There were no DRC errors or critical warnings. The final bitstream includes the configuration-bank voltage settings from the board constraints.

SHA-256 for the included basys3_digits.bit

```text
9055C34173295DC68B0A8EC965727181EC7DB31FFB3ACFA3990B5A162F21E84B
```

## Checks completed before programming

- The integer reference reproduced all 3,600 scores for 360 held-out examples. It classifies 354 correctly. The ROM export verified all 5,970 possible clamped inputs to the division circuit.
- The SystemVerilog design and testbench compiled with xvlog. XSim's compiler failed during elaboration on the build PC, so the full RTL testbench has not run there.
- A separate functional simulator evaluated Vivado's synthesized primitives on clock edges. At the UART byte boundary it matched 3,680 raw scores for the 360 test images and eight directed cases, including a tie. It checked malformed requests, recovery, LEDs and the 1,656-cycle count. A separate test drove simulated UART pins at 100 clocks per bit for one transaction in each of the four formats. See [netlist_results.txt](verification/netlist_results.txt).
- The design uses 1,656 cycles per request for one or four images. At 100 MHz this is 16.56 µs of core computation. Serial transfers, input preparation and host overhead add latency.
- The host self-tests use a simulated responder. Run **test.cmd** on the programmed board for physical validation and wall-clock measurements. Use **replay.cmd** separately to test saved personal examples.

## Reproducing the tests

Run **test.cmd --self-test** for the host tests. For RTL simulation from this folder, use **.\verification\run_sim.ps1** in PowerShell 7 with Vivado or **make -C verification** on Linux with Python 3, Icarus Verilog and GNU Make. Both run in fresh temporary directories. The SystemVerilog bench is the portable test for future RTL changes.

The optional netlist checker under **verification/netlist** is specific to the primitives and signal names in this synthesis run. It models functional behavior at clock edges. It cannot model physical delays, metastability or the USB adapter. A different synthesis version or design change may require updating it.

To reproduce that check, first generate a post_synth.dcp with build.tcl. In a new empty working directory, set ROOT to the absolute path of the extracted project and DCP to the absolute path of the checkpoint. In a shell with Vivado, Python 3 and g++ on PATH, use the following Bash commands.

```bash
python3 "$ROOT/verification/vectors.py"
vivado -mode batch -source "$ROOT/verification/netlist/export.tcl" -tclargs "$DCP"
python3 "$ROOT/verification/netlist/make_sim.py"
g++ -std=c++17 -O1 -c net.cpp -o net.o
g++ -std=c++17 -O1 "$ROOT/verification/netlist/check.cpp" net.o -o board_check
./board_check
```
