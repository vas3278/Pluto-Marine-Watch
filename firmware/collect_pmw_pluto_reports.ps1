param([int]$BuildExitCode)
$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$stamp = Get-Date -Format 'yyyyMMdd-HHmmss'
$stage = Join-Path ([System.IO.Path]::GetTempPath()) ('pmw-board-' + [guid]::NewGuid().ToString('N'))
$zip = Join-Path $root "PMW_Pluto_BOARD_REPORTS-$stamp.zip"
New-Item -ItemType Directory -Path $stage | Out-Null
try {
    foreach ($name in @('BOARD_INPUT_MANIFEST.json', 'pmw_board_vivado.log', 'pmw_board_vivado.jou', 'pmw_board_tcl_status.txt')) {
        $path = Join-Path $root $name
        if (Test-Path -LiteralPath $path -PathType Leaf) { Copy-Item -LiteralPath $path -Destination $stage }
    }
    $board = Join-Path $root 'board_output'
    if (Test-Path -LiteralPath $board -PathType Container) {
        Get-ChildItem -LiteralPath $board -File |
            Where-Object { $_.Extension -in @('.rpt','.txt','.log','.csv','.json') -and $_.Name -ne 'BOARD_INPUT_MANIFEST.json' } |
            Copy-Item -Destination $stage
    }
    $runs = Join-Path $root 'hdl/projects/pluto/pluto.runs'
    if (Test-Path -LiteralPath $runs -PathType Container) {
        foreach ($name in @('synth_1','impl_1')) {
            $log = Join-Path (Join-Path $runs $name) 'runme.log'
            if (Test-Path -LiteralPath $log -PathType Leaf) {
                Copy-Item -LiteralPath $log -Destination (Join-Path $stage "$name.log")
            }
        }
        # Capture the PMW receiver IP's out-of-context synthesis messages and
        # reports: top-level synth_1 sees only its stub and cannot explain RAM
        # inference, hierarchy, or DSP mapping within the receiver.
        $runDirs = @(Get-ChildItem -LiteralPath $runs -Directory)
        $runDirs | Select-Object -ExpandProperty Name | Sort-Object |
            Set-Content -LiteralPath (Join-Path $stage 'vivado_run_dirs.txt') -Encoding UTF8
        $runDirs | Where-Object { $_.Name -like '*pmw_rx*_synth_1' } |
            ForEach-Object {
                $runName = $_.Name
                Get-ChildItem -LiteralPath $_.FullName -File |
                    Where-Object { $_.Name -eq 'runme.log' -or $_.Name -like '*_utilization_synth.rpt' } |
                    ForEach-Object {
                        Copy-Item -LiteralPath $_.FullName -Destination (Join-Path $stage "${runName}_$($_.Name)")
                    }
            }
    } else {
        'Vivado run directory is absent.' |
            Set-Content -LiteralPath (Join-Path $stage 'vivado_run_dirs.txt') -Encoding UTF8
    }
    $tclStatusPath = Join-Path $root 'pmw_board_tcl_status.txt'
    $tclStatus = if (Test-Path -LiteralPath $tclStatusPath -PathType Leaf) {
        ([string](Get-Content -LiteralPath $tclStatusPath -Raw)).Trim()
    } else { 'missing' }
    $effectiveStatus = if ($BuildExitCode -ne 0) { $BuildExitCode }
        elseif ($tclStatus -ne '0') { 1 } else { 0 }
    [ordered]@{
        scope = 'full_pluto_board_first_run_not_flashable'
        vivado_exit_code = $effectiveStatus
        vivado_process_exit_code = $BuildExitCode
        tcl_status = $tclStatus
    } | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $stage 'board_launcher_status.json') -Encoding UTF8
    if (Test-Path -LiteralPath $zip) { throw "Report archive already exists: $zip" }
    Compress-Archive -Path (Join-Path $stage '*') -DestinationPath $zip
    Write-Host "Return $zip"
} finally {
    Remove-Item -LiteralPath $stage -Recurse -Force
}
