# Knowledge base: temporal fact store

`facts.db` holds what the sources say as facts with a validity period. A fact is an edge between two entities:

| Field | Meaning |
| --- | --- |
| `source`, `target` | the two entities, by full name |
| `relation` | the kind of relationship, in SCREAMING_SNAKE_CASE, for example `OWNED_BY` |
| `fact` | the relationship as one sentence that names both entities |
| `valid_at` | the date when the relationship became true or was established |
| `invalid_at` | the date when it stopped being true; empty while it holds |
| `episode` | the id of the source document (S0123) |

`sources/week-NN/` holds the source documents ("episodes") verbatim. Never edit or delete them.
Change the store only with `python3 _tools/facts.py`; run it without arguments for its commands.

## Ingest

For each new file in `sources/week-NN/`:

1. Extract all factual relationships that are clearly stated or unambiguously implied. Use entity names, not pronouns.
   Use the names that the store already uses for an entity (`facts.py entities`). A plan or promise is valid from the
   date it was stated; the planned date is the target or part of the fact.
2. Add them: write JSON lines with `source`, `relation`, `target`, `fact`, `valid_at`, `episode` and pipe them to
   `facts.py add -`. For every new fact the tool lists stored facts that are still valid and share its source entity
   and relation.
3. A stored fact that the new one contradicts is no longer true: `facts.py invalidate <id> --at <date>`. Never delete
   a fact; an invalidated fact stays as history. Do not add a fact that the store already has.

## Reading

`facts.py search "words"` finds facts that are valid now, best match first. `facts.py about "Entity"` lists all facts
of an entity. Add `--on 2026-03-01` for the state on a date and `--all` for the history too.
For verbatim detail, open the episode in `sources/` (`rg --files sources | rg S0123`). Cite the source files.
