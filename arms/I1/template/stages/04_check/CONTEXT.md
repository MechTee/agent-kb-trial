# 04_check - compare records with the documents

One job: catch what the earlier stages got wrong before the next week builds on it.

## Inputs
- Working (this run): `../../sources/week-NN/`
- Working (this run): the records that this week's facts touched
- Reference (every run): `../../_shared/rules.md`

Do NOT load: records that did not change.

## Process
1. For each source document, look up its facts in the records: value, date, source id, state.
2. Correct the record where it differs. If a file was renamed or added, run stage 03 again.

## Outputs
- corrected records

## Check
No difference is left. Write `check.md` to `output/`, first line `pass` or `fail: <why>`.
