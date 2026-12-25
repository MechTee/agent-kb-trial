# Knowledge base: Open Knowledge Format (OKF) bundle

This directory is the root of an OKF v0.3 bundle. `sources/week-NN/` holds the source documents verbatim. They are not
concepts: never edit or delete them, and expect the validator's warning W120 for them.

## Ingest

Use the `okf-generate` skill (`.agents/skills/okf-generate/SKILL.md`) to update the bundle from every new file in
`sources/week-NN/`. No person is available to answer questions during an ingest: where the skill asks for one, decide
yourself. Finish with the skill's validation step.

## Reading

Use the `okf-consume` skill (`.agents/skills/okf-consume/SKILL.md`). For verbatim detail, follow a concept's `sources`
or search `sources/` with `rg`. Cite the files you used.
