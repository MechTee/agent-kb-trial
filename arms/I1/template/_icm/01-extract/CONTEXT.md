# Stage 01: extract

Inputs: every file in `_raw/week-NN/` for the current week.
Process: for each source, list every fact it states (who, what, when, which project, which earlier fact it changes),
with the source file name. Do not touch any page outside `_icm/`.
Output: `_icm/01-extract/output/week-NN.md`, one bullet per fact. Overwrite it if it exists.
