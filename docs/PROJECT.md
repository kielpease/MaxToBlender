# MaxToBlender — working specification
Status: requirements baseline, not approved implementation design. Direction: 3ds Max/V-Ray to Blender (Cycles first proposed, Eevee compatibility later). Context: BAS architectural floorplans and HVAC assets, including animated equipment and legacy scenes. Confirm installed versions, library size, team and migration deadline during grilling.

## Objective and priorities
Convert existing scenes reliably and as accurately as possible for continued production editing. Preserve scene structure, geometry and functional behavior; approximate renderer-dependent appearance transparently. Audit only as needed to enable conversion. Reusable studio assets and pattern analytics are secondary.

## Requirements
### Scene and geometry
- Preserve units (system/display), axes, frame start/end/current, FPS including fractional rates, render resolution, pixel aspect, active camera, background and relevant render settings.
- Preserve object names (record any unavoidable Blender renames), unique package IDs, nested layers as collections, groups as appropriate parent empties, parent/child links, local/world transforms, pivots, visibility, frozen/selectability states, instances and shared data. Collections and parenting are separate relationships. Preserve empty layers and hidden source copies.
- Preserve evaluated geometry, topology where feasible, normals/smoothing, UV channels, face material IDs, dimensions, modifier stack metadata and negative/nonuniform scales. Preserve editable modifiers where proven equivalent; retain evaluated fallback.
### Splines, walls and helpers
- Export all spline contours, knots, handles, segment types, closure, interpolation, local plane, pivots, renderability, profile dimensions, orientation/alignment, caps, offsets, UVs, material IDs, Extrude/Sweep and other modifiers.
- Distinguish controller rectangles/circles/custom shapes (non-rendering curves), dummy boxes (empties with appropriate display size), path curves and modeling splines using source properties and relationships, not names or parenting alone. Ambiguous cases must be reported; a spline may have multiple roles.
- Reconstruct wall centerline profiles with height/width, closed footprint extrusions, holes and multiple contours separately. Preserve intersections, openings and geometry. Inspect https://github.com/kielpease/BlenderSpline and local implementation before designing compatibility; no invented API. Keep native scene usable without add-on where feasible. Preserve original hidden spline plus editable poly if both exist. Collapsed poly without source spline stays mesh; optional reverse reconstruction deferred. Use evaluated mesh if profile conversion fails comparison; avoid duplicate visible geometry.
### Animation
- Preserve master equipment controllers, fan rotation, damper movement, nested links and pivots. Capture keys, time units, interpolation, tangents, rotation order, looping/out-of-range behavior, constraints, path links, wire parameters and script controllers. Preserve multi-turn rotation; compare intermediate frames, not just endpoints. Native F-curves/constraints/drivers where equivalent; bake evaluated motion when needed, flag loss of editability. Never execute arbitrary source scripts in Blender.
### Materials and maps
- Support VRayMtl (including copper/metal presets by actual parameters), VRayLightMtl, VRayDirt map and AO material combinations, Multi/Sub-Object, legacy Standard, bitmap/VRayBitmap/VRayHDRI, Color Correction, normal/bump. Inventory unknown legacy HDRI/light probe class rather than assuming its name. Capture legacy matte/shadow and environment maps when present.
- Traverse actual material/map graph recursively with shared IDs, slots, enabled states, amounts, parameters and connections. Preserve sparse/nonsequential material IDs and polygon assignments, shared materials, bitmap paths, alpha, UV channels, tiling/offset/rotation, mapping projection, gamma/color space. Collect textures/HDRIs/IES with collision-safe paths and missing-file reporting.
- Convert VRayMtl to Principled, LightMtl to emission or appropriate world setup, Dirt to AO shader where supported; Standard to Principled; Multi/Sub to material slots; color correction to equivalent nodes. Reflection/glossiness/metalness/refraction mappings require version-specific tests; preserve raw parameters. No claim of exact visual equivalence. Native editable node graphs preferred.
### Lighting, cameras, render configurations
- Recreate rectangular/disc area lights, sphere/point, spot, sun/directional, dome/world HDRI, mesh emission and IES where applicable. Preserve position, orientation (axis conventions), dimensions, color/temperature, enabled state, shadow toggle, camera visibility, diffuse/specular/reflection contribution, directionality, normalization, units, animation and hierarchy. Calibrate energy by light type; retain source values. Verify engine/version support for each property.
- Preserve illumination and shadow include/exclude lists independently; reconstruct linking collections without disrupting original hierarchy. Verify semantics and engine support; flag unsupported cases.
- Cameras: perspective/orthographic, lens/sensor, framing, targets, clipping, DOF, animation. Environment: HDRI rotation/projection, lighting vs visible background, overrides, exposure/tone mapping and transparency. Preserve white clay overrides, AO (including Dirt+LightMtl), white masks/matte, shadow passes, render elements and exclusions as appropriate view layers/compositor configurations. Distinguish white diffuse from unlit white masks.
### Particle Flow
- Audit PF Source, events, operators, dependencies, emitters, birth, position, speed, rotation, shape instances, scale, age/delete, forces and material assignments. Convert common setups to editable Geometry Nodes only after inventory and tests; use evaluated cache/baked animation when necessary and report limitations. Do not assume universal event mapping.

## Proposed architecture (validate before committing)
MaxScript or supported Max API extraction shared between auditor and exporter -> versioned intermediate package -> Blender Python importer -> validation -> .blend + conversion report. Package should retain source IDs, raw metadata, evaluated geometry, textures and animation; support reimport without Max. Use explicit unit/axis/time conventions and schema version. Import in stages: create collections/objects, resolve references, reconstruct transforms/materials/animation, validate. Define duplicate-name mapping and deterministic asset paths. Preserve originals; batch open read-only in intent, never save source, isolate failures, handle dialogs/missing plugins, log and resume; atomic output and explicit overwrite policy. Test on copies in isolated sessions.

Direct Max polygon extraction is the accepted primary Milestone 1 transport for supported Editable Poly geometry. The prototype carried original face IDs, UV corners, node transforms, and instance relationships into Blender. Tuned FBX remains a candidate evaluated-geometry fallback that requires separate validation before use. Prefer Blender's native FBX importer for any follow-up comparison of object-offset pivots. Verify actual visible walls, hierarchy, evaluated modifier stacks, additional UV channels, normals, and negative or nonuniform scales before expanding the tested coverage.

## Audit
Start with representative scenes, not whole-library analytics. Single scene then batch: inventory class names, versions, plugin dependencies, modifier stacks, maps/materials, layers/groups, links, animation, lights, cameras, render passes, PFlow and missing assets. JSON detailed records, CSV summaries; HTML optional. Record extraction errors and unknown classes. Later aggregate recurring rigs/materials/workflows if useful; do not delay conversion.

## Milestones (proposed)

The Phase 0 and Milestone 1 reference configuration uses the owner's home machine: 3ds Max 2026.3.3 Security Fix (build 28.3.3.31043), V-Ray 7 Update 2 Hotfix 1 (7.20.02 build 00000), and Blender 5.2.5 LTS (build 5f2fd03c4701). Run full fidelity comparisons at home and a conversion smoke test on one work machine using an approved fixture copy. Check that conversion completes, the Blender output reopens, and any missing plugins or assets are reported. Record exact application and plugin versions for each run. Use discrepancies to identify which workplace versions and legacy dependencies need further checks.

0. Confirm scope and versions; audit representative files; test extraction and transport.
1. Vertical slice: simple equipment and floorplan geometry, scene settings, layers, groups, pivots, instances, UVs and material IDs; validation and fallback.
2. Animated AHU and wall splines: controllers, links, animation, profile integration, collapsed poly fallback.
3. Camera placement and basic lighting. The AHU shot, editable camera targets, native lights and object-level light/shadow linking are complete for the tested scope. Camera framing, lens and output geometry, light placement and dimensions, and a neutral clay comparison were verified. Renderer-dependent differences are recorded in the decision log.
4. Core and legacy materials/maps, asset collection and visual comparisons. Use the verified shot as a reference. Continue with advanced lighting and rendering, including environment/HDRI, V-Ray layer linking, photometric calibration, exposure, and AO/matte passes.
5. Particle Flow and remaining audited high-value features.
6. Batch conversion, resumability, packaging and artist acceptance. Introduce batch smoke tests earlier; don't wait until the end.
7. Optional reusable asset library and workflow analytics.

## Acceptance and validation

The owner selected `MauiHPC__MSTR_05.max` as the first Phase 0 architecture fixture. The initial Max Batch inventory confirmed feet-based geometry, layers, substantial parenting, hidden and frozen nodes, and both mesh and shape classes. Use these as source checks in transport comparisons. Verify unresolved texture references from the original project context before judging appearance. Most production test scenes reside on work machines, OneDrive, or SharePoint.

For Milestone 1, convert the visible Editable Poly walls to native Blender meshes that support polygon editing. Preserve source polygon boundaries where supported and validate evaluated wall geometry. Report any triangulation or topology change. Preserve separate hidden Line objects, including `Walls_000`, as hidden editable Blender curves with their source profile settings. Compare spline contours, knot positions, handles where applicable, closure, and profile settings against Max. Validate Blender-side wall profile generation in Milestone 2.

Milestone 1 requires both the Maui architecture scene and `AHU_Type10_01.max`. Use Maui to validate wall geometry, hidden spline data, layers, and parenting. Use the AHU actuator hierarchy and nonzero object offsets to validate parenting and pivot placement. Max's Instance Manager found no shared instances in the AHU. A supplemental synthetic fixture uses three objects with the same asymmetric Editable Poly geometry: an original, a true Max instance with a distinct translation and rotation, and an independent copy. In Blender, verify separate object transforms, one shared mesh datablock for the instance pair, and a separate datablock for the copy. Editing the shared mesh should affect both linked objects.

### Milestone 1 scope and acceptance

Implementation and home-machine fixture comparisons are complete. Workplace acceptance remains pending one work-machine smoke test. Run the converter using the instructions in [README.md](../README.md).

Source-hidden objects start hidden with Blender's per-view-layer Outliner eye toggle. Artists can reveal and select them using that toggle. Preserve source render visibility and frozen selectability separately.

Produce a versioned package, an editable `.blend`, and a conversion report for the three fixtures. Convert supported static geometry at the captured frame. Retain the in-scope scene settings, layer and group membership, parent links, visibility, pivots, UVs, and raw face material IDs. Preserve hidden wall curves and profile settings. Inventory animation, renderer-dependent features, and unsupported data for later milestones. Report any approximation, fallback, or failure and block acceptance when required geometry or relationships are missing. A tuned FBX fallback would need its own validation before use.

- **Maui.** Compare visible wall polygons and geometry, layer membership including empty layers, hidden state, and hidden spline contours and profile metadata.
- **AHU.** Compare actuator parent links, pivots, and world-space geometry at the captured frame. Use `Actuator_070` and `Actuator_071` as named pivot checks.
- **Synthetic bracket.** Verify polygon boundaries, independent transforms, shared mesh editing for the instance pair, and isolation of the independent copy.
- **Thresholds.** Use a maximum absolute distance of 0.1 mm for corresponding world-space vertices and pivots after unit conversion. Compare required topology, hierarchy, instance membership, and raw face material IDs exactly. Report mismatches and measured error in the conversion report.
- **Runtime.** Run full comparisons on the home reference configuration, reopen each `.blend`, and run one conversion smoke test on a work machine.

Some Max polygons use repeated boundary vertices to represent openings. Blender rejects those loops. For such faces, import Max's evaluated triangles, retain the raw loops in the package, and record the source polygon index on every replacement face. Preserve and compare the surrounding polygons normally.

Implementation order:

1. Define the package fields and fixture comparisons. Build the shared Max extractor for scene structure, polygon meshes, and hidden wall curves.
2. Build the Blender importer for native editable meshes and curves. Recreate transforms, mesh sharing, scene organization, and the required metadata.
3. Generate the conversion report, validate all fixtures end to end, and run the workplace smoke test.

Fixtures: simple HVAC, animated AHU with fan and damper, architectural floorplan with spline and poly walls, complex light/HDRI/AO scene, legacy materials/PFlow scene. Include duplicate names, nested layers/groups, hidden objects, instances, sparse material IDs, missing textures, unusual transforms, multi-turn rotation, profile holes and mixed controller/modeling curves. Use synthetic fixtures plus approved production copies. Compare counts, stable ID mappings, bounds/dimensions, transforms, pivots, hierarchy, instance relationships, topology/UV/material assignments, frame settings and sampled animation; compare camera framing, light sizes and linking, representative beauty/AO/matte renders. Agree numeric tolerances and visual review criteria before claiming fidelity. Report exact/within tolerance, approximated, fallback, unsupported, missing, failed and not tested separately. Block success on missing critical geometry/links or failed validation. Preserve report and package alongside output. Verify output reopens and renders on a clean Blender installation; test batch recovery and repeated imports.

## Non-goals
Universal MAX parser, pixel-identical cross-renderer results, automatic reconstruction of every collapsed mesh, universal procedural/PFlow conversion, studio analytics before migration, mandatory toolbar dependency. Optional BlenderToolbar entry later; no cross-repo changes without approval.
