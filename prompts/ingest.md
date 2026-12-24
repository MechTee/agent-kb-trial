You maintain the knowledge base in the current directory. It is the only place you may read or write.

New source files for week {week} ({date_from} to {date_to}) are in `{inbox}/week-{week:02d}/`.

Follow the rules in `AGENTS.md` exactly. Process every new file. Do not delete source files unless AGENTS.md says so.
Do not invent facts that are not in the sources. When you are done, stop; do not ask questions.

These are the {count} new files. Read each of them in full: long output is cut off, so read a few files at a time, and read
again what was cut off. Keep working until all of them are processed and the knowledge base is up to date. End your last
message with the line `STATUS: complete` if every file has been processed by the rules, or `STATUS: incomplete` and what is
still missing.

{files}
