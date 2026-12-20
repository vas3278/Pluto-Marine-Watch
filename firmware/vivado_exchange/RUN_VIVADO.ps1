$ErrorActionPreference = 'Stop'
Set-Location $PSScriptRoot
$manifest = Get-Content INPUT_MANIFEST.json -Raw | ConvertFrom-Json
$vivado = if ($env:PMW_VIVADO) { $env:PMW_VIVADO } else { 'vivado.bat' }
$result = Join-Path $PSScriptRoot 'RESULT'
$zip = Join-Path $PSScriptRoot 'PMW_Vivado_RESULT.zip'
$reports = Join-Path $PSScriptRoot 'PMW_Vivado_REPORTS.zip'
if ((Test-Path $result) -or (Test-Path $zip) -or (Test-Path $reports)) { throw 'Use a fresh extraction directory' }
New-Item -ItemType Directory $result | Out-Null
Copy-Item INPUT_MANIFEST.json $result
$code = 1
try {
    $sha256 = [System.Security.Cryptography.SHA256]::Create()
    try {
        foreach ($p in $manifest.files.PSObject.Properties) {
            $stream = [System.IO.File]::OpenRead((Join-Path $PSScriptRoot $p.Name))
            try {
                $digest = [System.BitConverter]::ToString($sha256.ComputeHash($stream)).Replace('-', '').ToLowerInvariant()
            } finally { $stream.Dispose() }
            if ($digest -ne $p.Value) { throw "Input hash mismatch: $($p.Name)" }
        }
    } finally { $sha256.Dispose() }
    # Capture native output and exit status before invoking another command.
    $ErrorActionPreference = 'Continue'
    try {
        $versionOutput = & $vivado -version 2>&1
        $versionCode = $LASTEXITCODE
    } finally { $ErrorActionPreference = 'Stop' }
    $versionOutput | Out-File -Encoding utf8 "$result/version.txt"
    if ($versionCode -ne 0 -or (($versionOutput | Out-String) -notmatch 'Vivado v2022\.2\b')) { throw "Expected Vivado 2022.2 (exit $versionCode)" }
    $ErrorActionPreference = 'Continue'
    try {
        & $vivado -mode batch -source fpga/synthesis/synth_receiver.tcl -log "$result/vivado.log" -journal "$result/vivado.jou" -tclargs generated 2>&1 | Out-File -Encoding utf8 "$result/console.txt"
        $code = $LASTEXITCODE
    } finally { $ErrorActionPreference = 'Stop' }
} catch {
    $_ | Out-String | Set-Content "$result/launcher_error.txt"
} finally {
    Get-ChildItem generated -File | Where-Object { $_.Extension -in '.rpt','.dcp' } | Copy-Item -Destination $result
    @{exit_code=$code;scope='standalone_receiver_not_board';revision=$manifest.revision;profile_id=$manifest.profile_id} | ConvertTo-Json | Set-Content "$result/status.json"
    $reportFiles = @(Get-ChildItem -LiteralPath $result -File | Where-Object { $_.Extension -ne '.dcp' } | ForEach-Object { $_.FullName })
    Compress-Archive -LiteralPath $reportFiles -DestinationPath $reports
    Compress-Archive -Path "$result/*" -DestinationPath $zip
}
Write-Host "Return $reports (exit $code); keep $zip locally."
exit $code
