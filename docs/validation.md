# Is the design right? Gates before the main runs

The main runs (`benchmark/plan.json`) start only when these gates have been worked through. The criteria were written before
the checks ran. When a gate failed, the design was changed and the check repeated. All checks use the development world
(seed 1), whose answers never enter the results.

| Gate | Question it settles | Passes if | Result |
| --- | --- | --- | --- |
| G1 Golds | Do the golds follow from the documents? | the prover derives 100% of the golds of every main world; no oracle failure shared by two model families comes from a wrong or ambiguous gold; 30 golds of the main worlds hold up in a check by hand | passed: 2,494 of 2,494 golds in 14 worlds derived; five oracle failures shared by Haiku and Luna, read one by one, all rest on correct golds (four times both missed that a codename and a project are the same thing, once both gave only a first name); 30 of 30 golds hold in the check by hand (`proof/handcheck.md`), which first found four kinds of unfair questions, see below |
| G2 Talk | Does the added talk stay free of tracked facts? | no line of talk names a value of a tracked attribute; a model that reads a sample of lines finds none that states one | passed: 0 of 285,359 lines name one; none of 400 lines read by a model states one |
| G3 Positive control | Can the benchmark show a benefit of structure? | a store written from the ledger beats the raw folder by at least 10 points, 95% interval above zero | passed: Haiku 99.4% against 78.1%, difference +21 points [+15, +28]; Luna 100% against 77.5%, difference +23 points [+13, +32] |
| G4 Harm control | Can it show harm? | a store that stopped being updated in week 4 scores below the perfect store on update questions, interval above zero | passed: 29% against 100% on update questions, difference −71 points [−84, −58] |
| G5 A/A test | Does it report differences where there are none? | the raw folder asked twice: interval includes zero | passed: 79.0% and 79.0% of 300 questions, difference 0.0 [−4.0, +4.0] |
| G6 Manipulation | Do the arms differ in what they are meant to differ in? | four-week pilot: each curated layer holds at least 60% of the current values, is opened for at least 80% of the questions, and every ingest session reads the arm's own instructions | Haiku passed: the six stores hold 82 to 100% of the current values, readers open the curated layer for every question. Luna passed: after two weeks with the final settings its six stores hold 76 to 95% (O1 after one week: 84%). Its main builds had started twelve minutes earlier, when M1, O1 and T1 had passed with the final settings and W1, W2 and I1 with earlier ones. How often Luna's readers open the curated layer is measured in the main runs |
| G7 Judge | Is the grading right? | rule judge and a judge of another family agree on at least 97% of the calibration answers; every contradiction has been read and no systematic error of the rule judge is left | passed: 99.3% of 742 answers; of the 5 contradictions the rule judge was right in 4, the fifth was a bare first name, after which the prompt asks for a full name |
| G8 Statistics | Does the analysis find what is there and nothing else? | on simulated runs: at most 5% false alarms without an effect, about 95% coverage, and at least 80% power for a difference of 5 points | partly: false alarms at most 4%, coverage 95 to 97%; a 5-point difference of the six packages together is found in 82 to 100% of simulated studies, of a single arm only in 22 to 76%. The study therefore rests on the group comparison, and a single arm without a difference counts as undecided |
| G9 Review | What did we not see? | an independent model reviews the design as an adversary; no fatal flaw stays open | passed after changes: GPT-6.3 Astra raised 2 fatal and 13 serious points, all answered below |

`analysis/gates.py` computes G3 to G5 and the oracle failures (G3 on the final wording of the questions), `python3 -m kbtrial.coverage` the first part of G6,
`analysis/simulate.py` G8, `proof/solve.py` the proof of the golds.

## What the gates changed

**G9 split the study in two.** The first design compared the published methods only as complete packages, each with its own
layout, instructions and tools. A difference could not have been traced to the structure. Part A now holds the facts constant
and varies only the layout; part B compares packages and claims nothing about causes. The world became the unit of
replication, the primary test became a comparison of groups, and the hypotheses lost everything that one build per arm cannot
support.

**G1 found unfair questions four times.** The golds followed from the documents, but the questions left room:

- "What day is the security review for X?" had the gold "not in the knowledge base" where somebody had proposed a day that
  nobody confirmed. Both model families answered with the proposal and noted that it was one. The questions now ask which day
  *was agreed*.
- "Answer with one of: QA lead; UX lead; …" left out the way out, so agents picked a role and noted "inferred, not stated". Every
  choice list now ends with "not in the knowledge base".
- Values with several good translations, such as roles and risks, now come with the list of choices.
- Counts now ask for numbered items, because the added talk contains unnumbered promises.

**G6 found that the harness, not the method, decided what a store held.** Codex CLI cuts long tool output. With its default
limit GPT-6 Luna read the week's documents only in part and stopped: the temporal fact store held 29% of the current values after
four weeks. With a higher limit it stated 99% of the first week's. Three more changes followed:

- An agent that ends its turn before it reports the week as complete is told to go on, in the same session. In a new session it
  had forgotten what it had read.
- Codex shows its model at most 10,000 tokens per call unless the model asks for more. Luna read forty files at once, saw a cut-off
  result and gave up. Its prompt now names the limit and how to raise it.
- One arm's instructions named its skills without their directory, which Luna then did not find. The directory is now given.

**G7 and the first pilots** made the prompt ask for a bare value with remarks in a separate field, so that most answers can be
compared as values.

## What the gates missed

The main runs brought up faults that no gate had caught.

- **A systematic error of the rule judge.** It marked "supply-forecast" wrong where the gold was "supply forecast". 29 of 7,899 answers were
  affected, all of them right and 28 of them from the same layout (L2). The second judge contradicted the rule there; since then the rule ignores hyphens in
  names. The calibration answers of G7 had contained no such case. A judge of another kind is worth its cost during the main runs too.
- **Two smaller errors of the rule judge.** Of the 66 contradictions of the whole study, read one by one, five were the rule's fault. It accepted four answers that listed a wrong
  client beside the right one, and it rejected one that said in other words that no day had been agreed. Both are repaired, all answers were graded again, and exactly these
  five verdicts changed (item 26).
- **Rate limits.** The pilots ran few sessions at a time. In the main runs Luna's provider limited the tokens per minute, and Anthropic the
  number of simultaneous requests. The sample for Luna became smaller, sessions lost to a limit were repeated from the last good state
  (PREREGISTRATION.md, items 8 and 9).
- **A price list with a cliff.** Haiku 5.5 costs five times as much per token in requests of more than 100,000 tokens
  ([price list](https://platform.claude.com/docs/en/models/haiku-5-5/overview)). The price table did not know that, and each process of the
  run control only added up what it had started itself. The gates had long requests too, but nobody compared their cost with the
  bill. Haiku's weekly builds cost $138 instead of the recorded $36, and the credit ended before the builds did (items 10 to 13). The cost now comes from
  Claude Code itself, which prices every request.
- **Two processes on one store.** After a mistake in the run control, two processes built on the same four stores for some minutes. They
  were reset to the last week that one process had finished alone (item 16).
- **A package that guards its own files.** The cross-linker of obsidian-wiki (W1) does not write into a git repository with uncommitted changes. The
  runner keeps every store in git and commits after each week, so some weeks went without that step: Luna reported it for 6 of 104 weeks
  (four in b2, one each in b4 and b5), Haiku never. The step adds links and no facts. It could have worked if the runner had committed
  before the cross-linker ran.
- **A tool that did not run.** obsidian-wiki (W1) is the only arm with a command outside its store. Where the documents were taken away, the wrapper
  of this command looked for a folder that was gone, so it failed whenever it was called, for 232 of 258 answers. The changed stores of the two deletion
  experiments had been made without the command, for all 46 answers. Luna read on without it, so nothing failed visibly, and the pilots had not covered
  W1 in these conditions. A review of the code in the pull request found the first fault, following it up the second. All 304 answers were asked again
  (item 36), and the command worked in every session that called it. Tests now run it in a snapshot without the documents and compare a changed store
  with its original.

  | | Questions | Before | After |
  | --- | --- | --- | --- |
  | W1 without the documents, right answers | 258 | 50.4% | 50.0% |
  | W1 without the current facts, right answers | 29 | 37.9% | 17.2% |
  | W1 without the earlier values as well, right answers | 17 | 29.4% | 23.5% |
  | Six packages, loss by the deletion in points | 231 | 29.4 [22.5, 36.3] | 32.0 [25.4, 38.6] |
  | Six packages, gain without the earlier values in points | 133 | 15.8 [5.3, 26.2] | 16.5 [5.7, 27.8] |

- **Building time of the contextual search.** When a reply with contexts was malformed, C1 asked again, and only the time of the last try was
  recorded. The minutes of its stores in `analysis/results.json` lack 48 of 6,951 requests, 47 of them with Haiku. No text uses these
  minutes, and the costs count every try. New builds record all of the time.
- **Questions asked twice.** Two processes put the same two questions of part A. The first answer counts (item 25). The analysis now stops
  if one arm has two answers to a question, or reports how many are missing.
- **A draft that claimed too much.** A model of another vendor read the finished paper, the article and the data and listed 18 points. The
  most important: two single results depended on the pooled error, the handicap of W1 was missing in both texts, and causes were named
  where the design only shows a pattern. Items 22 to 24 list the analyses that came out of it. A second round on the
  corrected draft brought 14 more points and items 26 to 29, three more rounds 23 more and items 30 to 35.
- **A text search that finds too much.** Whether a store states a fact is decided by a text search. Tried with values that the subject never had, it finds 7 to 38% of them in
  Luna's stores of week 26, and 2 to 25% of the ends that a task never had, most in the memory file and the ICM workspace, whose lines hold many facts. If it erred as often with missing facts, the memory file would state 90% of the facts instead
  of 94, the ICM workspace 91 instead of 94 and obsidian-wiki 48 instead of 54. In the other direction we read 26 of the 175 answers for which the search had not found the value; it was missing every time.
