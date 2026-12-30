# Trigger and waveform verification

## Results for the included build

All 10 groups passed on the synthesized design. Across 13 triggered-mode requests and six legacy requests, all 9,728 returned samples matched their references. The recorded runs in [netlist_results.txt](netlist_results.txt) used one process per group. The test sends serial requests at the simulated RX pin and decodes the simulated TX pin at 100 clock ticks per bit. Every capture checks all 512 samples, the reply header, the XOR checksum, UART framing and reply length.

| Test | What it checks |
| --- | --- |
| C6 periodic signals | Both edge directions, equality at the trigger threshold, the earliest eligible sample, all four internal waveforms and a slower sample rate |
| C6 one-shot pulse | The 12 high samples at indices 700 through 711 force a buffer wrap. Rising and falling edges land at indices 128 and 384 respectively. An unreachable threshold returns the latest 512 samples with the pulse starting at index 188. |
| C6 UART RX | Five contiguous FF bytes precede a 55 or A6 hex probe. The checker reconstructs the preamble, start, data, stop and idle bits independently at ten samples per bit. A separate idle test must time out. |
| C6 synthetic ADC | Two runs start at the same reset phase. The rising ramp crosses one threshold at sample 1023 and reaches the next threshold one sample too late. Only the first may trigger. |
| C5 and E1 | Legacy capture, synthetic ADC strides 1 and 4, four reference periods, all 40 integer scores, class and LED outputs, and the 1,656-cycle count |
| Invalid requests | Rejection of corrupt checksums and out-of-range fields followed by valid replies |

This is a functional simulation. A deterministic data-ready signal and digital ramp stand in for the XADC. Physical accuracy, analog bandwidth, sample clock accuracy, board connectivity, USB throughput and timing closure require separate checks. Model accuracy on varied synthetic waveforms is also separate.

The checked synthesis checkpoint and bitstream from the same Vivado 2025.2 run have the following SHA-256 digests.

| File | SHA-256 |
| --- | --- |
| post_synth.dcp | `68161B875C84C4CAB3EA804223B20590F99095728DF087AE552B819258712817` |
| basys3_trigger.bit | `7FD72FECB955F79E5F9BD6AC83B6956CCA909A90D7B22C48B31144F8C80356C7` |

## Reproduce the checks on a synthesized checkpoint

Run the supplied build.tcl first. In a PowerShell window with Vivado, Python 3.10+ and Node.js on PATH, start from the extracted ScopeTrigger folder. Use a fresh scratch directory for each run. Keep Python assertions enabled. These scripts never access the physical serial port.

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

The export collects primitive connectivity and initialization data. The generator checks the synthesized weight ROM against weights.mem and produces a clock-edge model for this particular design. A different Vivado version or RTL change may require updating the generator. It models the subset of FPGA primitives present in this build, with synchronous state changes and no propagation delays. To isolate a test, append the group number from the result log to the Node command. With no argument, the checker runs every group in one process.

The reference script computes periods from their mathematical definitions, applies the same acquisition.measure preprocessing as the scope application and computes all ten expected scores using the integer model. The checker stimulates the RX pin and decodes the TX pin. A separate capture comparison verifies the samples that would enter preprocessing.

## Portable RTL bench

Vivado xvlog compiled the production-rate SystemVerilog bench. XSim stopped during elaboration while compiling its generated C file. The recorded results come from the independent post-synthesis simulator described above.

In Linux or WSL with Python 3.10+, GNU Make and Icarus Verilog available, run from the project root.

```sh
make -C verification
make -C verification BAUD=-DREAL_BAUD
```

The first command shortens the bit period for faster simulation. The second uses the production rate and enables the UART RX capture tests. The portable testbench substitutes a ramp for the entire scope_xadc module and also exercises a gap timeout and mid-packet reset. Include only the RTL sources named in the Makefile so the simulated ADC replaces the physical primitive.
