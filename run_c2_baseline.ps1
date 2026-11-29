# Distributed 1-D engine: new phase B baseline after decision 6-22 (C2 default at expansion interfaces).
# Runs the full phase B suite twice on the same commit:
#   1. C2 default        -> Desktop\onedim_baseline_c2_<stamp>.log           (the new baseline)
#   2. explicit reference -> Desktop\onedim_baseline_explicit_<stamp>.log     (ONEDIM_COUPLING=none)
# Each log starts with the commit, Python/numpy versions and the coupling mode, so the run is reproducible.
# Earlier baselines are not touched (onedim_phaseB_20261126_221044.log = explicit, onedim_c2_stageC_20261128_125926.log = C2 opt-in).
# Usage:  powershell -ExecutionPolicy Bypass -File .\run_c2_baseline.ps1               (both runs)
#         powershell -ExecutionPolicy Bypass -File .\run_c2_baseline.ps1 -SkipExplicit (C2 run only)
param([switch]$SkipExplicit)
$Repo    = "D:\My Projects\Dam-Breach-Studio"
$Desktop = [Environment]::GetFolderPath("Desktop")
$Stamp   = Get-Date -Format "yyyyMMdd_HHmmss"

Set-Location $Repo
$Commit = (git rev-parse --short HEAD) 2>$null
$Dirty  = (git status --porcelain) 2>$null
Set-Location (Join-Path $Repo "python")
python -c "import numpy, scipy" 2>$null
if ($LASTEXITCODE -ne 0) { python -m pip install numpy scipy }
$Versions = python -c "import sys, numpy, scipy; print('python', sys.version.split()[0], '| numpy', numpy.__version__, '| scipy', scipy.__version__)"

function Run-Suite($Label, $Coupling) {
    $Log = Join-Path $Desktop "onedim_baseline_${Label}_$Stamp.log"
    if ($Coupling) { $env:ONEDIM_COUPLING = $Coupling } else { Remove-Item Env:\ONEDIM_COUPLING -ErrorAction SilentlyContinue }
    $Head = @(
        "=== Phase B baseline: $Label ===",
        "date     $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss')",
        "commit   $Commit$(if ($Dirty) { ' (working tree has local changes)' })",
        "versions $Versions",
        "env      ONEDIM_COUPLING=$(if ($Coupling) { $Coupling } else { '(unset, default c2)' })",
        ""
    )
    $Head | Tee-Object -FilePath $Log
    python -B -u -m onedim.verification.run_phase_b 2>&1 | Tee-Object -FilePath $Log -Append
    Remove-Item Env:\ONEDIM_COUPLING -ErrorAction SilentlyContinue
    Write-Host "`nLog written to $Log`n"
}

Run-Suite "c2" $null
if (-not $SkipExplicit) { Run-Suite "explicit" "none" }
