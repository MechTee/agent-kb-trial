# Company records - the pipeline

The flow in one line: extract what the week's documents establish, file it in the records, link the records, check them.

| Stage | Job |
|---|---|
| `01_extract` | list what the documents establish |
| `02_file` | bring the records up to date |
| `03_link` | connect records, rebuild indexes |
| `04_check` | compare records with the documents |

Each stage's own `CONTEXT.md` holds its inputs, outputs and check.

Factory (stable, every run): `_shared/rules.md`, `_templates/`
Product: the records in `projects/`, `clients/`, `people/`
