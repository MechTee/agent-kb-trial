"""Turns without facts: what people at a consultancy talk about between decisions.

The text is real content about projects (test environments, mappings, training, invoices), but it never states a
value the ledger tracks, never proposes a choice and never closes an item, so no gold can depend on it or be
contradicted by it. Some lines name a tracked matter without its value ("the go-live checklist has 14 entries"):
a search for the matter finds them, and only reading shows that they answer nothing.
"""

from __future__ import annotations

import random
from typing import Dict, List, Tuple

_SLOTS = {
    "en": {
        "sys": ["the staging system", "the import job", "the message queue", "the reporting module", "the login service",
                "the document store", "the nightly batch", "the search index", "the notification service",
                "the master data sync", "the archive", "the admin console"],
        "doc": ["the interface sheet", "the glossary", "the test handbook", "the onboarding page", "the mapping table",
                "the release notes", "the error catalogue", "the meeting template", "the wiki page", "the user guide",
                "the data dictionary", "the runbook draft"],
        "team": ["the platform team", "the support desk", "the integration team", "the people in finance", "the client's IT",
                 "the test team", "the data team", "the front-end people", "procurement", "the operations team"],
        "thing": ["the export format", "the retry logic", "the field lengths", "the error texts", "the archive rules",
                  "the access rights", "the naming scheme", "the upload limit", "the time zones", "the duplicate check",
                  "the address format", "the rounding rules"],
        "event": ["the all-hands", "the summer party", "the team lunch", "the customer day", "the training week",
                  "the hiring fair", "the internal demo", "the retrospective"],
    },
    "de": {
        "sys": ["das Staging-System", "der Importjob", "die Message Queue", "das Reporting-Modul", "der Login-Service",
                "die Dokumentenablage", "der Nachtlauf", "der Suchindex", "der Benachrichtigungsdienst",
                "der Stammdatenabgleich", "das Archiv", "die Admin-Konsole"],
        "doc": ["das Schnittstellenblatt", "das Glossar", "das Testhandbuch", "die Onboarding-Seite", "die Mapping-Tabelle",
                "die Release Notes", "der Fehlerkatalog", "die Protokollvorlage", "die Wiki-Seite", "das Benutzerhandbuch",
                "das Datenlexikon", "der Runbook-Entwurf"],
        "team": ["das Plattformteam", "der Support", "das Integrationsteam", "die Buchhaltung", "die IT des Kunden",
                 "das Testteam", "das Datenteam", "das Frontend-Team", "der Einkauf", "der Betrieb"],
        "thing": ["das Exportformat", "die Retry-Logik", "die Feldlängen", "die Fehlertexte", "die Archivregeln",
                  "die Zugriffsrechte", "das Namensschema", "das Upload-Limit", "die Zeitzonen", "die Dublettenprüfung",
                  "das Adressformat", "die Rundungsregeln"],
        "event": ["das All-Hands", "das Sommerfest", "das Teamessen", "der Kundentag", "die Schulungswoche",
                  "die Jobmesse", "die interne Demo", "die Retrospektive"],
    },
}

# Topic -> opening lines, middle lines, closing lines. {p} the project at hand, {q} another project, {who} a full
# name, {n} and {m} counts.
_TOPICS = {
    "en": [
        (["On {p}, {sys} was down again for {n} minutes this morning.",
          "Quick one on the {p} test environment: {sys} behaves differently from what we see locally."],
         ["I looked at the logs and found {n} timeouts, all from the same node.",
          "{team} restarted it twice, and it came back both times without anyone knowing why.",
          "It only happens when more than {n} people are logged in at once.",
          "We should at least write down what we tried, otherwise we start from zero next time.",
          "{who} saw the same thing last month and has some notes on it.",
          "My guess is a certificate that nobody renews. I cannot prove it yet.",
          "Let me rerun it with {m} threads and see whether it breaks at the same spot.",
          "For {q} we solved it with a longer timeout, but that hides the problem more than it fixes it.",
          "The dashboard shows everything in green, which tells you how much the dashboard is worth."],
         ["I will keep an eye on it and post what I find.", "Fine for now, let us see how it looks tomorrow."]),
        (["Can we talk about {thing} for {p}? I read {doc} twice and I am still not sure what we want.",
          "Somebody changed {thing} in {doc} for {p}, and I do not think everybody noticed."],
         ["The old version had {n} entries, the new one has {m}. Which of them are really used, I cannot say.",
          "{team} reads it differently than we do, and both readings make sense.",
          "In {q} we had exactly this discussion, and it took us {n} meetings to end it.",
          "I would rather have one ugly rule than three elegant exceptions.",
          "Please put examples in it. Nobody understands the abstract description.",
          "{who} wrote the first draft, so ask there before you rewrite it.",
          "Half of the comments are from people who have left the thread.",
          "It is not wrong, it is just written for somebody who already knows the answer.",
          "We can live with it as long as {sys} does not reject the records."],
         ["I will clean up {doc} and send the link around.", "Let us park it until {team} has had a look."]),
        (["The training for {p} is taking shape. We have {n} people on the list so far.",
          "{team} asks whether the users of {p} get a hands-on session or only slides."],
         ["Last time we had {n} seats and {m} people in the room, which was not great for anybody.",
          "Hands-on is better, but then somebody has to prepare {n} accounts.",
          "The feedback from the {q} session was good, except for the room.",
          "{who} offered to run the first round.",
          "Can we record it? A third of the people are never there when we do these things.",
          "The exercises are too close to our own test cases. Users do not think like that.",
          "I would cut the part about {sys}. Nobody asked for it.",
          "Coffee and something to eat helps more than another slide, believe me."],
         ["I will draft an agenda and share it.", "Good, then I will ask for the big room."]),
        (["We went through the backlog for {p} yesterday. {n} tickets have not been touched in {m} weeks.",
          "The board for {p} is a mess again, sorry to say it."],
         ["Some of them describe the same thing in different words.",
          "I moved {n} of them to the bottom. If nobody complains, they were not important.",
          "Please write a sentence about why you need something, not only what you need.",
          "{team} opens tickets without a description and then wonders why nothing happens.",
          "Estimating them all makes no sense. We take the top {n} and leave the rest.",
          "For {q} we close everything older than half a year automatically.",
          "{who} knows the history behind the oldest ones.",
          "The labels do not help. We have {n} labels and everybody uses two of them."],
         ["I will go through the rest with {who} this week.", "Then let us look at the top of the board again next time."]),
        (["The go-live checklist for {p} has {n} entries, and nobody has looked at it for a while.",
          "A question on the go-live communication for {p}: who writes the mail to the users?"],
         ["Please do not reopen the discussion about the date here. What counts is in the minutes.",
          "The checklist from {q} is a good start, but half of it does not apply.",
          "{team} wants to know {n} days in advance, whatever the date is.",
          "We need a sentence for the case that something goes wrong on the day.",
          "Is there a banner in {sys}, or do we only send a mail?",
          "Somebody has to be reachable that evening. I do not want to find that out on the day.",
          "The rollback steps are written down in {doc}, but no one has tried them."],
         ["I will take the checklist home and mark what we can drop.", "Good. We do not touch dates here, only the text."]),
        (["The risk list for {p} needs a clean-up. Half of the entries are left over from the kickoff.",
          "I had to explain the risk list for {p} to {team} today, and it was not my best moment."],
         ["Entries without a name next to them do not help anybody.",
          "We rate everything as medium. That is not a rating, that is a shrug.",
          "In {q} they go through the list once a month and delete more than they add.",
          "A risk that already happened is not a risk, please take those out.",
          "{who} suggested a simple traffic light. I am not against it.",
          "The list has {n} lines and I could name three of them without looking.",
          "Can we agree that the wording stays short? One line each."],
         ["I will bring a shorter version next time.", "Leave the order as it is, please, I only want to fix the wording."]),
        (["The hosting invoice for {p} is {n} percent above last month, and nobody can tell me why.",
          "Procurement asked me about the hosting invoice for {p}. I could not answer a single question."],
         ["It might be the storage. {sys} keeps everything forever.",
          "We pay for {n} test machines and use maybe {m} of them.",
          "Can we switch the test systems off at night? That alone would help.",
          "{q} had the same surprise in spring, it was the backups.",
          "I have asked for a breakdown. The first answer was a spreadsheet with {n} columns.",
          "{team} says it is normal. It does not feel normal.",
          "{who} knows how to read these reports, I do not."],
         ["I will report back once I understand the numbers.", "Let us look at it again when the next invoice is in."]),
        (["Before I forget it: {event} needs {n} more volunteers.",
          "Did everybody see the mail about {event}? The answers are due soon."],
         ["I am in, as long as I do not have to give a speech.",
          "Last year we ordered for {n} and {m} came.",
          "{who} has the list, just write your name on it.",
          "Can we please have something without coriander this time?",
          "The coffee machine on our floor is broken again, by the way.",
          "Somebody left a bicycle helmet in the small meeting room.",
          "The parking garage is closed for a few days, take the train."],
         ["Good, back to work then.", "Enough of that, we have more on the list."]),
        (["{team} sent feedback on the first screens for {p}. It is {n} pages long.",
          "We watched {n} people use the {p} prototype, and none of them found the search."],
         ["Most of it is about wording. The button says one thing and does another.",
          "They like it, they just do not say so on the first page.",
          "The colours are fine. Please, let us not talk about the colours again.",
          "On a small screen the table is not usable. {n} columns are simply too many.",
          "{who} made sketches for a simpler version.",
          "In {q} we removed half of the fields and nobody noticed.",
          "People print this page. I did not believe it either."],
         ["I will sort the feedback into three piles.", "We take the wording now and the layout later."]),
        (["The access requests for {p} are still slow. A new colleague waited {n} days for an account.",
          "Who approves accounts for {p} at the moment? I have {n} requests in my inbox."],
         ["The form asks for a cost centre, and nobody knows what to enter.",
          "{team} says they never received it. I have the confirmation mail.",
          "In {q} we have one shared list, and that works surprisingly well.",
          "We gave out {n} accounts for {sys} and I doubt that all of them are still needed.",
          "Please do not share passwords in the chat, not even for five minutes.",
          "{who} can approve it as well, just ask nicely."],
         ["I will chase it once more.", "Then we write the steps down in {doc}, so the next one is faster."]),
        (["Small thing about the meeting notes for {p}: can we keep them shorter?",
          "I could not make it last time. Did I miss anything on {p}?"],
         ["Nothing dramatic. We talked about {thing} for most of the hour.",
          "{who} took notes, they are in {doc}.",
          "We started late because the room was double-booked.",
          "I wrote down {n} points and three of them were jokes.",
          "If it is not in the confirmed minutes, it did not happen, as far as I am concerned.",
          "Half of the group was in the {q} call at the same time."],
         ["Thanks, then I am up to date.", "Good. Then let us keep the notes to one page."]),
        (["The numbers from the last test run on {p}: {n} cases passed, {m} did not run at all.",
          "We finally automated part of the regression tests for {p}."],
         ["The ones that did not run need data that somebody deletes every night.",
          "It takes {n} minutes now. Before, it took half a day and a lot of patience.",
          "{team} wants to see it as a chart. I gave them a table.",
          "Three of the failures are in the test, not in the software.",
          "We should delete the tests nobody understands any more.",
          "{q} uses the same framework, so we can share the helper functions.",
          "{who} found a case where {sys} answers twice."],
         ["I will look into the ones that did not run.", "Good progress. Let us keep it running every night."]),
    ],
    "de": [
        (["Bei {p} war {sys} heute früh wieder {n} Minuten weg.",
          "Kurz zur Testumgebung von {p}: {sys} verhält sich anders als lokal."],
         ["In den Logs stehen {n} Timeouts, alle vom selben Knoten.",
          "{team} hat zweimal neu gestartet, danach lief es wieder, und niemand weiß warum.",
          "Es passiert nur, wenn mehr als {n} Leute gleichzeitig angemeldet sind.",
          "Wir sollten wenigstens aufschreiben, was wir probiert haben, sonst fangen wir wieder bei null an.",
          "{who} hatte das letzten Monat auch und hat Notizen dazu.",
          "Ich tippe auf ein Zertifikat, das niemand erneuert. Beweisen kann ich es noch nicht.",
          "Bei {q} haben wir den Timeout erhöht, aber das versteckt das Problem eher.",
          "Das Dashboard zeigt alles in Grün. So viel zum Dashboard."],
         ["Ich behalte es im Auge und melde mich.", "Für heute reicht das, morgen sehen wir weiter."]),
        (["Können wir über {thing} bei {p} reden? Ich habe {doc} zweimal gelesen und bin nicht schlauer.",
          "Jemand hat {thing} für {p} geändert, und ich glaube, das haben nicht alle mitbekommen."],
         ["Vorher waren es {n} Einträge, jetzt sind es {m}. Welche davon wirklich genutzt werden, kann ich nicht sagen.",
          "{team} liest das anders als wir, und beides ergibt Sinn.",
          "Bei {q} hatten wir genau diese Diskussion, und sie hat {n} Termine gedauert.",
          "Mir ist eine hässliche Regel lieber als drei elegante Ausnahmen.",
          "Bitte schreibt Beispiele dazu. Die abstrakte Beschreibung versteht niemand.",
          "{who} hat den ersten Entwurf geschrieben, fragt dort nach, bevor ihr alles umschreibt.",
          "Falsch ist es nicht, es ist nur für jemanden geschrieben, der die Antwort schon kennt."],
         ["Ich räume das auf und schicke den Link herum.", "Lassen wir das liegen, bis {team} draufgeschaut hat."]),
        (["Die Schulung für {p} nimmt Form an, wir haben bisher {n} Anmeldungen.",
          "{team} fragt, ob es für {p} eine praktische Übung gibt oder nur Folien."],
         ["Letztes Mal hatten wir {n} Plätze und {m} Leute im Raum.",
          "Praktisch ist besser, aber dann muss jemand {n} Zugänge vorbereiten.",
          "Die Rückmeldungen aus der Runde zu {q} waren gut, bis auf den Raum.",
          "{who} würde die erste Runde übernehmen.",
          "Können wir das aufzeichnen? Ein Drittel ist nie da, wenn wir so etwas machen.",
          "Kaffee hilft mehr als noch eine Folie, glaubt mir."],
         ["Ich mache einen Entwurf für die Agenda.", "Gut, dann frage ich nach dem großen Raum."]),
        (["Wir sind gestern das Backlog von {p} durchgegangen. {n} Tickets hat seit {m} Wochen niemand angefasst.",
          "Das Board von {p} ist wieder ein Durcheinander, tut mir leid."],
         ["Einige beschreiben dasselbe mit anderen Worten.",
          "{n} davon habe ich nach unten geschoben. Wenn sich niemand meldet, waren sie nicht wichtig.",
          "Schreibt bitte dazu, warum ihr etwas braucht, nicht nur was.",
          "Alles zu schätzen ergibt keinen Sinn. Wir nehmen die obersten {n} und lassen den Rest.",
          "Bei {q} schließen wir alles automatisch, was älter als ein halbes Jahr ist.",
          "{who} kennt die Geschichte hinter den ältesten."],
         ["Den Rest gehe ich diese Woche mit {who} durch.", "Dann schauen wir beim nächsten Mal wieder auf den Anfang der Liste."]),
        (["Die Go-live-Checkliste für {p} hat {n} Einträge, und lange hat niemand mehr hineingeschaut.",
          "Frage zur Kommunikation rund um den Go-live von {p}: Wer schreibt die Mail an die Anwender?"],
         ["Bitte hier nicht wieder über den Termin reden. Was gilt, steht im Protokoll.",
          "Die Checkliste von {q} ist ein guter Anfang, die Hälfte passt aber nicht.",
          "{team} möchte es {n} Tage vorher wissen, egal wann es ist.",
          "Wir brauchen einen Satz für den Fall, dass an dem Tag etwas schiefgeht.",
          "Abends muss jemand erreichbar sein. Das will ich nicht erst an dem Tag klären.",
          "Die Schritte für den Rückbau sind aufgeschrieben, ausprobiert hat sie niemand."],
         ["Ich nehme die Checkliste mit und streiche, was wir nicht brauchen.", "Gut. Termine fassen wir hier nicht an, nur den Text."]),
        (["Die Risikoliste von {p} müsste jemand aufräumen. Die Hälfte stammt noch vom Kickoff.",
          "Ich musste heute die Risikoliste von {p} erklären, und das war nicht mein bester Moment."],
         ["Einträge ohne Namen helfen niemandem.",
          "Wir bewerten alles mit mittel. Das ist keine Bewertung, das ist ein Schulterzucken.",
          "Bei {q} gehen sie die Liste einmal im Monat durch und streichen mehr, als sie ergänzen.",
          "Die Liste hat {n} Zeilen, und drei davon könnte ich auswendig.",
          "Können wir uns darauf einigen, dass die Texte kurz bleiben? Eine Zeile pro Eintrag."],
         ["Ich bringe beim nächsten Mal eine kürzere Fassung mit.", "Die Reihenfolge bleibt, ich will nur die Texte glätten."]),
        (["Die Hosting-Rechnung für {p} liegt {n} Prozent über dem letzten Monat, und niemand kann mir sagen warum.",
          "Der Einkauf hat mich nach der Hosting-Rechnung für {p} gefragt. Ich konnte keine einzige Frage beantworten."],
         ["Es könnte der Speicher sein. {sys} hebt alles ewig auf.",
          "Wir zahlen für {n} Testmaschinen und nutzen vielleicht {m}.",
          "Können wir die Testsysteme nachts abschalten? Das würde schon helfen.",
          "Bei {q} gab es im Frühjahr dieselbe Überraschung, da waren es die Backups.",
          "{who} kann diese Berichte lesen, ich nicht."],
         ["Ich melde mich, wenn ich die Zahlen verstanden habe.", "Schauen wir noch einmal, wenn die nächste Rechnung da ist."]),
        (["Bevor ich es vergesse: Für {event} fehlen noch {n} Freiwillige.",
          "Haben alle die Mail zu {event} gesehen? Die Antworten sind bald fällig."],
         ["Ich bin dabei, solange ich keine Rede halten muss.",
          "Letztes Jahr haben wir für {n} bestellt, und {m} kamen.",
          "{who} hat die Liste, tragt euch einfach ein.",
          "Die Kaffeemaschine auf unserem Stockwerk ist übrigens wieder kaputt.",
          "Im kleinen Besprechungsraum liegt noch ein Fahrradhelm."],
         ["Gut, dann zurück an die Arbeit.", "Genug davon, wir haben noch mehr auf der Liste."]),
        (["{team} hat Rückmeldung zu den ersten Masken von {p} geschickt. Es sind {n} Seiten.",
          "Wir haben {n} Leuten beim Prototyp von {p} zugeschaut, und niemand hat die Suche gefunden."],
         ["Das meiste betrifft die Texte. Auf dem Knopf steht etwas anderes, als er tut.",
          "Die Farben sind in Ordnung. Bitte nicht noch einmal über die Farben reden.",
          "Auf einem kleinen Bildschirm ist die Tabelle nicht benutzbar. {n} Spalten sind einfach zu viele.",
          "{who} hat Skizzen für eine einfachere Fassung gemacht.",
          "Bei {q} haben wir die Hälfte der Felder entfernt, und niemand hat es gemerkt."],
         ["Ich sortiere die Rückmeldungen in drei Stapel.", "Wir nehmen jetzt die Texte und später das Layout."]),
        (["Die Zahlen vom letzten Testlauf bei {p}: {n} Fälle bestanden, {m} liefen gar nicht erst an.",
          "Ein Teil der Regressionstests für {p} läuft endlich automatisch."],
         ["Die nicht gelaufenen brauchen Daten, die jemand jede Nacht löscht.",
          "Es dauert jetzt {n} Minuten. Vorher war es ein halber Tag und viel Geduld.",
          "Drei der Fehler stecken im Test und nicht in der Software.",
          "{q} nutzt dasselbe Framework, die Hilfsfunktionen können wir teilen.",
          "{who} hat einen Fall gefunden, in dem {sys} doppelt antwortet."],
         ["Ich schaue mir die nicht gelaufenen an.", "Guter Fortschritt. Das lassen wir jetzt jede Nacht laufen."]),
    ],
}


def _fill(template: str, lang: str, project: str, others: List[str], people: List[str], rng: random.Random) -> str:
    slots = {k: rng.choice(v) for k, v in _SLOTS[lang].items()}
    n, m = rng.randint(3, 48), rng.randint(3, 48)
    text = template.format(p=project, q=rng.choice(others), who=rng.choice(people), n=n, m=m if m != n else m + 1, **slots)
    return text[0].upper() + text[1:]


def block(rng: random.Random, lang: str, project: str, others: List[str], people: List[str], speakers: List[str],
          words: int) -> List[Tuple[str, str]]:
    """One stretch of talk about one topic, up to about `words` words, as (speaker, text) turns."""
    opening, middle, closing = rng.choice(_TOPICS[lang])
    lines = [rng.choice(opening), *rng.sample(middle, len(middle))]
    end = _fill(rng.choice(closing), lang, project, others, people, rng)
    turns: List[Tuple[str, str]] = []
    count, last = 0, None
    while lines and count < words:
        take = min(len(lines), rng.choice((1, 1, 2, 2, 3)))
        text = " ".join(_fill(t, lang, project, others, people, rng) for t in lines[:take])
        del lines[:take]
        speaker = rng.choice([s for s in speakers if s != last] or speakers)
        turns.append((speaker, text))
        last = speaker
        count += len(text.split())
    turns.append((rng.choice([s for s in speakers if s != last] or speakers), end))
    return turns


def talk(rng: random.Random, lang: str, project: str, others: List[str], people: List[str], speakers: List[str],
         words: int) -> List[List[Tuple[str, str]]]:
    """Blocks of talk that add up to about `words` words."""
    out: List[List[Tuple[str, str]]] = []
    count = 0
    while count < words:
        turns = block(rng, lang, project, others, people, speakers, words - count)
        out.append(turns)
        count += sum(len(text.split()) for _, text in turns)
    return out


def lines() -> Dict[str, List[str]]:
    """Every template, for the test that none states a tracked value."""
    return {lang: [t for topic in topics for part in topic for t in part] + [v for vs in _SLOTS[lang].values() for v in vs]
            for lang, topics in _TOPICS.items()}
