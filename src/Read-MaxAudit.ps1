param([string] $Package, [string] $Source)

$audit = [ordered]@{
    schema_version = 1; source = $Source; status = 'passed'; objects = 0
    materials = 0; cameras = 0; lights = 0; missing_dependencies = 0; renderer = ''
    assets = @(); notes = @(); node_classes = @{}; material_assignments_by_class = @{}; modifiers_by_class = @{}
}
$ids = [Collections.Generic.HashSet[string]]::new()
$dependencies = [Collections.Generic.HashSet[string]]::new([StringComparer]::OrdinalIgnoreCase)
$nodeId = $null
$complete = $false
foreach ($line in [IO.File]::ReadLines($Package)) {
    $fields = $line.Split([char]9)
    switch ($fields[0]) {
        'NODE' {
            $nodeId = $fields[1]
            $audit.objects++
            if ($fields[12] -eq 'camera') { $audit.cameras++ }
            if ($fields[12] -eq 'light') { $audit.lights++ }
            $class = [Uri]::UnescapeDataString($fields[11])
            $audit.node_classes[$class]++
        }
        'ENDNODE' { $nodeId = $null }
        'MATERIAL' { $audit.material_assignments_by_class[[Uri]::UnescapeDataString($fields[2])]++ }
        'MODIFIER' { $audit.modifiers_by_class[[Uri]::UnescapeDataString($fields[1])]++ }
        'END' { $complete = [int]$fields[1] -eq $audit.objects }
        'AUDIT_MATERIAL' { [void]$ids.Add($fields[1]) }
        'RENDERER' { $audit.renderer = [Uri]::UnescapeDataString($fields[1]) }
        'ASSET' {
            $asset = @{
                type = [Uri]::UnescapeDataString($fields[1])
                source = [Uri]::UnescapeDataString($fields[2])
                resolved = [Uri]::UnescapeDataString($fields[3])
            }
            $audit.assets += $asset
            if (!$asset.resolved -and $asset.source -and $asset.type.TrimStart('#') -ne 'renderoutput') {
                [void]$dependencies.Add($asset.source)
            }
        }
        'NOTE' {
            $message = [Uri]::UnescapeDataString($fields[2])
            $audit.notes += @{status = $fields[1]; message = $message; source_id = $nodeId}
            if ($fields[1] -in 'missing', 'missing_critical') {
                [void]$dependencies.Add(($message -replace '^(File|Plugin|XRef): ', ''))
            }
            if ($fields[1] -eq 'failure') { $audit.status = 'failed' }
        }
    }
}
if (!$complete) { throw 'The Max audit package is incomplete.' }
$audit.materials = $ids.Count
$audit.missing_dependencies = $dependencies.Count
$audit
