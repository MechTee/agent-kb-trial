# 01_extract - list what the documents establish

One job: turn the week's source documents into one list of facts.

## Inputs
- Working (this run): `../../sources/week-NN/` (every file of the new week)
- Reference (every run): `../../_shared/rules.md`

Do NOT load: records, other weeks' sources, other stages.

## Process
1. If the week's folder is missing or empty, stop and say so.
2. Read every file. For each, list the facts it establishes about projects, clients and people: decisions, values and
   their changes with the reason given, tasks and commitments with their id, state and person. Leave out talk that
   establishes nothing.
3. Give each fact its date and source id.

## Outputs
- `week-NN.md` -> `output/`, one section per source document, also for a document with no facts

## Check
Compare the sections with the file list of `../../sources/week-NN/`: every file has its section. Write `check.md`
beside the output, first line `pass` or `fail: <why>`.
