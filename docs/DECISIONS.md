# Decision log
## Established requirements from owner discussion
- Direction: Max to Blender; accurate, reliable migration for future work is primary.
- Preserve scene organization, settings, controller linking, animation, materials, lights and wall spline editability where feasible.
- Audit is useful, but workflow analytics are secondary.
## Proposed, not yet approved or tested
- Shared Max extraction, versioned intermediate package, native Blender importer and automated validation.
- Cycles first; FBX candidate only; evaluated geometry fallback; optional BlenderSpline and BlenderToolbar integration.
- Grilling before each milestone, starting with representative-scene audit and transport prototype.
## Open
Versions, repository state, test assets, deadline, transport, schema, tolerances, spline API, renderer-specific mapping and batch policy.

For new decisions record date, status, question, decision, rationale, alternatives and verification evidence.

### 2026-12-03 — Reference configuration for Phase 0 and Milestone 1

- **Confirmed inventory.** The owner's home screenshots identify 3ds Max 2026.3.3 Security Fix (build 28.3.3.31043) and V-Ray 7 Update 2 Hotfix 1 (7.20.02 build 00000). Work laptop, desktop, and coworker versions may vary. Exact workplace versions remain open.
- **Accepted.** Use the confirmed home Max and V-Ray builds with local Blender 5.2.5 LTS for full fidelity comparisons. Include one work-machine smoke test to check that conversion completes, the Blender file reopens, and any missing dependencies are reported. Workplace version coverage can expand if a representative scene exposes a compatibility issue. Work machine and smoke-test fixture selection remain open.
- **Rationale.** A single configuration isolates conversion problems from version differences. Legacy scenes may still require their original Max version or plugins to evaluate correctly.
- **Alternative.** Include a known legacy configuration in the first acceptance matrix if a priority scene already requires it.
- **Evidence and verification.** The home application's About dialogs confirm the Max and V-Ray versions. Running `blender.exe --version` confirmed Blender 5.2.5 LTS (build 5f2fd03c4701) and a separate 5.0.1 install. Scene evaluation and conversion remain untested. The local BlenderSpline manifest declares a Blender minimum of 5.2.4. Its profile code uses a Geometry Nodes modifier on a native curve and exposes width and height inputs. Compatibility with migrated wall profiles remains open.

### 2026-12-03 — Access to test scenes

- **Confirmed.** The owner can make initial Max model files available at home. Most test scenes are on work machines, OneDrive, or SharePoint.
- **Accepted fixture selection.** Start Phase 0 with the owner-selected architecture scene, `MauiHPC__MSTR_05.max`. This gives the first audit a representative building model. A small HVAC assembly remains a candidate for a separate, focused pivot and hierarchy test.
- **Tested in Max.** 3ds Max Batch 2026.3.3 build 28.3.3.31043 loaded a temporary native copy with Safe Scene enabled and V-Ray 7 Update 2 Hotfix 1 as the current renderer. SHA-256 of the source and test copy matched after the audit. No conversion or work-machine acceptance run was performed.
- **Observed.** 954 nodes across 33 layers, including two empty layers. The inventory classified 887 nodes as geometry, 62 as shapes, four as V-Ray lights, and one as a physical camera. It counted 802 parented, 61 hidden, and 10 frozen nodes. The file uses feet at system scale 1.0 and US display units. Render resolution is 3840 × 2160 at 30 fps over frames 0–100.
- **Dependencies.** The load reported no missing DLLs, and the live queries found zero scene and object XRef records. The asset registry separately listed a self-named XRef entry and four unresolved bitmap/HDRI references in the temporary-copy session. Two matching bitmap filenames exist under the source reference tree. The material traversal found VRayMtl, VRayLightMtl, Multi/Sub-Object and Standard materials, plus bitmap, VRayDirt, Bricks and Color Correction maps.
- **Coverage limits.** The listener reached the end of the inventory, but Max Batch returned -130. Its system log reported that V-Ray could not read an OCIO profile from a Max 2025 installation path. The relationship between that error and the exit code is unverified. Transform key queries were inconclusive. The inventory did not evaluate mesh fidelity, spline roles, instance relationships, or material appearance. Milestone 1 acceptance remains open.

### 2026-12-03 — Wall representation in the architecture fixture

- **Accepted requirement.** Visible walls are expected to be Max Editable Poly objects and should remain polygon-editable in Blender. Preserve polygon boundaries where supported, validate evaluated geometry, and report topology changes.
- **Owner evidence.** The scene contains separate hidden wall splines with render profiles. The screenshot shows `Walls_000` as a Line with a rectangular profile and both render and viewport geometry enabled in the Line settings. Object visibility is a separate property. Verify wall classifications and profile values through extraction.
- **Accepted for Milestone 1.** Preserve hidden wall splines as native hidden, editable curves and retain their source profile settings. This keeps the construction data available while the first slice validates the visible wall geometry. Working profile generation was considered for Milestone 1 and deferred to Milestone 2. Extraction and Blender round-trip validation are pending.

### 2026-12-03 — Milestone 1 acceptance fixtures

- **Accepted.** Require both `MauiHPC__MSTR_05.max` and a separate HVAC fixture. An architecture-only pass would leave pivot and instance behavior without a focused acceptance case.
- **Accepted HVAC fixture.** The owner selected `AHU_Type10_01.max`. Verified that the file is accessible in the local models directory.
- **Tested in Max.** 3ds Max Batch 2026.3.3 loaded a temporary native AHU copy with Safe Scene enabled and returned exit code 0. Source and copy SHA-256 matched after the run. The inventory found 521 nodes across 38 layers, including 428 geometry nodes, 85 shapes, six lights, and two cameras. It counted 454 parented, 285 hidden, and 86 with nonzero object position offsets. The scene uses feet and V-Ray GPU 7 Update 2 Hotfix 1.
- **Acceptance candidates.** `Actuator_070` and `Actuator_071` are both parented to `_CTRL_Actuator007` and have nonzero geometry offsets relative to their pivots. Instance Manager returned only the queried node for all 521 nodes.
- **Dependency and coverage limits.** Max found zero live scene or object XRefs and reported no missing DLLs. The asset registry did not resolve one bitmap and two Substance render-script entries from the temporary copy. Render scripts were not run. Transform-key queries remain inconclusive. Both scenes still require source-to-Blender comparisons.
- **Accepted.** Add a synthetic instance case alongside the two production fixtures. Use one asymmetric Editable Poly, one true instance with its own placement, and one independent copy of the original geometry. This checks both preservation of sharing and correct handling of identical but independent geometry.
- **Tested in Max.** Created and reopened `InstanceSharing.max` in 3ds Max Batch 2026.3.3. The bracket has 12 vertices and eight faces. Instance Manager returned two members for the original and one for the independent copy. The transport probe below verified mesh sharing in Blender.

### 2026-12-03 — Phase 0 geometry transport comparison

- **Tested.** Compared a disposable MaxScript polygon extract and FBX import in Max 2026.3.3 and Blender 5.2.5 LTS. Samples were the bracket with an in-memory pivot offset and sparse IDs 1, 7, and 19 on the independent copy, an 18-face polygon sample evaluated from a copy of the hidden Maui `Walls_000` spline, and Maui's six-face `AirCooledChiller_25` with UV channel 1.
- **Direct.** Reconstructed all source face boundaries in their original winding, the bracket instance pair and independent copy, the tested pivots, raw face-ID assignments, and all 24 UV corners with zero measured UV difference. Maximum measured world-space vertex error was about 0.00000054 m.
- **FBX.** The first export triangulated the eight-face bracket to 20 triangles even with `Triangulate=false`. Setting `PreserveEdgeOrientation=false` retained all eight boundaries. Blender's native FBX importer preserved the offset pivot and mesh sharing. The legacy importer shifted that pivot by about 0.262 m with the same FBX. Both importers retained the chiller sample's UV corners and mapped its six raw face IDs to a single material slot. The sparse Multi/Sub bracket assignments survived the tuned export.
- **Limits.** This was a geometry probe. The wall sample was derived from the hidden spline and did not test an existing visible wall mesh. The probe did not validate material appearance, hierarchy, modifier evaluation fidelity, normals, or other UV channels. Max Batch returned -130 after emitting the completion marker for the Maui run. Blender imported all four exported files successfully, and the Maui test copy matched the original file hash.
- **Accepted.** Use direct polygon extraction as the primary transport for supported Editable Poly geometry in Milestone 1. The probe demonstrated source polygon boundary, pivot, face-ID, UV, and instance preservation on the tested samples. Tuned FBX remains a fallback candidate pending separate validation. Report topology changes and preserve original face IDs separately wherever possible. Milestone approval and full-fixture validation remain pending.

### 2026-12-03 — Milestone 1 position tolerance

- **Accepted.** Require a maximum absolute distance of 0.1 mm for corresponding world-space vertices and pivots in the Maui and AHU fixtures after unit conversion. Apply the same threshold to the synthetic bracket in the acceptance proposal. Require exact agreement for in-scope polygon boundaries, parent links, instance membership, and source face material IDs.
- **Rationale and verification.** The transport probe stayed under 0.001 mm on its direct-extraction samples. The full fixtures have yet to be measured. Report any exceedance before considering a wider threshold.
- **Approved.** The owner approved the first implementation scope, fixture checks, and work sequence on 2026-12-03. Acceptance requires the full fixture runs and work-machine smoke test.

### 2026-12-03 — Milestone 1 implementation and home validation

- **Tested.** Max 2026.3.3 and Blender 5.2.5 LTS converted and reopened all three fixtures. Maui preserved 954 source nodes with maximum vertex and pivot errors of 0.00394 mm and 0.00214 mm. The AHU preserved 521 nodes with errors of 0.01526 mm and 0.00054 mm. The three-node bracket had 0.00036 mm maximum vertex error and zero measured pivot error.
- **Editing checks.** Reopened Maui and verified editable n-gons on `Walls__Poly4` and the hidden `Walls_000` curve with its 8.0 × 0.8 source profile. Verified the two named AHU actuators' parent links and the bracket's shared edit behavior using a temporary in-memory mesh edit.
- **Fallback tested.** Repeated-vertex face loops required Max's evaluated triangles for 52 Maui faces across 14 meshes and 36 AHU faces across 12 meshes. The source loops remain in the package. Maui's Instance Manager returned relationships between different object stacks, which were preserved as metadata while their evaluated meshes remained separate.
- **Runtime limits.** Maui completed extraction and passed Blender validation despite Max Batch exit -130. The Max log records an unreadable legacy OCIO profile. The converter records unresolved assets and uses material placeholders. Source file hashes were verified around extraction.
- **Acceptance pending.** One work-machine smoke test remains. Record the machine's exact application and plugin versions, conversion outcome, Blender reopen result, and dependency differences.

### 2026-12-03 — Reveal source-hidden objects in the Outliner

- **Changed and tested.** Source-hidden objects now use Blender's per-view-layer eye toggle instead of the global viewport disable. The saved Maui file contains 16 separate hidden wall curves, three hidden wall meshes, and both hidden generator meshes. After reopening the revised file, all 21 could be revealed and selected individually. Maui, AHU, and bracket reimports passed validation.

- **Owner review.** The owner confirmed that the Maui wall splines look good in the revised scene and that the AHU geometry, gizmos, parenting, collections, and hierarchies look good in Blender.

### 2026-12-04 — Work-machine smoke-test fixture

- **Accepted.** Use `VAV_3_MSTR_03.max` as a work-machine smoke-test fixture only. It does not replace or expand the formal Milestone 1 acceptance fixtures.
- **Rationale.** The scene is available on the work laptop and is suitable for checking execution, output reopening, and dependency reporting, but it has not been audited against the MS1 geometry, hierarchy, spline, and instance acceptance cases.
- **Verification planned.** Run the existing converter with the work installation of 3ds Max 2026.2, V-Ray 7 Update 2 Hotfix 1 (7.20.02 build 00000), and the installed Blender executable. Record conversion status, Max exit code/logs, Blender reopen success, unresolved dependencies, and source-hash preservation.
- **Tested.** On the work laptop, extraction completed with Max batch exit code 0 and 610 nodes; Blender 5.2.5 LTS imported 610 nodes (516 meshes, 95 curves) and successfully reopened the generated `.blend`. Maximum measured vertex error was 0.01526 mm and maximum pivot error was 0.000534 mm. The source hash was preserved and the report contained no Max error lines.
- **Observed dependencies and approximations.** The report lists eight asset records, including unresolved HDRI/bitmap paths and Substance render-script entries. Renderer-specific data, evaluated-geometry fallbacks, curve/profile approximations, UV W-component loss, bridged-polygon triangulation, and other unsupported/approximated cases are recorded in the report; this smoke test is not formal MS1 fixture acceptance.

### 2026-12-04 — Optional Spline Profile integration

- **Accepted.** The Blender importer may use the installed `spline_maker` add-on for supported Max renderable rectangular profiles. The add-on remains optional; native editable curves and preserved Max profile metadata remain the fallback when it is unavailable or the profile is unsupported.
- **Rationale.** The work laptop has Spline 1.1.0 installed for Blender 5.2.5. Its profile implementation accepts native Bézier curves and creates an editable Geometry Nodes profile modifier, but it exposes no stable public conversion API.
- **Changed.** The importer now capability-detects `spline_maker.profile`, applies Width/Height from supported Max rectangular profile fields, stores the applied add-on metadata, and records availability/application/fallback counts in the conversion report.
- **Tested.** Reimported the existing work-machine package with Blender 5.2.5. The add-on was detected, the scene reopened, validation passed, and seven non-rectangular profile nodes were explicitly retained as fallback. No importer failures occurred. A positive rectangular-profile fixture comparison remains required before claiming dimensional equivalence.

### 2026-12-04 — Saved perspective viewport state

- **Proposed and implemented.** The extractor can emit a separate `VIEWPORT` record for a Max `#view_persp` transform, and the importer restores it into Blender 3D View areas without changing the render camera.
- **Tested limitation.** The work-machine batch extraction of `VAV_3_MSTR_03.max` produced no `VIEWPORT` record even though the scene is open interactively in Max. Geometry conversion and Blender reopen passed, but saved perspective restoration is not yet verified. The report now records this as `not_tested` rather than silently falling back.
- **Next verification.** Run the viewport extraction against a fixture where Max Batch demonstrably exposes the saved interactive viewport, or add a separately approved interactive-Max extraction path. Do not claim this feature is complete until the resulting `.blend` opens at the expected perspective position.

### 2026-12-04 — Blender startup configuration

- **Accepted.** The converter uses the user's current Blender startup configuration by default, including the startup scene, workspace, preferences and enabled extensions. `-FactoryStartup` remains available for clean-room, reproducible conversions.
- **Rationale.** The installed Spline extension and the user's preferred opening workspace are part of the intended work-machine workflow. Factory startup is useful for controlled validation but prevents those settings from participating in normal scene creation.
- **Verification.** Run a fresh conversion with the default options and confirm the resulting `.blend` opens with the user's expected workspace/extension state. Use `-FactoryStartup` for formal fixture comparisons when startup-state differences would confound results.
- **Tested.** The default-startup work-machine regression passed on `VAV_3_MSTR_03.max`: Blender 5.2.5 reopened the output, imported 610/610 nodes, detected the Spline extension, returned no Max error lines, and preserved the source SHA-256. The report still marks saved perspective viewport restoration as `not_tested` because Max Batch supplied no viewport transform.
- **Correction tested.** The first default-startup run still reset the startup scene because the importer called `read_factory_settings(use_empty=True)`. The importer now clears only startup-scene objects and collections, preserving the startup screens/workspaces. A fresh run passed validation and the saved `.blend` retained the user's workspace/screen set, including the `Main` workspace and multiple 3D View areas.
