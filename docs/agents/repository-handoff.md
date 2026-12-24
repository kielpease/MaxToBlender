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
- The importer accepts the calibrated Physical Camera Target EV settings from V-Ray 7 CPU and GPU packages and applies `9.04 − Target EV` as Blender view exposure. Compare raw EXRs independently of that view exposure.
- The updated importer passed saved-package regressions for AHU and Building 8441 on Blender 5.2.5 LTS. Both outputs reopened, and 8441 retained its wall-cap repair. The Cycles clay comparison ran with factory startup and no V-Ray add-on enabled.

The local archive `local-review-archive/AHU-Clay-Baseline-2026-12-23/` holds the reference EXRs, Blender comparison files, test scripts, and import report. The archive is excluded from Git. The locally packaged converter ZIP corresponds to source commit `6aa1de8`.

## AHU shader findings

Use the calibrated lighting above and compare Max V-Ray CPU, Blender V-Ray CPU, and native Cycles on the same linear exposure basis. The current shader variants are offline tests.

- **Duct Int.** A 90% reflection fade using the source 0.3048 m distance and 1.0 falloff came within 5% of Blender V-Ray in both isolated duct patches. With all lights, GI, and HDRI on, Cycles was 9% darker in the middle duct and 16% brighter in the upper duct than Max V-Ray. The V-Ray HDRI on/off pair added almost no brightness to the duct interiors. Cycles added 0.0140 in the upper duct and 0.0052 in the middle duct.
- **AluminumWorn.** Source linear Diffuse RGB as Base Color, with source-derived roughness 0.245 and metalness 0.92, was the best tested candidate. The isolated Blender V-Ray patch matched Max within 0.3% at the median. Face-masked Cycles housing brightness remained about 13% darker than Max in the full shot. The hottest pixels in the original crop belonged to Duct Int behind the fan. Reducing AluminumWorn reflections darkened its midtones.
- **CopperRed.** Linear Diffuse reached 96% of Max's median brightness across 173 blade pixels, compared with 50% for the current mapping and 117% when both Diffuse and Reflection RGB were treated as linear. The candidate leaned redder, and only five sampled pixels were clear of blade edges. The HDRI added less to the copper in Cycles than in V-Ray, while the top-panel contribution was close. A global HDRI adjustment would change regions that already agree.

### Next tests

1. Compare the 90% duct fade with a full cutoff at one foot. Render each with HDRI on and off and use the top panel and copper as controls.
2. Render a higher-resolution copper blade crop in all three renderers. Measure blade interiors separately from edges.
3. Run a full-shot regression with the selected duct, aluminum, and copper variants. Check the blue filter and top panel alongside the target materials.
4. Validate on a second scene with a reflection-distance-limited material and a different metallic finish before promoting any candidate to a general converter rule.

Reference EXRs and measurement scripts are archived locally under `local-review-archive/AHU-Shader-Comparisons/`.
