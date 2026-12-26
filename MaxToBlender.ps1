param([switch] $SmokeTest, [switch] $ConsoleFree)

$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing
[Windows.Forms.Application]::EnableVisualStyles()

$form = [Windows.Forms.Form]@{
    Text = 'MaxToBlender'; Width = 1050; Height = 620; MinimumSize = [Drawing.Size]::new(800,450)
    StartPosition = 'CenterScreen'; AllowDrop = $true
}
$layout = [Windows.Forms.TableLayoutPanel]@{ Dock = 'Fill'; ColumnCount = 1; RowCount = 4; Padding = [Windows.Forms.Padding]::new(12) }
foreach ($size in @(80, 1, 0, 42)) {
    $style = if ($size) { [Windows.Forms.RowStyle]::new('Absolute', $size) } else { [Windows.Forms.RowStyle]::new('Percent', 100) }
    [void]$layout.RowStyles.Add($style)
}
$form.Controls.Add($layout)
$toolbar = [Windows.Forms.FlowLayoutPanel]@{ Dock = 'Fill'; WrapContents = $true }
$layout.Controls.Add($toolbar, 0, 0)
function Add-Button($panel, $label) {
    $button = [Windows.Forms.Button]@{ Text = $label; AutoSize = $true; Height = 30 }
    $panel.Controls.Add($button)
    $button
}
$addFile = Add-Button $toolbar 'Add MAX files'
$addFolder = Add-Button $toolbar 'Add folder'
$remove = Add-Button $toolbar 'Remove selected'
$analyze = Add-Button $toolbar 'Analyze'
$convert = Add-Button $toolbar 'Convert'
$both = Add-Button $toolbar 'Analyze && Convert'
$openReport = Add-Button $toolbar 'Open report'
$openLog = Add-Button $toolbar 'Open log'
$advanced = Add-Button $toolbar 'Advanced settings'
$customCsv = [Windows.Forms.CheckBox]@{ Text='Choose CSV destination or name'; AutoSize=$true }
$customBlend = [Windows.Forms.CheckBox]@{ Text='Choose Blender destination or name'; AutoSize=$true }
$toolbar.Controls.Add($customCsv)
$toolbar.Controls.Add($customBlend)

$settings = [Windows.Forms.TableLayoutPanel]@{ Dock = 'Fill'; ColumnCount = 4; RowCount = 5; Visible=$false }
foreach ($width in @(110,0,124,0)) {
    $style = if ($width) { [Windows.Forms.ColumnStyle]::new('Absolute',$width) } else { [Windows.Forms.ColumnStyle]::new('Percent',50) }
    [void]$settings.ColumnStyles.Add($style)
}
$layout.Controls.Add($settings, 0, 1)
function Add-Setting($row, $column, $label, $hint) {
    $settings.Controls.Add([Windows.Forms.Label]@{ Text=$label; Dock='Fill'; TextAlign='MiddleLeft' },$column,$row)
    $box = [Windows.Forms.TextBox]@{ Dock='Fill'; AccessibleName=$label }
    if ($hint) {
        $help = [Windows.Forms.ToolTip]::new()
        $help.SetToolTip($box,$hint)
        $script:settingTips.Add($help)
    }
    $settings.Controls.Add($box,$column+1,$row)
    $box
}
$script:settingTips = [Collections.Generic.List[object]]::new()
$max = Add-Setting 0 0 '3ds Max Batch' 'Optional executable path'
$blender = Add-Setting 0 2 'Blender' 'Optional executable path'
$material = Add-Setting 1 0 'Material pilot' 'Leave blank to convert supported materials automatically, or enter a comma-separated list of names'
$bitmap = Add-Setting 1 2 'Bitmap override' 'Optional same-name replacement image for a supported diffuse bitmap'
$linearDiffuse = Add-Setting 2 0 'Linear diffuse' 'Optional comma-separated V-Ray material names whose diffuse swatches are already linear'
$linearReflection = Add-Setting 2 2 'Linear reflection' 'Optional comma-separated V-Ray material names whose reflection swatches are already linear'
$applyExposure = [Windows.Forms.CheckBox]@{ Text='Apply Max camera exposure'; AutoSize=$true }
$settings.Controls.Add($applyExposure, 0, 3)
$settings.SetColumnSpan($applyExposure, 2)
$zeroExposure = [Windows.Forms.CheckBox]@{ Text='Set exposure to 0'; AutoSize=$true }
$settings.Controls.Add($zeroExposure, 2, 3)
$settings.SetColumnSpan($zeroExposure, 2)
$applyExposure.Add_CheckedChanged({ if ($applyExposure.Checked) { $zeroExposure.Checked=$false } })
$zeroExposure.Add_CheckedChanged({ if ($zeroExposure.Checked) { $applyExposure.Checked=$false } })
$disableHDRIDiffuse = [Windows.Forms.CheckBox]@{ Text='Disable HDRI mesh diffuse rays'; AutoSize=$true }
$settings.Controls.Add($disableHDRIDiffuse, 0, 4)
$settings.SetColumnSpan($disableHDRIDiffuse, 2)
$useAgX = [Windows.Forms.CheckBox]@{ Text='Use AgX (no look)'; AutoSize=$true }
$settings.Controls.Add($useAgX, 2, 4)
$settings.SetColumnSpan($useAgX, 2)
$script:advancedOpen = $false
$advanced.Add_Click({
    $script:advancedOpen = !$script:advancedOpen
    $settings.Visible = $script:advancedOpen
    $layout.RowStyles[1].Height = if ($script:advancedOpen) { 160 } else { 1 }
})

$grid = [Windows.Forms.DataGridView]@{
    Dock='Fill'; ReadOnly=$true; AllowUserToAddRows=$false; AllowUserToDeleteRows=$false
    RowHeadersVisible=$false; SelectionMode='FullRowSelect'; AutoSizeColumnsMode='Fill'; AllowDrop=$true
}
foreach ($pair in @(@('source','Source'),@('status','Status'),@('result','Result'))) {
    [void]$grid.Columns.Add($pair[0],$pair[1])
}
$grid.Columns['source'].FillWeight=48
$grid.Columns['status'].FillWeight=14
$grid.Columns['result'].FillWeight=38
$layout.Controls.Add($grid,0,2)
$status = [Windows.Forms.Label]@{ Dock='Fill'; TextAlign='MiddleLeft'; Text='Drop MAX files or folders here. Folder scanning is non-recursive.' }
$layout.Controls.Add($status,0,3)
$script:rows = @{}
$script:process = $null
$script:seen = 0
$script:workerFailed = $false

function Add-Sources($paths) {
    if ($script:process) { return }
    foreach ($path in $paths) {
        $item = Get-Item -LiteralPath $path -ErrorAction SilentlyContinue
        if (!$item) { continue }
        $files = if ($item.PSIsContainer) {
            Get-ChildItem -LiteralPath $item.FullName -File -Filter '*.max' | Sort-Object Name
        } elseif ($item.Extension -eq '.max') { $item }
        foreach ($file in $files) {
            if (!$script:rows.ContainsKey($file.FullName)) {
                $index = $grid.Rows.Add($file.FullName,'Queued','')
                $script:rows[$file.FullName] = $grid.Rows[$index]
            }
        }
    }
    $status.Text = "$($script:rows.Count) MAX files in queue"
}
$addFile.Add_Click({
    $dialog = [Windows.Forms.OpenFileDialog]@{ Filter='3ds Max scenes (*.max)|*.max'; Multiselect=$true }
    try { if ($dialog.ShowDialog($form) -eq 'OK') { Add-Sources $dialog.FileNames } } finally { $dialog.Dispose() }
})
$addFolder.Add_Click({
    $dialog = [Windows.Forms.FolderBrowserDialog]::new()
    try { if ($dialog.ShowDialog($form) -eq 'OK') { Add-Sources @($dialog.SelectedPath) } } finally { $dialog.Dispose() }
})
foreach ($control in @($form,$grid)) {
    $control.Add_DragEnter({
        param($sender,$event)
        if (!$script:process -and $event.Data.GetDataPresent([Windows.Forms.DataFormats]::FileDrop)) { $event.Effect='Copy' }
    })
    $control.Add_DragDrop({ param($sender,$event); Add-Sources $event.Data.GetData([Windows.Forms.DataFormats]::FileDrop) })
}
$remove.Add_Click({
    foreach ($row in @($grid.SelectedRows)) {
        $script:rows.Remove($row.Cells['source'].Value)
        $grid.Rows.Remove($row)
    }
    $status.Text="$($script:rows.Count) MAX files in queue"
})
function Open-TextFile($path) {
    if ($path -and (Test-Path -LiteralPath $path -PathType Leaf)) {
        Start-Process -FilePath notepad.exe -ArgumentList ('"{0}"' -f $path) -WindowStyle Normal
        return $true
    }
    return $false
}
$openReport.Add_Click({
    if ($grid.SelectedRows.Count) { [void](Open-TextFile $grid.SelectedRows[0].Tag.report) }
})
$openLog.Add_Click({
    if ($script:workerFailed -and (Open-TextFile $script:workerLog)) { return }
    if ($grid.SelectedRows.Count -and (Open-TextFile $grid.SelectedRows[0].Tag.log)) { return }
    if ($script:workerLog -and
        (Test-Path -LiteralPath $script:workerLog -PathType Leaf) -and
        (Get-Item -LiteralPath $script:workerLog).Length -gt 0 -and
        (Open-TextFile $script:workerLog)) { return }
    $status.Text = 'No log is available for the selected scene.'
})
$busyControls = @($toolbar,$settings)
$timer = [Windows.Forms.Timer]@{ Interval=500 }
$timer.Add_Tick({
    if (Test-Path -LiteralPath $script:progressPath) {
        $lines = @(Get-Content -LiteralPath $script:progressPath)
        for (; $script:seen -lt $lines.Count; $script:seen++) {
            try { $entry = $lines[$script:seen] | ConvertFrom-Json -ErrorAction Stop } catch { break }
            $row = $script:rows[$entry.source]
            $row.Cells['status'].Value=$entry.status
            $row.Cells['result'].Value=(@($entry.output,$entry.csv,$entry.detail) | Where-Object { $_ }) -join ' | '
            $row.Tag=$entry
        }
    }
    if ($script:process.HasExited) {
        $timer.Stop()
        $script:workerFailed = $script:process.ExitCode -ne 0
        $status.Text = if ($script:workerFailed) { 'Batch stopped. Click Open log for details.' }
            else { 'Batch finished. Select a row and click Open log or Open report.' }
        $script:process.Dispose()
        $script:process=$null
        foreach ($control in $busyControls) { $control.Enabled=$true }
    }
})

function Select-Output($extension, $label, $sources) {
    if ($sources.Count -eq 1) {
        $dialog = [Windows.Forms.SaveFileDialog]@{
            Filter="$label (*.$extension)|*.$extension"; DefaultExt=$extension; AddExtension=$true
            FileName=([IO.Path]::GetFileNameWithoutExtension($sources[0]) + ".$extension")
            InitialDirectory=[IO.Path]::GetDirectoryName($sources[0]); OverwritePrompt=$false
            Title="Choose $label destination and name"
        }
        try {
            if ($dialog.ShowDialog($form) -eq 'OK') {
                if ([IO.Path]::GetExtension($dialog.FileName) -ne ".$extension") { throw "Choose a .$extension filename." }
                return @{path=$dialog.FileName}
            }
        } finally { $dialog.Dispose() }
    } else {
        $dialog = [Windows.Forms.FolderBrowserDialog]@{ Description="Choose a folder for $label outputs" }
        try { if ($dialog.ShowDialog($form) -eq 'OK') { return @{folder=$dialog.SelectedPath} } }
        finally { $dialog.Dispose() }
    }
}

function Start-Batch($mode) {
    if (!$script:rows.Count -or $script:process) { return }
    try {
        $id=[DateTime]::Now.ToString('yyyyMMdd-HHmmss')+'-'+[Guid]::NewGuid().ToString('N').Substring(0,8)
        $sources = @($grid.Rows | ForEach-Object { $_.Cells['source'].Value })
        $csv = @{}
        $blend = @{}
        if ($customCsv.Checked -and $mode -ne 'Convert') {
            $csv = Select-Output 'csv' 'Analysis CSV' $sources
            if (!$csv) { return }
        }
        if ($customBlend.Checked -and $mode -ne 'Analyze') {
            $blend = Select-Output 'blend' 'Blender file' $sources
            if (!$blend) { return }
        }
        $run=Join-Path ([IO.Path]::GetTempPath()) "MaxToBlender-UI-$id"
        [void][IO.Directory]::CreateDirectory($run)
        $path=Join-Path $run 'job.json'
        $script:progressPath=Join-Path $run 'progress.jsonl'
        $script:workerLog=Join-Path $run 'worker-errors.log'
        @{
            id=$id; mode=$mode; csvPath=$csv.path; csvFolder=$csv.folder
            blendPath=$blend.path; blendFolder=$blend.folder; sources=$sources
            MaxBatch=$max.Text.Trim(); Blender=$blender.Text.Trim()
            MaterialPilot=$material.Text.Trim(); MaterialBitmap=$bitmap.Text.Trim()
            LinearVRayDiffuse=$linearDiffuse.Text.Trim(); LinearVRayReflection=$linearReflection.Text.Trim()
            ApplyMaxCameraExposure=$applyExposure.Checked; ZeroExposure=$zeroExposure.Checked
            DisableHDRIDiffuse=$disableHDRIDiffuse.Checked; UseAgX=$useAgX.Checked
        } | ConvertTo-Json | Set-Content -LiteralPath $path -Encoding UTF8
        $worker=Join-Path $PSScriptRoot 'src\Run-MaxBatch.ps1'
        $script:process=Start-Process -FilePath (Join-Path $PSHOME 'powershell.exe') -ArgumentList (
            '-NoProfile -ExecutionPolicy Bypass -File "{0}" -JobPath "{1}"' -f $worker,$path
        ) -WindowStyle Hidden -PassThru -RedirectStandardError $script:workerLog -RedirectStandardOutput (Join-Path $run 'worker.log')
        foreach ($row in $grid.Rows) {
            $row.Cells['status'].Value='Queued'
            $row.Cells['result'].Value=''
            $row.Tag=$null
        }
        foreach ($control in $busyControls) { $control.Enabled=$false }
        $script:workerFailed=$false
        $script:seen=0
        $timer.Start()
        $status.Text="$mode running"
    } catch { $status.Text=$_.Exception.Message }
}
$analyze.Add_Click({ Start-Batch 'Analyze' })
$convert.Add_Click({ Start-Batch 'Convert' })
$both.Add_Click({ Start-Batch 'Both' })
$form.Add_FormClosing({
    param($sender,$event)
    if ($script:process -and !$script:process.HasExited) {
        $event.Cancel=$true
        $status.Text='The batch is running. Wait for it to finish before closing.'
    }
})
if ($SmokeTest) {
    if ($grid.Columns.Count -ne 3 -or !$grid.AllowDrop) { throw 'UI initialization failed' }
    if (!$toolbar.Controls.Contains($openLog)) { throw 'Open log button is missing' }
    if ($customCsv.Checked -or $customBlend.Checked -or $applyExposure.Checked -or $zeroExposure.Checked -or
        $disableHDRIDiffuse.Checked -or $useAgX.Checked -or $layout.RowStyles[1].Height -ne 1) {
        throw 'Optional settings must start collapsed and output overrides must start unchecked'
    }
    $form.Dispose()
    return
}
if ($ConsoleFree) {
    Add-Type -Namespace MaxToBlender -Name NativeWindow -MemberDefinition @'
[System.Runtime.InteropServices.DllImport("user32.dll")]
public static extern bool ShowWindow(System.IntPtr handle, int command);
'@
    $form.Add_Shown({
        # The hidden process startup can suppress the first window show.
        [void][MaxToBlender.NativeWindow]::ShowWindow($form.Handle, 5)
    })
}
[Windows.Forms.Application]::Run($form)
