# Structural difficulty is generated in the world model, not by the renderer

The `hard` mode varied only wording, so a search plus a small model resolved it at query time. In the `structural`
mode the generator emits scenes (ordered turns with speaker, referent, corrections, tentative statements and
references back to earlier sources) and the template renderer writes them out with that structure intact. An LLM
re-render is optional and is accepted only by a round-trip check: a model from a family not under test must
recover every fact of the scene from the rewritten source, otherwise the template text is kept.

## Considered options

- **An LLM invents the structure from flat facts.** Rejected: the difficulty would depend on what one model wrote,
  the corpus could not be regenerated offline from its seed, and no check could confirm that a fact survived.
- **Keep the literal string check on re-renders.** Rejected: a fact carried by a pronoun, a relative date or a
  correction never appears literally, so every such source would fall back to the template.

## Consequences

- Golds stay derivable from the ledger alone, and the offline tests need no model.
- An LLM-rendered corpus cannot be regenerated from its seed. A corpus used for arm runs is kept as a release
  asset, with its checksum, seed, mode, size rung and generator commit in a tracked manifest.
