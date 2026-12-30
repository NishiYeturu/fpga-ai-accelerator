# Two-model oscilloscope verification

## Results for the included build

All 18 groups passed on the synthesized design at 1 Mbaud. The [run log](netlist_results.txt) records 50 captures with 25,600 matching samples and 45 inferences with 450 matching scores. These totals include repeat requests in the model-switching tests. Every one of the 28 replay settings produced the expected diagnosis.

The test sends serial requests at the simulated RX pin and decodes TX at 100 clock ticks per bit. It checks every reply's header, length, XOR checksum and UART framing. Each capture is compared sample by sample. Each inference is checked against all ten signed scores from the corresponding integer model, the predicted class, the 1,656-cycle count and both LED displays.

| Test | What it checks |
| --- | --- |
| C7 and E2 | All seven replay cases at all four variations. The checker compares 512 returned samples with an independent generator and checks acquisition latency for 512 samples at 520 clocks per sample. It then sends the corresponding 64 host features to E2. |
| E2 and E1 in succession | Both model banks run without a reset. Six E2 inputs include zeros, maximum values and four seeded random vectors. Both C6 and C5 work again after a C7 replay. |
| C6 periodic signals | Both edge directions, equality at the trigger threshold, the earliest eligible sample, all four internal waveforms and a slower sample rate |
| C6 one-shot pulse | The 12 high samples at indices 700 through 711 force a buffer wrap. Rising and falling edges land at indices 128 and 384 respectively. An unreachable threshold returns the latest 512 samples with the pulse starting at index 188. |
| C6 UART RX | Five contiguous FF bytes precede a 55 or A6 hex probe. The checker reconstructs the preamble, start, data, stop and idle bits independently at ten samples per bit. A separate idle test must time out. |
| C6 synthetic ADC | Two runs start at the same reset phase. The rising ramp crosses one threshold at sample 1023 and reaches the next threshold one sample too late. Only the first may trigger. |
| C5 and E1 | Legacy capture, synthetic ADC strides 1 and 4, and four reference periods with their waveform classifications |
| Invalid requests | Rejection of corrupt checksums and out-of-range fields followed by valid replies |

This is a functional simulation. A deterministic data-ready signal and digital ramp stand in for the XADC. Physical accuracy, analog bandwidth, sample clock accuracy, board connectivity, USB throughput and timing closure require separate checks. These known fixtures check the implementation. They cannot establish model accuracy on unseen signals.

The checked synthesis checkpoint and bitstream from the same Vivado 2025.2 run have the following SHA-256 digests.

| File | SHA-256 |
| --- | --- |
| post_synth.dcp | `04D8FE5F2E805F2F9D633AB3A7E1DA98F4868DC58ED9B48DBD1AF343F8BC505B` |
| basys3_ai.bit | `8CC2EBD53AEC7E5CBC722EC89ABCEF6F621CF458B3343B10F7A1B87C30292C75` |

## Reproduce the checks on a synthesized checkpoint

Run the supplied build.tcl first. In a PowerShell window with Vivado, Python 3.10+ and Node.js on PATH, start from the ScopeAI folder. Use a fresh scratch directory for each run. Keep Python assertions enabled. These scripts never access the physical serial port.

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
    foreach ($group in 0..17) {
        node "$root\verification\check.js" $group
        if ($LASTEXITCODE) {throw "Group $group failed"}
    }
} finally {
    Pop-Location
}
```

The export collects primitive connectivity and initialization data. The generator compares the two synthesized block ROMs with weights.mem and fault_weights.mem and produces a clock-edge model for this particular design. A different Vivado version or RTL change may require updating the generator. It models the subset of FPGA primitives present in this build, with synchronous state changes and no propagation delays. Groups 0 through 9 cover the legacy commands. Groups 10 through 16 cover all four variations of one case each. Group 17 tests invalid requests, switching between models and returning to the legacy commands.

The reference script checks both sets of weight and bias files against their JSON models. It computes periods from their mathematical definitions and separately reproduces the disturbance formulas. It uses the app's acquisition.measure for E1 and fault_model.features for E2. The replay case, variation and expected class are never supplied to either classifier. A separate capture comparison checks that the FPGA produces exactly the samples used to generate the host vectors.

## Portable RTL bench

Vivado xvlog compiled the production-rate SystemVerilog bench. XSim stopped during elaboration while compiling its generated C file. The recorded results come from the independent post-synthesis simulator described above.

In Linux or WSL with Python 3.10+, GNU Make and Icarus Verilog available, run from the project root.

```sh
make -C verification
make -C verification BAUD=-DREAL_BAUD
```

The first command shortens the bit period for faster simulation. The second uses the production rate and enables the UART RX capture tests. The portable testbench substitutes a ramp for the entire scope_xadc module and also exercises a gap timeout and mid-packet reset. Include only the RTL sources named in the Makefile so the simulated ADC replaces the physical primitive.
