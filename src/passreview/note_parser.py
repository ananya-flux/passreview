"""Read short handover clauses with a frozen lexicon and bounded negation scope."""
import re
from functools import lru_cache

import yaml
from .config import ROOT

# Lexicon entries are words: YAML's default loader interprets "no" as False.
with (ROOT / "config" / "note_lexicon.yaml").open(encoding="utf-8") as source:
    LEX = yaml.load(source, Loader=yaml.BaseLoader)
SCOPE = int(LEX["negation_window"])
WORDS = re.compile(r"[a-z]+(?:'[a-z]+)?|[0-9]+")


@lru_cache(maxsize=None)
def phrase_pattern(phrases):
    return re.compile(r"\b(?:" + "|".join(re.escape(term) for term in phrases) + r")\b")


def match(text, phrases):
    return phrase_pattern(tuple(phrases)).search(text)


def clauses(note):
    # Keep the consequence of a conditional with its premise across a comma.
    for part in re.split(r"[.!?;\n]+|\s+(?:but|however|and)\s+", note, flags=re.I):
        units = [part] if match(part.lower(), LEX["conditional"]) else part.split(",")
        for unit in units:
            if unit.strip():
                yield unit.strip()


def inspect_clause(quote):
    words = [LEX["aliases"].get(w, w) for w in WORDS.findall(quote.lower().replace("’", "'"))]
    text = " ".join(words)
    tense = "current"
    if match(text, LEX["conditional"]):
        tense = "conditional"
    elif match(text, LEX["past"]):
        tense = "past"
    certainty = "hedged" if match(text, LEX["hedges"]) else "asserted"
    ambiguous = bool(match(text, LEX["ambiguous"]))
    tags = [name for name, hints in LEX["context"].items() if match(text, hints)]
    subsystem = next((name for name, terms in LEX["subsystems"].items() if match(text, terms)), "unspecified")
    kind, anchor = "unknown", None
    # A specific fault or recovery claim takes priority over a general reassuring word.
    for name in ("reset", "sensor", "recovery", "symptoms", "alarm", "calm"):
        found = match(text, LEX[name])
        if found:
            kind, anchor = name, found.start()
            break
    if kind == "reset":
        subsystem = "avionics"
    elif kind == "recovery" and subsystem == "unspecified":
        subsystem = "power"
    elif kind == "symptoms" and subsystem == "unspecified" and "hot" in words:
        subsystem = "thermal"
    if kind == "unknown":
        if tags:
            kind = "context"
        elif match(text, LEX["support"]):
            kind = "qualifier"
    polarity = "positive"
    if anchor is not None and kind != "calm":
        preceding = text[:anchor].split()[-SCOPE:]
        trailing = text[anchor:].split()[1:1+SCOPE]
        if any(w in LEX["negators"] for w in preceding) or match(" ".join(trailing), LEX["post_negation"]):
            polarity = "negative"
    if ambiguous:
        polarity = "ambiguous"
    return dict(quote=quote, kind=kind, subsystem=subsystem, polarity=polarity, tense=tense,
                certainty=certainty, context_tags=tags,
                escalation=bool(match(text, LEX["alarm"])) and polarity == "positive" and tense == "current")


def parse_note(note):
    claims = [inspect_clause(q) for q in clauses(str(note or ""))]
    unknown = [c["quote"] for c in claims if c["kind"] == "unknown" and c["tense"] == "current"]
    return dict(claims=claims, context_tags=sorted({tag for c in claims for tag in c["context_tags"]
                                                   if c["tense"] == "current"}),
                escalation_flags=[c["quote"] for c in claims if c["escalation"]],
                needs_clarification=bool(unknown or not claims), unknown=unknown)


def active(claim, reading):
    if claim["tense"] != "current":
        return False
    if claim["polarity"] == "ambiguous":
        return reading == "assert"
    if claim["certainty"] == "hedged" and reading == "ignore":
        return False
    return True
