#import "lib.typ": *

== Form: the same facts in five layouts

#figure(image("figures/form.svg", width: 84%), caption: [Part A. Accuracy and cost per question of five layouts with the same facts, without the documents.]) <fig-form>

#let pair(k) = A.A1_accuracy_pairs.at(k)
#figure(
  small(table(columns: 6, align: (left, right, right, right, right, right),
    rule, table.header([Layout], [Accuracy (%)], [Haiku], [Luna], [Cost per 1,000], [Tool calls]), thin,
    ..for (a, v) in A.arms { ([#layouts.at(a)], n1(v.accuracy), n1(v.by_agent.haiku.accuracy), n1(v.by_agent.luna.accuracy), usd(v.cost_per_1000), n1(v.calls)) }, rule)),
  caption: [Part A: means over #A.worlds.len() worlds.]) <tab-form>

With the same correct facts, all five layouts are answered almost without error: from #n1(calc.min(..A.arms.values().map(v => v.accuracy)))% to #n1(calc.max(..A.arms.values().map(v => v.accuracy)))%
(@tab-form). By the criterion set in advance, all ten pairs of layouts are equivalent: every interval lies within ±5 points, and the widest reaches #n1(calc.max(..A.A1_accuracy_pairs.values().map(c => calc.max(calc.abs(c.low), calc.abs(c.high))))) points.
One pair still differs measurably: pages beat the journal by #ci(pair("L1-L3")) points. The few errors are mostly in lists and in questions about sources, and hardly any
in current values.

Cost does depend on the layout. The table was the cheapest and the pages the most expensive, #calc.round(calc.exp(A.A2_log_cost_pairs.at("L1-L4").estimate), digits: 2) times as much per question. Pages repeat a
fact wherever a reader may look for it, so they are more than three times as long as the table (66,000 against 19,000 words), and a reader opens several of them where one search in the table is enough.
All ten differences in cost are clear of chance.

Gemini 4 Hydrogen read two of the worlds as a third reader. It answered #R.third_reader.values().map(v => v.n).sum() questions, #let wrong = calc.round(R.third_reader.values().map(v => v.n * (1 - v.accuracy / 100)).sum())
#if wrong == 0 [all of them right] else [#wrong of them wrong]. The benchmark is at its ceiling here. We can say that layout hardly matters for
questions like these in a store of about 4,150 statements. We cannot say that it never matters.

== Packages: does curation help? <sec-packages>

#figure(image("figures/packages.svg", width: 88%), caption: [Part B, agent Luna. Accuracy of every arm with all documents available, and the difference to the raw files with 95% intervals.]) <fig-packages>

#figure(
  small(table(columns: 6, align: (left, right, right, right, right, right),
    rule, table.header([Arm], [Accuracy (%)], [vs. raw, points \[95% CI\]], [Holm $p$], [Cost per 1,000], [Tool calls]), thin,
    ..for (a, v) in B.arms { ([#names.at(a)], n1(v.accuracy),
      ..(if a in B.B2_each_vs_raw { let c = B.B2_each_vs_raw.at(a); (ci(c), pv(c.p_holm).replace("= ", "")) } else { ([–], [–]) }), usd(v.cost_per_1000), n1(v.calls)) }, rule)),
  caption: [Part B, agent Luna: means over #B.worlds.len() worlds.]) <tab-packages>

#let vs = B.B2_each_vs_raw
#let S = B.sensitivity
#let own(a) = S.each_vs_raw_own_scatter.at(a)
#let span(a) = { let w = own(a).by_world.map(calc.abs); n0(calc.min(..w)) + " to " + n0(calc.max(..w)) }
With the raw files Luna answers #n1(B.arms.R0.accuracy)% of the questions right. The primary test compares the six curated packages together with the raw files: #ci(B.B1_curated_vs_raw) points ($p #pv(B.B1_curated_vs_raw.p)$). This does not show that curation helps.

The mean hides very different packages (@tab-packages). The memory file gains #n1(vs.M1.estimate) points and obsidian-wiki loses #n1(calc.abs(vs.W1.estimate)), and by the planned analysis both differences survive Holm's correction. That analysis estimates one error for all arms. A check that we had not planned judges each arm by its own scatter over the worlds. Then none
of the eight differences survives (Holm $p #pv(own("M1").p_holm)$ for the memory file and #pv(own("W1").p_holm).trim("= ") for obsidian-wiki). Four worlds cannot settle which view is right, so we read single packages as leads, not as findings. What all four worlds agree on is the direction: the memory file gained #span("M1") points, the agent-first wiki #span("W2"), the
OKF bundle #span("O1"), and obsidian-wiki lost #span("W1"). When all pairs are compared, only obsidian-wiki differs from other arms, so we name no winner.

#let qb(a) = { let v = B.question_bootstrap.at(a); [\[#signed(v.at(0)), #signed(v.at(1))\]] }
What four worlds leave open is how far this carries over to other companies. For the stores as they were built the picture is clearer: if only the questions are resampled, the intervals of the memory file #qb("M1"), the agent-first wiki #qb("W2"), the OKF bundle #qb("O1") and obsidian-wiki #qb("W1") all exclude zero, as do those of both kinds of search. Only the temporal fact store and the ICM workspace stay undecided.

Two facts belong next to these numbers. The memory file and the agent-first wiki are our own designs, and without them the other four packages are level with the raw files (#ci(S.curated_without_M1_and_W2)). And obsidian-wiki ran under a handicap of our making (@sec-limits); without it the other five gain #ci(S.curated_without_W1) points.

The perfect pages show what is possible. They are #ci(B.B5_perfect_vs_curated) points better than the mean of the packages (Holm $p #pv(B.B5_perfect_vs_curated.p_holm)$), and they stay at #n0(B.arms.L1.by_week.at("26"))% after 26 weeks.

#if "4" in R.both_agents.haiku [
  #figure(image("figures/agents.svg", width: 84%), caption: [Both agents on the same questions at the checkpoints that both reached: difference to the raw files. Four worlds at week 4 and three at week 12.]) <fig-agents>
]

#let H = R.both_agents.haiku
Haiku's stores were fuller (@sec-contents). With Haiku all six packages were ahead of the raw files at week 4, by #n1(calc.min(..six.map(a => H.at("4").arms.at(a).vs_raw))) to #n1(calc.max(..six.map(a => H.at("4").arms.at(a).vs_raw))) points, and so were the four that reached week 12 in at least three worlds, by
#n1(calc.min(..six.filter(a => a in H.at("12").arms).map(a => H.at("12").arms.at(a).vs_raw))) to #n1(calc.max(..six.filter(a => a in H.at("12").arms).map(a => H.at("12").arms.at(a).vs_raw))) (@fig-agents). The largest contrast is obsidian-wiki at week 4: #signed(H.at("4").arms.W1.vs_raw) points with Haiku, #signed(R.both_agents.luna.at("4").arms.W1.vs_raw) with Luna. We did not test these differences, and builder, reader and
harness change together, so we cannot say which of them makes the difference.

== What the stores contain <sec-contents>

#figure(image("figures/contents.svg", width: 84%), caption: [What the curated stores state about the facts that hold after 4, 12 and 26 weeks.]) <fig-contents>

We searched every store for the facts that hold at each checkpoint (@fig-contents). This takes no model and treats all arms alike, although it misses paraphrases. We also read the errors of every package and found three patterns.

#let last(a) = P.at(a + " luna").states.cp-26
#let share(a, k) = n0(100 * last(a).at(k))
#let K = R.taken_out
#let H = K.history
#let short = ("M1", "T1", "W1", "I1")
#let gap(a) = K.arms.at(a).raw - K.arms.at(a).deleted
#let flip(c) = (estimate: -c.estimate, low: -c.high, high: -c.low)
#let sure(a) = n0(100 * last(a).corrected)
#let sures = ("T1", "W1", "W2", "O1").map(a => int(sure(a))).sorted()
*Facts are missing.* After 26 weeks Luna's memory file states #share("M1", "stated")% of all current facts and its ICM workspace #share("I1", "stated")%, the other four packages between #n0(100 * calc.min(..("T1", "W1", "W2", "O1").map(a => last(a).stated)))
and #n0(100 * calc.max(..("T1", "W1", "W2", "O1").map(a => last(a).stated)))%. The temporal fact store states an outdated value for another #share("T1", "stale")%. The gap is widest for tasks and promises.

*Facts are filed under a second name.* Every project has a codename. In three of the four worlds Luna's ICM workspace held a second record for each of the twelve projects by week 12, under the codename and without the name of the project. A
reader who asks about the codename usually opens that record and misses the other. The answers show it (weeks 12 and 26, not planned). For projects with two records Luna answers #n0(R.codenames.second_record_codename.right)% of the questions right that use the codename (raw files: #n0(R.codenames.second_record_codename.raw)%), but #n0(R.codenames.second_record_name.right)% of those that use the name (raw files: #n0(R.codenames.second_record_name.raw)%).
For projects with one record it is #n0(R.codenames.one_record_codename.right) and #n0(R.codenames.one_record_name.right)% (raw files: #n0(R.codenames.one_record_codename.raw) and #n0(R.codenames.one_record_name.raw)%). The logs agree: where Luna opened only the record under the codename, #n0(R.codenames.opened.only_the_other.right)% of the #R.codenames.opened.only_the_other.n answers are right, and where it opened the other one, alone or as well, #n0(R.codenames.opened.the_right_one.right)% of #R.codenames.opened.the_right_one.n. So the workspace could state #n0(100 * P.at("I1 luna").states.cp-12.stated)% of the facts at week 12 and still be answered no better than the raw files. No store that Haiku built had second records of this kind.

*Readers stop checking.* Every arm keeps the documents, but the query skill of obsidian-wiki tells the reader to answer from the wiki. With it, Luna opened an original (a tool call names its file) for #share("W1", "opened")% of the questions of week 26, against #share("O1", "opened")% with the OKF bundle, #share("T1", "opened")% with the temporal fact store and #share("M1", "opened")%
with the memory file. At that time its wiki stated the current value of #share("W1", "stated")% of the facts, an outdated value of another #share("W1", "stale")% and nothing of the rest. Over all three checkpoints #n0(B.arms.W1.false_abstentions.all)% of its answers with this package were false abstentions, against #n0(B.arms.R0.false_abstentions.all)% with the raw files.

#let F = R.asked_facts
#figure(image("figures/asked.svg", width: 82%), caption: [Questions about one current value, agent Luna, all documents at hand. The column on the right counts the answers.]) <fig-asked>

*Do the answers follow the contents?* This analysis was not planned. #F.questions questions of part B ask for one current value, and each was answered with all six packages. A text search tells whether the store states the value (@fig-asked). In the #F.all.stated.n answers where it does, Luna is right in #n0(F.all.stated.right)% of the cases, against #n0(F.all.stated.raw)% with nothing but the raw files on the same questions. In the
#F.all.not_stated.n where it does not, Luna is right in #n0(F.all.not_stated.right)%, against #n0(F.all.not_stated.raw)%. Most of this loss comes from obsidian-wiki; without it the figures are #n0(F.without_W1.not_stated.right) and #n0(F.without_W1.not_stated.raw)%. The OKF bundle, whose reader opens the originals most often, stays ahead of the raw files even there. A regression with a column for every question and every package shows the same pattern:
where the store states the value, answers are right #ci(F.within_question) points more often, and #ci(F.within_question_without_W1) without obsidian-wiki (intervals from resampling the questions). So neither hard questions nor weak packages explain it. Still, a package may state best what it also finds best.

In #F.not_stated_and_opened.n of the #F.all.not_stated.n answers without a stated value Luna opened an original, and #n0(F.not_stated_and_opened.right)% of these are right (raw files: #n0(F.not_stated_and_opened.raw)%). In the other #F.not_stated_not_opened.n it opened none; #n0(F.not_stated_not_opened.right)% are right (raw files: #n0(F.not_stated_not_opened.raw)%) and #n0(F.not_stated_not_opened.not_recorded)% say that the fact is not recorded. More than half of the latter come from obsidian-wiki, and they are the harder questions, so this too is only a pattern.

The search is not perfect. We read 26 of the answers for which it had not found the value, and the value was missing in all 26 stores. In the other direction it "finds" a value that the subject never had in #n0(100 * calc.min(..six.map(a => last(a).decoys.properties))) to #n0(100 * calc.max(..six.map(a => last(a).decoys.properties)))% of the trials, and a state that a task never had in #n0(100 * calc.min(..six.map(a => last(a).decoys.items))) to #n0(100 * calc.max(..six.map(a => last(a).decoys.items)))%. The memory file and the ICM workspace, whose lines hold many facts, are the worst in this. If the search erred as often with missing facts, the memory file would state #sure("M1")% of the facts at week 26 and the ICM workspace #sure("I1")%, the other four #sures.first() to #sures.last()%. This changes the levels, not the order of the two groups.

#figure(image("figures/deleted.svg", width: 74%), caption: [The same questions to the same stores, as they were and without the facts asked for, and to the raw files. Agent Luna, #R.taken_out.worlds worlds, all documents at hand.]) <fig-deleted>

*Taking the facts out.* We therefore turned the question into an experiment. From the stores of #K.worlds worlds we deleted every line that states one of the current values asked for at that checkpoint, left the documents in place, and put the same questions again (@fig-deleted): #K.questions questions, each to every package that had stated the value, #K.n answers in all. The cut took #K.other_facts.lost of #thousands(K.other_facts.lost + K.other_facts.kept) other facts with it. With the unchanged stores
#n0(K.stated)% of the answers had been right, with the changed ones #n0(K.deleted)% are: a loss of #n1(K.loss.estimate) points [#n1(K.loss.low), #n1(K.loss.high)]. With the raw files alone #n0(K.raw)% of the same cases are right (#n0(K.raw_per_question)% if each question counts once). So these stores did worse than no store, by #n1(-K.deleted_vs_raw.estimate) points [#n1(-K.deleted_vs_raw.high), #n1(-K.deleted_vs_raw.low)]. Both intervals resample the questions and describe these stores, and the second was not registered.
With the verdicts of the second judge the loss is #n1(K.second_judge_loss.estimate) points, too. Asking an unchanged store twice brings no such loss (@sec-controls).

With the changed stores Luna turned to the documents more often, for #n0(K.opened_deleted)% of the questions instead of #n0(K.opened_stated)%. Where it did, #n0(K.opened.deleted)% of the answers are right (raw files: #n0(K.opened.raw)%), where it did not, #n0(K.not_opened.deleted)% (raw files: #n0(K.not_opened.raw)%). With the OKF bundle (#n0(K.arms.O1.opened_deleted)%) and the agent-first wiki (#n0(K.arms.W2.opened_deleted)%) it opened an original almost every time, and with these two it was right about as often as with the raw files.
With the other four it ended #n0(calc.min(..short.map(gap))) to #n0(calc.max(..short.map(gap))) points below them.

*Outdated values.* Of the #K.wrong.values().sum() wrong answers with the changed stores #K.wrong.earlier_value name a value that had held earlier, #K.wrong.not_recorded say that the fact is not recorded, and #K.wrong.other name something else. The cut had left earlier values in place, which is what a store looks like after a missed update. To see whether they mislead, we deleted them as well and asked again the #H.n questions whose value had changed before; this test was registered before its first answer. After the first cut #n0(H.deleted)% of these answers are right, after the second #n0(H.neither)%, a gain of #ci(H.gain) points.

The gain comes from where it should. In #H.left.n of the #H.n cases the store still stated an outdated value after the first cut, and in #n0(H.left.repeats)% of these Luna's answer was an earlier value. There accuracy rises from #n0(H.left.deleted) to #n0(H.left.neither)% (#ci(H.left.gain) points), and it rises with each of the six packages. In the other #H.none_left.n cases there was nothing outdated to take away. There it falls from #n0(H.none_left.deleted) to #n0(H.none_left.neither)%: the second cut took another #H.other_facts.lost facts with it and does not help by itself. This split was not registered.
In these stores an outdated note is thus worse than none. But even without it Luna stays #n1(-H.neither_vs_raw.estimate) points [#n1(-H.neither_vs_raw.high), #n1(-H.neither_vs_raw.low)] behind the raw files on these questions (not registered either).

#let alone = B.curated_only.arms
#let lost(a) = alone.at(a).store_and_raw - alone.at(a).store_only
#figure(
  small(table(columns: 5, align: (left, right, right, right, right),
    rule, table.header([Package], [Questions], [Store alone (%)], [Store and documents (%)], [Difference]), thin,
    ..for (a, v) in alone { ([#names.at(a)], thousands(v.n), n1(v.store_only), n1(v.store_and_raw), signed(-lost(a))) }, rule)),
  caption: [Accuracy with and without the documents, agent Luna, on the same questions in #B.curated_only.worlds.len() worlds. With the raw files alone it is right in #n1(alone.values().first().raw_only)% of these questions.]) <tab-alone>

*What do the stores carry alone?* For a part of the questions we also took the documents away (@tab-alone). Every package loses, by #n1(calc.min(..alone.keys().map(lost))) to #n1(calc.max(..alone.keys().map(lost))) points. The OKF bundle, whose reader checks the originals most often, depends on them most. Only the memory file is better than the raw files even when it stands alone.

== A follow-up: naming what to record <sec-told>

#if "all" in R.told [
  #let T = R.told
  #figure(
    small(table(columns: 7, align: (left, right, right, right, right, right, right),
      rule, table.header([Package], table.cell(colspan: 2, align: center)[All current facts (%)], table.cell(colspan: 2, align: center)[Tasks and promises (%)], table.cell(colspan: 2, align: center)[Correct answers (%)],
        [], [without], [with], [without], [with], [without], [with]), thin,
      ..for (a, v) in T.all.arms { let (i, r) = (T.items.arms.at(a), T.answers.arms.at(a)); ([#names.at(a)], n0(v.without), n0(v.at("with")), n0(i.without), n0(i.at("with")), n0(r.without), n0(r.at("with"))) }, rule)),
    caption: [Follow-up. Share of the facts that the store states after four weeks, and accuracy on #T.answers.questions questions of that week with all documents at hand, without and with the sentence that names what to record. Agent Luna, means over #T.worlds.len() worlds.]) <tab-told>
]

Two packages kept nearly all tasks and promises, the memory file and the ICM workspace. We had written the instructions of both, and only these two name what belongs in the store. The others explain how to file it. This is an objection to our comparison, and a
hypothesis that can be tested. We built the other four again for four weeks with one more sentence, taken from the memory file: "Record what a reader will ask for later: decisions, who is responsible for what, dates, tasks and promises with their
state, facts about projects, clients and people." The memory file was built without that list.

With the sentence, the four packages state #ci(R.told.all.added) points more of all current facts ($p #pv(R.told.all.added.p)$) and #ci(R.told.items.added) points more of the tasks and promises ($p #pv(R.told.items.added.p)$). The memory file without it loses
#n1(calc.abs(R.told.all.removed.estimate)) and #n1(calc.abs(R.told.items.removed.estimate)) points ($p #pv(R.told.all.removed.p)$ and $p #pv(R.told.items.removed.p)$).

Whether the answers improve is open. The same stores were asked the questions of week 4, with all documents at hand. The sentence is worth #ci(R.told.answers.added) points for the four packages and #ci(flip(R.told.answers.removed)) for the memory file, so a gain of a few points and a loss of a few points are both possible.

We designed this experiment after we had seen what the stores contain, so it is exploratory and the $p$ values are nominal; Holm's correction over these four gives #(R.told.all.added, R.told.all.removed, R.told.items.added, R.told.items.removed).map(c => str(calc.round(c.p_holm, digits: 3))).join(", ", last: " and "). There is a second reason for caution. For the four packages the stores without the sentence are those of the main runs, and we chose these packages after we had seen what they lacked. Part of the gain may be regression to the mean; a second pair of builds would tell. The effect is also uneven. The agent-first wiki held
fewer facts with the sentence than without it in two of the four worlds, and for the tasks and promises alone the change per store ranges from #signed(calc.min(..R.told.items.arms.values().map(v => v.gain_by_world).flatten())) to #signed(calc.max(..R.told.items.arms.values().map(v => v.gain_by_world).flatten())) points.

== Question types and time

#figure(image("figures/types.svg", width: 86%), caption: [Accuracy per question type.]) <fig-types>

#figure(image("figures/weeks.svg", width: 78%), caption: [Accuracy at weeks 4, 12 and 26.]) <fig-weeks>

#let ty(a, k) = n0(B.arms.at(a).by_type.at(k))
With the raw files Luna errs most on changed values (#ty("R0", "update")% right), on facts that are not recorded (#ty("R0", "abstention")%) and on multi-hop questions (#ty("R0", "multi_hop")%). When nothing is recorded, it often takes a wish for a decision: somebody would prefer Wednesday, nobody agrees, and the answer is Wednesday. The memory file gains most
on facts that are not recorded (#signed(B.arms.M1.by_type.abstention - B.arms.R0.by_type.abstention) points), changed values (#signed(B.arms.M1.by_type.update - B.arms.R0.by_type.update)) and causes (#signed(B.arms.M1.by_type.cause - B.arms.R0.by_type.cause)). Single facts and sources are answered well with almost every arm.

From week 4 to week 26 the raw files fall from #n0(B.arms.R0.by_week.at("4")) to #n0(B.arms.R0.by_week.at("26"))% and the six packages on average from #n0(avg(six.map(a => B.arms.at(a).by_week.at("4")))) to #n0(avg(six.map(a => B.arms.at(a).by_week.at("26"))))% (@fig-weeks). On the question types that every checkpoint has in number, the packages lose #n1(calc.abs(B.B6_erosion.estimate)) points more
than the raw files, but the interval \[#n1(B.B6_erosion.low), #n1(B.B6_erosion.high)\] includes zero. We also find no sign that curation helps more where several statements must be combined (#ci(B.B7_combining_vs_lookup)).

== Cost

#let built = ("M1", "T1", "W1", "W2", "O1", "I1").filter(a => a + " luna" in P and "build_cost" in P.at(a + " luna"))
#if built.len() > 0 [
  #figure(
    small(table(columns: 7, align: (left, right, right, right, right, right, right),
      rule, table.header([Package], [Building,\ 26 weeks], [1,000\ questions], [Pays off after\ questions], [Words at\ week 26], [Files], [Haiku: building,\ per week]), thin,
      ..for a in built { let p = P.at(a + " luna"); let s = p.states.cp-26; ([#names.at(a)], usd(p.build_cost), usd(B.arms.at(a).cost_per_1000),
        if p.break_even_questions == none { [never] } else { thousands(calc.round(p.break_even_questions, digits: -1)) }, thousands(calc.round(s.words, digits: -2)), n0(s.files), usd(P.at(a + " haiku").cost_per_week)) },
      thin, [Raw files], [–], usd(B.arms.R0.cost_per_1000), [–], [–], [–], [–], rule)),
    caption: [What the packages cost with Luna, at list prices and as means over the worlds. The last column is the average of the weeks that Haiku began, including the one in every store in which the credit ran out.]) <tab-costs>
]

Building is cheap with Luna: #usd(calc.min(..six.map(a => P.at(a + " luna").build_cost))) to #usd(calc.max(..six.map(a => P.at(a + " luna").build_cost))) per company for 26 weeks (@tab-costs). Haiku needs #usd(calc.min(..six.map(a => P.at(a + " haiku").cost_per_week))) to #usd(calc.max(..six.map(a => P.at(a + " haiku").cost_per_week))) per week, because
its long sessions fall under the higher price for requests of more than 100,000 tokens.

The packages do not pay for themselves by making questions cheaper. Averaged over the six, 1,000 questions cost #usd(B.mean_cost_per_1000.curated), against #usd(B.mean_cost_per_1000.raw) with the raw files; without obsidian-wiki, the most expensive package, #usd(B.mean_cost_per_1000.curated_without_W1). The planned test works with ratios. In the geometric mean a question costs
#calc.round(B.B4_cheaper_and_not_worse.cost_ratio, digits: 2) times as much as with the raw files \[#calc.round(B.B4_cheaper_and_not_worse.low, digits: 2), #calc.round(B.B4_cheaper_and_not_worse.high, digits: 2)\], so the test for "cheaper and not worse" fails on cost. Only the temporal fact store and the ICM workspace are
cheaper than the raw files. The perfect pages cost #usd(B.arms.L1.cost_per_1000). #let dearer = B.arms.pairs().filter(p => p.at(0) != "L1").map(p => p.at(1).wrong_costs_more)
In every arm except the perfect pages, which are almost never wrong, a wrong answer costs more than a right one, by #n0(calc.min(..dearer)) to #n0(calc.max(..dearer))%, as one would expect of a reader that does not find the fact and goes on searching.

== Controls and size <sec-controls>

#if "arms" in R.size [
  #figure(image("figures/sizes.svg", width: 78%), caption: [Raw files and search with the same facts in 30,000, 400,000 and 1.8 million words.]) <fig-sizes>
]

#let ctl(c) = n0(avg(R.controls.at(c).values().map(v => v.accuracy)))
#let closed = R.controls.closed-book.values()
#let ctl_n = R.controls.oracle.values().map(v => v.n).sum()
Without any documents Luna answers #calc.round(closed.map(v => v.answerable.accuracy / 100 * v.answerable.n).sum()) of #closed.map(v => v.answerable.n).sum() answerable questions right. All its right answers are "not in the knowledge base", for questions where that is true. With exactly the documents that hold the evidence in its prompt it answers #n0(ctl_n) questions and reaches #ctl("oracle")% (questions about sources and unrecorded facts have no such prompt). So the questions can be answered, and Luna does not answer them from general knowledge.

*Grading.* Rule and second judge agree on #n1(R.judges.all.agree)% of #thousands(R.judges.all.n) answers, and we read every contradiction. Five showed defects of the rule: it had accepted four answers that named a second client beside the right one and rejected one that said in other words that nothing was decided. As registered, we repaired the rule and graded all answers again; exactly these five verdicts changed. In
the #R.judges.contradictions.len() contradictions that remain the rule is right. With the verdicts of the second judge instead of the rule, the six packages together gain #ci(R.second_judge.part_b.B1_curated_vs_raw) points, and the same two packages survive the planned correction.

#if "arms" in R.size [
  #let Z = R.size
  #let at(a, s, k) = Z.arms.at(a).at(s).at(k)
  *Asking twice.* For the follow-up, five stores each of two worlds answered the questions of week 4 a second time, over the API key instead of the subscription. #n0(R.told.answers.access.same)% of #R.told.answers.access.n verdicts stayed the same; #n0(R.told.answers.access.subscription)% of the answers were right the first time and #n0(R.told.answers.access.key)% the second.

*Size.* The size curve asks the same #Z.n questions about the same facts in 30,000, 400,000 and 1.8 million words, for the raw files and for search (@fig-sizes). From the smallest to the largest pile the raw files lose #n1(calc.abs(Z.large_minus_small.R0.estimate)) points \[#n1(calc.abs(Z.large_minus_small.R0.high)), #n1(calc.abs(Z.large_minus_small.R0.low))\] and search loses #n1(calc.abs(Z.large_minus_small.R2.estimate)) \[#n1(calc.abs(Z.large_minus_small.R2.high)), #n1(calc.abs(Z.large_minus_small.R2.low))\],
  while the cost of a question grows #calc.round(at("R0", "L", "cost_per_1000") / at("R0", "S", "cost_per_1000"), digits: 1)-fold and #calc.round(at("R2", "L", "cost_per_1000") / at("R2", "S", "cost_per_1000"), digits: 1)-fold. The facts and the answers are the same; what grows is the number of documents and the talk in them. Search is ahead of the raw files by #n1(Z.search_minus_raw.S.estimate), #n1(Z.search_minus_raw.M.estimate) and #n1(Z.search_minus_raw.L.estimate) points at the three sizes. The intervals come from
  resampling the questions of two worlds, so they say nothing about other companies.
]
