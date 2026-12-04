# MaxToBlender agent instructions
Read docs/PROJECT.md and docs/GRILLING.md before planning or editing. The project is a migration tool from 3ds Max to Blender, not the reverse. Fidelity and future editability outrank convenience and feature breadth.

- Inspect existing repository and BlenderSpline implementation before assuming APIs or replacing files.
- Start with requirements grilling; do not implement until the owner approves the first milestone. Record decisions in docs/DECISIONS.md; distinguish proposed, accepted and tested.
- Never save over source MAX files or silently discard unsupported data. Do not commit production assets, credentials or proprietary plugin binaries.
- Preserve source metadata and evaluated geometry; prefer native editable Blender objects. Report every approximation, fallback and failure.
- Develop vertical slices with reproducible fixtures and source/destination comparisons. Do not claim runtime validation without running the relevant Max/Blender versions.
- Keep audit and export extraction shared; do not turn analytics into a prerequisite for migration.
- Ask before changing related repositories or installing dependencies. Keep changes small and reviewable.
