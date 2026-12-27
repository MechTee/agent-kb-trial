# Knowledge base: fact base

`facts.db` holds one fact per statement: what it is about (`source`), the property (`relation`), the value (`target`), and
the period in which it held. A fact that still holds is valid until now.
Every entry carries its date and the id of its source document (S1234). The documents themselves, if they are kept, are in
`sources/week-NN/`.

## Reading

`python3 _tools/facts.py search "words"` finds facts that are valid now, best match first. `facts.py about "Entity"` lists
all facts of an entity. Add `--on 2026-03-01` for the state on a date and `--all` for the history too. Cite the files you used.
