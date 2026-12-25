# agent-kb-trial

A controlled trial of knowledge bases that coding agents build and read. Agents file 26 weeks of a synthetic consultancy's
documents by six methods, then answer questions whose answers follow from a hidden ledger. A second part
gives them the same correct facts in five layouts, so that form and curation can be told apart.

- Article: `site/src/pages/form-or-facts.astro`, published with the [results site](https://mechtee.github.io/agent-kb-trial/)
- Whitepaper: [`site/public/form-or-facts.pdf`](site/public/form-or-facts.pdf), source in [`paper/`](paper/paper.typ)
- What was fixed in advance: [`PREREGISTRATION.md`](PREREGISTRATION.md) and [`benchmark/plan.json`](benchmark/plan.json)
- Why the design can be trusted, and where not: [`docs/validation.md`](docs/validation.md)
- Which approaches there are, and why some were not run: [`docs/approaches.md`](docs/approaches.md)
- What was installed and how it was checked: [`docs/security-review.md`](docs/security-review.md)

## Status

Version 1 has run: 6 worlds with five layouts and 4 worlds of about 400,000 words with ten arms. GPT-6 Luna went through all of it, Claude
Haiku 5.5 through the layouts and the questions of weeks 4 and 12, because the API credit ended. No person has audited the golds or the grading yet. The other pages of the site show an older pilot (one run per
arm, 21,000 words); its numbers come from the analysis at commit `5fb60e8`.

## What came out

| Question | Answer |
|---|---|
| Does the form matter? | Hardly. Five layouts with the same correct facts are answered 98.1 to 99.5% right, and all pairs are equivalent within ±5 points. Pages cost 1.52 times as much per question as a table. |
| Does it pay to let an agent curate? | Not surely. With Luna the six packages together gain +4.0 [−2.3, +10.3] points over the raw files. The one with the highest mean, a file of notes, is at +13.5, the one with the lowest, obsidian-wiki, at −13.1, perfect pages at +23.4. |
| When does a store help? | Where it states the fact that is asked for: 86% right, against 74% with the raw files on the same questions. When these facts are deleted from the stores of two companies, 87% become 58%, below the 84% of the raw files. Where an outdated value was left, deleting it as well raises 27% to 57%: an outdated note is worse than none. |
| What makes a store fuller? | One sentence that names what to record: +9.6 [+4.9, +14.4] points of all current facts in four packages (exploratory). After four weeks no gain in the answers is visible: +0.2 [−5.8, +6.2]. |

Two of the six packages are designs of this project, the companies are synthetic and both agents are small models. The paper lists the
limits, among them a handicap that our runner caused for obsidian-wiki.

## Layout

```
kbtrial/world.py      synthetic world and hidden fact ledger (deterministic per seed)
kbtrial/render.py     ledger -> documents; chatter.py adds talk without tracked facts, wording.py and lexicon.py the languages
kbtrial/questions.py  ledger -> questions with golds, 9 types, per checkpoint
kbtrial/layouts.py    ledger -> the same facts in five layouts (part A)
kbtrial/runner.py     build a store by weekly ingest; ask about frozen snapshots
kbtrial/agents.py     agent command lines, token counts and prices; sandbox.py what a session may see
kbtrial/matrix.py     a whole plan in parallel, within budgets and quotas
kbtrial/judge.py      rule judge; panel.py a judge of the other model family; grade.py both for a whole directory
kbtrial/coverage.py   what a curated store states: current, outdated or missing
kbtrial/knockout.py   deletes facts from finished stores and asks the same questions again
proof/                a solver that derives every gold from the documents, and 30 golds checked by reading
analysis/             tests, simulations, gates and figures (numpy and scipy, through uv)
benchmark/            feature rates, the run plan, the gate plan
arms/<ID>/            arm.json + template/ copied into each store
prompts/              ingest, query and judge prompts
harnesses.json        how each agent is started
site/                 Astro site, deployed to GitHub Pages from main
```

Arms of part B: `R0` raw files, `R2` BM25 search, `C1` contextual search, `M1` memory file, `T1` temporal fact store, `W1`
obsidian-wiki, `W2` agent-first wiki, `O1` OKF bundle, `I1` ICM workspace, `L1` perfect pages. Part A: `L1` to `L5`. `R1` (qmd)
and `X0` (a store that is no longer updated, a control) are not part of the study. `T1n`, `W1n`, `W2n`, `O1n` and `M1g` are
variants for one follow-up experiment: the same arm with, or `M1` without, the sentence that names what to record.

## Reproduce the study

Two agents need logins or keys (`harnesses.json` says where they are read), and the plan's budgets are real money.

```sh
bash benchmark/worlds.sh                                            # all 14 worlds, each gold proven from the documents
python3 -m kbtrial matrix --plan benchmark/plan.json --runs runs/main   # resumes where it stopped
python3 -m kbtrial.grade runs/main                                  # rule judge, second judge, store contents
python3 -m kbtrial.knockout runs/main runs/knockout b{2,3}-M-{M1,T1,W1,W2,O1,I1}-luna   # facts taken out
python3 -m kbtrial.knockout runs/main runs/knockout-history b{2,3}-M-{M1,T1,W1,W2,O1,I1}-luna --history   # outdated values, too
for d in runs/knockout runs/knockout-history; do python3 -m kbtrial.grade $d; done
uv run analysis/analyze.py runs/main --out analysis/results.json
python3 analysis/figures.py                                         # figures for the paper and the site
typst compile --root . paper/paper.typ site/public/form-or-facts.pdf
```

## Quick start

Python 3.9+, standard library only, plus `git` and `tar`. Packing release assets and running
the full offline suite require POSIX file locking (`fcntl`).

```sh
python3 -m kbtrial gen --out corpus/s1 --seed 1                 # 26 weeks, 300 questions
python3 -m kbtrial build --corpus corpus/s1 --arm W2 --harness claude --run-dir runs/W2-claude-r1
python3 -m kbtrial ask   --run-dir runs/W2-claude-r1 --questions corpus/s1/questions.jsonl --harness claude --jobs 4
python3 -m kbtrial judge --run-dir runs/W2-claude-r1 --questions corpus/s1/questions.jsonl --harness claude
python3 -m kbtrial audit --run-dir runs/W2-claude-r1 --questions corpus/s1/questions.jsonl --harness claude
python3 -m kbtrial health --run-dir runs/W2-claude-r1 --ledger corpus/s1/ledger.jsonl
python3 -m kbtrial report runs/* --out report.md
python3 -m unittest discover -s tests                         # offline, uses the fake agent
```

For a structural corpus, add `--difficulty structural` to `gen`. Structural mode uses template rendering:
some go-live dates are established across several turns, and the scenes are saved in `world.json`.
Pass `--rates FILE` to change the defaults, e.g. `{"split_facts": 0.5, "late_arrival": 0.1}`.

- `split_facts` defaults to `0.35` and must be greater than `0` and at most `1`. Every corpus has at least
  one split; `1` splits every eligible date.
- `late_arrival` defaults to `0.20` and accepts `0` to `1` inclusive. Charters, introductions and
  “How we work” arrive in week 1. Other sources can arrive 1–3 weeks late, capped at the final week.
- `conflicts` and `corrections` each default to `0.20` per project and accept `0` to `1` inclusive.
  Each positive rate selects at least one project. Conflicts pit a chat against a signed support contract
  and an unconfirmed meeting remark against a charter decision. Corrections change one charter term and
  reverse a change to another.
- `tentative_statements` defaults to `0.20` per project and accepts `0` to `1` inclusive.
  Each positive rate selects at least one project. Charters give a day for one of three reviews.
  Selected projects discuss a possible day for a second without deciding it. The rest go unmentioned.
- `implicit_linking`, `multi_project_meetings`, `threads` and `duplicates` each default to `0.20`.
  Set a rate to `0` to disable it, or up to `1` to select all eligible cases. A positive rate selects
  at least one case where possible:
  - Per project, signed terms omit the project name and refer to a unique kickoff time in the charter.
  - Per disjoint project pair, confirmed minutes record both projects' top risks.
  - Per directory update in each channel (chat and email), the reply quotes a question and selects
    an option from the earlier message. The two arrive together.
  - Per client introduction, a forward and a near-duplicate repeat the account lead without adding
    ledger entries. Provenance asks for the original introduction, not a copy.
- `shared_names` defaults to `0.20` per disjoint pair of people. Structural mode adds one contact per
  client to the `--people` consultancy staff. Sources use a shared first name alone only when exactly
  one participant has it and no other namesake is mentioned. Questions always name people in full.
  Charters define what CR means on each project and name the client contact in that role.
  Questions can ask for either the meaning or the person. The week-one staff distribution list
  and client introductions make both members of each pair visible even in a short corpus.
  A different person with the same first name counts as a competing answer regardless of role.
- `reworded_questions` defaults to `0.20` per sampled question naming a project. Selected questions
  use the project's week-one charter codename instead of its name. For value questions the charter
  counts as supporting evidence. Both rates accept `0` (off) through `1` (all eligible cases).
  Positive rates cover at least two name pairs and one reworded question, respectively, where possible.

Value questions include the charter or earlier message needed to interpret a linked source in
`gold_sources`. For structural value questions, raw citations must match those sources or their
arrived copies (`copy_sources`); curated pages still use text matching. Provenance questions list
only the source that first established the answer. Naming a different source in the answer cannot
be rescued by citing the original.

Structural abstentions distinguish `never_mentioned` from `undecided`. The latter keep the proposed
values in the question file and audit sheet, not the ledger. The rule judge accepts abstention, an
explicit lack of a decision, or a proposed day described as a suggestion, not as the answer.

“How we work” explains which statements bind. The structural ledger records each fact's `authority`;
rejected statements stay in the scenes, not in the ledger. A later remark need not be the right answer.

In `world.json` and `ledger.jsonl`, `date` is the event date shown in the source header and filename.
`week` is the arrival week (`sources/week-NN/`), when the facts become known. Golds use only facts known
by the checkpoint, ordered by event date, not arrival. Late minutes can therefore change an answer about
the past. A single-fact question can ask about a value that changes later, provided only one fact is known
at its checkpoint. Generation saves the effective `rates.json` beside
`world.json`; pass it back as `--rates` with the same seed and generation options to reproduce the corpus byte for byte.
A week with no arrivals still gets its weekly commit and any scheduled checkpoint, without an ingest call.

Run real-agent builds inside an isolated box (for example `o-mac-y box`): ingest runs agents with file-write
permission inside the store directory.

## Query conditions (baselines)

`ask`, `judge` and `audit` take `--condition`; each condition writes its own `answers-`, `judged-` and
`audit-<harness>-<condition>.jsonl` in the run directory, and the report gives it its own row ("W2 curated-only").

- `tools` (default): the agent searches the checkpoint snapshot.
- `curated-only`: as `tools`, with the arm's `curated_exclude` folders (its raw archive) removed from the snapshot.
  Shows what the curated layer answers alone. Arms without a curated layer (R0, R1) refuse it.
- `oracle`: one prompt with exactly the documents that a question's gold rests on, no tools. Shows what the model can do
  when nothing has to be found.
- `closed-book`: the question without any documents. Shows what can be guessed.
- `full-context`: every file of the snapshot (AGENTS.md and hidden files left out) goes into the prompt on stdin,
  and the agent gets no tools (the harness's `full_cmd`; claude only). It runs only on raw-dump arms (R0), so the
  prompt is all sources up to the checkpoint.
  The report's "Full-context baseline" section says per corpus whether it is at ceiling (accuracy >= 0.95); a corpus
  at ceiling is marked as not fit to rank arms.

```sh
python3 -m kbtrial ask --run-dir runs/R0-h1 --questions corpus/h1/questions-cp26.jsonl --harness claude \
  --model claude-haiku-5-5 --condition full-context
python3 -m kbtrial ask --run-dir runs/W2-h1 --questions corpus/h1/questions-cp26.jsonl --harness claude \
  --model claude-haiku-5-5 --condition curated-only        # likewise O1, I1, W1
# then judge and audit with the same --condition, and report as usual
```

## Judging and the audit

`ask`, `judge` and `audit` check the question wording and checkpoint before reusing results.
If you regenerate questions with a different wording rate, use a fresh run directory or move
the previous answers, grades and audit sheet together before asking again. Historical answers
without recorded wording remain usable for corpora predating `reworded_questions`.
When combining historical and new grades for the same corpus, `report` reads the original
question file in the recorded corpus directory. Restore that file or rejudge the historical
run if it is unavailable. Historical-only reports do not need the file.

- **Rule judge** (always runs). Counts are graded on the first number the answer states. Other answers pass when
  the gold value is the first value of its attribute that the answer names: "Azure (moved from GCP)" passes,
  "GCP, or possibly Azure" and the bare list "Azure; GCP" fail. Answers that name another value at all are flagged `multi_value`.
  Rejected alternatives count across projects for the same attribute.
- **Citation support** also credits “How we work” when a conflicting statement and the binding source
  have both arrived. The binding source remains the provenance answer.
- **LLM judge** (optional). Set `KBT_JUDGE_CMD` to a command that reads the prompt on stdin and prints one JSON
  line, from a model family that is not under test, then run `judge` again. When it runs, its verdict is the
  final one and `disagree` marks the answers where the two judges differ.
- **Human audit.** `audit` writes `audit-<harness>.jsonl` into the run directory. Set `"human"` to `true` or
  `false` on each line; running `audit` again keeps what you entered. The report shows both judges, the
  disagreements and the audit, and a checked verdict replaces the judge's.

## Open items

- A person has to audit the golds (`proof/handcheck.md` lists 30) and a sample of the grades (`kbtrial audit`).
- All text comes from templates. A corpus rendered by a model of a third family (`--render llm`) would need a check that
  every fact survives.
- The worlds are not published as a release asset yet; `benchmark/worlds.sh` regenerates them.

## Freeze and fetch a corpus

Use a distinct corpus directory name for each freeze. From the clean generator checkout, record
`generator_commit=$(git rev-parse HEAD)` **before** generating the corpus. For an existing corpus, use
its known generator commit, not the current checkout's commit. Keep the corpus and tarball outside
the checkout; commit only the new entry in [`corpus-manifest.json`](corpus-manifest.json).
Structural corpora must include their generated `rates.json`. A corpus generated before size
rungs were introduced has `size_rung: null`; packing does not assign a rung retroactively.
Packing uses a POSIX file lock to serialize updates to the manifest. Both `pack` and frozen
builds need temporary space outside the corpus for a private copy. Keep `TMPDIR` outside it.

```sh
repo=MechTee/agent-kb-trial
tag=corpora-v1                                 # use the release tag you plan to publish
name=trial-s2-v1                               # use the actual corpus directory name
storage=../trial-corpora
asset="https://github.com/$repo/releases/download/$tag/$name.tar"

python3 -m kbtrial pack --corpus "$storage/$name" --out "$storage/$name.tar" \
  --generator-commit "$generator_commit" --release-asset "$asset"
gh release upload "$tag" "$storage/$name.tar" --repo "$repo"     # create the release first if needed
```

To fetch a frozen corpus, take the release tag and asset filename from its manifest entry, download
to a fresh location, and extract into a directory named exactly as the manifest entry:

```sh
download=../fetched-trial-corpora
mkdir -p "$download"
gh release download "$tag" --pattern "$name.tar" --dir "$download" --repo "$repo"
sha256sum "$download/$name.tar"                  # compare with the manifest's sha256 before extracting
mkdir "$download/$name"
tar -xf "$download/$name.tar" -C "$download/$name"
```

Pass the extracted directory to `build --corpus`. For a listed corpus, build verifies a private
copy against the asset checksum and ingests from that copy, even on `--resume` and without the
downloaded tarball. Keep the run directory and its store, logs and tools outside the corpus.
Resuming an existing run requires its original Git store with a completed setup commit. If the
store is missing or incomplete, use a new run directory. For an unlisted corpus, `--resume`
can also initialize a fresh run.

The report's verification applies to ingest only. Keep the extracted corpus unchanged: `ask`,
`judge`, `audit` and `health` do not verify their question or ledger inputs against the manifest.
An unlisted corpus can still be built, but its report says **not frozen**. If it is later frozen,
start a new run rather than resuming the earlier build.
Older checksummed runs verified the live directory before ingest, not a private snapshot.
They remain reportable with that distinction, but cannot be resumed as snapshot-verified runs.
