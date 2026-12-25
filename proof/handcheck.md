# Thirty golds checked by hand

Checked on 24 December 2026 by the AI agent that built this benchmark (Claude Opus 5.6), before any main run. It drew 30
questions from the ten worlds of the study at random (4 single fact, 4 multi-hop, 3 temporal, 4 update, 3 count, 4 set, 3 cause,
3 provenance, 2 not in the knowledge base), read the documents that had arrived by the question's week, wrote down its
answers, and only then opened the golds.

Result: 28 of 30 answers equalled the gold. In the other two the documents side with the gold:

- No. 10: the reader found the handover to Jule Yilmaz of 15 May and overlooked the slides of 19 May that name Olga Kraus.
- No. 17: the reader counted network monitoring. Its minutes of 13 February repeat the date that already stood, 15 May 2026.

So all 30 golds hold. Two questions (No. 1 and 21) were reworded afterwards to ask which day was *agreed*; their golds did not change. No human has checked them yet. To do so, open the named source; the last column quotes its deciding line.

| No. | Question | Week | Type | Text | Answer without the gold | Gold | Deciding line |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | b3-M Q0128 | 26 | abstention | What day was agreed for the design review for Otter? | not in the knowledge base | same | S7766: Felix Sauer: The codename for mobile app relaunch is Otter. |
| 2 | f26-S Q0005 | 4 | abstention | What is the support window for the supplier directory project? | not in the knowledge base | same | no source states it |
| 3 | b2-M Q0013 | 4 | aggregation | How many of the numbered commitments (C001 and up) to Marlow Bank are still open? | 2 | same | S8240: Jonas Unger: Ich habe Marlow Bank heute eine aktualisierte Datenschutzvereinbarung zugesagt, das ist Zusage C007. |
| 4 | f22-S Q0006 | 4 | aggregation | How many of the numbered action items (A001 and up) are open on the claims automation project? | 2 | same | S3188: [00:18] Julius Vogt: Aufgabe A075 ist offen. |
| 5 | f23-S Q0106 | 26 | aggregation | How many of the numbered action items (A001 and up) are open on the Egret project? | 0 | same | S5797: [00:02] Lilli Meyer: Action item A548 is done. |
| 6 | b2-M Q0147 | 26 | cause | Why did the go-live of the Badger project slip most recently? | staff shortage in testing | same | S5141: [01:08] Olga Hahn: Das Testteam besteht nur noch aus einer Person, die Testphase dauert länger und der Termin verschiebt sich. |
| 7 | b5-M Q0146 | 26 | cause | Why did the go-live of the billing migration project move to 2026-08-28? | delayed hardware delivery | same | S7681: [00:02] Gero Engel: The servers are still stuck at the supplier, so the date has to move. |
| 8 | f25-S Q0111 | 26 | cause | Why did the go-live of the chat assistant project move to 2026-06-19? | missing interface specification | same | S3925: [00:00] Mara Albers: Nobody has sent us the interface specification, so we are building blind and have to move. |
| 9 | b3-M Q0160 | 26 | multi-hop | Who owned the Badger project when its go-live date was last changed? | Moritz Zander | same | S1606: Moritz Zander: Moritz Zander is the owner of the ERP cutover project. |
| 10 | b4-M Q0162 | 26 | multi-hop | Who owned the data platform project when its go-live date was last changed? | Jule Yilmaz | **Olga Kraus** | S6322: - Verantwortlich: Olga Kraus |
| 11 | b5-M Q0024 | 4 | multi-hop | Who is the account lead of the client behind the Wren project? | Kai Kraus | same | S7758: Quentin Engel: Kai Kraus is our account lead for Quill Media. |
| 12 | f23-S Q0013 | 4 | multi-hop | What is the job role of the person who owns the Walrus project now? | QA lead | same | S4604: Hakan Brandt: I'm now working as QA lead. |
| 13 | b5-M Q0096 | 12 | provenance | Which source document first established that the answer to "Who owns the pricing engine project?" is Hannes Conrad? | S6420 | same | S6420: - Verantwortlich: Hannes Conrad (bisher David Albers) |
| 14 | f25-S Q0125 | 26 | provenance | Which source document first established that the answer to "Which client was commitment C131 made to?" is Dunmore Hotels? | S7056 | same | S7056: Judith Sauer: Wir schicken Dunmore Hotels den Testbericht. Das ist als Zusage C131 erfasst. |
| 15 | f26-S Q0127 | 26 | provenance | Which source document first established that the answer to "Which programming language is the Yak project built in?" is Go? | S7760 | same | S7760: Lorenz Conrad: For trial archive we build in Go. |
| 16 | b4-M Q0094 | 12 | set | Which commitments to Nordwind Logistics are still open? Give all ids. | C008 | same | S3486: Dana Yilmaz: Commitment C014 is delivered. |
| 17 | f24-S Q0128 | 26 | set | For which projects was an existing go-live date moved to another day in February 2026? Name all of them. | the 11 projects of the gold and network monitoring | **without network monitoring** | S7579: [00:00] Edgar Unger: Wir müssen neu festlegen, wann Dingo live geht. \| [00:06] Elena Albers: Zur Auswahl stehen 2026-06-05 und 2026-06-12. \| [00:08] E |
| 18 | f24-S Q0082 | 12 | set | Which projects does Clara Lange own now? Name all of them. | mobile app relaunch; price comparison; ticket routing | same | S2256: Clara Lange: Clara Lange is the owner of the mobile app relaunch project. |
| 19 | f25-S Q0082 | 12 | set | Which projects does Ilse Winter own now? Name all of them. | intranet relaunch; partner onboarding | same | S9200: Ilse Winter: Ilse is the owner of the partner onboarding project. |
| 20 | b2-M Q0100 | 12 | single | Which programming language is the supply forecast project built in? | C# | same | S2032: Lena Zander: For supply forecast we build in C#. |
| 21 | f23-S Q0133 | 26 | single | What day was agreed for the security review for energy dashboard? | Friday | same | S8802: Merle Pohl: We settled on Friday for the security review for energy dashboard. |
| 22 | f24-S Q0036 | 4 | single | What is the go-live date of the analytics lakehouse project? | 2026-06-05 | same | S9089: Anton Jansen: We need to settle when analytics lakehouse goes live. \| Marlene Thiel: The two available dates are 2026-05-29 and 2026-06-05. \| Anton Ja |
| 23 | f26-S Q0032 | 4 | single | Where is Malte Vogt based? | Berlin | same | S9308: Malte Vogt: I'm based in Berlin from now on. |
| 24 | b2-M Q0109 | 12 | temporal | Where is Hanna Quast based as of 2026-03-11? | Stuttgart | same | S5546: Hanna Quast: Use the first one.  <-  2026-01-26-S7900-chat.md: Tara Vogt: Which entry should I use for your new location? Options: Stuttgart or Hambur |
| 25 | b4-M Q0112 | 12 | temporal | What is the latest agreed hosting of the identity rollout project as of 2026-03-25? | on-premises | same | S3841: Nils Neumann: identity rollout will run on on-premises. |
| 26 | f23-S Q0139 | 26 | temporal | What is the latest agreed hosting of the Walrus project as of 2026-07-02? | AWS | same | S1075: Hakan Brandt: fraud scoring will run on AWS. |
| 27 | b3-M Q0194 | 26 | update | What is the go-live date of the partner onboarding project? (current value) | 2026-08-28 | same | S2919: [00:30] Vera Dietz: We take partner onboarding live on 28 August 2026. |
| 28 | b4-M Q0055 | 4 | update | Who owns the pricing engine project? (current value) | Jonas Hahn | same | S8073: - Owner: Jonas Hahn (was Quentin Albers) |
| 29 | f21-S Q0143 | 26 | update | What is the go-live date of the chat assistant project? (current value) | 2026-08-07 | same | S9617: [00:10] Gudrun Vogt: Der neue Termin für die Inbetriebnahme von Gecko ist 2026-08-07. |
| 30 | f22-S Q0147 | 26 | update | What is the latest agreed hosting of the Newt project? (current value) | AWS | same | S8135: - Hosting: AWS (bisher eigenes Rechenzentrum) |
