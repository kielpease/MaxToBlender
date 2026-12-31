# MaxToBlender

Current portable release: [v0.1.0](https://github.com/kielpease/MaxToBlender/releases/tag/v0.1.0).

## Windows desktop launcher

To move the converter to another Windows machine, extract the full ZIP to a folder and run `MaxToBlender.vbs` from that folder. The target machine needs working 3ds Max Batch and Blender installations. Install the Max plugins required by your scenes, such as V-Ray, and make their external textures and HDRIs available. Use **Advanced settings** if your executable paths differ from the defaults.

Double-click `MaxToBlender.vbs` to open the app without a console window. Use `MaxToBlender.cmd` to see PowerShell output when troubleshooting startup. Browse or drop MAX files and folders into the queue. A folder adds its immediate MAX files. By default, outputs are saved beside their source as `Model.csv` and `Model.blend`. Existing outputs are skipped.

- **Analyze** saves one CSV per source with status, object and directly assigned material counts, cameras, lights, missing dependencies, renderer, and report paths.
- **Convert** runs the existing conversion and validation independently of Analyze. Completed files use their source names, and a failed file does not stop the other queued scenes. Per-scene JSON reports and logs go under `MaxToBlender-reports` in the destination. Select a row and click **Open report** for details.

- **Analyze & Convert** uses one Max Batch extraction per scene to produce both outputs.

Select a scene and click **Open log** to open its Max Batch log in Notepad. If the batch worker stops unexpectedly, **Open log** opens the worker error log.

The CSV and Blender destination checkboxes are off by default. With one scene queued, either checkbox lets you choose the folder and filename for that output. With multiple scenes queued, each checkbox lets you choose a common folder for that output and keeps each source basename.

Expand **Advanced settings** for executable paths and material overrides. The executable fields are optional when Max and Blender use the default installation paths. Leave **Material pilot** blank to convert supported, directly assigned Standard and VRayMtl shaders automatically. Enter a comma-separated list to limit conversion to specific material names. Use **Bitmap override** to point to a relocated diffuse bitmap with the same filename. Materials outside the supported mapping still use placeholders that preserve material slots and face assignments.

Use **Linear diffuse** and **Linear reflection** to list V-Ray materials whose respective source swatches are already linear. Enter comma-separated Max material names. Each option applies to the corresponding constant color swatch. Leave the fields blank to retain the standard color mapping. From PowerShell, use `-LinearVRayDiffuse` and `-LinearVRayReflection`.

If automatic conversion cannot find a supported diffuse bitmap, it uses the source material's diffuse color and records the missing file in the report.

For a stale bitmap path, automatic conversion checks the MAX folder and its `ref` and `textures` subfolders for a unique match with the original filename. **Bitmap override** can select the intended file when several copies exist.

Supported diffuse bitmaps retain explicit UV channel tiling, offset, and rotation around W as editable shader nodes. The mesh keeps its original UV coordinates.

Direct grayscale bump bitmaps on supported Standard and VRayMtl surfaces are packed as Non-Color and connected to an editable Bump node. Bump uses an editable 1 mm distance reference. Source bump amount is preserved in the material metadata.

For a 3ds Max Normal Bump map in Tangent mode, a direct bitmap with default explicit UV mapping becomes a Blender Normal Map node. The converter preserves the source UV channel and Flip Green setting. Additional bump layers, red flips, channel swaps, transformed UVs, and the separate VRayNormalMap wrapper are outside this mapping.

A direct, full-strength VRayMtl reflection glossiness bitmap is packed as Non-Color and drives Principled Roughness. The converter inverts glossiness and reads the bitmap directly when V-Ray's Use Roughness setting is enabled.

Multi/Sub-Object materials map Max face IDs to Blender material slots, including sparse IDs. Supported submaterials use the same shader mappings as directly assigned materials. Blender shares slots for IDs that point to the same source material, and the mesh retains the original per-face IDs in `max_face_material_id`. Faces whose IDs have no assigned submaterial get a reported placeholder.

The supported stacked Max Tiles preset converts to an editable Brick Texture using the source UV channel, tile counts, and colors. Grout width is approximate. Unmapped solid VRayMtl glass converts to Principled Transmission with the source refraction tint and IOR. V-Ray fog and separate reflection and refraction glossiness remain source metadata.

Unmapped V-Ray Coat converts to editable Principled Coat Weight, Roughness, IOR, and Tint. Basic Max Color Correction wrappers around a diffuse or bump bitmap map to editable Blender Brightness/Contrast nodes in source order, with the original UVs. The importer supports up to eight wrappers. Hue shifts, channel remapping, and advanced lightness modes are outside this mapping. Pass `-mxsString "nestedCorrection:true"` to the bitmap fixture to exercise one and two wrappers with V-Ray GI enabled.

Supported VRayMtl shaders expose Diffuse Color, Reflection Color, Metalness, Roughness, and Reflection IOR in an editable shader group. Unmapped metallic surfaces use Diffuse for Principled Base Color and retain the source Metalness. On Blender versions with the Cycles Raycast node, the group also exposes **Dim Amount**, **Dim Distance (m)**, and **Dim Falloff**, including on supported textured materials and solid glass. **Dim Amount** starts at 0 unless the source enables a supported distance fade. The probe follows the ideal reflected ray and retains 10% of the original shader at full distance. On supported solid glass the fade scales specular level and preserves transmission.

Floor materials use their exported V-Ray swatches, roughness, metalness, and fade settings. The separate floorplan exposure calibration applies with V-Ray GI off, a supported source Target EV, and Filmic / Low Contrast. An explicit exposure override takes precedence. Opaque unmapped V-Ray door materials identified by name start matte and retain the source diffuse color. A VRayLightMtl with a supported VRayDirt Light Color map becomes an Ambient Occlusion and Emission shader. Its radius is converted to Blender units, while the V-Ray falloff and distribution remain source metadata.

A VRayLightMtl with a direct HDR or EXR Light Color bitmap and supported explicit UVs converts to mesh emission in Cycles. The converter packs the linear image and keeps the source mapping, emission multiplier, sidedness, and primary and secondary ray visibility.

The converter looks for supported XYZ Euler rotation tracks in every scene. The AHU orientation-constraint fixture uses its separate sample and import scripts.

For the Maui ACC review, use `-AutoMaterials -AnimationPattern 'AirCooledChiller_FanBlades_*' -DiffuseMetalBase 'Metal1_VR,Metal2_VR,Metal3_VR'`. The animation option preserves source keys on supported linear and flat XYZ rotation tracks with constant extrapolation. The material option uses the listed V-Ray materials' diffuse color for Principled Base Color and preserves source Metallic.

To reproduce the approved Maui color comparison, also pass `-LinearVRayDiffuse 'GenOrange,Floor,ACC_Tan,Material #30'`. The option reads the selected unmapped V-Ray diffuse swatches as linear RGB. Textures and reflection colors use their existing color handling.

Wall meshes identified by the object or layer name are checked for overlapping horizontal top faces. A successful repair preserves the original imported mesh in the Blender file. Use `-RepairWallCaps` to specify the mesh names explicitly.

V-Ray plane lights in Radiant power or Default (image) mode convert to normalized Cycles area lights. Radiant power uses `1.44 × source watts`. Default (image) uses `3.16 × source multiplier × light area in m²`. Other unit modes and older packages without unit information use the reported preview mapping.

V-Ray light color values are divided by 255 to recover the source linear RGB. Light power and camera exposure are applied separately.

V-Ray plane lights map Affect Reflections to Cycles Glossy ray visibility. Turning Glossy off also suppresses the light's separate V-Ray specular contribution. The source settings are retained in light metadata.

When the source V-Ray scene disables GI, the converter sets Cycles Diffuse Bounces to zero and assigns a black World with zero strength. GI-enabled scenes retain the Blender startup World and bounce settings.

The converter retains the Blender startup exposure by default. **Set exposure to 0** in Advanced settings (or `-ZeroExposure` in PowerShell) sets the converted scene to zero without changing Blender's startup file. For the calibrated V-Ray 7 Physical Camera Target EV setup, **Apply Max camera exposure** (or `-ApplyMaxCameraExposure`) applies `9.04 − Target EV` for the captured shot or when all imported cameras agree. Supported cameras store their calculated stops even when the option is off.

**Use AgX (no look)** (or `-UseAgX`) overrides the startup view transform for the converted file. **Disable HDRI mesh diffuse rays** (or `-DisableHDRIDiffuse`) disables diffuse visibility for supported converted HDRI emission meshes and preserves their other ray-visibility settings. Both options are off by default.

## Milestone 1 converter

Run the converter in PowerShell with the source scene and a new output directory:

```powershell
.\Convert-MaxScene.ps1 -Source 'C:\Scenes\Model.max' -OutputDirectory 'C:\Conversions\Model'
```

The script runs the installed 3ds Max Batch and Blender using the current Blender startup configuration, including the user's startup scene, workspace and enabled extensions. Set `-MaxBatch` and `-Blender` to use different executable paths. Add `-FactoryStartup` for a clean Blender startup when reproducibility is more important than the user's configuration. If local PowerShell policy blocks scripts, use the process-scoped invocation `powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Convert-MaxScene.ps1` with the same arguments.

The output directory contains the versioned `scene.tsv` package, the editable `scene.blend`, the `conversion-report.json` and Max logs. Inspect the report before using the output. The source opens from a temporary native copy, so relative dependencies can resolve differently. The converter captures evaluated geometry at the saved frame, imports supported XYZ Euler rotation tracks, preserves available source metadata, and records unsupported features and fallbacks in the report.

Use `-AutoMaterials` to enable the same automatic mapping from PowerShell. Use `-MaterialPilot AluminumWorn` to select the AHU fixture's editable Principled shader and retain the source V-Ray parameters, or pass a comma-separated list to select several directly assigned materials. The mapping covers opaque VRayMtl or Standard materials and can pack one full-strength sRGB diffuse Bitmaptexture per material that uses an explicit map channel with default UV transforms. Other materials use placeholders. Use `-MaterialBitmap <local-image-path>` with either mode if a bitmap moved to another folder with the same filename. To reproduce the bitmap test, use `src/create_bitmap_material_fixture.ms` with a PNG path and convert the resulting Max file with `-AutoMaterials`.

To import an existing package without running Max, use a new output path for each file:

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' -b --python-exit-code 1 --python .\src\import_scene.py -- C:\Conversions\Model\scene.tsv C:\Conversions\Model\reimport.blend C:\Conversions\Model\reimport-report.json
```

See [the project specification](docs/PROJECT.md) for fixture coverage and acceptance criteria.

The synthetic fixture can be regenerated with `src/create_instance_fixture.ms` in a fresh Max Batch session. Pass `-mxsString "fixture:C:\Fixtures\InstanceSharing.max"` with a new destination.
