# Knowledge base: Open Knowledge Format (OKF) bundle

This directory is an OKF v0.3 bundle. Keep it valid. (This file has no `type`, so OKF consumers ignore it.)

## OKF rules that apply here

- Every knowledge file is markdown with YAML frontmatter. `type` is required; files without it are not knowledge.
- The directory tree is the hierarchy. Links do not imply parent/child.
- The root `index.md` keeps its frontmatter (`description`, `okf_version`) when you regenerate it.
- Links: a value starting with `/` resolves from the bundle root; anything else from the file's own directory.
- Optional fields used here: `description` (required by this bundle), `sources`, `status`
  (active | done | superseded), `superseded_by`, `generated` (`at`, `by`), `trust` (unverified | machine-confirmed).

## Layout (subject hierarchy)

```
index.md                                      bundle root index, one line per knowledge file
people/<slug>.md                              type: person
clients/<client-slug>/index.md                type: organization
clients/<client-slug>/<project-slug>/index.md type: project (owner, dates, stack, risks, status)
clients/<client-slug>/<project-slug>/meetings/YYYY-MM-DD.md   type: meeting
clients/<client-slug>/<project-slug>/actions.md               type: action-list
sources/incoming/week-NN/                     new raw sources
sources/archive/                              raw sources after ingest; never edit, never delete
```

## Ingest

For each new file in `sources/incoming/week-NN/`, update the knowledge files it affects, then move it unchanged
to `sources/archive/`. When a fact changes, write the new value and keep the old one in a `## History` section
with date and source. A file that is replaced entirely gets `status: superseded` and `superseded_by`.
Set `generated.by` to your tool name and `trust: unverified`. Keep `index.md` complete.

## Reading

Start at `index.md`. Use `rg` over the bundle and over `sources/archive/` for verbatim detail. Cite files.
