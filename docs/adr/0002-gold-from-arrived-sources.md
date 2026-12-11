# A gold uses only facts whose source has arrived by the checkpoint

Sources can arrive weeks after the event they describe, so each source has an event date and an arrival week, and
each fact is valid from the first and known from the second. The gold of a question at a checkpoint is derived
only from facts known by then; a question "as of date D" uses the event date among those facts. The trial measures
what a store keeps findable, so a gold must never depend on a source the agents have not received.

## Considered options

- **World truth at the checkpoint.** Rejected: some questions would be unanswerable from any store, and the
  failure would be counted against the arm.

## Consequences

- The same question can have different golds at two checkpoints without the world having changed, when minutes of
  an earlier meeting arrive in between.
- Late minutes can replace a value that a store already holds as current; an arm that orders by arrival instead of
  event date will be wrong.
