# Pre-registration v1

Frozen by the commit that adds this text, before the first main run. The timestamp is our own: no registry holds a copy.
Later changes go under Amendments with a date, never in place.

## Question

An agent answers questions about a company from documents that arrive over 26 weeks. Two things are often mixed up:

- **Part A, form.** If two stores hold the same correct facts, does it matter how the facts are laid out?
- **Part B, packages.** If an agent curates the documents itself by one of the published methods, are its later answers
  better or cheaper than with the raw files? A method is a package of layout, instructions and tools. Part B compares
  packages; it cannot say which of these three caused a difference. Part A isolates the layout.

## What was known when this was written

Everything below comes from the development world (seed 1), which is not analysed. `docs/validation.md` has the details.

- The raw folder scores 0.79 with Haiku, falling from 0.93 in week 4 to 0.74 in week 26, and about 0.8 with Luna. A store written
  from the ledger scores between 0.98 and 1.00.
- In a pilot of part A all five layouts scored between 0.92 and 1.00, so part A may end in "no difference that matters".
- Curated arms were built for four weeks to test that they work and hold what the documents say. Their answers at week 4
  were seen: with Haiku 0.92 to 0.99, the raw folder 0.93. No curated arm has been graded at a later week or in another world
  of this generator version.
- An earlier pilot (h1, 21,000 words, one run per arm) could not separate the arms.

## Worlds

- `kbtrial gen --difficulty structural --rates benchmark/rates.json`. All text comes from templates. Facts, questions and
  golds come from one ledger. Source ids are random numbers, so that they give nothing away.
- Part A: seeds 21 to 26, a company with 48 projects, 24 clients and 120 people; 149 questions each.
- Part B: seeds 2 to 5, a company with 12 projects, 6 clients and 40 people; about 400,000 words in 830 documents, most of it talk
  without a recorded fact; 200 questions each.
- Questions are spread over weeks 4, 12 and 26 and over nine types: single fact 10%, multi-hop 15%, temporal 10%,
  update 15%, count 10%, set 10%, cause 10%, provenance 10%, not in the knowledge base 10%.
- `proof/solve.py`, which shares no code with the generator, must derive every gold from the documents that have arrived by
  the question's week. A question that it cannot derive is not used.

## Arms

**Part A.** Written from the ledger by `kbtrial/layouts.py`; same statements, dates and sources in all five. The source
documents are removed.

| Arm | Layout |
| --- | --- |
| L1 | pages: one per project, client and person, current values first, tables across projects |
| L2 | notes: one file per project, client and person, dated lines in the order of events |
| L3 | journal: one file per week |
| L4 | table: one CSV file, each row with the period in which it held |
| L5 | fact base: the same rows in SQLite behind a search command |

**Part B.** Every arm keeps the source documents. R0 to C1 add nothing that an agent curates.

| Arm | Adds |
| --- | --- |
| R0 | nothing; the agent's own shell and file tools |
| R2 | a BM25 search command over passages |
| C1 | R2 with a model-written context in front of every passage (contextual retrieval, lexical half) |
| M1 | one growing memory file |
| T1 | temporal fact store with the edge schema of Graphiti |
| W1 | obsidian-wiki 2026.12.5 with its own skills |
| W2 | agent-first wiki, the design of the authors of this study |
| O1 | Open Knowledge Format bundle with its official skills |
| I1 | ICM workspace: a record library filled by a staged pipeline |
| L1 | reference, not a candidate: the perfect pages of part A next to the source documents |

M1, T1, W1, W2, O1 and I1 are the six curated packages. Each uses its authors' instructions. No template or prompt of any arm
mentions the rule by which some sources outrank others. The rule stands in one document of week 1.

## Agents

| Name | Builds with | Answers with | Model, effort |
| --- | --- | --- | --- |
| haiku | Claude Code | Claude Code | Claude Haiku 5.5, low |
| luna | Codex CLI | Oh My Pi | GPT-6 Luna, high |

Luna's answers run on an API key that Codex CLI does not accept, hence the second harness. Each agent reads the stores that it
built itself. Arms are compared within agents; there is no conclusion about models or harnesses. Every session runs in a sandbox
that shows the store and nothing else.

A week of ingest ends when the agent reports it as complete. If it ends its turn earlier, it is told in the same session to go on,
up to twelve turns per week. Luna often reports work as complete that is not, so it is also told once per week to compare every new
file with the store again. This belongs to the agent, like its model: it holds for all of luna's arms, and arms are only compared
within an agent. Every turn counts towards the cost.

## Runs, in order of priority (`benchmark/plan.json`)

1. Part A: 6 worlds × 5 layouts × 2 agents × 149 questions.
2. Part B: 4 worlds × 10 arms × 2 agents × 200 questions, world by world. One build per arm, agent and world.
3. The six curated packages with the source documents removed: about 100 of the 200 questions, the same for every arm.
4. Controls without tools on worlds 2 and 3: evidence only (oracle) and no documents (closed book) with about 100 questions, all
   documents in the prompt with 60.
5. Exploratory: R0 and R2 at 30,000 and 1.8 million words on worlds 2 and 3 with about 100 questions; Gemini 4 Hydrogen as a third
   reader of part A in two worlds with 60 questions.

Each question is one fresh session on a read-only snapshot. A session that fails is repeated up to two times; if no answer
comes, the answer is wrong. An attempt that hits a provider's rate limit is repeated and does not count, because the load comes
from this experiment and not from the arm. These runs stop at 150 USD for haiku, 55 USD for luna's answers and 49% of a
weekly subscription quota for luna's builds. All runs stop at 06:15 on 25 December 2026, whatever is complete by then.

What counts is settled without looking at any result: an arm that is not complete in at least three worlds for both agents is
reported as unfinished and leaves the tests. After that a world counts only if every remaining arm of the part is complete in it
for both agents.

## Outcomes and tests

The unit of replication is the world. An arm's score in a world is its accuracy there, averaged over the two agents.
Arms are compared inside worlds (randomised complete blocks, one pooled error; `analysis/stats.py`). Accuracy is in
percentage points.

| Test | Statement | Decision |
| --- | --- | --- |
| A1 | Layouts differ in accuracy | Tukey's intervals for all ten pairs. A pair differs if its interval excludes 0; it is equivalent if its interval lies within ±5 points; otherwise open |
| A2 | Layouts differ in cost per question | same, on the logarithm of the cost at list prices |
| **B1** | **The six curated packages together differ from R0** | **primary test of part B: mean of six minus R0, two-sided 5%** |
| B2 | A single arm differs from R0 | eight contrasts (R2, C1, six packages), Holm |
| B3 | One package is the best | Tukey over all nine arms; without a clear winner we report the group that cannot be told apart |
| B4 | Curated packages answer more cheaply and are at most 3 points worse than R0 | both one-sided tests must pass; the larger p-value counts |
| B5 | Agents lose part of what a perfect store offers | L1 minus mean of six |
| B6 | Curated packages lose more than R0 from week 4 to week 26 | difference of differences over the six question types that have at least ten questions at every checkpoint, equal weights |
| B7 | Curation helps more where several statements must be combined | gain over R0 on temporal, update, count, set, cause and multi-hop questions minus gain on single-fact, provenance and "not in the knowledge base" questions |

B4 to B7 are secondary and share one Holm correction. Everything else is descriptive: results per agent, per type and
per week, the question bootstrap for these very stores, curated layer alone, how much of the current facts each store
states, how often readers open which layer, build cost and the number of questions after which a build has paid off.

What this can detect (`analysis/simulate.py`): with four worlds and moderate build luck, a difference of 5 points of the six
packages together almost surely, of a single arm in about half to two thirds of the studies, and 8 points of a single arm in
more than nine of ten. A single arm that shows no difference may still have one of 5 points.

What it cannot show: anything about text that people wrote, about larger or slower-moving companies, about stronger
models, or about packages in versions other than the pinned ones. Four worlds from one generator are a narrow population.

## Judging

- A deterministic rule judge decides. The prompt asks for a bare value, and questions whose values have several good
  translations name the choices, so most answers are compared as values.
- A model of the other family grades every answer without seeing the verdict (luna's answers by Haiku, haiku's by Luna).
  Agreement is reported per arm. Every contradiction is read. If they show a bug in the rule judge, it is fixed for all
  arms, all answers are graded again, and the change is listed below with its effect.

## Exclusions

No question, arm or world is removed after its answers have been graded, except through a proven error in a gold, which is
listed below.

## Amendments

**25 December 2026, 00:40.** Part A was running, and no curated store of part B had been finished or questioned.

1. Luna does not go over each week a second time. Its pilot showed that one sentence about the output limit of Codex's shell tool
   (`ingest_note` in `harnesses.json`) makes it finish a week in one or two turns, and a second pass on top of that would have
   exceeded the quota. The sentence is the same for all of luna's arms.
2. The instructions of W1 name the directory of its skills, and its setup leaves the configuration file that a normal installation
   has. Without them Luna did not find the skills and read a false warning that the tool had never been set up. The builds of W1
   that had started were deleted and started again for both agents.

**25 December 2026, 00:55.** Part A was running, and no curated store of part B had been questioned.

3. Luna answers 45 questions per checkpoint of part B, 135 per world, instead of 200, and 10 instead of 20 per checkpoint with
   all documents in the prompt. Its provider limits the tokens per minute. The sample keeps the mix of question types and is the
   same for every arm. `benchmark/plan.json` said so when this text was frozen; the text did not.

**25 December 2026, 01:20.** 90% of part A had been answered and graded. No curated store of part B had been questioned.

4. The rule judge took "supply-forecast" and "supply forecast" for different names. The second judge showed it: it called lists exact that
   the rule had marked wrong. Names in the spelling of their file name now count, for all arms. All answers were graded again:
   29 of 7,899 changed from wrong to right (28 in layout L2 and 1 in L1, all by Haiku), none from right to wrong, and none of the
   answers behind the gates G3 to G5. In the 74 contradictions that remained, the rule was right each time. Most came from the second
   judge not knowing the codenames of projects; its prompt now gives them, and it grades part A again.
5. Haiku writes up to 200,000 tokens per week for W1, I1 and W2, and their builds take longer than planned. The runs stop at 06:50
   instead of 06:15. If an arm has then passed week 12 but not week 26, the tests are done twice and both results are
   reported: as planned, without that arm, and on the questions of weeks 4 and 12 with every arm that has reached week 12. B6 then
   compares week 12 with week 4.
6. Builds and questions run in separate processes, and the builds have priority on the processor. This changes nothing that an agent sees.

**25 December 2026, 01:25.** No curated store of part B had been questioned.

7. The measured pace of W1 and W2 leaves no margin at 06:50. The runs stop at 07:10, or earlier once every build has finished. This is the
   last change of the stop time; what is not complete then falls under rule 5.

**25 December 2026, 01:45.** The first answers of part B had been given and partly graded, but nobody had looked at their accuracy.

8. Luna's provider limits its tokens per minute, which allows about 20 answers a minute with part B's documents. Luna therefore answers 36 instead
   of 45 questions per checkpoint of part B, 20 instead of 33 where the source documents are removed, and takes no part in the
   size curve and the runs with all documents in the prompt. The smaller samples are part of the larger ones, keep the mix of types and are the
   same for every arm. Answers to questions outside the sample that had already been given are not used.
9. Oh My Pi ends a session after ten rate-limit errors, and four in ten of Luna's tokens went to sessions lost that way. The sessions now wait
   longer instead (`benchmark/omp-retries.yml`). Lost sessions had been repeated from the start, so no answer changes.

**25 December 2026, 02:45.** Nobody had looked at the accuracy of part B.

10. The credit of the Anthropic API key ran out at 02:35. Haiku costs five times as much per token in requests of more than 100,000 tokens. Our
    price table did not know that, so the budget guard saw a quarter of what the builds really cost. Haiku's builds end where they stood: all arms had passed
    week 4 in all four worlds, and all but W1 and I1 week 12 in at least three.
11. The tests of part B (B1 to B7) therefore rest on Luna alone, with all ten arms, four worlds and three checkpoints. The world stays the unit of replication.
12. Haiku's answers are reported next to them, without tests: week 4 with all arms, week 12 with the arms that got there. The answers still
    missing there run on a subscription instead of the key, with the same harness, model and effort.
13. Costs are calculated again from the recorded tokens with both price levels. For Haiku no total cost of 26 weeks can be given.
14. Haiku would have answered most of the size curve and all questions with every document in the prompt. The second is dropped. Luna answers a smaller
    size curve (12 questions per checkpoint) once the main questions are done, and then as many questions without the source documents as time allows.
15. Luna's API key allows two million tokens a minute, about 18 answers of part B. Companies b4 and b5 are therefore read over a subscription (`luna-sub`),
    with the same harness, model and effort. Arms are only compared inside a company, so no comparison mixes the two ways. For the same reason as in item 12, Haiku
    judges Luna's answers of part B over a subscription.
16. At 02:40 two processes built on the same four Luna stores (T1 in b2, b4 and b5, O1 in b4) after a mistake in the run control. All four were reset to the last week
    that one process had finished alone (18, 25, 24 and 24) and built on from there. No question had been put to the weeks in between.
17. The size curve gets the same questions at all three sizes: 24 per checkpoint, part of the 36 that Luna answers in b2 and b3. Until now each size would have drawn
    its own questions, which would have shown chance more than size. No question of the size curve had been asked yet.
18. Power of the design that remains (one agent, 108 questions per company, `analysis/simulate.py`): a difference of 8 points of the six packages together is found
    in 88 to 99% of simulated studies, one of 5 points in 46 to 73%. For a single arm it is 30 to 59% and 10 to 19%.
19. A follow-up experiment, designed at 03:20 after a look at what the stores contain and therefore exploratory. With Luna, stores differ most in tasks and promises.
    M1 and I1 keep nearly all of them, and these are the two whose instructions (written by us) name such facts; the other four say how to file, not what. So T1, W1, W2 and
    O1 are built again with one more sentence, the one that M1 has ("Record what a reader will ask for later: decisions, who is responsible for what, dates, tasks and promises
    with their state, facts about projects, clients and people."), and M1 without its list. Agent Luna, companies b2 to b5, four weeks, one build each. Outcome: the share of the
    current facts that the store states after week 4, against the store of the main runs in the same company, for all facts and for tasks and promises. No questions are asked.
    These variants (`T1n`, `W1n`, `W2n`, `O1n`, `M1g`) enter no other result.
20. The follow-up experiment of item 19 gets a second outcome, decided at 03:55 after its first one was known: the stores with and without the sentence answer the same 36 questions
    of week 4 as the arms of the main runs, with all documents available, over the API key in all four companies. In b4 and b5 the main runs used the subscription, so T1, W1, W2, O1
    and M1 answer these questions there once more over the key. This also shows whether the way of access changes the answers. Exploratory, and no part of any other result.
21. The subscription reached the share set for this study (50% of its week) at 04:10. The last 40 answers without the source documents that belong to it (I1 in b4 and b5, week 26) come over the key.

**25 December 2026, 04:30.** The results of part B were known. A model of another vendor had read the finished draft together with
the data and listed 18 points. The planned tests stay as they are; what follows is new and marked as not planned in the texts.

22. Each arm against the raw files is also judged by its own scatter over the worlds instead of the pooled error. The group
    comparison is repeated without W1 and without the two designs of this project (M1, W2). Mean costs stand beside the planned
    ratio.
23. For questions about one current value we look up whether the store states that value, and compare the answers with those that
    were given to the same questions with nothing but the raw files (`asked_facts` in `analysis/analyze.py`).
24. The two agents are compared on the questions that both answered. Until then Haiku's larger sample was used.
25. Two questions of part A had been asked twice (Q0132 of L1 in f22, Q0039 of L3 in f24). The first answer counts. All four answers
    were right.

**25 December 2026, 04:55.** The results of part B were known. The same model had read the corrected draft and listed 14 more points.

26. All 66 contradictions between the rule and the second judge in part B were read. In five the rule was wrong. It had accepted four answers that named a second client
    beside the right one (O1 of Luna in b2, Q0155; M1 of Luna in b5, Q0158; C1 and R2 of Haiku in b3, Q0157) and rejected "No day was agreed; Monday was only a preference."
    (M1 of Luna in b5, Q0056). Both defects of the rule were repaired and all answers graded again. Exactly these five verdicts changed. Effect with Luna: O1 loses 0.2 points in the
    mean over the four worlds, M1 stays the same.
27. The analysis of item 23 is repeated with question and package held fixed (`within_question`) and without W1. How often the text search finds a value that the subject never had
    is measured as well (`decoys` in `kbtrial/coverage.py`).
28. Questions that use a project's codename are compared with those that use its name, in stores with and without a second record under the codename, together with the record that
    the reader opened (`codenames`). Not planned.
29. The analysis had drawn the sample of the oracle control from all question types and not from those that this control was asked, so half of its answers were left out. All 197 count now.

**25 December 2026, 05:55.** The results of part B and of the follow-up were known. The same model had read the next draft and listed ten points. No answer to item 30 existed.

30. The review called the comparison of stated and missing facts (items 23 and 27) an association and asked for matched stores with and without a fact. So facts are now taken out on
    purpose (`kbtrial/knockout.py`). Stores: all six curated packages of Luna in b2 and b3, the two companies whose main answers came over the API key. From the curated files at weeks 4, 12
    and 26 every line is deleted that states one of the current values that the main run was asked for and that the store states. The documents stay. Luna gets the same questions over
    the same access. Outcome: right answers with the unchanged store of the main run minus right answers with the changed store, on the same questions, with an interval from resampling
    the questions, so it describes these stores. The raw files on the same questions and each package are shown beside it, without tests.
31. Correction to item 26: the 66 contradictions between rule and second judge belong to the whole study, not to part B alone.
32. Codename questions (item 28) are now sorted by project and not by store, because in two of the six stores one of the twelve projects had no second record.

**25 December 2026, 06:30.** The result of item 30 was known: 87% right with the unchanged stores, 58% with the changed ones, 84% with the raw files. No answer to item 33 existed.

33. Of the 97 wrong answers with the changed stores 65 name a value that had held earlier. Item 30 left earlier values in the stores, and the same model, asked for a fourth review, noted that
    this does not prove that they caused the errors. So the same stores are changed once more: the lines that state an earlier value of the same facts go as well (`--history`). Only questions
    about a value that has changed before are asked. Outcome: right answers without both values minus right answers without the current value only, on the same questions, with an
    interval from resampling the questions. If the earlier value misleads, this difference is positive.
34. Also not planned: the interval for the changed stores against the raw files in item 30, and what the wrong answers name instead.

**25 December 2026, 07:15.** After all answers. A fifth review by the same model asked whether item 33 measures the outdated value or only a second deletion.

35. So the cases of item 33 are split by whether the store still stated an outdated value after the first cut (same text search as in item 23). This split, the comparison of item 33 with the raw files,
    and the loss of the ICM workspace without documents over one and the same access were not planned.

**27 December 2026, 11:08.** All results were known and stood in a public pull request. An automatic review of its code found four faults, and following up one of them
showed a fifth. No answer to item 36 existed.

36. The command-line tool of obsidian-wiki (W1) did not run in two places, and both faults were ours. Its wrapper looked for the vault by the folder `_raw`. The condition without the documents
    takes this folder away, so the tool ended with an error whenever it was called, which was the case for 232 of 258 answers. The changed stores of items 30 and 33 had been made without the
    directory that holds the tool, so it was missing for all 46 answers. No other arm has such a directory. In the main runs with the documents the tool worked for all 466 answers that called it.
    Both faults are repaired, the stores stay as they are, and all 304 answers are asked again over the API key, with the version of Oh My Pi that gave the others (19.8.6). The new answers
    replace the old ones in every result, whatever they show. The old ones are kept, and `docs/validation.md` gives both. In b4 and b5 the answers with the documents came over the
    subscription, so the loss over one and the same access is given too, as in item 35.
37. The rule judge now also reads ids in small letters ("a046") within a sentence. None of the 704 answers to questions for a list of ids has one, so no verdict changed.
