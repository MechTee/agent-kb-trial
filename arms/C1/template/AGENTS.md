# Knowledge base: raw sources with contextual keyword search

All source documents are stored verbatim under `sources/week-NN/`, one file per document, named
`YYYY-MM-DD-<id>-<kind>.md`.

Search them with BM25 ranking: `python3 _tools/search.py "your words"`. It prints the best passages with file, lines
and date. Each passage was indexed together with a short context that situates it within its document; the context is
printed above the passage. Options: `-n 20` for more passages, `--since 2026-03-01`, `--until 2026-03-31`. Then read
the files it names. You may also use `rg`.
