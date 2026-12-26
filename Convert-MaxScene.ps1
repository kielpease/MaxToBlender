[CmdletBinding()]
param(
    [Parameter(Mandatory)][string] $Source,
    [Parameter(Mandatory)][string] $OutputDirectory,
    [string] $MaxBatch = 'C:\Program Files\Autodesk\3ds Max 2026\3dsmaxbatch.exe',
    [string] $Blender = 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe',
    [switch] $FactoryStartup,
    [string] $MaterialPilot,
    [string] $MaterialBitmap,
    [switch] $AnalyzeOnly,
    [switch] $IncludeAnalysis,
    [switch] $AutoMaterials = $true,
    [string] $AnimationPattern,
    [string] $DiffuseMetalBase,
    [string] $LinearVRayDiffuse,
    [string] $RepairWallCaps,
    [string] $LinearVRayReflection,
    [switch] $ApplyMaxCameraExposure,
    [switch] $ZeroExposure,
    [switch] $DisableHDRIDiffuse,
    [switch] $UseAgX
)

$ErrorActionPreference = 'Stop'
if ($ApplyMaxCameraExposure -and $ZeroExposure) {
    throw 'Choose either Max camera exposure or zero exposure.'
}
$sourceFile = Get-Item -LiteralPath $Source
if ($sourceFile.PSIsContainer -or $sourceFile.Extension -ne '.max') {
    throw 'Source must be a .max file.'
}
if ($MaterialBitmap) {
    if (!$MaterialPilot -and !$AutoMaterials) { throw 'MaterialBitmap requires MaterialPilot or AutoMaterials.' }
    $replacement = Get-Item -LiteralPath $MaterialBitmap
    if ($replacement.PSIsContainer) { throw 'MaterialBitmap must be an image file.' }
    $MaterialBitmap = $replacement.FullName
}
$maxExe = (Get-Item -LiteralPath $MaxBatch).FullName
$blenderExe = if (!$AnalyzeOnly) { (Get-Item -LiteralPath $Blender).FullName }
$destination = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($OutputDirectory)
if (Test-Path -LiteralPath $destination) {
    throw 'Choose a new output directory.'
}
[IO.Directory]::CreateDirectory($destination) | Out-Null
$run = Join-Path ([IO.Path]::GetTempPath()) ('MaxToBlender-' + [Guid]::NewGuid().ToString('N'))
[IO.Directory]::CreateDirectory($run) | Out-Null
$copy = Join-Path $run $sourceFile.Name
$package = Join-Path $destination 'scene.tsv'
$listener = Join-Path $destination 'max-listener.log'
$maxLog = Join-Path $destination 'max.log'
$blend = Join-Path $destination 'scene.blend'
$report = Join-Path $destination 'conversion-report.json'
$extractor = Join-Path $PSScriptRoot 'src\extract.ms'
$importer = Join-Path $PSScriptRoot 'src\import_scene.py'
$sourceHash = $null
$maxExit = $null
$automaticMaterialMapping = $AutoMaterials -and !$AnalyzeOnly -and !$MaterialPilot

try {
    $sourceHash = (Get-FileHash -LiteralPath $sourceFile.FullName).Hash
    Copy-Item -LiteralPath $sourceFile.FullName -Destination $copy
    if ((Get-FileHash -LiteralPath $copy).Hash -ne $sourceHash) {
        throw 'The source changed while making the test copy.'
    }
    Push-Location -LiteralPath $sourceFile.DirectoryName
    try {
        # Max Batch embeds mxsString values in MAXScript string literals.
        $sourceArgument = $copy.Replace('\', '/')
        $packageArgument = $package.Replace('\', '/')
        $maxArgs = @($extractor, '-safescene', 'on', '-listenerlog', $listener, '-log', $maxLog,
            '-mxsString', "source:$sourceArgument", '-mxsString', "package:$packageArgument")
        if ($MaterialPilot) { $maxArgs += @('-mxsString', "materialPilot:$MaterialPilot") }
        if ($automaticMaterialMapping) { $maxArgs += @('-mxsString', 'autoMaterials:true') }
        if ($automaticMaterialMapping) {
            $maxArgs += @('-mxsString', ('materialSearchFolder:' + $sourceFile.DirectoryName.Replace('\', '/')))
        }
        if ($AnalyzeOnly) { $maxArgs += @('-mxsString', 'analyzeOnly:true') }
        if ($AnimationPattern -and !$AnalyzeOnly) { $maxArgs += @('-mxsString', "animationPattern:$AnimationPattern") }
        if ($MaterialBitmap) {
            $bitmapArgument = $MaterialBitmap.Replace('\', '/')
            $maxArgs += @('-mxsString', "materialBitmap:$bitmapArgument")
        }
        & $maxExe @maxArgs | Out-Null
        $maxExit = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ((Get-FileHash -LiteralPath $sourceFile.FullName).Hash -ne $sourceHash -or
        (Get-FileHash -LiteralPath $copy).Hash -ne $sourceHash) {
        throw 'The source or temporary copy changed during extraction.'
    }
    if (!(Test-Path -LiteralPath $package -PathType Leaf) -or
        !(Test-Path -LiteralPath $listener -PathType Leaf) -or
        !(Select-String -LiteralPath $listener -Pattern '^EXTRACTION_COMPLETE \d+$' -Quiet)) {
        throw "3ds Max did not complete extraction (exit $maxExit). See the logs in $destination."
    }
    if ($maxExit -ne 0) {
        Write-Warning "3ds Max returned $maxExit after writing the extraction completion marker. See max.log."
    }
    if ($AnalyzeOnly -or $IncludeAnalysis) {
        $audit = & (Join-Path $PSScriptRoot 'src\Read-MaxAudit.ps1') -Package $package -Source $sourceFile.FullName
        $audit.source_sha256 = $sourceHash
        $audit.max_batch_exit_code = $maxExit
        $auditReport = if ($AnalyzeOnly) { $report } else { Join-Path $destination 'analysis-report.json' }
        $audit | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $auditReport -Encoding UTF8
        if ($audit.status -eq 'failed') { throw "Max audit reported failures. See $auditReport." }
        if ($AnalyzeOnly) {
            Write-Output $report
            return
        }
    }
    $blenderArgs = @('-b')
    if ($FactoryStartup) { $blenderArgs += '--factory-startup' }
    $blenderArgs += @('--python-exit-code', '1', '--python', $importer, '--',
        $package, $blend, $report, "--max-exit-code=$maxExit")
    if ($automaticMaterialMapping) { $blenderArgs += '--allow-missing-material-bitmaps' }
    if ($DiffuseMetalBase) { $blenderArgs += @('--diffuse-metal-base', $DiffuseMetalBase) }
    if ($LinearVRayDiffuse) { $blenderArgs += @('--linear-vray-diffuse', $LinearVRayDiffuse) }
    if ($LinearVRayReflection) { $blenderArgs += @('--linear-vray-reflection', $LinearVRayReflection) }
    if ($ApplyMaxCameraExposure) { $blenderArgs += '--apply-max-camera-exposure' }
    if ($ZeroExposure) { $blenderArgs += '--zero-exposure' }
    if ($DisableHDRIDiffuse) { $blenderArgs += '--disable-hdri-diffuse' }
    if ($UseAgX) { $blenderArgs += '--use-agx' }
    if ($RepairWallCaps) { $blenderArgs += @('--repair-wall-caps', $RepairWallCaps) }
    & $blenderExe @blenderArgs
    $blenderExit = $LASTEXITCODE
    if (Test-Path -LiteralPath $report -PathType Leaf) {
        $result = Get-Content -LiteralPath $report -Raw | ConvertFrom-Json
        $result | Add-Member -NotePropertyName source_sha256 -NotePropertyValue $sourceHash
        $errors = @(Select-String -LiteralPath $maxLog -Pattern ' ERR: ' | ForEach-Object { $_.Line })
        $result | Add-Member -NotePropertyName max_errors -NotePropertyValue $errors
        $result | ConvertTo-Json -Depth 20 | Set-Content -LiteralPath $report -Encoding UTF8
    }
    if ($blenderExit -ne 0 -or !(Test-Path -LiteralPath $report -PathType Leaf)) {
        throw "Blender conversion or validation failed (exit $blenderExit). See $destination."
    }
    Write-Output $report
} catch {
    if (!(Test-Path -LiteralPath $report -PathType Leaf)) {
        @{
            schema_version = 1
            source = $sourceFile.Name
            source_sha256 = $sourceHash
            max_batch_exit_code = $maxExit
            status = 'failed'
            notes = @(@{ status = 'failure'; message = $_.Exception.Message })
        } | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $report -Encoding UTF8
    }
    throw
} finally {
    if ([IO.File]::Exists($copy)) { [IO.File]::Delete($copy) }
    if ([IO.Directory]::Exists($run) -and ![IO.Directory]::EnumerateFileSystemEntries($run).GetEnumerator().MoveNext()) {
        [IO.Directory]::Delete($run)
    }
}
