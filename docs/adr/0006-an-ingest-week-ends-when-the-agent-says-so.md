# An ingest week ends when the agent says it is complete

Agents sometimes end their turn with half of a week's documents filed. The runner asks for a status line. If it does not say
`STATUS: complete`, the runner tells the agent to go on, in the same session, up to twelve turns.

## Considered options

- **One turn per week, whatever comes out.** Rejected: GPT-6 Luna in Codex CLI stopped after a fraction of the documents, so
  the arms would have been compared on how long an agent's first turn is.
- **Continue in a new session.** Rejected after a pilot: the agent no longer knew what it had read and started again.
- **A second pass over every week.** Rejected: one sentence about the output limit of Codex's shell tool solved the
  same problem, and a pass over everything again would have cost about as much as the first.

## Consequences

- Every turn counts towards the cost of a build.
- A week whose last turn is still incomplete is committed as it is and counted in the results as unfinished.
