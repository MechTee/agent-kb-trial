# 03_link - connect records, rebuild indexes

One job: make every record reachable.

## Inputs
- Working (this run): the records that stage 02 changed
- Reference (every run): `../../_shared/rules.md`

Do NOT load: source documents.

## Process
1. Where a record names another record, link it once.
2. Run `python3 -I _tools/index.py projects clients people` from the workspace root.

## Outputs
- `_index.md` -> each shelf (written by the script, never by hand)

## Check
`python3 -I _tools/links.py` reports no broken link. Write `check.md` to `output/`, first line `pass` or `fail: <why>`.
