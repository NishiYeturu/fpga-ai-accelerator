# Checking the gesture classifier

The tests compare the FPGA result against a separate calculation that squares each pixel difference and sums the 64 squares. This checks the hardware's matrix multiplication, class selection, serial interface and LEDs. All test images are synthetic. A live hand test is still needed to evaluate recognition accuracy.

## What passed

Vivado 2025.2 exported the synthesized design for the included bitstream. The clock-edge simulation in **check.js** sent 11 valid requests through the simulated RX pin at 100 clock cycles per bit and decoded all 11 replies from TX. Every class and all 33 distances matched. The checker also verified the maximum distance of 1,032,256, ties, a one-unit winning margin, checksum and pixel-range rejection, timeout recovery, reset recovery and both LED views. See [netlist_results.txt](netlist_results.txt).

The separate SystemVerilog testbench compiled with xvlog. XSim failed while compiling generated C on the build PC, so the results above come from the synthesized-primitive model. Timing and routing are checked separately by Vivado.

Bitstream SHA-256

```text
E3385F4426603B4B8E5D1E9551629853C41F8CE67216480B905A2B4F2DD3FEDB
```

## Run the portable RTL bench

From the project root on Linux or WSL with Icarus Verilog and GNU Make, use either command. The default reduces the simulated clock count per serial bit to speed up testing.

```sh
make -C verification
make -C verification BAUD=-DREAL_BAUD
```

## Reproduce the synthesized-primitive checks

This optional path requires Vivado, Python 3.10+ and Node.js. Rebuild with **build.tcl** first to produce **post_synth.dcp**. From the project root in a Vivado-enabled PowerShell session with Python and Node on PATH, run the following. It uses the most recent checkpoint under the project root and a fresh temporary working directory.

```powershell
$root = (Get-Location).Path
$dcp = Get-ChildItem -Path '.\build_*\post_synth.dcp' |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (!$dcp) { throw 'Build the design first' }
$dir = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
Push-Location -LiteralPath $dir.FullName
try {
    vivado -mode batch -source "$root\verification\export.tcl" -tclargs $dcp.FullName
    if ($LASTEXITCODE) { throw 'Cannot export checkpoint' }
    python "$root\verification\netlist.py"
    if ($LASTEXITCODE) { throw 'Cannot generate model' }
    node "$root\verification\check.js"
    if ($LASTEXITCODE) { throw 'Gesture verification failed' }
} finally {
    Pop-Location
}
```

The Python generator reads the exported cell connectivity and primitive properties, then writes **net.js** in the scratch folder. It models the subset of Vivado primitives used by this build as a single synchronous clock domain. Other synthesis versions or RTL changes may use different primitives and require adapting the generator. The simulation excludes physical delays, analog effects and USB behavior.
