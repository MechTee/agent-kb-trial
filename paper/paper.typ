// Build: typst compile --root . paper/paper.typ site/public/form-or-facts.pdf   (typst 0.15.1)
// Every number in the results comes from analysis/results.json.
#import "lib.typ": *
#let (I1: alone-icm, W1: alone-wiki) = R.part_b.curated_only.arms
#let loss(v) = n1(v.store_and_raw - v.store_only)

#set document(title: "Form or facts? What a knowledge base does for the agent that reads it", author: "anonymous")
#set page(paper: "a4", margin: (x: 2.3cm, top: 2.1cm, bottom: 2.2cm), numbering: "1")
#set text(font: "Libertinus Serif", size: 10pt, lang: "en")
#set par(justify: true, leading: 0.62em, spacing: 0.95em)
#set heading(numbering: "1.1")
#show heading.where(level: 1): it => block(above: 1.6em, below: 0.8em, text(size: 13pt, it))
#show heading.where(level: 2): it => block(above: 1.25em, below: 0.65em, text(size: 11pt, it))
#show figure.caption: it => block(width: 100%, align(left, text(size: 9pt, [*#it.supplement #context it.counter.display(it.numbering).* #it.body])))
#show figure: set block(above: 1.4em, below: 1.4em)
#set figure(placement: auto)
#show link: set text(fill: rgb("#1f5fa8"))
#set table(stroke: none, inset: (x: 5pt, y: 3.6pt))
#align(center)[
  #text(size: 17pt, weight: "bold")[Form or facts?\ What a knowledge base does for the agent that reads it]
  #v(0.5em)
  anonymous \
  #small[Independent researcher] \
  #small[27 December 2026 · preprint, not peer reviewed]
]
#v(0.6em)

#include "abstract.typ"

= Introduction

Coding agents no longer only write code. Teams hand them minutes, mail and chat, and ask who owns a project now, why a date moved, or
what is still open. The pile grows every week. So most teams put something between the pile and the agent: one memory file, a wiki that
an agent maintains @karpathy @owiki, a bundle in a common format @okf, a staged workspace @icm, or a temporal graph of facts @zep.

Every such recipe makes two claims at once. The first is about _form_: an agent finds facts more easily in pages than in a journal,
or in a table than in prose. The second is about _curation_: it pays to let an agent read everything once and write down what holds.
When a wiki beats a folder of raw files, either claim can be the reason. When it loses, its layout may be bad, or the agent
may have lost facts while filing them. One score per product cannot tell these apart.

This study takes the two claims apart (@fig-design).

- *Part A, form.* A program writes the same correct facts in five layouts. Only the form differs.
- *Part B, packages.* Agents build knowledge bases week by week with six recipes, four from published projects and two of our own. We compare them with the raw
  files and with search over the raw files.

Both parts ask the same kinds of questions about the same kind of company, with the same readers and the same grading. The analysis was fixed
before the main runs. Before that, we tested the benchmark itself: whether its answer key is right, whether it can show a gain and a harm, and
whether it stays silent when there is nothing to find.

#figure(image("figures/design.svg", width: 88%), caption: [Design of the study.]) <fig-design>

= Related work

*Benchmarks for agent memory.* LoCoMo @locomo, LongMemEval @longmemeval, MemoryAgentBench @memoryagentbench and BEAM @beam ask questions about long
conversations, LongMemEval-V2 @longmemeval2 about the past work of an agent. They compare memory systems as finished products. Answer keys can be
wrong: an audit of LoCoMo found 99 wrong entries among 1,540, and its usual model judge accepted 63% of vague answers that
were wrong on purpose @penfield. Our answers come from a ledger, are proven from the documents by a second program, and are graded by a rule.

*Structured stores.* Zep keeps a temporal knowledge graph @zep, A-MEM a network of linked notes @amem, Mem0 a set of extracted memories @mem0, HippoRAG 2 a
graph over passages @hipporag. The last paper also notes that many structure-augmented methods fall below plain retrieval on simple facts. Work on agent
contexts describes how repeated rewriting wears away what a memory holds @ace.

*Plain files.* Several results speak against much structure. An agent with nothing but conversation files reached 74% on LoCoMo @letta. On
questions about long conversations `grep` generally beat vector search, and the scores depended strongly on the harness @grep. Of four stores for past
reasoning (a file, vectors, a graph, git), none made an agent more accurate on new problems @gitofthoughts.

*Closest work.* Zhou et al. vary how a file-based memory is organised @fsmemory. Organised stores halve the cost of search where there is much
material, but they do not improve the answers, and with all but the strongest agent their order decays. Cochran compares four ways into the same 709 wiki pages in a
preregistered study @cochran: quality held while cost fell. StructMemEval asks whether agents can organise a memory in the form that a task needs @structmem.
We add three things. We hold the facts constant while the whole layout changes. We compare whole packages, most of them with published instructions, over
26 weeks of filing. And we treat the company, not the question, as the unit of the statistics.

= The benchmark

== Companies, documents and the ledger

A generator invents a consultancy with projects, clients and staff, and a _ledger_ of what becomes true in 26 weeks: owners, dates,
risks, roles, action items, promises. Templates turn the ledger into documents that arrive week by week: minutes, e-mail, chat,
discussions, slides, tickets, contracts, plans. We call one such company a _world_. All worlds come from fixed seeds, so anybody can regenerate them.

The documents contain what makes real piles hard. Some facts are spread over several turns of a conversation. Some documents arrive
weeks late. People suggest things that nobody confirms, correct themselves, use codenames, and share first names. About 30% of the documents
are in German, and some mix both languages. Sources contradict each other. One document of week 1 states which statement then counts,
for example that a signed contract beats chat. No arm's instructions mention that rule, so an agent has to find it.

#figure(
  small(table(columns: 6, align: (left, left, right, right, right, right),
    rule, table.header([Use], [Worlds], [Projects], [Ledger entries], [Documents], [Words]), thin,
    [Part A], [6], [48], [4,150], [1,630 to 1,660], [113,000],
    [Part B], [4], [12], [980 to 1,080], [830 to 850], [405,000 to 415,000],
    [Size curve, small], [2], [12], [980 to 1,040], [410 to 430], [29,000],
    [Size curve, large], [2], [12], [980 to 1,040], [2,100 to 2,120], [1,810,000], rule)),
  caption: [The worlds. In part B and in the large worlds most text is talk that states no recorded fact. The small and large worlds have the same facts as two worlds of part B.]) <tab-worlds>

== Questions and answers

Questions are asked after weeks 4, 12 and 26, about what is known by then (@tab-questions). A part A world has 149 questions, a part B world 200.
A tenth of the questions have no answer in the documents. The right reply to them is that the knowledge base does not say.

#figure(
  small(table(columns: (auto, auto, 1fr), align: (left, right, left),
    rule, table.header([Type], [Share], [Example]), thin,
    [single fact], [10%], [What day was agreed for the release review for Marten?],
    [multi-hop], [15%], [What is the job role of the person who owns the Wren project now?],
    [past value], [10%], [What is the biggest risk on the analytics lakehouse project as of 2026-03-30?],
    [changed value], [15%], [What is Bianca Vogt's role? (current value)],
    [count], [10%], [How many of the numbered action items are open on the document AI pilot project?],
    [list], [10%], [Compare the Plover project on 2026-03-06 with today. Which of these are different now: go-live date, hosting, owner, status, top risk?],
    [cause], [10%], [Why did the go-live of the analytics lakehouse project move to 2026-06-26?],
    [source], [10%], [Which source document first established that the answer to "…" is Friday?],
    [not recorded], [10%], [What day was agreed for the design review for Bison?], rule)),
  caption: [Question types with examples. Questions with several plausible wordings of the answer list the choices, and every list ends with "not in the knowledge base".]) <tab-questions>

The expected answer to every question follows from the ledger. That it also follows from the _documents_ is a separate claim, and we prove it: a solver that shares no code
with the generator reads the documents that have arrived by the question's week and must derive every answer. It derives 2,494 of 2,494. In addition, thirty answers of the main worlds
were checked by reading the documents without seeing the answers; all thirty hold.

A rule grades the answers. The prompt asks for a bare value, so most answers are compared as values, dates, numbers or sets. A model judge of
the _other_ model family grades the answers as well, because judges favour their own family and make errors of their own @judges @selfpreference @evalstats. It never decides, but
we read every contradiction.

= Study design

== Part A: the same facts in five layouts

A program writes the ledger as _pages_ (one per project, client and person, current values first), _notes_ (one file per subject, dated lines in order), a _journal_ (one file per week),
a _table_ (one CSV file with a period for each row) or a _fact base_ (the same rows in SQLite with a search command). Every layout holds the same statements with their dates and sources. A layout includes its way in: the pages repeat facts on several pages, and the fact base brings its search command.
The original documents are removed. Six worlds, two agents and 149 questions per world give #thousands(A.questions) answers.

== Part B: packages

An arm is a layout together with its instructions and tools (@tab-arms). W1 and O1 run with the skills of their own authors. I1 is a workspace that we set up by its author's method and with his
scripts, T1 follows the schema and the extraction rules of Graphiti, and M1 and W2 are our own designs. We changed no wording to help or hurt an arm; the one change after the start named the directory in which W1 finds its skills, and its builds began again after that. But the instructions are not equally well informed: M1 and I1 name the kinds of facts to record, and we also wrote the questions (@sec-told).
Every arm keeps the raw documents, so a reader can always fall back on them. The perfect pages of part A, placed next to the documents, mark what a faultless
curator would achieve.

#figure(
  small(table(columns: (auto, auto, 1fr), align: left,
    rule, table.header([], [Arm], [What the reader finds next to the documents]), thin,
    [R0], [Raw files], [nothing; the agent uses its own shell and file tools],
    [R2], [Raw + search], [a BM25 search command over passages],
    [C1], [Raw + contextual search], [the same with a sentence of context, written by a model, in front of each passage @contextual (without embeddings)],
    thin,
    [M1], [Memory file], [one growing file of notes, the simplest form of curation, with our own instructions],
    [T1], [Temporal fact store], [facts with validity periods, with the edge schema of Graphiti @zep, behind a small command (not Graphiti itself)],
    [W1], [obsidian-wiki], [the wiki of obsidian-wiki 2026.12.5 with its own skills @owiki, after an idea of Karpathy @karpathy],
    [W2], [Agent-first wiki], [a wiki designed by the author of this study],
    [O1], [OKF bundle], [an Open Knowledge Format bundle made with its official skills @okf],
    [I1], [ICM workspace], [a record library filled by a staged pipeline @icm],
    thin,
    [L1], [Perfect pages], [reference: the pages of part A, written from the ledger], rule)),
  caption: [The arms of part B. M1 to I1 are the six curated packages.]) <tab-arms>

Each store is built once per agent and world, in weekly sessions that see only that week's documents and the store so far. At weeks 4, 12 and 26 the
store is frozen, and every question is put to a fresh session on a read-only copy.

GPT-6 Luna built all ten arms in all four worlds over 26 weeks and answered 36 questions per checkpoint on average, #thousands(B.questions) in total. Claude Haiku was meant to do the same with all questions, but its builds
ended when our API credit ran out (@sec-changes). All its arms had passed week 4, and all but two had passed week 12 in at least three worlds. The tests of part B therefore rest on Luna. Haiku's answers
stand next to Luna's at the two checkpoints that both reached, for the questions that both answered. We describe them and do not test them.

== Agents

#figure(
  small(table(columns: 4, align: left,
    rule, table.header([], [Model and effort], [Builds with], [Answers with]), thin,
    [Haiku], [Claude Haiku 5.5, low], [Claude Code], [Claude Code],
    [Luna], [GPT-6 Luna, high], [Codex CLI], [Oh My Pi], rule)),
  caption: [The two agents. Each reads the stores that it built itself.]) <tab-agents>

Both models are small and cheap, which suits a task that is repeated thousands of times. We compare arms within an agent and draw no conclusion about models or harnesses. In part A both agents answer all questions.
Each session runs in a sandbox that shows the store and nothing else. A week counts as filed when the agent reports it as complete; if it stops earlier, it is told in the same session to go on, up to eleven times. After that the store goes on as it is. With Luna this happened in 10 of 624 weeks of curation,
five times each with T1 and I1; with Haiku in 3 of 338, apart from the weeks in which the credit ran out.

== Statistics

Answers within one company resemble each other, so more questions do not make up for few companies. The unit of replication is therefore the world. An arm's score in a world is its accuracy there, in part A averaged
over the two agents, and arms are compared inside worlds, as in a randomised block design. Part A compares all pairs of layouts with Tukey's method; two layouts count as equivalent if the
interval of their difference lies within ±5 points. The primary test of part B compares the six curated packages together with the raw files. Single arms are compared with the raw files after Holm's correction.

Simulations show what part B can detect with one agent. If the six packages together differ from the raw files by 8 points, 88 to 99% of studies like this one find it, at 5 points 46 to 73%. The same 5 points of
a single arm are found in 10 to 19%. A single arm without a clear difference is therefore undecided, not equal @power. With both agents the plan had promised 82 to 100% for the group.

== What changed after the start <sec-changes>

The plan was fixed before the main runs, and every later change is dated in the preregistration. Items 1 to 18 were made before anybody had looked at the accuracy of part B. Items 19 to 21 concern the follow-up of @sec-told, and the later ones came with five reviews of the draft (@sec-disclosure); what they add is marked as not planned. Three early ones matter here.

- *The credit ran out.* Haiku costs five times as much per token in requests of more than 100,000 tokens. Our price table did not know that, and the budget guard saw a quarter of what the builds really cost. They ended after six
  to 26 weeks, depending on the arm. Two parts of the plan were dropped or cut with them: the runs with every document in the prompt, and most of the size curve.
- *Rate limits.* Luna's provider allows two million tokens a minute, about 18 answers of part B. Its sample shrank from 45 to 36 questions per checkpoint, the same ones for every arm. Two of the four worlds were read
  over a subscription instead of the API; as arms are compared inside worlds, this touches no comparison between arms. Only in @tab-alone do #(alone-icm.n - alone-icm.same_access.n) answers for the ICM workspace and #(alone-wiki.n - alone-wiki.same_access.n) for obsidian-wiki come over the API while their twins with documents came over the subscription; without them the losses are #loss(alone-icm.same_access) instead of #loss(alone-icm) and #loss(alone-wiki.same_access) instead of #loss(alone-wiki) points.
- *An error of the rule.* It counted "supply-forecast" wrong where "supply forecast" was expected. The second judge exposed it, and 29 answers of part A became right.
- *A tool that did not run.* After the first posting a review of the code found that the command-line tool of obsidian-wiki had failed, through our fault, wherever the documents were taken away (@tab-alone). We then saw that the stores without the facts asked for (@sec-contents) lacked it, too. All
  #(alone-wiki.n + R.taken_out.arms.W1.n + R.taken_out.history.left.arms.W1.n + R.taken_out.history.none_left.arms.W1.n) answers were registered and asked again. Without the documents #n1(alone-wiki.store_only)% are right (before: 50.4%), without the facts #n1(R.taken_out.arms.W1.deleted)% (before: 37.9%). The loss by deletion over all six packages is #n1(R.taken_out.loss.estimate) points (before: 29.4). No conclusion changed.

= Testing the benchmark first <sec-gates>

Before the main runs we worked through nine checks, with pass criteria written down in advance (@tab-gates). The checks with agents used a world that never enters the results. Two of them fell short of their criteria, and we went on knowingly.
Luna's stores were to be examined after four weeks; most of them we saw after two, and its first builds started twelve minutes before the last one had been seen. And a difference of five points for a single arm was found in only 22 to 76% of simulated studies, which is why
the group comparison is the primary test. That readers use the curated files could be checked for Luna only in the main runs: it opened them for every question.

#figure(
  small(table(columns: (auto, 1fr, 1.25fr), align: left,
    rule, table.header([Check], [Question], [Result]), thin,
    [Answers], [Do they follow from the documents?], [2,494 of 2,494 proven; 30 of 30 hold when read],
    [Talk], [Does added text leak facts?], [0 of 285,359 lines],
    [Gain], [Can the benchmark show one?], [perfect store against raw files: +21 points \[+15, +28\] with Haiku, +23 \[+13, +32\] with Luna],
    [Harm], [Can it show one?], [store not updated since week 4, on changed values: −71 points \[−84, −58\]],
    [Silence], [Does it invent differences?], [raw files asked twice: 0.0 points \[−4.0, +4.0\]],
    [Contents], [Do curated stores hold the facts?], [82 to 100% of the current facts after four weeks with Haiku, 76 to 95% after two weeks with Luna (one store: after one)],
    [Grading], [Do rule and model judge agree?], [99.3% of 742 answers],
    [Statistics], [Are errors under control?], [at most 4% false alarms, 95 to 97% coverage],
    [Review], [What did we overlook?], [a model of another vendor raised 2 fatal and 13 serious points; all led to changes or stated limits], rule)),
  caption: [Checks before the main runs. Those with agents used a development world.]) <tab-gates>

The checks changed the study more than once, and some of the lessons apply to other benchmarks of this kind.

- *Correct answers do not make fair questions.* "What day is the review?" expected "not recorded" where somebody had proposed a day and nobody had confirmed it. Models named the day and added that it was only a proposal. We now ask which day
  _was agreed_. A list of choices without a way out made models guess, so every list now has one.
- *A limit of the harness can look like a flaw of the method.* Codex CLI shortens long tool output. With its default limit, Luna read the documents only in part, and the temporal fact store held 29% of the current facts after four weeks. With a higher limit it held 99% of the first week's.
- *Agents stop early.* Luna often ended a turn with the week half filed. When a new session was told to continue, it had forgotten what it had read. Continuing the same session solved most of this.
- *The first design could not answer its own question.* It compared packages only and would have credited every difference to structure. Part A exists because a reviewer model pointed this out.

= Results

#include "results.typ"

= Discussion

*Facts before form.* Five layouts with the same correct facts were equivalent within five points. Six packages with facts that an agent had filed spread over #n0(calc.max(..six.map(a => B.arms.at(a).accuracy)) - calc.min(..six.map(a => B.arms.at(a).accuracy))) points. Part B alone cannot say what causes such a spread, because packages differ in many ways
at once. But the contents mattered: when we deleted the facts that were asked for, accuracy fell by #n0(R.taken_out.loss.estimate) points. A comparison of knowledge bases that does not measure what the stores contain cannot tell a bad layout from a gap in the facts.

*A gap can be worse than no store.* Where an outdated value was left in the store, Luna mostly repeated it, although the documents lay beside it. It did better when that value was gone, too, but it still stayed behind the raw files. It seems to take a store for complete. Without the documents, in turn, every package answered worse (@tab-alone). For the reader, a store should be an index to
its sources and not their replacement.

*Instructions should name the content.* The recipes that people share describe folders, page types and links. In our follow-up one sentence about the content changed what the stores held. What it does to the answers is open, but it costs nothing to try.

*A recipe is half of a system.* On the same questions obsidian-wiki was ahead of the raw files with one agent and behind them with the other. Results for a package hold for the agent that was tested with it, and that includes ours.

= Limits <sec-limits>

- *A handicap of our making.* The cross-linker of obsidian-wiki refuses to write into a git repository with open changes. Our runner keeps every store in one and commits after the session. Luna reported this for 6 of 104 weeks: four in the first world, one each in the third and the fourth, and none in the second, where the package did best (#signed(B.sensitivity.each_vs_raw_own_scatter.W1.by_world.at(1)) points).
  The step adds links and no facts, but we cannot rule out that it cost answers. It does not explain everything: in the third and fourth world the first such week came after week 4, and by then the package was 5 and 13 points behind. The result holds for obsidian-wiki as we ran it.
- *Synthetic text.* Templates write the documents. They contain contradictions, late arrivals and two languages, but no person's style. The levels of accuracy will differ elsewhere; we rely only on comparisons between arms.
- *Few worlds from one generator.* Six and four worlds cover one kind of company. The intervals describe other companies from the same generator, not all companies. With four worlds, results for single packages depend on the error model (@sec-packages).
- *Two small models.* Stronger models may need less help, or curate better.
- *One build each.* A store is built once per agent and world. Luck in a build is part of the variation between worlds, but we cannot separate the two.
- *Packages at pinned versions.* No arm searches with embeddings, and none is a memory product as its vendor ships it. C1 leaves out the embedding half of its method, T1 is a small store with Graphiti's schema and not Graphiti itself, and M1 and W2 are designs of this project. W2 had come out best in its pilot, so we have an interest in it.
- *Instructions by people who know the questions.* We wrote what M1 and I1 tell the agent to record, and we wrote the questions. General packages do not know what will be asked. @sec-told examines this.
- *Different harnesses.* Luna builds with one harness and answers with another, because its API key was not accepted by the first. This holds for all of its arms alike.
- *Known data while writing.* The analysis was fixed before the main runs, but by our own commit and without a public registry. Later changes are listed with dates in the preregistration.

= Disclosure and data <sec-disclosure>

An AI agent (Claude Opus 5.6) wrote the generator, the arms, the analysis and this text, ran the study and checked the thirty answers by reading. A person set the question, the budget and the constraints. No person has yet checked the answer key or the grading.
Haiku belongs to the same model family as that agent; Luna and the review model come from another vendor. The two contestants also grade each other's answers, but the rule decides.
The review model also read the finished draft together with the data, five times. Its 18, 14, 10, 7 and 6 points led to the analyses that we mark as not planned, to the repair of the rule, to the experiments that take facts out and to more careful wording.

The repository contains the generator with all seeds, the solver, the arms with pinned versions, the preregistration with its amendments, the checks and the analysis, but not the single answers and the session logs. Every number in the results is read from one file that the analysis writes. Prices are list prices of December 2026.

#set text(size: 8pt)
#bibliography("refs.yml", title: "References", style: "ieee")
