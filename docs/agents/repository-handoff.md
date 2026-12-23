# MaxToBlender handoff

Use `main` as the integration branch. The supported workflow converts legacy 3ds Max scenes into editable Blender scenes with native Cycles materials. V-Ray for Blender is a comparison tool for calibration. Reading the original V-Ray materials during Max extraction can require the Max V-Ray plugin.

## AHU calibration, December 23, 2026

- The local AHU V-Ray comparison used the converter's hierarchy and geometry alongside editable V-Ray materials, source lights, and the original HDRI sphere. The comparison is a separate Blender file. It does not add a V-Ray output mode to the repository.
- Match the source shot at frame 0 on `PhysCamera002`. Lights 001, 003, 005, and 006 are on. Lights 002 and 004 are off. The HDRI multiplier is 0.9, and the progressive noise threshold is 0.01.
- With light 001 only and both hosts using V-Ray CPU, the neutral diffuse test matched at the median. Restoring the source materials, GI, and HDRI left Blender 1.3% darker overall and 5.6% darker in the middle duct at the median. The original Max GPU configuration was approximately 32% brighter than Max CPU in that duct. Use the matched Max CPU settings for the next native Cycles comparison.
- The two V-Ray comparison slots `DuctsExterior [ID 3]` and `Motor` still need assignment verification. A full-scene CPU-to-CPU comparison with all four enabled lights, an external-machine smoke test, and a native Cycles render on Blender without V-Ray remain open.

The comparison scenes and EXRs are local calibration artifacts. A documented, reusable reference fixture and render archive are future work. The locally packaged converter ZIP corresponds to source commit `6aa1de8`.
