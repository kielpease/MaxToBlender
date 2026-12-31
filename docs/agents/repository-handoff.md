# MaxToBlender handoff

Use `main` as the integration branch. The supported workflow converts legacy 3ds Max scenes into editable Blender scenes with native Cycles materials. V-Ray for Blender is a comparison tool for calibration. Reading the original V-Ray materials during Max extraction can require the Max V-Ray plugin.

## AHU calibration, December 23, 2026

- The local AHU V-Ray comparison used the converter's hierarchy and geometry alongside editable V-Ray materials, source lights, and the original HDRI sphere. The comparison is a separate Blender file. It does not add a V-Ray output mode to the repository.
- Match the source shot at frame 0 on `PhysCamera002`. Lights 001, 003, 005, and 006 are on. Lights 002 and 004 are off. The HDRI multiplier is 0.9, and the progressive noise threshold is 0.01.
- With light 001 only and both hosts using V-Ray CPU, the neutral diffuse test matched at the median. Restoring the source materials, GI, and HDRI left Blender 1.3% darker overall and 5.6% darker in the middle duct at the median. The original Max GPU configuration was approximately 32% brighter than Max CPU in that duct. Use the matched Max CPU settings for the next native Cycles comparison.
- The two V-Ray comparison slots `DuctsExterior [ID 3]` and `Motor` still need assignment verification. The all-lights CPU clay and beauty comparisons are complete for this AHU shot. The external-machine smoke test remains open.

## AHU Cycles lighting baseline

- Fixture: `AHU_Type10_02.max`, `PhysCamera002`, frame 0, 480 × 270 linear EXR. Use neutral white diffuse equipment surfaces with the original HDRI sphere at strength 0.9. Compare with V-Ray CPU in Max. The all-lights V-Ray clay pair measured Blender 2.9% darker at the median.
- Use the generalized planar face shading fix. In the Cycles test, the black World Background has zero strength, GI uses four diffuse bounces, and the HDRI mesh contributes to glossy rays with diffuse visibility disabled. The chrome witness retained its measured reflection with diffuse visibility disabled.
- Light 001 exposed a color conversion error. Max's 0–255 V-Ray light color is already linear. Dividing by 255 preserves the exported V-Ray RGB. After correcting the color, the measured light 001 target was 12.27 W, close to the existing normalized rectangular light calculation at 12.25 W. The earlier 16.8 W test compensated for an unnecessary sRGB decode. Lights 003 and 005 remained within about 1% at 0.694 W and 0.100 W. Lights 002 and 004 are off. The 0.88 W sphere-light trial for 006 matches the brighter region and needs broader calibration.
- Compare scene-linear values before applying view exposure. Normalize the Max EXR by the source V-Ray RGB exposure multipliers `(8.229664, 8.226727, 8.222657)`. In the corrected full-clay pair, Cycles was 7.1% brighter at the median across 44,208 comparable pixels. Upper duct +8.1%, far-right duct −3.4%, fan +2.5%, middle duct +11.0%, top panel +5.5%.
- With corrected light 001 RGB and the 12.27 W trial, the revised full clay comparison measured Cycles 3.8% brighter overall at the median. Upper duct +4.5%, middle duct +7.6%, fan within 1%. The sphere-light trial and the diffuse-ray exception for the mesh HDRI remain AHU test settings.
- The importer records the calibrated Physical Camera Target EV settings from V-Ray 7 CPU and GPU packages. It retains the Blender startup exposure by default. **Apply Max camera exposure** opts into `9.04 − Target EV`. The fresh AHU import verified the startup value of +0.40 and the opt-in value of +3.04. The AHU review copy for the owner uses 0.0 with Filmic / Low Contrast. Compare raw EXRs independently of view exposure.
- The updated importer passed saved-package regressions for AHU and Building 8441 on Blender 5.2.5 LTS. Both outputs reopened, and 8441 retained its wall-cap repair. The Cycles clay comparison ran with factory startup and no V-Ray add-on enabled.

The local archive `local-review-archive/AHU-Clay-Baseline-2026-12-23/` holds the reference EXRs, Blender comparison files, test scripts, and import report. The archive is excluded from Git. The locally packaged converter ZIP corresponds to source commit `6aa1de8`.

## AHU shader findings

Use the calibrated lighting above and compare Max V-Ray CPU, Blender V-Ray CPU, and native Cycles on the same linear exposure basis. The current shader variants are offline tests.

- **Duct Int.** A 90% reflection fade using the source 0.3048 m distance and 1.0 falloff came within 5% of Blender V-Ray in both isolated duct patches. With all lights, GI, and HDRI on, Cycles was 9% darker in the middle duct and 16% brighter in the upper duct than Max V-Ray. The V-Ray HDRI on/off pair added almost no brightness to the duct interiors. Cycles added 0.0140 in the upper duct and 0.0052 in the middle duct.
- **AluminumWorn.** Source linear Diffuse RGB as Base Color, with source-derived roughness 0.245 and metalness 0.92, was the best tested candidate. The isolated Blender V-Ray patch matched Max within 0.3% at the median. Face-masked Cycles housing brightness remained about 13% darker than Max in the full shot. The hottest pixels in the original crop belonged to Duct Int behind the fan. Reducing AluminumWorn reflections darkened its midtones.
- **CopperRed.** Linear Diffuse reached 96% of Max's median brightness across 173 blade pixels, compared with 50% for the current mapping and 117% when both Diffuse and Reflection RGB were treated as linear. The candidate leaned redder, and only five sampled pixels were clear of blade edges. The HDRI added less to the copper in Cycles than in V-Ray, while the top-panel contribution was close. A global HDRI adjustment would change regions that already agree.

### AHU material closeout, December 26, 2026

Use Blender V-Ray as the comparison renderer for this shot. Keep the approved Cycles review scene as the appearance reference.

- **Copper coil and return bends.** The owner approved using the extracted diffuse and reflection RGB directly as linear. Median brightness improved from 34% to 77% of Blender V-Ray. The strongest highlights overshot. The earlier blade figures above use a different region and reference.
- **Blue filter.** The owner approved using the extracted diffuse RGB directly as linear. Median brightness improved from 19% to 79% of Blender V-Ray. The AHU review scene carries both approved material adjustments.
- **Fan housing.** With the linear-diffuse candidate and approved copper and filter in place, housing median and 95th-percentile brightness were 87% and 88% of Blender V-Ray respectively. Keep this candidate for the shot.
- **Cardboard filter trim.** The owner approved linear diffuse RGB for `Material #61`. Median brightness improved from 18% to 96% of Blender V-Ray.
- **Duct cut trim.** The owner approved linear diffuse and reflection RGB for `Material #60` after a full-shot review. The two front-facing cut strips measured 100% and 102% of Blender V-Ray median brightness. The adjacent tall side face sharing that material measured 114%. Source roughness and metalness were retained.
- **Top-panel diagnostic.** At the earlier 0.45 roughness trial, the HDRI produced the Cycles streak. That diagnostic did not establish a lighting or roughness change.
- **Fresnel and light calibration.** After explicitly disabling Fresnel on the V-Ray mirror, the center-matched HDRI probes agreed within 1% at the rim median. Under uniform white, the IOR 1.5 dielectric agreed across 0°–89°. The head-on rectangular mirror footprint was 120 × 34 pixels in both engines. The brightness matched at 0.715 W in Cycles for that fixture. The earlier roughness sweep used an unverified emitter footprint and does not establish a conversion rule.
- **Light 006.** Matching fan geometry blocked the same sample rays. The isolated flat receiver showed the same inverse-square falloff and a 4.5× level difference for the Cycles sphere diagnostic. That ratio did not generalize across the fan, so retain the existing conversion.

The AHU material visual comparison is complete. A fresh Max extraction confirmed that the selected swatch values divided by 255 agree with the Blender V-Ray shader inputs for this scene. The converter accepts independent opt-in lists for linear diffuse and reflection swatches in Advanced settings and on the command line. For this AHU, use `AluminumWorn,CopperRed,Material #59,Material #60,Material #61` for diffuse and `CopperRed,Material #60` for reflection. The exporter does not identify the encoding of arbitrary swatches, so the default mapping is preserved.

The fresh AHU package imported and reopened successfully in Blender 5.2.5. All selected swatches were verified, six objects had animation actions, and the native scene contained no V-Ray material nodes. The import had no active shot camera, so the validation render selected the imported `PhysCamera002` explicitly. Reflection distance and falloff are now mapped from enabled source properties on unmapped opaque V-Ray materials. The AHU interior validated at 0.3048 m, falloff 1.0, source roughness 0.22, and 10% shader retention at full distance. A second distance fixture verified unit conversion and the existing Floor approximation. The approved fresh conversion uses **Set exposure to 0**, **Use AgX (no look)**, and **Disable HDRI mesh diffuse rays** alongside the swatch lists above. These are opt-in choices. The ordinary converter retains startup color management and source HDRI visibility. The fan light retains its source-derived conversion. The import report lists unresolved source references and material approximations.

Reference EXRs and measurement scripts are archived locally under `local-review-archive/AHU-Shader-Comparisons/`. The `AHU-Material-Closeout-2026-12-26/` subfolder contains the calibrated material review scene and `AHU-VRay-Approved-New-Matched-Display.png`, the owner-approved fresh conversion comparison on a shared display scale.

## Floorplan defaults, December 28, 2026

- BLDG07477 validated in Blender 5.2.5 with editable distance and falloff, the approved Floor preset, and matte exterior doors. The floor color swatches were estimated from the supplied screenshot. See the README for preset values and scope.
- The saved BLDG07477 Max V-Ray beauty image was used for the Filmic / Low Contrast exposure calibration. Its GI-off conversion used +3.70 stops. The Max shot did not identify an active camera, so the comparison used the imported `PhysCamera002`. The floorplan bitmap was remapped to the local `ref` folder. The source HDRI was unresolved.

## Source-driven reflection dimming, December 31, 2026

- The approved mapping replaces the named Floor shader preset with exported V-Ray settings. BLDG07477 now uses its source 2.286 m distance and 0.9 falloff. The floorplan exposure calibration remains separate.
- Verified reconversion of BLDG07477 and fixtures for a renamed textured material, a textured material with dimming off, and solid glass. The exact user template file was outside this validation.

## Material UV portability

- **Reproduced in Blender 5.2.5 LTS.** With the existing bitmap builder, the same packed diagnostic bitmap rendered normally on a plane using `Max UV 1` and sampled black on a plane using native `UVMap`. The converter's named UV Map node was the only difference.
- Ordinary channel-1 bitmap graphs now follow the mesh's active render UV layer. Imported meshes keep `Max UV 1` and select it for rendering. The converter retains named bindings when a material uses multiple mapping channels or a non-channel-1 binding. HDRI and procedural Tiles keep their existing named paths. Bitmap transforms, image color spaces, and packed images are preserved. The `max_*_uv` properties still identify the source UV layer, and `max_bitmap_uv_mode` records active-render mode.
- **Validated.** BLDG07477 reconverted and reopened with its original imported UV layers and packed floorplan bitmap. An emission diagnostic rendered the bitmap on the actual imported `FP_7477_01` mesh. A separate Cycles diagnostic compared equivalent plane UVs under imported and native names, plus a two-channel named material with its other UV layer active. The transformed bitmap covered matching pixels after reopening. The native plane selected a separate UV map for editing to verify that the shader follows the render layer. The fixture verified rotation and tiling basis coefficients and offsets, and exercised the packed sRGB and Non-Color paths.
- **BlenderMaterialBrowser 0.1.9.** In a background Blender 5.2.5 process, the browser discovered the converted material and its Apply action assigned the same datablock to a native UV sphere. The saved scene reopened and rendered the sphere with the bitmap. The test exercised assignment without opening the floating browser window.
- **Legacy repair.** An opt-in utility is reasonable for converter-authored, single-channel materials with intact source metadata. It should clear only verified channel-1 bitmap UV bindings and corresponding tangent normal bindings, preserving transforms and reporting skipped ambiguous graphs. No utility or automatic migration is included in this change. Reconversion applies the new policy.
