# Requirements grilling protocol
Inspired by Matt Pocock / AI Hero: https://www.aihero.dev/posts and https://github.com/mattpocock/skills . Prefer grill-with-docs if installed; otherwise follow this local protocol. This is a project-specific adaptation, not an installed upstream skill.

Read AGENTS.md, PROJECT.md and DECISIONS.md. Inspect repository, existing code and available APIs before asking questions answerable by inspection. Ask one consequential question at a time, explain the tradeoff, recommend a default and wait for the owner's answer. Do not re-ask settled requirements unless contradictory evidence emerges. Record decisions, rationale, alternatives and verification needs. Resolve dependencies before downstream choices. Timebox the first session to the first vertical slice; defer later-stage questions until relevant. If uncertain, propose a small disposable experiment and ask permission to run it. No production implementation before milestone approval.

## Question backlog (not a questionnaire to dump on the owner)
1. Which Max/V-Ray versions and legacy plugins must be supported? Which Blender version is actually installed? How long is Max access available?
2. Which representative files can be used safely? What are the critical acceptance cases and deadline?
3. Which source extraction and geometry transport preserve IDs, pivots, UVs, topology and instances? Prototype alternatives before deciding.
4. How are layers/groups, hidden objects and XRefs used? What should happen on duplicate names and missing dependencies?
5. What units and axis conventions occur? What tolerance is acceptable for dimensions and sampled transforms?
6. How does BlenderSpline actually store wall profiles? What Max construction methods dominate? How should ambiguous splines and collapsed walls be handled?
7. Which animation controller types and loops occur? When is baking acceptable?
8. Which V-Ray/legacy material classes, maps, color spaces and AO/matte configurations are actually present? What appearance deviations are acceptable?
9. Which light types, linking/shadow behaviors, cameras and environment overrides are used? Which render engine is required first?
10. Which PFlow operators matter? What fallback is acceptable?
11. What batch output naming, overwrite, logging, texture collection and failure policies are required? What studio distribution constraints exist?

After each milestone's grilling, update the spec and decision log, define acceptance tests, propose small implementation tickets, and request approval. Keep unresolved items explicit; never substitute guesses for verified runtime behavior.
