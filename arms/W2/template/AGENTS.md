# Knowledge base: agent-first layout

You are the maintainer and the reader of this knowledge base. Follow this schema exactly.

## Layout

```
index.md                        routing page: every page, one line each: `- [[path]]: summary`
log.md                          one line per ingest: date, files processed, pages created/updated
_meta/taxonomy.md               the only allowed tags
_raw/week-NN/                   new sources waiting for ingest
_raw/_archived/                 verbatim sources after ingest; never edit, never delete
projects/<slug>.md              type: project
meetings/YYYY-MM-DD-<slug>.md   type: meeting
journal/YYYY-MM-DD.md           type: journal
entities/<slug>.md              type: entity (people, organisations, tools, systems)
concepts/<slug>.md              type: concept
skills/<slug>.md                type: skill (how-tos)
references/<slug>.md            type: reference
synthesis/<slug>.md             type: synthesis
```

No subfolders inside the type folders. Each page lives in exactly one folder, chosen by its type.

## Frontmatter (required on every page)

```yaml
type: project            # one of the types above
summary: one line that tells this page apart from similar pages
created: YYYY-MM-DD
updated: YYYY-MM-DD
status: active           # active | done | superseded
project: "[[projects/<slug>]]"   # when it belongs to a project
people: ["[[entities/<slug>]]"]
tags: [from _meta/taxonomy.md]
sources: ["_raw/_archived/<file>.md"]
```

## Rules

1. File names: lowercase kebab-case slugs; never rename a page once it is linked. Time-bound pages start with the ISO date.
2. Ingest: for each new file in `_raw/week-NN/`, write or update the pages it affects, then move the file
   unchanged to `_raw/_archived/`. One meeting page per meeting transcript.
3. Never lose a fact. Pages summarise and link; the verbatim source stays in `_raw/_archived/`.
4. When a fact changes (a new owner, a new date), update the current value on the page, keep the old value in a
   `## History` section with its date and source, and keep `updated` current.
5. Links both ways: every `[[link]]` to a project, person or system gets a matching backlink on the target page.
6. Finished work: set `status: done`. Never move or delete pages.
7. Keep `index.md` complete and `log.md` appended.
8. Before finishing an ingest, check: no duplicate pages for the same thing, no missing backlinks, no tags outside
   the taxonomy, no page in the wrong folder, no page without `summary`. Fix what you find.

## Reading

Start at `index.md`, then follow links. Use `rg` over the pages, and over `_raw/_archived/` for verbatim detail.
Cite the files you used.
