# Pre-registration (DRAFT, not frozen)

Freeze by tagging `prereg-v1` before phase 2. After that, changes go in a dated amendments section, never in place.

## Question

Which knowledge-base structure lets coding agents keep the most facts findable and correct over 26 weeks of
ingest, at the lowest cost per question?

## Hypotheses

1. H1 raw access: arms with searchable verbatim sources (R0, R1, W2, O1, I1) beat W1 on single-fact and provenance accuracy.
2. H2 time: W2, O1, I1 beat W1 on temporal and update questions.
3. H3 cost: curated arms cost less per question than R0 at equal or better accuracy (non-inferiority margin 3 points).
4. H4 schema: W2 and O1 have fewer schema violations, one-way links and near-duplicates per 100 pages than W1 at week 26.
5. H5 staged ingest: I1 has lower fact loss and fewer schema violations than W2, at higher ingest cost.
6. H6 human methods (optional arms): PARA and Johnny.Decimal do not beat W2 and have more misfiled notes.

## Primary outcome

Answer accuracy (judge-confirmed) over all question types at the week-26 checkpoint.

## Secondary outcomes

Per-type accuracy, citation support, false abstentions, query cost, ingest cost, fact recall, store health, drift
from week 4 to 26.

## Design

- Corpus: seed-fixed synthetic world (`kbtrial gen`), rendered by a model from a family not under test.
- Arms: R0, R1, W1, W2, O1, I1 (core); P1, Z1, J1 (optional).
- Runs: 3 per arm in phase 2, one harness (Claude Code) and one pinned model; phase 3 repeats the best two arms and
  W1 on Codex and Pi.
- Queries: fresh session per question, snapshot without git history, answer JSON with citations.
- Judge: rule judge plus an LLM judge from a third family; human audit of a random 10% and all disagreements.

## Analysis

- Mixed-effects logistic regression: correct ~ arm * type + checkpoint + (1 | question) + (1 | run).
- Comparisons: each core arm vs W1 and vs R0; Holm correction over H1 to H5.
- Bootstrap 95% intervals over questions.
- Minimum detectable difference about 7 points (300 paired questions, alpha 0.05, power 0.8, 20% discordance).
- All runs, including failed ones, are reported.

## Exclusions

A run is excluded only if the harness crashed before week 4; it is then re-run once with a new seed and both are
reported.
