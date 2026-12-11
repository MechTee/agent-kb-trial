# Agent knowledge-base trial

A controlled trial of knowledge-base layouts that coding agents build and query themselves, scored against a
synthetic consultancy whose true facts are known.

## Language

### World and corpus

**Ledger**:
The hidden list of true facts about the synthetic world; the only origin of gold answers.
_Avoid_: ground truth file, answer key

**Fact**:
One ledger entry: a value of one attribute of one subject, valid from a date on.

**Source**:
One document of the synthetic consultancy (meeting transcript, email, chat, charter, decision record) that agents ingest.
_Avoid_: document, file, note

**Scene**:
The structured account of what is said in one source: ordered turns with speaker, referent, corrections, tentative remarks and references back to earlier sources.

**Corpus**:
One generated world as agents receive it: its sources, ledger and questions for one seed, mode and size rung.

**Mode**:
The kind of difficulty a corpus is generated with: `basic` (plain statements), `hard` (lexical variation) or `structural` (difficulty in how facts are spread, linked and contested).
_Avoid_: difficulty level, hard corpus (for anything but mode `hard`)

**Size rung**:
One of the declared corpus sizes: S (pilot size, for tests), M (larger than one context window), L (a per-project search exceeds one context window).

**Authority rule**:
The rule for which of several conflicting statements is true; it is written down in a source of the world itself.

**Tentative statement**:
A statement in a source that proposes a value which is not decided; it never becomes a fact.
_Avoid_: rumour (the `hard` mode's marked variant only)

**Event date**:
The day on which what a source describes took place; a fact is valid from it.

**Arrival week**:
The week in which a source reaches the agents; a fact is known from it. It can be later than the event date.
_Avoid_: document date, ingest date

### Questions

**Gold**:
The correct answer to a question at its checkpoint, derived from the facts known by then. It is a ledger value, a count or a set of ledger items, never free text.

**State question**:
A question whose gold needs several sources combined over time: the current value after changes (update), a count (aggregation) or a set of items (set).

**Abstention**:
The correct answer when the knowledge base cannot give a value: the matter was never mentioned, or it was discussed in tentative statements and never decided.

### Trial

**Arm**:
One knowledge-base layout under test, with its own instructions.

**Checkpoint**:
A week at whose end the store is snapshotted and questions are asked.

**Development seed**:
The seed on which the generator's feature rates are calibrated; it is never used for arm comparisons.

**Calibration**:
Setting the generator's feature rates against the raw-dump arm only, on size rung M of the development seed, before the rates are frozen.
_Avoid_: tuning

**Round-trip check**:
The acceptance test for a re-rendered source: a model from a family not under test must recover every fact of the scene from it.
