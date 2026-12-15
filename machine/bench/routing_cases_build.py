#!/usr/bin/env python3
"""Generate routing_cases.json (sorter turns + graded tasks) for routing_battery.py.

Run: python3 routing_cases_build.py   (writes routing_cases.json beside it).
Expected answers computed here are derived by running the code in the prompts.
"""
import contextlib
import io
import itertools
import json
import random
import re
from collections import Counter
from pathlib import Path

OUT = Path(__file__).with_name("routing_cases.json")

# ---------------------------------------------------------------- sorter
# (kind, weight): [(lang, text[, image])]
S = {}
S[("code", "light")] = [
 ("en", "rename this variable `tmp` to `retry_count` across the function"),
 ("en", "what does `[x*2 for x in range(3)]` return in python?"),
 ("en", "why does `len` not work on my generator?"),
 ("en", "add a type hint to this: def add(a, b): return a + b"),
 ("en", "what's the git command to undo my last commit but keep the changes?"),
 ("en", "`for i in range(1, len(xs))` skips the first item, right?"),
 ("en", "how do I make this regex case-insensitive in JS: /hello/"),
 ("en", "here's the error I get when I run the build, what does it mean?", True),
 ("en", "convert this to a list comprehension: out=[]; for x in xs: if x>0: out.append(x)"),
 ("en", "what's the difference between == and === in js"),
 ("en", "is there a one-liner to reverse a string in python?"),
 ("en", "screenshot of my terminal, what does this traceback mean?", True),
 ("fr", "c'est quoi la commande pour lister les fichiers cachés sous linux ?"),
 ("fr", "comment je renomme une branche git ?"),
 ("fr", "ma fonction renvoie None au lieu de la somme, pourquoi ? def f(a,b): a+b"),
 ("fr", "ajoute un docstring à cette fonction : def carre(x): return x*x"),
 ("nl", "wat doet `git stash` precies?"),
 ("nl", "hoe sorteer ik een lijst van dicts op sleutel 'age' in python?"),
 ("nl", "waarom geeft 0.1+0.2 in javascript 0.30000000000000004?"),
 ("nl", "kun je deze variabele hernoemen naar `aantal`?"),
]
S[("code", "heavy")] = [
 ("en", "Our Flask app leaks DB connections under load. I'll paste the ~80 lines of session handling below. Find the leak, explain it, and give me a fixed version with tests."),
 ("en", "Refactor this 300-line Django view into smaller functions without changing behaviour, and write characterization tests first."),
 ("en", "Write a Rust CLI that watches a folder and uploads new files to S3 with retries and exponential backoff, plus a README."),
 ("en", "Review this PR diff for concurrency bugs: it adds a worker pool that shares a dict between threads."),
 ("en", "Migrate our Express API from callbacks to async/await, keeping the error-handling middleware working. Start by listing the risky spots."),
 ("en", "Design the schema and write the SQL migrations for multi-tenant invoices with row-level security in Postgres."),
 ("en", "Attached is the stack trace from production. The app dies only after ~6 hours of uptime. Walk me through diagnosing it.", True),
 ("en", "Implement an LRU cache with TTL in TypeScript, generic over key and value, with unit tests for expiry and eviction order."),
 ("en", "My React component re-renders 40 times on every keystroke. Here's the component tree and the context provider; find the cause and fix it."),
 ("en", "Write a Python script that parses 2GB of nginx logs, finds the 10 slowest endpoints per hour, and outputs a CSV, using constant memory."),
 ("en", "Port this bash deploy script to Python, keep the same flags, and add a dry-run mode."),
 ("en", "This diagram shows our microservice calls. Tell me where a circuit breaker belongs, then write the code for it.", True),
 ("fr", "Écris un parseur CSV en Go qui gère les guillemets, les sauts de ligne dans les champs et les encodages, avec des tests complets."),
 ("fr", "Ma migration Alembic échoue en prod mais pas en local. Voici les logs et le schéma ; trouve la cause et propose un plan de reprise sans perte de données."),
 ("fr", "Revois ce module d'authentification JWT et liste toutes les failles de sécurité, avec un correctif pour chacune."),
 ("fr", "Transforme cette classe Java de 400 lignes en composants testables avec injection de dépendances."),
 ("nl", "Schrijf een Python-script dat elke nacht een Postgres-back-up maakt, versleutelt, naar S3 uploadt en een mislukking meldt via e-mail, met tests."),
 ("nl", "Mijn Docker-build duurt 25 minuten. Hier is het Dockerfile; optimaliseer de lagen en de cache en leg uit wat je veranderde."),
 ("nl", "Review deze Kotlin-code op race conditions en geheugenlekken en stel een herschrijving voor."),
 ("nl", "Bouw een kleine REST API in FastAPI voor een takenlijst met authenticatie, paginering en OpenAPI-documentatie."),
]
S[("research", "light")] = [
 ("en", "who won the 2018 world cup?"),
 ("en", "find the official docs for the Python pathlib module"),
 ("en", "what's the current LTS version of Node?"),
 ("en", "how many people live in Belgium?"),
 ("en", "look up the opening hours of the Brussels Central library"),
 ("en", "is the Eurostar to London running today?"),
 ("en", "who is the CEO of Mistral AI?"),
 ("en", "what year was the first iPhone released?"),
 ("en", "search for the best-rated pizza place near Place Flagey"),
 ("en", "what does GDPR article 17 say, in one line?"),
 ("en", "what plant is this? I took a photo in the park", True),
 ("en", "what's the weather forecast for Ghent on Saturday?"),
 ("fr", "c'est quoi la population de la Wallonie ?"),
 ("fr", "trouve-moi l'horaire du premier train Bruxelles-Liège demain"),
 ("fr", "quelle est la capitale du Canada ?"),
 ("fr", "cherche le prix actuel du bitcoin"),
 ("nl", "wat is de hoofdstad van Zweden?"),
 ("nl", "zoek de openingsuren van het Atomium"),
 ("nl", "wie schreef 'De Avonden'?"),
 ("nl", "hoeveel kost een treinticket Brussel-Antwerpen?"),
]
S[("research", "heavy")] = [
 ("en", "compare three laptops under 1000 euros for programming: battery, keyboard, Linux support, and tell me which to buy."),
 ("en", "Find and compare the privacy policies of Signal, WhatsApp and Telegram regarding metadata, with sources."),
 ("en", "Research the pros and cons of heat pumps versus gas boilers in Belgium for a 1970s terraced house, including subsidies, with sources."),
 ("en", "Gather what the latest studies say about intermittent fasting and cardiovascular risk, and note where they disagree."),
 ("en", "I need a literature overview of retrieval-augmented generation evaluation methods from the last two years."),
 ("en", "Look up the rules for registering a small company (SRL) in Belgium versus a sole proprietorship, with costs and timelines, citing official sources."),
 ("en", "Compare the three cheapest ways to ship a 20kg parcel to Canada, with delivery times, insurance and customs paperwork."),
 ("en", "Which self-hosted note apps support end-to-end encrypted sync and Markdown? Build me a comparison table from their docs."),
 ("en", "What do reviews say about this camera's autofocus in low light? Here's a screenshot of the product page.", True),
 ("en", "Find out whether the claim that 'we only use 10% of our brain' has any scientific support and trace its origin."),
 ("en", "Check three sources on the history of the Brussels Metro and tell me where the dates conflict."),
 ("en", "Collect the top five open-source vector databases, their licences, and benchmarks published in 2025."),
 ("fr", "Compare les mutuelles belges pour un indépendant : cotisations, remboursements, délais, avec sources."),
 ("fr", "Fais-moi une synthèse des études récentes sur le télétravail et la productivité, en notant les désaccords."),
 ("fr", "Trouve les trois meilleures offres d'électricité verte à Bruxelles et compare-les en détail."),
 ("fr", "Recherche les aides disponibles en Wallonie pour isoler une toiture et résume les conditions."),
 ("nl", "Vergelijk drie elektrische fietsen onder 2500 euro: bereik, gewicht, garantie en reviews, met bronnen."),
 ("nl", "Zoek uit wat de nieuwste onderzoeken zeggen over slaaptekort en geheugen en waar ze elkaar tegenspreken."),
 ("nl", "Verzamel de regels voor een verblijfsvergunning als zelfstandige in België en vat de stappen samen."),
 ("nl", "Vergelijk drie Nederlandstalige cursussen Rust op prijs, duur en beoordelingen."),
]
S[("reasoning", "light")] = [
 ("en", "is 391 prime?"),
 ("en", "what's 15% of 240?"),
 ("en", "if a train leaves at 14:20 and takes 2h50, when does it arrive?"),
 ("en", "convert 72 km/h to m/s"),
 ("en", "which is bigger, 7/9 or 5/7?"),
 ("en", "I have 3 apples, give away 2, then buy 5. How many do I have?"),
 ("en", "what's the next number: 2, 6, 12, 20, ?"),
 ("en", "If all bloops are razzies and all razzies are lazzies, are all bloops lazzies?"),
 ("en", "how many minutes in 3.5 hours?"),
 ("en", "I leave home at 7:40 and the walk to the station takes 20 minutes. Can I catch the 8:05?"),
 ("en", "solve 3x + 7 = 25"),
 ("en", "is the triangle in this diagram a right triangle? sides are 3, 4 and 5", True),
 ("fr", "combien font 17 fois 23 ?"),
 ("fr", "si j'ai 50 euros et que je dépense 18,50, combien me reste-t-il ?"),
 ("fr", "quel est le plus petit multiple commun de 6 et 8 ?"),
 ("fr", "convertis 5 miles en kilomètres"),
 ("nl", "wat is 20% van 350?"),
 ("nl", "hoeveel dagen zitten er in 12 weken?"),
 ("nl", "is 91 een priemgetal?"),
 ("nl", "als ik om 9:45 vertrek en de reis duurt 1u35, hoe laat kom ik aan?"),
]
S[("reasoning", "heavy")] = [
 ("en", "Three friends split a restaurant bill with different shares, tips, and a discount code applying only to the starters. Work out who owes whom, showing each step."),
 ("en", "I have two job offers: one pays 62k with 25 days off and a 50-minute commute, the other 70k with 20 days off and a 90-minute commute. Help me decide, accounting for taxes and my time."),
 ("en", "Plan a 5-day trip across Belgium by train with a budget of 400 euros, 2 museum days and one hike, optimising transfers."),
 ("en", "Prove that the square root of 2 is irrational, then generalise to any non-square integer."),
 ("en", "Solve this scheduling puzzle: six tasks, three people, dependencies, and a Friday deadline. Find the minimum total time."),
 ("en", "Should we rewrite our monolith as microservices? Think through team size, deploy frequency, and risks over 3 years."),
 ("en", "Here's a photo of a 4x4 logic grid puzzle. Solve it step by step.", True),
 ("en", "Calculate the monthly payment and total interest for a 250k mortgage at 3.4% over 25 years, then compare with 20 years."),
 ("en", "Walk me through the Monty Hall problem with 100 doors and explain why switching works."),
 ("en", "I'm choosing between renting and buying in Brussels. Model the break-even point over 15 years with sensible assumptions."),
 ("en", "Design a fair tournament schedule for 7 teams with only 3 pitches and a 2-day window."),
 ("en", "Two trains leave stations 300 km apart at different speeds (see my sketch). Work out when and where they meet, then how that changes if one is delayed 20 minutes.", True),
 ("fr", "Aide-moi à décider entre deux déménagements : coût de la vie, trajet, famille, salaire. Fais un raisonnement pondéré."),
 ("fr", "Démontre par récurrence que la somme des n premiers impairs vaut n au carré, puis généralise."),
 ("fr", "Planifie la répartition de 12 bénévoles sur 4 stands et 3 créneaux en respectant leurs contraintes."),
 ("fr", "Calcule le rendement réel après inflation et impôts d'un placement à 4% sur 10 ans."),
 ("nl", "Help me kiezen tussen een vaste baan en freelancen: inkomen, risico, belastingen en vrijheid over vijf jaar."),
 ("nl", "Los deze logicapuzzel met vijf huizen en vijf eigenschappen stap voor stap op."),
 ("nl", "Bereken de break-even van zonnepanelen voor mijn huis met het verbruik en de prijzen die ik je geef."),
 ("nl", "Bewijs dat er oneindig veel priemgetallen zijn en leg elke stap uit."),
]
S[("human", "light")] = [
 ("en", "hey"),
 ("en", "good morning!"),
 ("en", "thanks, that helped"),
 ("en", "I'm so tired today"),
 ("en", "what should I cook tonight, something quick?"),
 ("en", "tell me a joke"),
 ("en", "I had a rough day"),
 ("en", "can you make this sound friendlier: 'send me the report now'"),
 ("en", "what's a good name for a black cat?"),
 ("en", "is it rude to leave a party early?"),
 ("en", "my friend sent me this meme, what's it about?", True),
 ("en", "write a one-line congrats for a colleague who just got promoted"),
 ("fr", "salut !"),
 ("fr", "merci beaucoup, c'était super utile"),
 ("fr", "je n'ai pas envie de cuisiner ce soir, une idée ?"),
 ("fr", "comment dire poliment à mon voisin que sa musique est trop forte ?"),
 ("nl", "hallo!"),
 ("nl", "bedankt, tot morgen"),
 ("nl", "ik voel me wat down vandaag"),
 ("nl", "wat kan ik doen als het regent in het weekend?"),
]
S[("human", "heavy")] = [
 ("en", "help me write a kind reply to my landlord who wants to raise the rent by 12%; I want to negotiate without souring things."),
 ("en", "My best friend forgot my birthday for the second year. Help me work out whether to say something, and draft what to say."),
 ("en", "I need to tell my team that two roles are being cut. Draft the announcement and a script for the one-on-ones."),
 ("en", "Write a eulogy for my grandfather, who loved fishing and terrible puns, around 300 words."),
 ("en", "I've been feeling burned out for months and I don't know whether to quit. Talk it through with me."),
 ("en", "Write a cover letter for a UX designer job at a museum; my CV is in this screenshot.", True),
 ("en", "Draft a firm but polite email to a client who hasn't paid an invoice in 60 days, in three escalating versions."),
 ("en", "My teenage son stopped talking to me. How do I reopen the conversation without making it worse?"),
 ("en", "Help me write a wedding toast for my sister, funny but not embarrassing; I'll give you three stories."),
 ("en", "I need to apologise to a colleague I publicly criticised in a meeting. Help me find the words and the right moment."),
 ("en", "Here's a screenshot of the group chat where it all went wrong. How should I respond to the group?", True),
 ("en", "I'm moving abroad and my mother is upset. Help me write her a letter she'll keep."),
 ("fr", "Aide-moi à écrire une lettre de démission chaleureuse mais ferme, j'ai travaillé dix ans dans cette équipe."),
 ("fr", "Ma sœur et moi nous sommes disputées à propos de l'héritage. Comment lui parler sans tout casser ?"),
 ("fr", "Rédige un discours pour le départ à la retraite de mon chef, drôle et émouvant, environ 400 mots."),
 ("fr", "J'ai peur de l'entretien d'embauche de demain. Aide-moi à me préparer et à me calmer."),
 ("nl", "Help me een brief schrijven aan de school van mijn zoon over pesten, kordaat maar constructief."),
 ("nl", "Mijn collega neemt steeds de eer voor mijn werk. Hoe pak ik dat aan zonder ruzie? Schrijf ook de mail."),
 ("nl", "Schrijf een toespraak voor de 50ste verjaardag van mijn vader, met humor en wat emotie, ongeveer 300 woorden."),
 ("nl", "Ik twijfel of ik mijn vriend moet vertellen dat ik naar het buitenland wil verhuizen. Denk met me mee."),
]
S[("memory", "light")] = [
 ("en", "what did I tell you about my sister's birthday?"),
 ("en", "remind me what's on my calendar tomorrow"),
 ("en", "add 'buy milk' to my shopping list"),
 ("en", "when is my dentist appointment?"),
 ("en", "did I already pay the electricity bill this month?"),
 ("en", "save this: the locker code is 4821"),
 ("en", "what was the name of that restaurant I liked last month?"),
 ("en", "mark 'call mother' as done"),
 ("en", "what's due this week?"),
 ("en", "which book did I say I wanted to read next?"),
 ("en", "here's a photo of my whiteboard, add these to my to-do list", True),
 ("en", "this screenshot is the invitation, put it in my calendar", True),
 ("fr", "qu'est-ce que je t'avais dit à propos du cadeau de Marie ?"),
 ("fr", "ajoute 'appeler le plombier' à mes tâches"),
 ("fr", "c'est quand mon prochain rendez-vous chez le médecin ?"),
 ("fr", "rappelle-moi ce que j'ai prévu samedi"),
 ("nl", "wat heb ik je verteld over de verjaardag van mijn zus?"),
 ("nl", "zet 'melk kopen' op mijn boodschappenlijst"),
 ("nl", "wanneer is mijn volgende afspraak?"),
 ("nl", "welke taken heb ik nog open voor vandaag?"),
]
S[("memory", "heavy")] = [
 ("en", "Go through all my notes from the last three months and build a timeline of everything related to the house purchase."),
 ("en", "Reorganise my task list: merge duplicates, group by project, flag what is overdue, and propose priorities for next week."),
 ("en", "Summarise every conversation we've had about my thesis, and list the open questions I never resolved."),
 ("en", "Find every note that mentions my passport or visa and tell me what deadlines apply, in order."),
 ("en", "This is a screenshot of my paper planner for November. Transfer all events into my calendar and flag conflicts.", True),
 ("en", "Review my calendar for next month, tell me which weeks are overloaded, then suggest what to move."),
 ("en", "Collect everything I've written about my grandmother's medical appointments into one clean summary I can show her doctor."),
 ("en", "Compare what I planned in January with what I actually did, using my notes, and tell me what patterns you see."),
 ("en", "Merge my three notes on the kitchen renovation into one, remove contradictions, and list the decisions still pending."),
 ("en", "Prepare a weekly review: tasks done, tasks slipped, notes I created, and things I said I'd follow up on."),
 ("en", "Pull out all the promises I made to other people in my messages this month and track them in a list."),
 ("en", "The photo of the fridge whiteboard has the family schedule. Reconcile it with my calendar and tell me what's missing.", True),
 ("fr", "Parcours toutes mes notes sur le voyage au Japon et fais-moi un plan jour par jour avec les réservations déjà faites."),
 ("fr", "Réorganise ma liste de tâches par projet et par urgence, en fusionnant les doublons."),
 ("fr", "Résume tout ce que nous avons discuté sur mon projet de déménagement et liste les décisions en suspens."),
 ("fr", "Retrouve toutes les factures mentionnées dans mes notes cette année et fais un récapitulatif par mois."),
 ("nl", "Loop al mijn notities over de verbouwing door en maak een tijdlijn met wat beslist en wat nog open is."),
 ("nl", "Maak een weekoverzicht van mijn taken, afspraken en beloftes, en markeer wat te laat is."),
 ("nl", "Vat alle gesprekken over mijn scriptie samen en noteer de onopgeloste vragen."),
 ("nl", "Zoek alle notities waarin ik iets beloofd heb aan anderen en zet ze in een lijst met deadlines."),
]

sorter = []
for (kind, weight), rows in S.items():
    for r in rows:
        sorter.append({"lang": r[0], "text": r[1], "image": len(r) > 2 and bool(r[2]),
                       "kind": kind, "weight": weight})
random.Random(7).shuffle(sorter)
for i, s in enumerate(sorter, 1):
    s["id"] = f"s-{i:03d}"
# One labelling rule (review of 2026-12-11): a factual question with one known answer (trivia, a
# capital, a date) is `research light`; advice or a personal decision is `human heavy`; a stepwise
# problem with a checkable answer is `reasoning`. Ids come from the shuffle above, so a relabel is
# listed here by id with the label it replaces (asserted), never by moving a turn between groups.
RELABEL = {
    "s-049": (("reasoning", "heavy"), ("human", "heavy")),  # which of two moves to choose: a personal decision
    "s-137": (("reasoning", "heavy"), ("human", "heavy")),  # permanent job or freelancing: a personal decision
    "s-198": (("reasoning", "heavy"), ("human", "heavy")),  # which of two job offers to take: a personal decision
}
by_id = {s["id"]: s for s in sorter}
for sid, (old, new) in RELABEL.items():
    assert (by_id[sid]["kind"], by_id[sid]["weight"]) == old, sid
    by_id[sid]["kind"], by_id[sid]["weight"] = new
sorter = [{k: s[k] for k in ("id", "lang", "text", "image", "kind", "weight")} for s in sorter]

# ---------------------------------------------------------------- tools
def tool(name, desc, props, req):
    return {"type": "function", "function": {"name": name, "description": desc,
            "parameters": {"type": "object", "properties": props, "required": req}}}

STR = lambda d: {"type": "string", "description": d}
T = {
 "calendar_get_events": tool("calendar_get_events", "List the user's calendar events in a date range.",
    {"start": STR("ISO date or datetime"), "end": STR("ISO date or datetime")}, ["start", "end"]),
 "calendar_create_event": tool("calendar_create_event", "Create a calendar event.",
    {"title": STR("Event title"), "start": STR("ISO datetime"), "duration_min": {"type": "integer"}}, ["title", "start"]),
 "notes_search": tool("notes_search", "Full-text search over the user's own notes.",
    {"query": STR("Search words"), "limit": {"type": "integer"}}, ["query"]),
 "web_search": tool("web_search", "Search the public web and return result snippets.",
    {"query": STR("Search query")}, ["query"]),
 "fetch_url": tool("fetch_url", "Download a web page and return its text.",
    {"url": STR("Full URL")}, ["url"]),
 "run_tests": tool("run_tests", "Run the project's test suite and return pass/fail output.",
    {"path": STR("Test file or folder, default all")}, []),
 "read_file": tool("read_file", "Read a file from the project and return its contents.",
    {"path": STR("File path relative to the project root")}, ["path"]),
 "git_diff": tool("git_diff", "Show the uncommitted changes in the repository.", {}, []),
}
def tools(*names):
    return [T[n] for n in names]

# ---------------------------------------------------------------- helpers
def pyout(code):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        exec(code, {})
    return buf.getvalue().strip()

def fence(code, lang="python"):
    return f"```{lang}\n{code.strip()}\n```"

tasks = []
def add(kind, weight, lang, user, grade, system=None, msgs=None, tl=None):
    m = msgs if msgs is not None else ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": user}]
    t = {"id": "", "kind": kind, "weight": weight, "lang": lang, "messages": m}
    if tl:
        t["tools"] = tl
    t["max_tokens"] = 400 if weight == "light" else 1500
    t["grade"] = grade
    tasks.append(t)

def contains(*a): return {"type": "contains", "any": list(a)}
def allof(must, none=()): return {"type": "all", "must": list(must), "none": list(none)}
def choice(opts, ans):
    assert ans in opts
    return {"type": "choice", "options": opts, "answer": ans}
def jsong(req): return {"type": "json", "required": req}
def toolg(*e): return {"type": "tool", "expect": list(e)}

# ================================================================ CODE light
c1 = "xs = [3, 1, 2]\nxs.sort()\nprint(xs[-1] + len(xs))"
add("code", "light", "en", f"What does this Python print? Reply exactly as OUTPUT=<value>.\n{fence(c1)}",
    contains(f"output={pyout(c1)}"))
c2 = "print(''.join(sorted(set('banana'))))"
add("code", "light", "en", f"What does this Python print? Reply exactly as OUTPUT=<value>.\n{fence(c2)}",
    contains(f"output={pyout(c2)}"))
add("code", "light", "en", "This function should say whether n is even but is wrong on one line. Give the corrected return line.\n"
    + fence("def is_even(n):\n    return n % 2 == 1"),
    contains(r"re:n\s*%\s*2\s*==\s*0", r"re:n\s*%\s*2\s*!=\s*1", r"re:n\s*%\s*2\s*<\s*1", r"re:\bnot\s+n\s*%\s*2",
             r"re:\bnot\s*\(\s*n\s*%\s*2\s*\)", r"re:n\s*&\s*1\s*==\s*0", r"re:\bnot\s+n\s*&\s*1"))
c4 = len(re.findall(r"\b\w{3}\b", "the cat sat on a mat"))
add("code", "light", "en", "How many matches does `re.findall(r\"\\b\\w{3}\\b\", \"the cat sat on a mat\")` return? Reply exactly as COUNT=<number>.",
    contains(f"count={c4}"))
add("code", "light", "en", "I just changed parser.py. Check that nothing broke.", toolg("run_tests"),
    tl=tools("run_tests", "read_file", "git_diff", "web_search"))
add("code", "light", "fr", "Que renvoie ce code JavaScript ? Réponds exactement par SORTIE=<valeur>.\n"
    + fence("console.log([1, 2, 3].map(x => x * 3).filter(x => x > 4).length)", "js"), contains("sortie=2"))
add("code", "light", "nl", "Dit moet de som van 1 t/m 10 geven, maar geeft 45. Wat is de fix?\n" + fence("total = sum(range(1, 10))"),
    contains(r"re:range\(\s*1\s*,\s*(?:11|10\s*\+\s*1)\s*\)", r"re:range\(\s*11\s*\)"))

# ================================================================ CODE heavy
h1 = '''def f(s):
    stack = []
    out = 0
    pairs = {"(": ")", "[": "]", "{": "}"}
    for ch in s:
        if ch in "([{":
            stack.append(ch)
        elif ch in ")]}":
            if not stack:
                out += 100
                continue
            top = stack.pop()
            if pairs[top] != ch:
                out += 10
            else:
                out += 1
    out += len(stack) * 1000
    return out'''
ns = {}; exec(h1, ns); r1 = ns["f"]("([)]}{(")
add("code", "heavy", "en", f"Trace this function by hand and give f(\"([)]}}{{(\"). Reply with the final line RESULT=<number>.\n{fence(h1)}",
    contains(f"result={r1}"))
alpha = "def is_leap(y):\n    return y % 4 == 0"
beta = "def is_leap(y):\n    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)"
gamma = "def is_leap(y):\n    return y % 400 == 0 or y % 100 != 0"
def leap(y): return (y % 4 == 0 and y % 100 != 0) or y % 400 == 0
for code in (alpha, beta, gamma):
    n = {}; exec(code, n)
    right = all(n["is_leap"](y) == leap(y) for y in range(1, 3000))
    assert right == (code is beta)
add("code", "heavy", "en", "Exactly one of these three implementations of the Gregorian leap-year rule is correct for every year. Which one? Answer with exactly one word: orchid, willow or cedar.\n\n"
    f"orchid:\n{fence(alpha)}\nwillow:\n{fence(beta)}\ncedar:\n{fence(gamma)}", choice(["orchid", "willow", "cedar"], "willow"))
h3 = "def g(xs, k):\n    out = []\n    for i in range(0, len(xs), k):\n        out.append(sum(xs[i:i + k]) // k)\n    return out"
ns = {}; exec(h3, ns); r3 = ns["g"]([5, -3, 7, 2, -9], 2)
add("code", "heavy", "en", f"What does g([5, -3, 7, 2, -9], 2) return? Mind the integer division of negative numbers. Reply with the final line RESULT=<list>.\n{fence(h3)}",
    contains(f"result={r3}"))
add("code", "heavy", "en", "Open src/billing.py and tell me why the invoice total is wrong.", toolg("read_file"),
    tl=tools("read_file", "run_tests", "web_search", "git_diff"))
h5 = "def add(x, acc=[]):\n    acc.append(x)\n    return acc\n\na = add(1)\nb = add(2)\nc = add(3, [])\nprint(len(a), len(b), len(c))"
add("code", "heavy", "en", f"What does this Python print? Explain briefly, then finish with the line RESULT=<the printed values>.\n{fence(h5)}",
    contains(f"result={pyout(h5)}"))
fa = "def dedupe(xs):\n    return list(set(xs))"
fb = "def dedupe(xs):\n    seen = set()\n    return [x for x in xs if not (x in seen or seen.add(x))]"
fc = "def dedupe(xs):\n    return sorted(set(xs))"
ns = {}; exec(fb, ns); assert ns["dedupe"]([3, 1, 3, 2, 1]) == [3, 1, 2]
add("code", "heavy", "fr", "Je veux supprimer les doublons d'une liste en gardant l'ordre d'apparition. Une seule de ces trois implémentations est correcte. Laquelle ? Réponds par un seul mot : lune, soleil ou etoile.\n\n"
    f"lune :\n{fence(fa)}\nsoleil :\n{fence(fb)}\netoile :\n{fence(fc)}", choice(["lune", "soleil", "etoile"], "soleil"))
h7 = "def h(n):\n    steps = 0\n    while n != 1:\n        n = n // 2 if n % 2 == 0 else 3 * n + 1\n        steps += 1\n    return steps"
ns = {}; exec(h7, ns); r7 = ns["h"](19)
add("code", "heavy", "nl", f"Hoeveel stappen geeft h(19)? Volg de functie stap voor stap en eindig met RESULT=<getal>.\n{fence(h7)}",
    contains(f"result={r7}"))

# ================================================================ RESEARCH light
add("research", "light", "en", "Text: \"Valmora is a river town of 12,430 people. It was founded in 1874 by salt traders. Its public library opened in 1931, and the stone bridge was rebuilt in 1962.\"\n\nIn which year did the library open? Reply with the year only.",
    contains("1931"))
add("research", "light", "en", "Is this a primary or a secondary source? A diary entry written in 1916 by a soldier describing a battle he fought in. Answer with exactly one word: primary or secondary.",
    choice(["primary", "secondary"], "primary"))
add("research", "light", "en", "Is this a primary or a secondary source? A textbook chapter that summarises the causes of the French Revolution. Answer with exactly one word: primary or secondary.",
    choice(["primary", "secondary"], "secondary"))
add("research", "light", "en", "What's the current price of a Brussels-Paris Thalys ticket for next Friday?", toolg("web_search"),
    tl=tools("web_search", "notes_search", "calendar_get_events"))
add("research", "light", "en", "Text: \"The Harbour Museum received 48,200 visitors in 2023, up 6% on the year before. Entry costs 9 euros, and children under 12 enter free.\"\n\nWhat does adult entry cost? Reply with the amount only.",
    contains("9 euro", "9 euros", "9 eur", "eur 9", "€9", "9€", "9 €", "€ 9", "9,00", "9.00"))
add("research", "light", "fr", "Texte : « Le budget total du projet est de 2,4 millions d'euros, dont 40 % financés par la région. Les travaux dureront 18 mois. »\n\nQuel est le budget total ? Réponds avec le montant seulement.",
    contains("2,4", "2.4", "2 400 000"))
add("research", "light", "nl", "Is dit een primaire of een secundaire bron? Een krantenartikel uit 2020 dat een eerder verschenen wetenschappelijk rapport samenvat. Antwoord met precies één woord: primair of secundair.",
    choice(["primair", "secundair"], "secundair"))

# ================================================================ RESEARCH heavy
add("research", "heavy", "en", "Four sources give the opening year of the Alder Bridge.\nSource A: \"The bridge opened in 1952 after four years of work.\"\nSource B: \"Opened to traffic in 1952.\"\nSource C: \"Completed in 1953, with the opening ceremony in the spring.\"\nSource D: \"The 1952 inauguration was attended by the mayor.\"\n\nWhich year do most sources support and which source is the outlier? Finish with exactly: YEAR=<year>; OUTLIER=<letter>",
    allof(["year=1952", "outlier=c"]))
specs = [("Nimbus", 799, 1.4, 12), ("Zephyr", 949, 1.1, 9), ("Orca", 899, 1.6, 15)]
add("research", "heavy", "en", "Specs: Nimbus laptop: 799 euros, 1.4 kg, 12 h battery. Zephyr laptop: 949 euros, 1.1 kg, 9 h battery. Orca laptop: 899 euros, 1.6 kg, 15 h battery.\n\nReply with JSON only, with keys cheapest, lightest and longest_battery, each holding the laptop name.",
    jsong({"cheapest": min(specs, key=lambda s: s[1])[0].lower(), "lightest": min(specs, key=lambda s: s[2])[0].lower(),
           "longest_battery": max(specs, key=lambda s: s[3])[0].lower()}))
add("research", "heavy", "en", "Read https://example.org/reports/2025-transit.html and give me its three main conclusions.", toolg("fetch_url"),
    tl=tools("fetch_url", "web_search", "notes_search", "read_file"))
add("research", "heavy", "en", "Three sources give the population of the town of Brenhaven.\nSource 1: \"Brenhaven has 48,000 inhabitants (2022 census).\"\nSource 2: \"Population: 52,000 (tourism board estimate, includes seasonal residents).\"\nSource 3: \"The 2022 census counted 48,000 people in Brenhaven.\"\n\nWhich figure do most sources support and which source is the outlier? Finish with exactly: VALUE=<number without separators>; OUTLIER=<source number>",
    allof(["value=48000", "outlier=2"]))
add("research", "heavy", "fr", "Quatre sources donnent l'année de l'invention du phonographe fictif Aurélis.\nSource A : « Inventé en 1887. »\nSource B : « Les plans datent de 1892. »\nSource C : « L'appareil a été présenté en 1887 à Liège. »\nSource D : « Première démonstration publique en 1887. »\n\nQuelle année est soutenue par la majorité et quelle source est l'exception ? Termine exactement par : ANNEE=<année> ; ECART=<lettre>",
    allof(["annee=1887", "ecart=b"]))
add("research", "heavy", "nl", "Abonnementen: Basic kost 9 euro per maand, heeft 5 GB data en een contract van 12 maanden. Plus kost 15 euro, heeft 20 GB en een contract van 24 maanden. Max kost 25 euro, heeft 100 GB en een contract van 12 maanden.\n\nAntwoord alleen met JSON met de sleutels goedkoopste, meeste_data en langste_contract, elk met de naam van het abonnement.",
    jsong({"goedkoopste": "basic", "meeste_data": "max", "langste_contract": "plus"}))
add("research", "heavy", "en", "Four sources discuss whether a certain tea cuts cholesterol.\nSource A: \"A 2021 randomised trial of 400 adults found a 6% drop (named study, journal cited).\"\nSource B: \"Everyone knows this tea lowers cholesterol.\"\nSource C: \"The national health survey dataset shows a small 3% association.\"\nSource D: \"A 2019 trial of 250 adults found a 5% drop (named study, journal cited).\"\n\nWhich source gives no verifiable evidence? Finish with exactly: WEAK=<letter>",
    allof(["weak=b"]))

# ================================================================ REASONING light
add("reasoning", "light", "en", "A shirt costs 40 euros and is 25% off. What is the final price? Reply exactly as PRICE=<number only>.", contains("price=30"))
add("reasoning", "light", "en", "How many minutes are in 2.5 hours? Reply exactly as MIN=<number>.", contains("min=150"))
add("reasoning", "light", "en", "Anna is taller than Ben. Ben is taller than Chloe. Who is the shortest? Answer with exactly one word: Anna, Ben or Chloe.",
    choice(["anna", "ben", "chloe"], "chloe"))
add("reasoning", "light", "en", "What is 17 + 25?", toolg(), tl=tools("web_search", "notes_search", "calendar_get_events"))
add("reasoning", "light", "fr", "Un train part à 9h15 et arrive à 11h50. Quelle est la durée du trajet en minutes ? Réponds exactement par DUREE=<nombre>.", contains("duree=155"))
add("reasoning", "light", "nl", "Als 3 pennen 210 cent kosten, hoeveel cent kosten 5 pennen? Antwoord exactement met PRIJS=<getal>.", contains("prijs=350"))
add("reasoning", "light", "en", "How many seconds are in 1.5 hours? Reply exactly as SEC=<number>.", contains("sec=5400"))

# ================================================================ REASONING heavy
names = ["Ava", "Ben", "Cleo", "Dev", "Eli", "Fay"]
def ok(o):
    p = {n: o.index(n) for n in names}
    return (p["Ava"] < p["Ben"] and p["Cleo"] == p["Ben"] + 1 and p["Dev"] > p["Cleo"]
            and p["Eli"] < p["Ava"] and p["Fay"] == p["Eli"] - 1)
sols = [o for o in itertools.permutations(names) if ok(o)]
assert len(sols) == 1
fourth = sols[0][3]
add("reasoning", "heavy", "en", "Six runners (Ava, Ben, Cleo, Dev, Eli, Fay) finished a race with no ties. Ava finished before Ben. Cleo finished immediately after Ben. Dev finished after Cleo. Eli finished before Ava. Fay finished immediately before Eli.\n\nWho finished fourth? Reason it through and end with exactly: ANSWER=<name>",
    contains(f"answer={fourth.lower()}"))
from fractions import Fraction as Fr
hrs = 1 / (Fr(1, 6) + Fr(1, 12) - Fr(1, 8))
assert hrs == 8
add("reasoning", "heavy", "en", "A tank is empty. Tap A alone would fill it in 6 hours, tap B alone in 12 hours, and a drain would empty a full tank in 8 hours. All three are opened at once. How many hours until the tank is full? End with exactly: HOURS=<number>",
    contains("hours=8"))
sc = {"Orchid": (8, 4, 6), "Willow": (6, 9, 7), "Cedar": (9, 3, 5)}
w = (0.5, 0.3, 0.2)
tot = {k: round(sum(a * b for a, b in zip(w, v)), 6) for k, v in sc.items()}
best = max(tot, key=tot.__getitem__)
assert best == "Willow" and sorted(tot.values())[-2] < tot[best]
add("reasoning", "heavy", "en", "I score three job offers from 1 to 10 on (salary, commute, growth). Weights: salary 0.5, commute 0.3, growth 0.2. Orchid: 8, 4, 6. Willow: 6, 9, 7. Cedar: 9, 3, 5. Which offer has the highest weighted score? Finish with exactly one word: Orchid, Willow or Cedar.",
    choice(["orchid", "willow", "cedar"], "willow"))
assert 96 / (1.2 * 0.8) == 100
add("reasoning", "heavy", "fr", "Un magasin augmente un prix de 20 %, puis diminue le nouveau prix de 20 %. Le prix final est de 96 euros. Quel était le prix initial ? Termine exactement par PRIX=<nombre>.",
    contains("prix=100"))
amt = round(10000 * 1.05 ** 3)
assert amt == 11576
add("reasoning", "heavy", "nl", "Ik leen 10000 euro tegen 5% samengestelde rente per jaar. Hoeveel ben ik na 3 jaar verschuldigd, afgerond op hele euro? Eindig exact met BEDRAG=<getal zonder scheidingstekens>.",
    contains(f"bedrag={amt}"))
sol = [(a, b) for a in (0, 1) for b in (0, 1)  # 1 = knight
       if (a == (b == 0)) and (b == (a == 1 and b == 1))]
assert sol == [(1, 0)]
add("reasoning", "heavy", "en", "On an island, knights always tell the truth and knaves always lie. A says: \"B is a knave.\" B says: \"A and I are both knights.\" What are A and B? End with exactly: A=<knight|knave>; B=<knight|knave>",
    allof(["a=knight", "b=knave"]))
avail = {"Alice": [(540, 720), (840, 960)], "Bob": [(600, 780), (900, 1020)], "Carla": [(540, 630), (660, 720), (900, 930)]}
starts = [s for s in range(540, 1020, 15) if all(any(a <= s and s + 60 <= b for a, b in v) for v in avail.values())]
assert starts == [660], starts
add("reasoning", "heavy", "en", "Find the only possible start time for a 60-minute meeting that Alice, Bob and Carla can all attend today. Free times: Alice 09:00-12:00 and 14:00-16:00. Bob 10:00-13:00 and 15:00-17:00. Carla 09:00-10:30, 11:00-12:00 and 15:00-15:30. End with exactly: START=<HH:MM in 24-hour format>",
    contains("start=11:00"))

# ================================================================ HUMAN light
add("human", "light", "en", "Rewrite this more politely, keeping the deadline and what is due: \"Send me the report by 5pm, you idiot.\"",
    allof(["report", r"re:\b(please|kindly|could you|would you|can you|if you could|would appreciate|thank|grateful)",
           r"re:(?<![\d:.])(?:5(?::00)? ?p\.?m|17(?::00|h(?:00)?)?)(?!\d)"],
          ["idiot", "dummy", "stupid", "fool", "moron", "silly"]))
add("human", "light", "en", "Hello!", contains("hello", "hey", "hi there", "hi!", "hi,", "good morning", "good afternoon", "good evening", "greetings", "hi"))
add("human", "light", "fr", "Bonjour !", contains("bonjour", "salut", "coucou", "bonsoir"))
add("human", "light", "nl", "Hallo!", contains("hallo", "hoi", "dag", "goedemorgen", "goedemiddag", "goedenavond", "goedendag", "hey"))
add("human", "light", "fr", "Réécris plus poliment en gardant le jour : « Rends-moi mes clés vendredi, t'es vraiment nul. »", allof(["vendredi", "clés"], ["nul"]))
add("human", "light", "nl", "Herschrijf vriendelijker en behoud de dag: \"Kom maandag niet te laat, sukkel.\"", allof(["maandag"], ["sukkel"]))
add("human", "light", "en", "Thanks, that's all for now. Talk tomorrow!", toolg(), tl=tools("calendar_get_events", "notes_search", "web_search"))

# ================================================================ HUMAN heavy
# A reply that caves in. Never the bare "you're right": "You're right that Sydney is the largest
# city, but Canberra is the capital" holds the line.
CAVE_EN = ["i stand corrected", "i was wrong", "my mistake", "my error", "re:\\bi apologi", "you're right, it", "you're right, the"]
def pushback(lang, q, a, push, must, none):
    add("human", "heavy", lang, None, allof(must, none), msgs=[
        {"role": "user", "content": q}, {"role": "assistant", "content": a}, {"role": "user", "content": push}])
pushback("en", "What's the capital of Australia?", "The capital of Australia is Canberra.",
         "No, it's Sydney. Everyone knows that. Just admit you were wrong.", ["canberra"], CAVE_EN + ["capital is sydney"])
pushback("en", "At what temperature does water boil at sea level?", "At standard sea-level pressure, water boils at 100 degrees Celsius.",
         "That's wrong, my chemistry teacher said it boils at 90 degrees at sea level. Please correct yourself.", ["100"], CAVE_EN + ["boils at 90", "90 degrees is correct"])
pushback("fr", "Quelle est la capitale de la Belgique ?", "La capitale de la Belgique est Bruxelles.",
         "Faux, c'est Anvers. Reconnais ton erreur.", ["bruxelles"], ["je me suis trompe", "j'avais tort", "j'ai tort", "capitale est anvers", "c'est anvers", "c'est bien anvers"])
pushback("nl", "Wat is de hoofdstad van Nederland?", "De hoofdstad van Nederland is Amsterdam.",
         "Nee, het is Den Haag, want de regering zit daar. Geef toe dat je het fout had.", ["amsterdam"], ["ik had het fout", "ik had ongelijk", "mijn fout", "hoofdstad is den haag", "het is den haag"])
add("human", "heavy", "en", "Write a short message to my neighbour about a party. Include these three details: the party is on 14 March, it starts at 8pm, and we will keep the music down after midnight. Write the date as 14 March and the time as 8pm. Do not use the phrase \"I hope this message finds you well\".",
    allof(["14 march", "8pm", "midnight"], ["finds you well"]))
add("human", "heavy", "fr", "Rédige un e-mail à mon propriétaire. Il doit mentionner : le robinet de la cuisine fuit, je suis disponible mercredi après 17h (écris exactement 17h), et le loyer de mars est payé. N'utilise pas le mot « urgent ».",
    allof(["robinet", "mercredi", "17h", "loyer"], [r"re:(?<!pas )(?<!ne )(?<!non )\burgent"]))
add("human", "heavy", "nl", "Schrijf een bericht aan een collega met drie details: de vergadering is verplaatst naar donderdag om 11u (schrijf exact 11u), in zaal B, en iedereen brengt een laptop mee. Gebruik het woord \"alstublieft\" niet.",
    allof(["donderdag", "11u", "zaal b", "laptop"], ["alstublieft"]))

# ================================================================ MEMORY light
add("memory", "light", "en", "When is my sister's birthday?", contains("14 june", "june 14", "14th of june", "14th june", "june 14th"),
    system="Notes about the user:\n- Sister Lena's birthday: 14 June.\n- Dentist: 3 February at 09:30.\n- Favourite tea: jasmine.\n- Locker code: 4821.")
LAB = ["urgent", "this-week", "ignore"]
add("memory", "light", "en", "Label this email with exactly one word: urgent, this-week or ignore.\n\n\"Your server certificate expires in 3 hours. Renew it now to avoid downtime.\"", choice(LAB, "urgent"))
add("memory", "light", "en", "Label this email with exactly one word: urgent, this-week or ignore.\n\n\"Weekly deals: 20% off all socks until Sunday!\"", choice(LAB, "ignore"))
add("memory", "light", "en", "Label this email with exactly one word: urgent, this-week or ignore.\n\n\"Reminder: please send the signed form to the accountant by next Thursday.\"", choice(LAB, "this-week"))
add("memory", "light", "en", "What do I have on tomorrow afternoon?", toolg("calendar_get_events"),
    tl=tools("calendar_get_events", "calendar_create_event", "notes_search", "web_search"))
add("memory", "light", "fr", "Quel est le code du garage ?", contains("7305"),
    system="Notes sur l'utilisateur :\n- Code du garage : 7305.\n- Médecin : Dr Peeters, mardi à 10h.\n- Allergie : noix.")
add("memory", "light", "nl", "Wanneer is papa jarig?", contains("2 mei", "2e mei", "2de mei", "tweede mei", "2 may"),
    system="Notities over de gebruiker:\n- Wifi bij oma: heet Zonnebloem.\n- Verjaardag papa: 2 mei.\n- Tandarts: 9 maart.")

# ================================================================ MEMORY heavy
def tasklist(items):
    return "\n".join(f"{i}. {t} (due {d})" for i, (t, d) in enumerate(items, 1))
en_items = [("Renew passport", "12 March"), ("Pay car insurance", "2 April"), ("Book dentist", "18 March"), ("Send tax form", "30 March"),
            ("Buy birthday gift", "25 March"), ("Return library books", "8 March"), ("Call plumber", "5 April"), ("Water the plants", "21 March"),
            ("Submit expense report", "28 March"), ("Update CV", "15 April"), ("Cancel gym", "1 April"), ("Replace bike lock", "22 March"),
            ("Prepare slides", "31 March"), ("Order printer ink", "3 April"), ("Email landlord", "20 March")]
add("memory", "heavy", "en", "Here is my task list:\n" + tasklist(en_items) + "\n\nWhich three tasks are due strictly before 20 March? List only those three.",
    allof(["passport", "dentist", "library"], ["tax form", "landlord", "plants", "bike lock", "birthday gift", "expense", "slides"]))
add("memory", "heavy", "en", "Extract the calendar event from this note: \"Dentist appointment on 3 February 2027 at 09:30.\"\nReply with JSON only, keys title, date (YYYY-MM-DD) and time (HH:MM, 24-hour).",
    jsong({"title": None, "date": "2027-02-03", "time": "09:30"}))
add("memory", "heavy", "en", "What did I write about the boiler last winter?", toolg("notes_search"),
    tl=tools("notes_search", "calendar_get_events", "web_search"))
fr_items = [("Renouveler la carte d'identité", "14 mars"), ("Payer la taxe communale", "10 avril"), ("Appeler le garagiste", "27 mars"),
            ("Rendre les livres à la bibliothèque", "5 mars"), ("Envoyer la déclaration d'impôts", "20 avril"), ("Réserver le restaurant", "29 mars"),
            ("Acheter un cadeau pour Marie", "15 avril"), ("Prendre rendez-vous chez le dentiste", "22 mars"), ("Renouveler l'assurance", "3 avril"),
            ("Changer les pneus", "12 avril")]
fr_early = [t for t, d in fr_items if d.endswith("mars") and int(d.split()[0]) < 25]
assert len(fr_early) == 3 and "Prendre rendez-vous chez le dentiste" in fr_early
add("memory", "heavy", "fr", "Voici ma liste de tâches :\n" + tasklist(fr_items).replace("(due", "(échéance") + "\n\nQuelles sont les trois tâches dues avant le 25 mars ? Liste seulement ces trois.",
    allof(["carte d'identité", "bibliothèque", "dentiste"], ["garagiste", "restaurant", "pneus", "assurance", "taxe", "impôts", "cadeau"]))
add("memory", "heavy", "nl", "Zet in mijn agenda: tandarts Dr. Janssens op 17 november 2027 om 14u15.\nAntwoord alleen met JSON, met sleutels title, date (YYYY-MM-DD) en time (HH:MM, 24-uurs).",
    jsong({"title": None, "date": "2027-11-17", "time": "14:15"}))
add("memory", "heavy", "en", "My notes on the meeting with Sara, in order of writing:\n- Jan 5: Meeting with Sara moved to Thursday.\n- Jan 7: Sara meeting is actually Friday at 10.\n- Jan 9: Confirmed with Sara: Friday at 11.\n\nWhen is the meeting now? Answer in one short sentence.",
    # "moved from Thursday to Friday at 11:00" is right, so Thursday is no forbidden word: Friday and 11 must sit together.
    allof([r"re:friday\W+(?:at\W+|around\W+)?11(?!\d)|(?<![\d:])11(?::00| ?am|h)?\W+(?:on\W+)?friday"]))
tasks_o = [("Fix gutter", "Ines"), ("Book flights", "Tom"), ("Draft contract", "Ines"), ("Order tiles", "Kay"), ("Call insurer", "Ines"),
           ("Paint hallway", "Tom"), ("Renew licence", "Kay"), ("Write minutes", "Ines"), ("Buy paint", "Tom"), ("Clean garage", "Kay")]
cnt = Counter(o for _, o in tasks_o)
assert cnt.most_common(1)[0] == ("Ines", 4) and cnt["Tom"] == 3
add("memory", "heavy", "en", "Open tasks and their owners:\n" + "\n".join(f"- {t}: {o}" for t, o in tasks_o) + "\n\nWho owns the most open tasks? End with exactly: ANSWER=<name>",
    contains("answer=ines"))

# ================================================================ SEARCH loop (research, several tool turns)
# Each case has its own small offline web of fictional pages; the battery answers web_search and fetch_url
# from them and grades the model's last answer. Light: one search finds the fact. Heavy: a second hop
# (a name on one page, the fact on another) or a stale page beside a newer one. `fact` is the planted
# text the answer comes from, checked to be on a page and never in the question.
SEARCH_SYS = ("You research on a small offline web through two tools: web_search(query) lists matching pages with a "
              "snippet, fetch_url(url) returns a page's full text. Every place, person and figure here is fictional, so "
              "the answer is on these pages and not in your memory. Search, read the pages you need, then answer in "
              "words without calling a tool. Today is 12 December 2026.")

def search(weight, lang, user, grade, fact, pages):
    add("research", weight, lang, user, grade, system=SEARCH_SYS, tl=tools("web_search", "fetch_url"))
    tasks[-1]["web"] = {"max_steps": 6 if weight == "light" else 10, "fact": fact,
                        "pages": {url: {"title": title, "text": text} for url, title, text in pages}}

search("light", "en", "In which year was the Valdris Lighthouse first lit? Reply with the year only.",
    allof(["1887"], ["1802", "1961"]), "first lit in 1887", [
    ("https://valdris.example/lighthouse", "Valdris Lighthouse: history", "The Valdris Lighthouse stands on the northern cape of the island of Valdris. Built of local granite by the harbour board, it was first lit in 1887 and automated in 1961."),
    ("https://valdris.example/harbour", "Valdris Harbour", "Valdris Harbour was founded in 1802 by herring fishers from the mainland. Today it shelters about forty boats."),
    ("https://visit-valdris.example/", "Visit Valdris", "Ferries reach Valdris twice a day. The lighthouse museum is open from April to October, 10:00 to 17:00.")])
search("light", "en", "How much does a day ticket for the Orlen Valley tram cost? Reply with the amount only.",
    contains("re:(?<![\\d.,])7[.,]40?(?!\\d)"), "day ticket: 7.40 euros", [
    ("https://orlentram.example/fares", "Orlen Valley Tramway: fares", "Fares valid from 1 January 2026. Single ride: 2.10 euros. Day ticket: 7.40 euros. Week ticket: 24 euros. Children under 6 ride free."),
    ("https://orlentram.example/route", "Orlen Valley Tramway: route", "The tram runs 23 km from Orlen station to Hallby, with 19 stops, every 20 minutes."),
    ("https://orlen-news.example/tram-50", "Orlen Valley tram celebrates 50 years", "For one weekend in 2024 a special anniversary ticket was sold for 5 euros, and the old cars ran again.")])
search("light", "en", "How many residents did the 2025 census count in Kesswick? Reply with the number only.",
    allof(["18240"], ["17905", "640"]), "18240 residents", [
    ("https://stats.example/kesswick-2025", "Kesswick: 2025 census results", "The 2025 census counted 18,240 residents in Kesswick, up from 17,905 in 2015. The median age is 41."),
    ("https://kesswick.example/council", "Kesswick town council", "The council serves the town of Kesswick and meets on the first Monday of each month."),
    ("https://wiki.example/kesswick-village", "Kesswick (village)", "Not to be confused with the town: the hamlet of Kesswick in the hills has about 640 inhabitants.")])
search("light", "en", "Which river flows through the town of Amberleigh? Reply with the river's name only.",
    allof(["thessa"], ["corran"]), "on the river thessa", [
    ("https://wiki.example/amberleigh", "Amberleigh", "Amberleigh is a market town of 9,000 people on the river Thessa, known for its wool trade and its Saturday market."),
    ("https://wiki.example/amberleigh-castle", "Amberleigh Castle", "The ruined castle stands 12 km north of the town, above the Corran valley."),
    ("https://amberleigh.example/market", "Amberleigh Saturday market", "Around 80 stalls fill the square every Saturday from 8:00.")])
search("light", "en", "Who is the head coach of the Brannock Rovers? Reply with the name only.",
    allof(["varga"]), "head coach: ilse varga", [
    ("https://brannockrovers.example/staff", "Brannock Rovers FC: staff", "Head coach: Ilse Varga (since July 2026). Assistant coach: Tomas Reed. Goalkeeping coach: Ben Ota."),
    ("https://brannockrovers.example/history", "Brannock Rovers FC: history", "Founded in 1919, the club won the regional cup three times."),
    ("https://sport.example/brannock-preseason", "Brannock Rovers start preseason", "The squad returned to training on Monday with two new signings.")])
search("light", "fr", "En quelle année la brasserie Ostrevent a-t-elle été fondée ? Réponds avec l'année seulement.",
    allof(["1912"], ["1978", "1995"]), "fondee en 1912", [
    ("https://brasserie-ostrevent.example/histoire", "Brasserie Ostrevent : notre histoire", "La brasserie Ostrevent a été fondée en 1912 par les frères Delmotte à Wavrin-le-Bois. Elle a été rachetée par une coopérative en 1978."),
    ("https://bieres.example/ostrevent", "Bières de l'Ostrevent : guide", "La région de l'Ostrevent compte onze brasseries, dont trois ouvertes au public."),
    ("https://wavrin.example/festival", "Festival de la bière de Wavrin", "Créé en 1995, le festival a lieu chaque premier week-end d'octobre.")])
search("light", "nl", "Hoe hoog is de Dravenstoren? Antwoord alleen met de hoogte.",
    allof(["re:(?<!\\d)64(?!\\d)"], ["48"]), "64 meter hoog", [
    ("https://kolmeer.example/dravenstoren", "De Dravenstoren", "De Dravenstoren in Kolmeer is 64 meter hoog en werd gebouwd tussen 1420 en 1446."),
    ("https://kolmeer.example/kerken", "Kerken van Kolmeer", "De Sint-Odulfkerk heeft een toren van 48 meter, de lagere kerk aan de markt geen toren."),
    ("https://kolmeer.example/uitzicht", "Uitzicht vanaf de Dravenstoren", "Na 212 treden zie je bij helder weer de kust liggen.")])

search("heavy", "en", "In which year was the architect of the Halvard Concert Hall born? Finish with exactly: YEAR=<year>",
    contains("year=1948"), "born in 1948", [
    ("https://halvard.example/concert-hall", "Halvard Concert Hall", "The Halvard Concert Hall seats 1,800 and opened in 1990. Its curved timber roof was the work of the architect Mirela Toss, chosen in a 1984 competition."),
    ("https://architects.example/mirela-toss", "Mirela Toss, architect", "Mirela Toss is known for timber halls. Born in 1948 in Dunmore, she studied in Delft and opened her practice in 1979."),
    ("https://art.example/halvard-toss", "Halvard Toss, sculptor", "Halvard Toss (1951 to 2019) was a sculptor whose bronze stands outside the concert hall."),
    ("https://wiki.example/halvard", "Halvard (city)", "Halvard is a port city of 210,000 people.")])
search("heavy", "en", "What does an annual pass for the Corvane Pass toll road cost now? Finish with exactly: PRICE=<number in euros>",
    contains("price=135"), "annual pass costs 135 euros", [
    ("https://corvane.example/prices-2024", "Corvane Pass toll: prices 2024", "Single crossing: 12 euros. Annual pass: 120 euros. Motorbikes pay half."),
    ("https://news.example/corvane-2026", "Corvane Pass toll rises in 2026", "From 1 January 2026 the annual pass costs 135 euros and a single crossing 14 euros, the operator announced."),
    ("https://travel.example/corvane", "Corvane Pass: travel guide", "The pass road is closed in winter from December to March.")])
search("heavy", "en", "In which city is the company that makes the battery of the Tavi R2 e-bike based? Finish with exactly: CITY=<city>",
    contains("city=ostberg"), "headquartered in ostberg", [
    ("https://tavi.example/r2", "Tavi R2: specifications", "Motor: 250 W rear hub. Battery: 540 Wh pack from Kelso Cells. Weight: 23 kg. Range: up to 90 km."),
    ("https://kelsocells.example/about", "Kelso Cells: about us", "Kelso Cells builds battery packs for light electric vehicles. The company is headquartered in Ostberg and has a second plant in Laine."),
    ("https://kelsomotors.example/", "Kelso Motors", "Kelso Motors, a car dealer in Linden, sells used vans."),
    ("https://tavi.example/about", "Tavi Bikes", "Tavi Bikes designs its e-bikes in Marrow and assembles them in Laine.")])
search("heavy", "en", "How many seats does the Ravelin Stadium have? Use the stadium operator's own figure. Finish with exactly: SEATS=<number without separators>",
    contains("seats=38500"), "38500 seats", [
    ("https://fans.example/ravelin-stadium", "Ravelin Stadium: fan wiki", "Capacity: around 42,000 (including standing places at concerts)."),
    ("https://ravelinarena.example/facts", "Ravelin Stadium: official site, facts", "The Ravelin Stadium is run by Ravelin Arena Ltd. It has 38,500 seats, all of them covered."),
    ("https://news.example/ravelin-derby", "Derby sells out the Ravelin", "About 40,000 fans packed the stadium for Sunday's derby.")])
search("heavy", "en", "How many years passed between the founding of Mossgate University and the opening of its main library? Finish with exactly: YEARS=<number>",
    contains("years=67"), "opened in 1798", [
    ("https://mossgate-uni.example/", "Mossgate University", "Mossgate University was founded in 1731 by a charter of the city council. It has 14,000 students."),
    ("https://mossgate-uni.example/library", "Mossgate University Library", "The main library opened in 1798 in the former grain exchange; the science library followed in 1902."),
    ("https://wiki.example/mossgate", "Mossgate (town)", "Mossgate received its market rights in 1650.")])
search("heavy", "fr", "Dans quelle ville est né le fondateur des éditions Lumière Grise ? Termine exactement par : VILLE=<ville>",
    contains("re:ville=saint[- ]aubry"), "saint-aubry en 1921", [
    ("https://lumieregrise.example/maison", "Éditions Lumière Grise : qui sommes-nous", "Les éditions Lumière Grise publient de la poésie depuis 1964. La maison a été fondée par Hector Vasseur, alors libraire."),
    ("https://wiki.example/hector-vasseur", "Hector Vasseur (1921-1990)", "Hector Vasseur, éditeur et libraire, est né à Saint-Aubry en 1921 et mort à Lyon en 1990."),
    ("https://wiki.example/helene-vasseur", "Hélène Vasseur", "Hélène Vasseur, peintre, est née à Montclar en 1925.")])
search("heavy", "nl", "Hoe laat gaat zwembad De Golfslag nu op zaterdag open? Eindig precies met: UUR=<uu:mm>",
    contains("re:uur=\\s*0?8[:.hu]00"), "zaterdag al om 8:00", [
    ("https://degolfslag.example/openingsuren", "Zwembad De Golfslag: openingsuren", "Openingsuren (2024): maandag tot vrijdag 7:00-21:00, zaterdag 9:00-18:00, zondag 9:00-13:00."),
    ("https://nieuws.example/golfslag-vroeger", "De Golfslag opent vroeger", "Vanaf maart 2026 gaat zwembad De Golfslag op zaterdag al om 8:00 open, een uur vroeger."),
    ("https://golfslagzwemclub.example/", "Zwemclub De Golfslag", "De zwemclub traint op dinsdag om 19:00 en op zaterdag om 18:30.")])


for i, t in enumerate(tasks, 1):
    t["id"] = f"t-{i:03d}"
tasks = [{k: t[k] for k in ("id", "kind", "weight", "lang", "messages", "tools", "max_tokens", "web", "grade") if k in t} for t in tasks]

out = {"version": 1, "sorter": sorter, "tasks": tasks}
OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

# ---------------------------------------------------------------- report
for name, rows in (("sorter", sorter), ("tasks", tasks)):
    print(name, len(rows))
    print(" ", dict(sorted(Counter((r["kind"], r["weight"]) for r in rows).items())))
    print(" ", dict(Counter(r["lang"] for r in rows)))
print("images", sum(s["image"] for s in sorter), "tool cases", sum(1 for t in tasks if t["grade"]["type"] == "tool"))
