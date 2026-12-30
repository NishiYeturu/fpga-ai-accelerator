# Digital verification

## Results for the included build

The synthesized circuit returned all 2,048 expected digital samples across its four built-in sources and all 40 expected integer scores. Class, LED, framing and 1,656-cycle checks passed. The simulation also rejected malformed requests and recovered when a valid request followed. With a synthetic incrementing code in place of the XADC, two more captures verified 1,024 samples at strides 1 and 4. See [netlist_results.txt](netlist_results.txt).

These are functional simulations at the UART pins using 100 clock ticks per bit. The simulation generates a data-ready sequence and a digital ramp for the ADC interface. It cannot establish physical sample accuracy, analog performance, board connectivity, actual ADC sample rate or USB throughput. Only the four internal reference periods are tested here. Model validation on varied synthetic signals is separate.

The SystemVerilog testbench compiled with xvlog. XSim failed when compiling its generated C, so the results above use the independent synthesized-primitive simulator. The Icarus instructions below are an additional RTL test path.

Bitstream SHA-256

```text
438EA8654C337CD7F159E8A789BD8FCE7A10AC20D2DB04EA028FE01E6456291C
```

## Reproduce the checks on a synthesized checkpoint

Run the supplied build.tcl first. In a PowerShell window with Vivado, Python 3.10+ and Node.js on PATH, start from the extracted Scope folder. Use a fresh scratch directory for each run. Do not disable Python assertions. These scripts never access the physical serial port.

```powershell
$root = (Get-Location).Path
$dcp = Get-ChildItem -Path '.\build_*\post_synth.dcp' |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if (!$dcp) {throw 'Build the design first'}
$dir = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid().ToString()))
Push-Location -LiteralPath $dir.FullName
try {
    python -B "$root\verification\vectors.py"
    if ($LASTEXITCODE) {throw 'Vector generation failed'}
    vivado -mode batch -source "$root\verification\export.tcl" -tclargs $dcp.FullName
    if ($LASTEXITCODE) {throw 'Checkpoint export failed'}
    python -B "$root\verification\netlist.py"
    if ($LASTEXITCODE) {throw 'Primitive conversion failed'}
    node "$root\verification\check.js"
    if ($LASTEXITCODE) {throw 'Clock-edge tests failed'}
} finally {
    Pop-Location
}
```

The export collects primitive connectivity and initialization data. The generator checks the synthesized weight ROM against weights.mem and produces a clock-edge model for this particular design. A different Vivado version or RTL change may require updating the generator. It models the subset of FPGA primitives present in this build, with synchronous state changes and no propagation delays.

The reference script computes periods from their mathematical definitions, applies the same acquisition.measure preprocessing as the scope application and computes all ten expected scores using the integer model. The checker stimulates the RX pin and decodes the TX pin. A separate capture comparison verifies the samples that would enter preprocessing.

## Portable RTL bench

In Linux or WSL with Python 3.10+, GNU Make and Icarus Verilog available, run from the project root.

```sh
make -C verification
make -C verification BAUD=-DREAL_BAUD
```

The first command shortens the bit period for faster simulation. The second uses the production rate. The portable testbench substitutes a ramp for the entire scope_xadc module and also exercises a gap timeout and mid-packet reset. Include only the RTL sources named in the Makefile so the simulated ADC replaces the physical primitive.
