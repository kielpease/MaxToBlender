# MaxToBlender

## Milestone 1 converter

Run the converter in PowerShell with the source scene and a new output directory:

```powershell
.\Convert-MaxScene.ps1 -Source 'C:\Scenes\Model.max' -OutputDirectory 'C:\Conversions\Model'
```

The script runs the installed 3ds Max Batch and Blender using the current Blender startup configuration, including the user's startup scene, workspace and enabled extensions. Set `-MaxBatch` and `-Blender` to use different executable paths. Add `-FactoryStartup` for a clean Blender startup when reproducibility is more important than the user's configuration. If local PowerShell policy blocks scripts, use the process-scoped invocation `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Convert-MaxScene.ps1` with the same arguments.

The output directory contains the versioned `scene.tsv` package, the editable `scene.blend`, the `conversion-report.json` and Max logs. Inspect the report before using the output. The source opens from a temporary native copy, so relative dependencies can resolve differently. The converter captures one frame, preserves available geometry and source metadata, and records unsupported features and fallbacks in the report.

To import an existing package without running Max, use a new output path for each file:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' -b --python-exit-code 1 --python .\src\import_scene.py -- C:\Conversions\Model\scene.tsv C:\Conversions\Model\reimport.blend C:\Conversions\Model\reimport-report.json
```

See [the project specification](docs/PROJECT.md) for fixture coverage and acceptance criteria.

The synthetic fixture can be regenerated with `src/create_instance_fixture.ms` in a fresh Max Batch session. Pass `-mxsString "fixture:C:\Fixtures\InstanceSharing.max"` with a new destination.
