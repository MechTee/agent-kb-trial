# Company records

Records of the company's projects, clients and people, kept current from the source documents that arrive every week.

## Where things live

| Folder | What it holds |
|---|---|
| `projects/`, `clients/`, `people/` | the product: one record per project, client, person; `_index.md` lists them |
| `sources/week-NN/` | source documents, verbatim; never edited, never deleted |
| `stages/` | the ingest pipeline, in execution order |
| `_shared/` | factory: the rules that hold for every record |
| `_templates/` | blank starters: a new record is a copy, not a blank page |
| `_tools/` | scripts the stages call |

## Route by what just happened

| If | Go to | Then stop at |
|---|---|---|
| new files arrived in `sources/week-NN/` | [01_extract](stages/01_extract/CONTEXT.md) | the check of stage 04 |
| a stage passed its check | the next numbered stage | its check |
| a question about a project, client or person | that shelf's `_index.md`, then the one record | the answer |
| a question about several projects or people | the `_index.md` of each shelf concerned, then those records | the answer |
| a record leaves a detail open | the source document that the record cites; `rg` over `sources/` | the answer |

## The one rule

Nothing moves to the next stage until the last one's check passes.

Cite the files an answer rests on.
