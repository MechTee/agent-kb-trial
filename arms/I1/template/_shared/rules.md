# Rules for records

- One record per project, client and person, in the shelf of its kind. File names are kebab-case slugs of the name.
- One home per fact: a project's facts live in the project's record, a person's in the person's. Others link to it.
- Every entry carries its date and the id of its source document, for example `(2026-03-04, S0123)`.
- When a fact changes, the new value goes to the top of its section and the old one stays below under History.
- `status:` in the frontmatter says where the record stands: `active` or `closed`. `description:` is one sentence that
  tells this record apart from its neighbours; the shelf index shows it.
- Links between records are relative Markdown links.
- Write only what a source document says.
