# C2 verification, revision 3: same-CFL controls (V5bs, V7bs) and the breach 2 -> 40 m check (COSTs).
# Reuses the steady states cached by run_c2_revised.ps1 (computes them if missing).
# Usage:  powershell -ExecutionPolicy Bypass -File .\run_c2_followup.ps1
#         powershell -ExecutionPolicy Bypass -File .\run_c2_followup.ps1 -Only V7bs,COSTs
param([string]$Only = "V5bs,V7bs,COSTs")
$Repo  = "D:\My Projects\Dam-Breach-Studio"
$Stamp = Get-Date -Format "yyyyMMdd_HHmmss"
$Log   = Join-Path ([Environment]::GetFolderPath("Desktop")) "onedim_c2_followup_$Stamp.log"
Set-Location (Join-Path $Repo "python")
python -B -u -m onedim.verification.c2_tests_r3 --only $Only 2>&1 | Tee-Object -FilePath $Log
Write-Host "`nLog written to $Log"
