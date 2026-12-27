# The world is the unit of replication

Two hundred questions about one company are not two hundred independent observations: they rest on the same documents, the
same store and the same luck during its build. The tests therefore use one value per arm and world, averaged over the two
agents, and compare arms inside worlds. Questions only make that value more precise.

## Considered options

- **Tests over questions (McNemar, bootstrap).** The pilot did this. Rejected as the main test: the intervals describe
  these very stores and would be far too narrow for a statement about other companies. The question bootstrap is still
  reported, with that restriction.
- **A mixed model with random effects for worlds, questions and builds.** Rejected: with four worlds its variance
  estimates are unstable, and its result is harder to check than a table of means.

## Consequences

- The number of worlds limits what can be detected, so budget goes into worlds before it goes into questions.
- With four worlds a single arm needs a large difference to stand out. The primary test compares a group of six.
