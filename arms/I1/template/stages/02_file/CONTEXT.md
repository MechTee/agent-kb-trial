# 02_file - bring the records up to date

One job: write each new fact into the one record where it lives.

## Inputs
- Working (this run): `../01_extract/output/week-NN.md`
- Working (this run): the records it touches, found through the `_index.md` of `../../projects/`, `../../clients/`, `../../people/`
- Reference (every run): `../../_shared/rules.md`
- Reference (every run): `../../_templates/project.md`
- Reference (every run): `../../_templates/client.md`
- Reference (every run): `../../_templates/person.md`

Do NOT load: records that no fact of this week touches.

## Process
1. For something new, copy its template to its shelf and fill it.
2. For something known, change its record: new value on top, old value to History.
3. Close tasks and commitments that the list says are finished.

## Outputs
- records -> `../../projects/`, `../../clients/`, `../../people/`

## Check
Every fact in `week-NN.md` is in a record. Write `check.md` to `output/`, first line `pass` or `fail: <why>`.
