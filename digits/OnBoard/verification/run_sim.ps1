# Run the complete RTL regression in a new temporary directory. No hardware I/O.
# From OnBoard in PowerShell 7, run .\verification\run_sim.ps1
# Optional: -VivadoBin 'D:\Vivado\bin' -PythonExe 'D:\Python\python.exe'
# Use -CompileOnly to stop after xvlog. This does not run any RTL tests.
[CmdletBinding()]
param(
    [string]$VivadoBin,
    [string]$PythonExe,
    [string]$ScratchRoot = [IO.Path]::GetTempPath(),
    [switch]$CompileOnly
)

$ErrorActionPreference = 'Stop'
$project = Split-Path -Parent $PSScriptRoot
if (!$VivadoBin) {
    $compiler = Get-Command xvlog.bat -ErrorAction SilentlyContinue
    if ($compiler) {
        $VivadoBin = Split-Path -Parent $compiler.Source
    } elseif ($env:XILINX_VIVADO) {
        $VivadoBin = Join-Path $env:XILINX_VIVADO 'bin'
    } else {
        $VivadoBin = 'C:\AMDDesignTools\2025.2\Vivado\bin'
    }
}
if (!(Test-Path -LiteralPath (Join-Path $VivadoBin 'xvlog.bat'))) {
    throw 'Pass -VivadoBin pointing to the Vivado bin directory containing xvlog.bat.'
}
$VivadoBin = (Resolve-Path -LiteralPath $VivadoBin).Path
if (!$PythonExe) {
    $bundle = Join-Path (Split-Path -Parent $VivadoBin) 'tps\win64\python-3.13.0\python.exe'
    $PythonExe = if (Test-Path -LiteralPath $bundle) { $bundle } else { 'python.exe' }
}
$PythonExe = (Get-Command $PythonExe -CommandType Application).Source

function Invoke-SimulationStep([string]$Program, [string[]]$Options) {
    & $Program @Options
    if ($LASTEXITCODE -ne 0) {
        throw "$Program failed with exit code $LASTEXITCODE. Logs are in $scratch"
    }
}

$name = 'digits-' + [Guid]::NewGuid().ToString('N').Substring(0, 10)
$scratch = (New-Item -ItemType Directory -Path (Join-Path $ScratchRoot $name)).FullName
Write-Host "Simulation directory: $scratch"
Push-Location -LiteralPath $scratch
try {
    Copy-Item -LiteralPath (Join-Path $project 'weights.mem'), (Join-Path $project 'biases.mem') -Destination .
    Invoke-SimulationStep $PythonExe @('-B', '-s', '-E', (Join-Path $PSScriptRoot 'vectors.py'))
    $sources = @(Get-ChildItem -LiteralPath (Join-Path $project 'rtl') -File -Filter '*.sv' |
        Sort-Object Name | Select-Object -ExpandProperty FullName)
    $sources += Join-Path $PSScriptRoot 'tb.sv'
    Invoke-SimulationStep (Join-Path $VivadoBin 'xvlog.bat') (@('-sv') + $sources)
    if ($CompileOnly) {
        Write-Host 'xvlog completed. Simulation was skipped by -CompileOnly.'
        return
    }
    Invoke-SimulationStep (Join-Path $VivadoBin 'xelab.bat') @('work.tb', '-s', 'digits_tb')
    Invoke-SimulationStep (Join-Path $VivadoBin 'xsim.bat') @(
        'digits_tb', '-testplusarg', 'CYCLES=1656', '-runall', '-log', 'run.log'
    )
    foreach ($marker in @('PASS CORE', 'PASS UART', 'PASS ALL')) {
        if (!(Select-String -LiteralPath 'run.log' -SimpleMatch $marker -Quiet)) {
            throw "Missing '$marker'. Check $scratch\run.log"
        }
    }
} finally {
    Pop-Location
}
