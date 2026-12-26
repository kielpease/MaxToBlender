param([Parameter(Mandatory)][string] $JobPath)

$ErrorActionPreference = 'Stop'
$job = Get-Content -LiteralPath $JobPath -Raw | ConvertFrom-Json
$progressPath = Join-Path (Split-Path $JobPath) 'progress.jsonl'
$converter = Join-Path (Split-Path $PSScriptRoot) 'Convert-MaxScene.ps1'
$rows = [Collections.Generic.List[object]]::new()
$destinations = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)

function Write-ProgressEntry($entry) {
    $entry | ConvertTo-Json -Compress | Add-Content -LiteralPath $progressPath -Encoding UTF8
}

foreach ($source in $job.sources) {
    $sourceFolder = [IO.Path]::GetDirectoryName($source)
    $folder = if ($job.blendFolder) { $job.blendFolder } else { $sourceFolder }
    $csvFolder = if ($job.csvFolder) { $job.csvFolder } else { $sourceFolder }
    $basename = [IO.Path]::GetFileNameWithoutExtension($source)
    $target = [IO.Path]::GetFullPath((Join-Path $folder "$basename.blend"))
    if ($job.blendPath) { $target = $job.blendPath; $folder = Split-Path $target }
    $csvTarget = [IO.Path]::GetFullPath((Join-Path $csvFolder "$basename.csv"))
    if ($job.csvPath) { $csvTarget = $job.csvPath }
    if ($job.mode -eq 'Analyze') { $folder = Split-Path $csvTarget }
    $details = Join-Path $folder "MaxToBlender-reports\$($job.id)\$basename-$($rows.Count + 1)"
    $row = [ordered]@{
        source = $source; status = 'Running'; output = ''; csv = ''; report = ''; analysis_report = ''; detail = ''; log = ''
        objects = ''; materials = ''; cameras = ''; lights = ''; missing_dependencies = ''; renderer = ''
    }
    Write-ProgressEntry $row
    $skipped = @()
    $convert = $job.mode -ne 'Analyze'
    $analyze = $job.mode -ne 'Convert'
    if ($convert -and (!$destinations.Add($target) -or (Test-Path -LiteralPath $target))) {
        $convert = $false
        $skipped += "Skipped existing or duplicate BLEND: $target"
    }
    if ($analyze -and (!$destinations.Add($csvTarget) -or (Test-Path -LiteralPath $csvTarget))) {
        $analyze = $false
        $skipped += "Skipped existing or duplicate CSV: $csvTarget"
    }
    $auditPath = Join-Path $details $(if ($convert) { 'analysis-report.json' } else { 'conversion-report.json' })
    try {
        if (!$convert -and !$analyze) {
            $row.status = 'Skipped'
        } else {
            $params = @{Source = $source; OutputDirectory = $details; AnalyzeOnly = !$convert; IncludeAnalysis = ($analyze -and $convert); AutoMaterials = $convert}
            foreach ($key in 'MaxBatch', 'Blender', 'MaterialPilot', 'MaterialBitmap', 'LinearVRayDiffuse', 'LinearVRayReflection') {
                if ($job.$key) { $params[$key] = $job.$key }
            }
            if ($convert -and $job.ApplyMaxCameraExposure) { $params.ApplyMaxCameraExposure = $true }
            if ($convert -and $job.ZeroExposure) { $params.ZeroExposure = $true }
            if ($convert -and $job.DisableHDRIDiffuse) { $params.DisableHDRIDiffuse = $true }
            if ($convert -and $job.UseAgX) { $params.UseAgX = $true }
            if (!$convert) {
                $params.Remove('MaterialPilot')
                $params.Remove('MaterialBitmap')
                $params.Remove('LinearVRayDiffuse')
                $params.Remove('LinearVRayReflection')
            }
            $row.report = Join-Path $details 'conversion-report.json'
            & $converter @params | Out-Null
            if ($convert) {
                # Staging is on the destination volume. File.Move refuses an existing target.
                [IO.File]::Move((Join-Path $details 'scene.blend'), $target)
                $row.output = $target
            }
            $row.status = if ($convert -and $analyze) { 'Analyzed + Converted' } elseif ($convert) { 'Converted' } else { 'Analyzed' }
        }
    } catch {
        $row.status = 'Failed'
        $row.detail = $_.Exception.Message
    }
    if ($row.report -and !(Test-Path -LiteralPath $row.report)) { $row.report = '' }
    $row.detail = (@($row.detail) + $skipped | Where-Object { $_ }) -join ' | '
    if ($analyze) {
        try {
            if (Test-Path -LiteralPath $auditPath) {
                $row.analysis_report = $auditPath
                $audit = Get-Content -LiteralPath $auditPath -Raw | ConvertFrom-Json
                foreach ($key in 'objects','materials','cameras','lights','missing_dependencies','renderer') {
                    if ($null -ne $audit.$key) { $row[$key] = $audit.$key }
                }
            }
            $row.csv = $csvTarget
            $csvDir = Split-Path $csvTarget
            [void][IO.Directory]::CreateDirectory($csvDir)
            $stagedCsv = Join-Path $csvDir ('.max-to-blender-' + [Guid]::NewGuid().ToString('N') + '.tmp')
            try {
                [pscustomobject]$row | Export-Csv -LiteralPath $stagedCsv -NoTypeInformation -Encoding UTF8
                [IO.File]::Move($stagedCsv, $csvTarget)
            } finally {
                [IO.File]::Delete($stagedCsv)
            }
        } catch {
            $row.csv = ''
            $row.status = 'Failed'
            $row.detail = (@($row.detail, "CSV: $($_.Exception.Message)") | Where-Object { $_ }) -join ' | '
        }
    }
    foreach ($name in 'max.log', 'max-listener.log') {
        $log = Join-Path $details $name
        if (Test-Path -LiteralPath $log -PathType Leaf) {
            $row.log = $log
            break
        }
    }
    $rows.Add([pscustomobject]$row)
    Write-ProgressEntry $row
}
