"""How structural sources word a fact, in English and German.

Every variant states the same fact and nothing else, so a gold never depends on which one was drawn. Closed
vocabularies carry their German form, which question generation adds to the gold's aliases.
"""

from __future__ import annotations

import datetime as dt
import random
from typing import Dict, List

MONTHS = {"en": ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                 "November", "December"),
          "de": ("Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
                 "November", "Dezember")}

# Why a go-live slipped. The closed list of cause questions; no label is also a risk.
CAUSES = ["change request from the client", "data centre move", "delayed hardware delivery", "failed load test",
          "late client sign-off", "missing interface specification", "open security findings",
          "staff shortage in testing"]

GERMAN = {
    # roles
    "engineering lead": "Entwicklungsleitung", "product owner": "Produktverantwortung", "data architect": "Datenarchitektur",
    "delivery manager": "Lieferverantwortung", "QA lead": "Testleitung", "security officer": "Sicherheitsbeauftragung",
    "UX lead": "UX-Leitung", "consultant": "Beratung",
    # risks
    "vendor delay": "Lieferantenverzug", "missing test data": "fehlende Testdaten", "unclear scope": "unklarer Umfang",
    "budget overrun": "Budgetüberschreitung", "key person leaving": "Weggang einer Schlüsselperson",
    "licence audit": "Lizenzprüfung", "performance issues": "Performanceprobleme", "legal review": "rechtliche Prüfung",
    # causes
    "change request from the client": "Änderungswunsch des Kunden", "data centre move": "Umzug des Rechenzentrums",
    "delayed hardware delivery": "verspätete Hardwarelieferung", "failed load test": "fehlgeschlagener Lasttest",
    "late client sign-off": "späte Freigabe durch den Kunden",
    "missing interface specification": "fehlende Schnittstellenspezifikation",
    "open security findings": "offene Sicherheitsbefunde", "staff shortage in testing": "Personalmangel im Test",
    # support windows
    "weekday mornings": "werktags vormittags", "weekends only": "nur am Wochenende", "business hours": "zu Bürozeiten",
    "around the clock": "rund um die Uhr",
    # places, hosting, states, days
    "Munich": "München", "remote": "im Homeoffice", "on-premises": "eigenes Rechenzentrum",
    "active": "aktiv", "done": "abgeschlossen", "open": "offen",
    "Monday": "Montag", "Tuesday": "Dienstag", "Wednesday": "Mittwoch", "Thursday": "Donnerstag", "Friday": "Freitag",
}

TASKS_DE = {"send the estimate": "die Schätzung verschicken", "update the test plan": "den Testplan aktualisieren",
            "book the workshop": "den Workshop buchen", "review the contract": "den Vertrag prüfen",
            "fix the build": "den Build reparieren", "draft the cutover plan": "den Umstellungsplan entwerfen",
            "clarify the data model": "das Datenmodell klären"}

# What the consultancy promises a client: English, German.
DELIVERABLES = {"a revised estimate": "eine überarbeitete Schätzung", "the test report": "den Testbericht",
                "a training plan": "einen Schulungsplan", "the architecture overview": "die Architekturübersicht",
                "a list of open interfaces": "eine Liste der offenen Schnittstellen",
                "the migration runbook": "das Migrationshandbuch", "a draft operating manual": "einen Entwurf des Betriebshandbuchs",
                "an updated data protection agreement": "eine aktualisierte Datenschutzvereinbarung"}

CAUSE_TEXT = {
    "failed load test": {
        "en": ["The load test collapsed at half the expected traffic, so the date we had is off the table.",
               "We did not survive the load test. The current date cannot hold."],
        "de": ["Der Lasttest ist bei der Hälfte des erwarteten Verkehrs eingebrochen, der bisherige Termin ist damit vom Tisch.",
               "Den Lasttest haben wir nicht überstanden. Der aktuelle Termin ist nicht zu halten."]},
    "late client sign-off": {
        "en": ["The client signed off two weeks after the agreed day, and everything behind it moves with it.",
               "Their approval reached us far too late, so we have to move."],
        "de": ["Der Kunde hat erst zwei Wochen nach dem vereinbarten Tag freigegeben, damit verschiebt sich alles dahinter.",
               "Die Freigabe des Kunden kam viel zu spät, deshalb müssen wir schieben."]},
    "missing interface specification": {
        "en": ["We still have no specification for the interface to the other system. Without it the date cannot stand.",
               "Nobody has sent us the interface specification, so we are building blind and have to move."],
        "de": ["Uns fehlt immer noch die Spezifikation der Schnittstelle zum Nachbarsystem. Ohne sie ist der Termin nicht zu halten.",
               "Niemand hat uns die Schnittstellenspezifikation geschickt, wir bauen blind und müssen schieben."]},
    "data centre move": {
        "en": ["The data centre is relocating in exactly that week and nobody gets a change window, so we need another date.",
               "They are moving the data centre and have frozen all changes. Our slot is gone, so the date moves."],
        "de": ["Genau in der Woche zieht das Rechenzentrum um und niemand bekommt ein Wartungsfenster, wir brauchen also einen anderen Termin.",
               "Das Rechenzentrum zieht um, alle Änderungen sind eingefroren. Unser Termin ist weg, wir müssen schieben."]},
    "open security findings": {
        "en": ["The penetration test left findings that we have to close first. Until then we cannot go live, so the date moves.",
               "Security has not cleared us: there are findings to fix before we go live, so we need a later date."],
        "de": ["Der Penetrationstest hat Befunde hinterlassen, die wir erst schließen müssen. Vorher können wir nicht live gehen, der Termin verschiebt sich.",
               "Die Sicherheit hat uns nicht freigegeben: Es gibt Befunde, die vorher behoben sein müssen, wir brauchen also einen späteren Termin."]},
    "staff shortage in testing": {
        "en": ["Two testers are out and nobody can cover for them. We will not get through the test cases in time, so the date moves.",
               "The test team is down to one person, so the test phase takes longer than planned and the date moves."],
        "de": ["Zwei Tester fallen aus und niemand kann sie vertreten. Wir kommen nicht rechtzeitig durch die Testfälle, der Termin verschiebt sich also.",
               "Das Testteam besteht nur noch aus einer Person, die Testphase dauert länger und der Termin verschiebt sich."]},
    "delayed hardware delivery": {
        "en": ["The servers are still stuck at the supplier, so the date has to move.",
               "Our hardware arrives weeks later than ordered. We cannot keep the date."],
        "de": ["Die Server hängen noch beim Lieferanten, der Termin muss sich verschieben.",
               "Unsere Hardware kommt Wochen später als bestellt. Den Termin können wir nicht halten."]},
    "change request from the client": {
        "en": ["The client wants an additional approval step on top of the agreed scope. That costs us the date.",
               "There is a new requirement from the client that was never in the plan, so we have to move."],
        "de": ["Der Kunde möchte zusätzlich zum vereinbarten Umfang einen weiteren Freigabeschritt. Das kostet uns den Termin.",
               "Vom Kunden kommt eine neue Anforderung, die nie im Plan stand, deshalb müssen wir schieben."]},
}

# The same topics, ruled out as the reason.
NOT_CAUSE_TEXT = {
    "failed load test": {"en": "The load test went through cleanly, so that is not what holds us up.",
                         "de": "Der Lasttest lief sauber durch, daran liegt es nicht."},
    "late client sign-off": {"en": "The client signed off on time, so nobody can blame them.",
                             "de": "Der Kunde hat pünktlich freigegeben, an ihm liegt es nicht."},
    "missing interface specification": {"en": "The interface specification is complete, that is not the problem.",
                                        "de": "Die Schnittstellenspezifikation ist vollständig, das ist nicht das Problem."},
    "data centre move": {"en": "The data centre relocation does not touch us, that is a different week.",
                         "de": "Der Umzug des Rechenzentrums betrifft uns nicht, das ist eine andere Woche."},
    "open security findings": {"en": "All security findings are closed, so that is not the reason.",
                               "de": "Alle Sicherheitsbefunde sind geschlossen, das ist nicht der Grund."},
    "staff shortage in testing": {"en": "The test team is fully staffed, that is not it.",
                                  "de": "Das Testteam ist voll besetzt, daran liegt es nicht."},
    "delayed hardware delivery": {"en": "The hardware arrived as ordered, so it is not that.",
                                  "de": "Die Hardware kam wie bestellt, das ist es nicht."},
    "change request from the client": {"en": "The scope is unchanged, the client asked for nothing new.",
                                       "de": "Der Umfang ist unverändert, der Kunde hat nichts Neues verlangt."},
}

# (kind, attribute[, "change"]) -> wordings. {name} is the subject as the source calls it, {v} the value.
_SAY = {
    ("project", "client"): {"en": ["The {name} project is for {v}."], "de": ["Das Projekt {name} ist für {v}."]},
    ("project", "codename"): {"en": ["The codename for {name} is {v}."], "de": ["Der Codename für {name} ist {v}."]},
    ("project", "cr_role"): {"en": ["On {name}, CR means {v}."], "de": ["Bei {name} bedeutet CR {v}."]},
    ("project", "cr_contact"): {"en": ["{v} is our CR on the client side."], "de": ["{v} ist unser CR auf Kundenseite."]},
    ("project", "owner"): {"en": ["{v} is the owner of the {name} project."], "de": ["{v} verantwortet das Projekt {name}."]},
    ("project", "owner", "change"): {
        "en": ["{v} owns the {name} project from now on.", "{v} takes over {name} as of today.",
               "As of today, {name} is in the hands of {v}."],
        "de": ["{v} verantwortet das Projekt {name} ab sofort.", "{v} übernimmt {name} ab heute.",
               "Ab heute liegt {name} bei {v}."]},
    ("project", "tech_stack"): {"en": ["For {name} we build in {v}."], "de": ["Für {name} entwickeln wir in {v}."]},
    ("project", "support_window"): {"en": ["The support window for {name} is {v}."],
                                    "de": ["Das Supportfenster für {name}: {v}."]},
    ("project", "cloud"): {"en": ["{name} will run on {v}."], "de": ["{name} wird auf {v} laufen."]},
    ("project", "cloud", "change"): {
        "en": ["We are moving {name} to {v}.", "{name} goes to {v}, that is agreed.", "New home for {name}: {v}."],
        "de": ["Wir ziehen {name} auf {v} um.", "{name} geht auf {v}, das ist vereinbart.", "Neue Heimat für {name}: {v}."]},
    ("project", "go_live"): {"en": ["Go-live for {name} is planned for {v}."], "de": ["Der Go-live von {name} ist für {v} geplant."]},
    ("project", "go_live", "change"): {
        "en": ["Go-live for {name} is now {v}.", "We take {name} live on {v}.", "The new date for taking {name} live is {v}."],
        "de": ["Der Go-live von {name} ist jetzt {v}.", "Wir nehmen {name} am {v} in Betrieb.",
               "Der neue Termin für die Inbetriebnahme von {name} ist {v}."]},
    ("project", "status"): {"en": ["The {name} project is active."], "de": ["Das Projekt {name} ist aktiv."]},
    ("project", "status", "change"): {"en": ["The {name} project is closed as of today."],
                                      "de": ["Das Projekt {name} ist ab heute abgeschlossen."]},
    ("project", "top_risk"): {
        "en": ["The biggest risk on {name} right now is {v}.", "What worries us most on {name} at the moment: {v}.",
               "Top of the risk list for {name}: {v}."],
        "de": ["Das größte Risiko bei {name} ist derzeit: {v}.", "Am meisten Sorge macht uns bei {name} im Moment: {v}.",
               "Ganz oben auf der Risikoliste von {name}: {v}."]},
    ("client", "contact"): {"en": ["{v} is the contact on the {name} side."], "de": ["{v} ist die Kontaktperson bei {name}."]},
    ("client", "account_lead"): {"en": ["{v} is our account lead for {name}."],
                                 "de": ["{v} ist bei uns Account Lead für {name}."]},
    ("person", "role"): {"en": ["{name} is now working as {v}."], "de": ["{name} arbeitet jetzt in der Rolle {v}."]},
    ("person", "location"): {"en": ["{name} is based in {v} from now on."], "de": ["{name} arbeitet ab sofort von hier aus: {v}."]},
}
_SELF = {"role": {"en": "I'm now working as {v}.", "de": "Ich arbeite jetzt in der Rolle {v}."},
         "location": {"en": "I'm based in {v} from now on.", "de": "Ich arbeite ab sofort von hier aus: {v}."}}
_REVIEW = {"en": ["The {name} is on {v}.", "{v} works for everyone. That's our agreed day for the {name}.",
                  "We settled on {v} for the {name}.", "Put the {name} on the calendar for {v}. That's final."],
           "de": ["{name}: {v}. Das ist entschieden.", "Wir haben uns für {name} auf {v} geeinigt."]}
_TENTATIVE = {"en": ["Could we do the {name} on {v}?", "{v} would suit me for the {name}. What does everyone think?",
                     "How about {v} for the {name}?", "I'd prefer {v} for the {name}, if that works for the team."]}


def value(v: str, lang: str) -> str:
    return GERMAN.get(v, v) if lang == "de" else v


def date(iso: str, lang: str) -> str:
    d = dt.date.fromisoformat(iso)
    return f"{d.day}{'.' if lang == 'de' else ''} {MONTHS[lang][d.month - 1]} {d.year}"


def item(text: str, lang: str) -> str:
    """An action item's "<person> to <task>"."""
    owner, _, task = text.partition(" to ")
    return f"{owner} soll {TASKS_DE[task]}" if lang == "de" else text


def say(kind: str, attribute: str, name: str, v: str, change: bool, lang: str, rng: random.Random) -> str:
    wordings = (_SAY.get((kind, attribute, "change")) if change else None) or _SAY[(kind, attribute)]
    if attribute == "go_live":
        v = v if rng.random() < 0.5 else date(v, lang)
    return rng.choice(wordings[lang]).format(name=name, v=value(v, lang))


def say_self(attribute: str, v: str, lang: str) -> str:
    return _SELF[attribute][lang].format(v=value(v, lang))


def review(name: str, v: str, lang: str, rng: random.Random) -> str:
    return rng.choice(_REVIEW[lang]).format(name=name, v=value(v, lang))


def tentative(name: str, v: str, rng: random.Random) -> str:
    return rng.choice(_TENTATIVE["en"]).format(name=name, v=v)


def aliases(v: str) -> List[str]:
    """Other wordings of a closed-vocabulary value that a correct answer may use."""
    return [GERMAN[v]] if v in GERMAN else []


ACTIONS: Dict[str, Dict[str, List[str]]] = {
    # {id}, {text} "<person> to <task>", {name} the project, {owner}, {task}
    "open": {"en": ["Action item {id}: {text}. It is for {name} and it is open.",
                    "New for {name}, {id}: {text}. Open as of today."],
             "de": ["Aufgabe {id}: {text}. Sie gehört zu {name} und ist offen.",
                    "Neu für {name}, {id}: {text}. Ab heute offen."]},
    "done": {"en": ["Action item {id} is done.", "{id} is finished, you can close it."],
             "de": ["Aufgabe {id} ist erledigt.", "{id} ist fertig, die kann zu."]},
    "done_unnamed": {"en": ["The action for {owner} to {task} is complete."],
                     "de": ["Die Aufgabe für {owner}, {task}, ist erledigt."]},
}

PROMISES: Dict[str, Dict[str, List[str]]] = {
    # {id}, {what}, {client}
    "open": {"en": ["We will send {client} {what}. I logged it as commitment {id}.",
                    "I promised {client} {what} today, that is commitment {id}."],
             "de": ["Wir schicken {client} {what}. Das ist als Zusage {id} erfasst.",
                    "Ich habe {client} heute {what} zugesagt, das ist Zusage {id}."]},
    "delivered": {"en": ["Commitment {id} is delivered.", "{id} is off the list: {client} has what we promised."],
                  "de": ["Zusage {id} ist erfüllt.", "{id} ist von der Liste: {client} hat, was wir zugesagt haben."]},
    "delivered_unnamed": {"en": ["{client} has received {what} from us, so that promise is kept."],
                          "de": ["{client} hat {what} von uns bekommen, die Zusage ist damit erfüllt."]},
    "withdrawn": {"en": ["We agreed with {client} to drop commitment {id}. It is withdrawn."],
                  "de": ["Wir haben mit {client} vereinbart, Zusage {id} zu streichen. Sie ist zurückgezogen."]},
}
