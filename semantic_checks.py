"""Independent checks of the published annotation conventions.

These checks read rendered text and the pinned vocabulary. They do not call
generation code, use a sampled template ID, or require private event metadata.
Their scope is the language of this benchmark, not arbitrary clinical notes.
"""
from __future__ import annotations

import csv
import json
import re
from collections import Counter, defaultdict
from functools import lru_cache
from typing import Any

from dataset_config import (
    BRAND_NAME_MAP, DRUG_ABBREVIATIONS, DRUG_TABLE_PATH, HIGH_NOISE_ALIASES,
    MISSPELLING_PATTERNS, REGIMEN_TABLE_PATH,
)
from schema import Intent


def _tokens(names, flags=0):
    alternatives = "|".join(map(re.escape, sorted(names, key=lambda s: (-len(s), s))))
    return re.compile(r"(?<!\w)(?:" + alternatives + r")(?!\w)", flags)


@lru_cache(maxsize=1)
def _vocabulary():
    with DRUG_TABLE_PATH.open(encoding="utf-8", newline="") as handle:
        drugs = {r["drug_name"].casefold(): r["drug_name"] for r in csv.DictReader(handle)}
    names = dict(drugs)
    for mapping in (BRAND_NAME_MAP, DRUG_ABBREVIATIONS, HIGH_NOISE_ALIASES):
        for surface, drug in mapping.items():
            if drug.casefold() in drugs:
                names[surface.casefold()] = drugs[drug.casefold()]
    for drug, variants in MISSPELLING_PATTERNS.items():
        if drug.casefold() in drugs:
            for surface in variants:
                names[surface.casefold()] = drugs[drug.casefold()]

    # A lexical projection is a list, even when it happens to end in an alias.
    # Verify that each short identifier resolves to its own projected source row.
    with REGIMEN_TABLE_PATH.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    sources = {r["regimen_name"]: r for r in rows if r["projection_method"] == "lexical_name_projection"}
    aliases = {}
    for row in rows:
        if row["projection_method"] != "release_unique_terminal_acronym":
            continue
        name = row["regimen_name"]
        source = sources.get(row["canonical_regimen_name"])
        if (not source or not source["regimen_name"].casefold().endswith(f"({name.casefold()})")
                or source["regimen_id"] != row["regimen_id"]
                or json.loads(source["components_json"]) != json.loads(row["components_json"])
                or name in aliases):
            raise ValueError(f"unverified regimen alias {name!r}")
        aliases[name] = tuple(json.loads(row["components_json"]))
    if not aliases:
        raise ValueError("missing verified regimen identifiers")
    return names, _tokens(names, re.I), aliases, _tokens(aliases)


def _span(item):
    return item["start_char"], item["end_char"]


def _window(text, span, spans):
    """Text on each side up to the adjacent distinct evidence spans."""
    start, end = span
    left = max((b for a, b in spans if b <= start), default=0)
    right = min((a for a, b in spans if a >= end), default=len(text))
    return text[left:start], text[end:right]


def _event(text, span, spans):
    """Separate consecutive treatments, including two clauses in one sentence."""
    left, right = _window(text, span, spans)
    delimiter = (r"(?i)\.\s+|;\s+|\b(?:following|followed by|refractory to|after failure of|"
                 r"switched to|changed to|now starting|consolidation:|maintenance:|to)\s+")
    if any(b <= span[0] for a, b in spans):
        cuts = list(re.finditer(delimiter, left))
        if cuts:
            left = left[cuts[-1].start():]
    if any(a >= span[1] for a, b in spans):
        cut = re.search(delimiter, right)
        if cut:
            right = right[:cut.start()]
    return left + text[slice(*span)] + right


def _cycle_facts(event):
    """Read cycle number, duration and interval as separate quantities."""
    current = re.search(r"\bcycle\s*:?\s*(\d+)\b|\bC(\d+)(?:D\d+)?\b", event, re.I)
    total = re.search(r"\bcycle\s*:?\s*\d+\s*(?:/|of\s+)(\d+)\b|"
                      r"\b(?:x\s*)?(\d+)\s+(?:total\s+)?cycles\b", event, re.I)
    cadence = re.search(r"\bq\s*(\d+)\s*w\b|\b(?:every|in)\s+(\d+)\s+weeks?\b", event, re.I)
    def number(match):
        return next(g for g in match.groups() if g is not None)
    parts = []
    if current:
        parts.append("cycle " + number(current) + ("/" + number(total) if total else ""))
    elif total:
        parts.append(number(total) + " cycles")
    if cadence:
        parts.append("q" + number(cadence) + "w")
    return parts


def _intent(event):
    for item in Intent:
        name = item.value.replace("_plus", "").replace("_", "[- ]")
        if name == "neoadjuvant":
            name = "neo-?adjuvant"
        if item != Intent.OTHER and re.search(rf"\b{name}\b", event, re.I):
            return item.value
    return None


def _check_regimens(row, literals, aliases, pattern, errors):
    text = row["clinical_text"]
    regimens = {_span(r): r for r in row["regimen_mentions"]}
    inferred = defaultdict(list)
    for drug in row["drug_mentions"]:
        if drug["evidence_type"] == "regimen_inference":
            inferred[_span(drug)].append(drug)
    identifiers = {m.span(): m[0] for m in pattern.finditer(text)}
    for span in sorted((set(regimens) | set(inferred)) - set(identifiers)):
        errors.append(f"{span} is not a supported regimen identifier")
    for span, name in identifiers.items():
        event = _event(text, span, identifiers)
        # A separate sentence can expand a partially specified regimen.
        # In other tasks a new sentence can introduce a distinct treatment.
        if row["subcategory"].startswith("C3.3"):
            bounds = (0, len(text))
        else:
            start, end = span
            bounds = (max(text.rfind(".", 0, start), text.rfind(";", 0, start)) + 1,
                      min([p for p in (text.find(".", end), text.find(";", end)) if p >= 0]
                          or [len(text)]))
        visible = {drug for (a, b), drug in literals.items() if a >= bounds[0] and b <= bounds[1]}
        missing = set(aliases[name]) - visible
        if not missing:
            if span in regimens or span in inferred:
                errors.append(f"{span} redundant regimen for fully named components")
            continue
        regimen = regimens.get(span)
        if (not regimen or regimen["regimen_normalized"] != name
                or tuple(regimen["components_normalized"]) != aliases[name]):
            errors.append(f"{span} missing or incorrect {name} regimen mapping")
            continue
        targets = inferred.get(span, [])
        if Counter(d["drug_normalized"] for d in targets) != Counter(missing):
            errors.append(f"{span} expected inference for {sorted(missing)} only")
        if any(d.get("sig") for d in targets):
            errors.append(f"{span} inferred components cannot inherit a literal prescription")
        if len({(d["status"], d["uncertain"], d["negated"], d["allergy"]) for d in targets}) > 1:
            errors.append(f"{span} conflicting context for inferred targets")
        parts = _cycle_facts(event)
        actual = [s.strip().lower() for s in regimen.get("cycle_info", "").split(",") if s.strip()]
        if Counter(actual) != Counter(parts):
            errors.append(f"{span} cycle_info {actual!r} disagrees with local cycles {parts!r}")
        intent = _intent(event)
        if regimen.get("intent") != intent:
            errors.append(f"{span} expected local intent {intent!r}")


_ROUTE = {
    "PO": r"PO|oral|by mouth", "IV": r"IV|intravenous|infusion|infused",
    "SC": r"SC|subcutaneous", "IM": r"IM|intramuscular", "IT": r"IT|intrathecal",
    "PR": r"PR|rectal|per rectum", "SL": r"SL|sublingual",
}


def _check_sig(row, drug, left, right, errors):
    sig = drug.get("sig", {})
    span = _span(drug)
    # In "X taper following Y treatment: ...", Y is inside a modifier.
    # The schedule after the colon belongs to X, even if X and Y are identical.
    if re.match(r"\s+taper following\s*$", right, re.I):
        right = row["clinical_text"][span[1]:]
    elif re.search(r"\btaper following\s*$", left, re.I):
        if sig:
            errors.append(f"{span} preceding treatment cannot own the taper prescription")
        return
    visible_dose = re.search(
        r"(?<![\w.])(?:\d+(?:\.\d+)?\s*(?:mg|mcg|units|g|mL)\b|AUC\s*\d+)", right, re.I)
    if visible_dose and "cumulative dose" not in right.lower() and "dose_value" not in sig:
        errors.append(f"{span} missing dose")
    if re.search(r"\b(?:PO|IV|SC|IM|IT|PR|SL)\b", right) and "route" not in sig:
        errors.append(f"{span} missing route")
    if "dose_value" in sig:
        value, unit = re.escape(sig["dose_value"]), re.escape(sig["dose_unit"])
        dose = rf"AUC\s*{value}" if unit.upper() == "AUC" else rf"{value}\s*{unit}"
        if not re.search(rf"(?<![\w.]){dose}(?![\w/])", right, re.I):
            errors.append(f"{span} dose belongs to another occurrence")
    route = sig.get("route")
    if route:
        route_pattern = rf"\b(?:{_ROUTE.get(route, re.escape(route))})\b"
        if not re.search(route_pattern, right, re.I) and not re.search(route_pattern + r"\s*$", left, re.I):
            errors.append(f"{span} route lacks local evidence")
    day = re.search(r"\bCycle \d+, (Day \d+):\s*$", left, re.I)
    if day:
        if sig.get("cycle_day") != day[1]:
            errors.append(f"{span} cycle_day does not match the cycle heading")
    elif "cycle_day" in sig and sig["cycle_day"].casefold() not in right.casefold():
        errors.append(f"{span} cycle_day lacks local evidence")
    for field in ("form", "infusion_time", "frequency"):
        if field in sig and sig[field].casefold() not in right.casefold():
            errors.append(f"{span} {field} lacks local evidence")
    if "duration" in sig:
        duration = re.sub(r"^until ", "", sig["duration"], flags=re.I)
        local = right if not re.search(r"\bcomplete .+ course of\s*$", left, re.I) else left
        if duration.lower() not in local.lower():
            errors.append(f"{span} duration lacks local evidence")
    steps = re.findall(r"(?<![\w.])(\d+(?:\.\d+)?)\s*mg\b(?!/)", right, re.I)
    if "increase by" in right and len(steps) == 3:
        del steps[1]  # an increment, not a dose
    if "taper" in sig:
        reported = re.findall(r"\d+(?:\.\d+)?", sig["taper"])
        if len(reported) < 2 or reported != steps:
            errors.append(f"{span} taper does not match the ordered local doses")
    if row["subcategory"].startswith("C2.2") and len(steps) >= 2:
        if not re.search(r"\b(?:reduce|decrease) by\b", right, re.I) and "taper" not in sig:
            errors.append(f"{span} missing taper")
    if re.match(r"\s+taper\b", right, re.I) and drug["drug_surface"].lower() == "dexamethasone":
        if re.search(r"\b40 mg PO day 1", row["clinical_text"], re.I):
            if (steps != ["40", "20", "10"] or sig.get("route") != "PO"
                    or sig.get("dose_value") != "40" or "taper" not in sig):
                errors.append(f"{span} dexamethasone taper is missing or misassigned")


def _context(row, drug, left, right):
    """Interpret local cues. No temporal assertion is made for an unmarked order."""
    text = row["clinical_text"].lower()
    sub = row["subcategory"][:4]
    start, end = _span(drug)
    before = re.split(r"[.;]\s+", text[:start])[-1]
    after = re.split(r"[.;]\s+", text[end:])[0]
    prefix = re.split(r"[.;]\s+", left.lower())[-1]
    suffix = re.split(r"[.;]\s+", right.lower())[0]
    status = None
    uncertain = bool(re.search(r"\b(?:may start|considering|unsure about prior use of|"
                               r"might start|may begin|possibly taking)\s*$", prefix)
                     or re.match(r"\s+is unconfirmed\b", suffix))
    allergy = bool(re.search(r"\b(?:allergy(?: list| to)?|allergic to|allergies|"
                             r"hypersensitivity to|prior anaphylactic reaction to):?\s*$", prefix))
    if sub == "C4.2" and re.search(r"\b(?:anaphylaxis|hypersensitivity)\b", prefix + " " + suffix):
        allergy = True
    if re.match(r"allergies:", before) or (
            "previous treatment with" in prefix and text.startswith("patient allergic to")):
        allergy = True
    negated = bool(
        re.search(r"\b(?:not on|not a candidate for|denied taking|did not administer|never received|"
                  r"not currently receiving|not be using|declined|no(?: indication for| history of)?|"
                  r"defer|does not include|ruled out)\s*$", prefix)
        or re.match(r"\s+(?:was considered but not started|is not recommended|was not administered|"
                    r"but patient opted against|not given this cycle)\b", suffix)
    )
    if negated:
        status = "unknown"
    elif allergy or (sub == "C4.2" and not re.search(r"\b(?:continue|start|currently on)\s*$", prefix)):
        if re.match(r"\s+(?:was )?discontinued\b", suffix):
            status = "discontinued"
        elif re.search(r"\b(?:previous treatment with|patient developed .+ to|history of .+ with|patient reports prior .+ to)\s*$", prefix):
            status = "historical"
        else:
            status = "unknown"
    elif re.search(r"\btaper following\s*$", prefix):
        status = "historical"
    elif re.match(r"\s+taper following\s*$", suffix):
        status = "current"
    elif sub == "C3.3":
        if "next week" in text:
            status = "planned"
        elif drug["evidence_type"] == "regimen_inference":
            status = "unknown"
        else:
            status = "current"
    elif re.search(r"\b(?:prior use of|prior exposure to|previously (?:treated with|took|received)|"
                   r"prior treatment|prior therapy|past treatment|previous treatment|treatment history|prior regimen|"
                   r"completed (?:induction|first-line|\d+ cycles)|after failure of|refractory to|following \d+ cycles of induction)\b", before):
        status = "historical"
    elif re.search(r"\bcompleted\b", before) and "last year" in after:
        status = "historical"
    elif re.search(r"\b(?:now (?:re)?starting|now taking|currently taking|currently on|"
                   r"current therapy is|continues|continue|transitioned to|switched to|to current|"
                   r"current combination therapy|today the patient received|active medications|"
                   r"medication record for today|current orders for this cycle|currently receiving|"
                   r"today's treatment|current first-line therapy|now receiving|salvage treatment)\b", before):
        status = "current"
    elif "re-initiated" in suffix:
        status = "current"
    elif re.search(r"\b(?:hold|held|holding)\s*$", prefix) or re.match(
            r"\s+(?:was |remains )?(?:held|withheld|on hold)\b", suffix):
        status = "hold"
    elif re.search(r"\b(?:d/c|stopped|discontinued|no longer taking)\s*$", prefix) or re.match(
            r"\s+(?:was )?(?:permanently )?(?:stopped|discontinued)\b", suffix):
        status = "discontinued"
    elif sub == "C4.1" and re.search(r"\b(?:discontinue|omit)\s*$", prefix):
        status = "discontinued"
    elif re.search(r"\b(?:scheduled to receive|will start|will begin|may start|may begin|"
                   r"considering|might start|will add|recommend initiation of|will proceed with|"
                   r"plan: begin|patient to begin|patient to receive|plan to start|agreed to start)\b", before):
        status = "planned"
    elif re.match(r"\s+(?:the following week|will begin next week)\b", suffix) or re.search(
            r"\b(?:start date pending|starting 24 hours after|starting day 2)\b", after):
        status = "planned"
    elif "start date pending" in text and re.search(r"\b(?:rec|recommendation|plan):", before):
        status = "planned"
    elif re.search(r"\b(?:start|initiate|begin)\b", before) and re.search(r"\btoday\b", after):
        status = "current"
    elif re.search(r"\b(?:patient (?:is )?(?:on|taking|receiving)|active medication|"
                   r"current meds|current medications|current therapy|home medications)\b", before):
        status = "current"
    elif re.search(r"\bswitch from\s*$", prefix):
        status = "discontinued"
    elif (re.search(r"\bswitch from\b.*\bto\s*$", before)
          or re.search(r"\b(?:start|begin|then maintenance with)\s*$", prefix)
          or re.match(r"\s+(?:to follow|to be given|covered by insurance)\b", suffix)):
        status = "planned"
    elif re.search(r"\b(?:hold|stop|discontinue)\s*$", prefix) and re.match(
            r"\s+(?:on|after|if)\b", suffix):
        status = "current"
    elif sub == "C2.3":
        status = "current"  # a standing or conditional order
    elif re.match(r"^(?:administer|start|infuse|rx|orders?|give|begin|prescribe|initiate|"
                  r"pharmacy|pre-?medicate|please dispense|resume|treatment plan|verified order|"
                  r"chemotherapy order|plan|assessment/plan|oncology recommends)\b", text):
        status = "planned"
    elif (re.search(r"\b(?:taking|received|med reconciliation|medication list|pt on|started)\b", before)
          or re.match(r"\s+(?:given instead|given per chemo protocol|infusing now|administered|ongoing)\b", suffix)
          or re.search(r"\b(?:hold|stop) if\b", right.lower())):
        status = "current"
    elif re.search(r"\b(?:currently maintained|ongoing treatment|has been on|tolerating|"
                   r"current dose|pre-medications|treatment initiated|chart confirms|"
                   r"regimen includes|was given|today's chemo|combination therapy|dual therapy|"
                   r"supportive care|symptom relief|current regimen|medication reconciliation|"
                   r"recorded dose|dose adjusted|per protocol|step-wise increase|titrate|"
                   r"ramp-up schedule|taper|reduce|treatment duration|time-limited therapy|"
                   r"complete|tolerated|treatment includes|infused|added|medications|"
                   r"chemo|infusion|cycle \d+|day \d+|adjusted|increase|dose|prn|treatment|"
                   r"supportive|both)\b", before):
        status = "current"
    elif not before.strip() and re.search(r"\b(?:mg|mcg|auc|units|taper|dose escalation|"
                                          r"given|administered|initiated|to be completed)\b", after):
        status = "current"
    return {"status": status, "allergy": allergy, "negated": negated, "uncertain": uncertain}


def semantic_errors(row: dict[str, Any]) -> list[str]:
    """Return occurrence-level errors for one structurally valid serialized note."""
    text = row["clinical_text"]
    names, pattern, aliases, identifiers = _vocabulary()
    literals = {m.span(): names[m[0].casefold()] for m in pattern.finditer(text)}
    errors = []
    # No condition-specific stage mapping is enabled in the current projection.
    if re.search(r"\bstage\s+(?:[ivx]+|\d+)[a-c]?\b", text, re.I):
        errors.append("stage without a verified condition-specific classification")
    if re.search(r"\bprednisone\s+(?:infusion|IV)\b", text, re.I):
        errors.append("unsupported prednisone infusion")
    actual = Counter((_span(d), d["drug_normalized"]) for d in row["drug_mentions"]
                     if d["evidence_type"] == "explicit_surface")
    expected = Counter(literals.items())
    for span, drug in sorted(expected - actual):
        errors.append(f"{span} missing literal evidence for {drug}")
    for span, drug in sorted(actual - expected):
        errors.append(f"{span} incorrect or duplicate literal evidence for {drug}")
    _check_regimens(row, literals, aliases, identifiers, errors)
    spans = set(literals) | {m.span() for m in identifiers.finditer(text)}
    for drug in row["drug_mentions"]:
        span = _span(drug)
        left, right = _window(text, span, spans)
        expected_context = _context(row, drug, left, right)
        for field, value in expected_context.items():
            if value is not None and drug[field] != value:
                errors.append(f"{span} {field}={drug[field]!r}, expected {value!r}")
        if drug["evidence_type"] == "explicit_surface":
            _check_sig(row, drug, left, right, errors)
    return errors
