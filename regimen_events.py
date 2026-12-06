"""Render treatment events and record evidence at the point of insertion."""
from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from functools import lru_cache
from string import Formatter

from dataset_config import (
    CATEGORY_DISTRIBUTION, CUMULATIVE_DOSE_LIMITS, REGIMEN_PROJECTION_AUDIT_PATH,
    REGIMEN_TABLE_PATH,
)
from schema import BenchmarkSample, DrugMention, RegimenMention

LIST = "C3.1_multi_drug_explicit"
ACRONYM = "C3.2_regimen_acronym_only"
PARTIAL = "C3.3_regimen_partial"
CYCLES = "C3.4_cycles_lines_intent"
HISTORY = "C4.4_med_history_conflict"

TEMPLATES = {
    LIST: [
        "Current combination therapy: {current}.",
        "Now starting {current}.",
        "Today the patient received {current}.",
        "Active medications for cycle {cycle}: {current}.",
        "The patient will start {planned} next week.",
        "Medication record for today: {current}.",
        "Continues treatment with {current}.",
        "Next week the patient will begin {planned}.",
        "Current orders for this cycle: {current}.",
        "The patient completed treatment with {previous} last year.",
    ],
    ACRONYM: [
        "Now starting {current} for {condition}.",
        "The patient will begin {planned} next week for {condition}.",
        "Currently receiving {current}, {current.cycles}.",
        "Completed {previous.cycles} of {previous} last year.",
        "Treatment history: {previous} for {condition}.",
        "Previous treatment: {previous}. Now starting {current}.",
        "Will start {planned} next month for {planned.cycles}.",
        "Continues {current} for {condition}.",
        "Today's treatment: {current.cycles} of {current}.",
        "Previous treatment: {previous}. Will start {planned} next week.",
    ],
    PARTIAL: [
        "Received {course.drugs} today as part of {course}.",
        "{course} protocol: {course.drugs} given today.",
        "Today's medication record lists {course.drugs} under the {course} protocol.",
        "Treatment today: {course.drugs} per {course} protocol.",
        "The patient received {course.drugs} today on the {course} regimen.",
        "Administration record for {course}: {course.drugs} given today.",
        "The patient will start {course} next week, including {course.drugs}.",
        "Scheduled to start {course} next week with {course.drugs} among the planned agents.",
        "Next week the patient will begin {course}, which includes {course.drugs}.",
        "Planned treatment starting next week: {course} (includes {course.drugs}).",
    ],
    CYCLES: [
        "Completed induction with {previous} x {previous.cycles}. Now starting consolidation with {current} x {current.cycles}.",
        "Completed induction with {previous} x {previous.cycles}. Now starting maintenance with {current}.",
        "Completed first-line {previous} x {previous.cycles}. Now starting second-line {current}.",
        "Current first-line therapy: {current}, {current.cycles}.",
        "Will start adjuvant {planned} next week for {planned.cycles}.",
        "Now receiving third-line {current}, {current.cycles}.",
        "Previously received induction {previous} for {previous.cycles}. Will start consolidation {planned} next week for {planned.cycles}.",
        "Completed {previous.cycles} of induction {previous}. Maintenance with {planned} will begin next week.",
        "Currently on {current.cycles} of second-line {current} for {condition}.",
        "Salvage treatment with {current} continues, {current.cycles}.",
    ],
    HISTORY: [
        "Previously treated with {previous} ({cycles} cycles). Now starting {current}.",
        "The patient is unsure about prior use of {previous}. Currently taking {current}.",
        "Continues {current}. May start {tentative} next week.",
        "Previously received {previous}. Will start {planned} next week.",
        "Prior exposure to {previous} is unconfirmed. Current therapy is {current}.",
        "Current therapy is {current}. Considering {tentative} for the next course.",
        "Previously received {previous}. Now restarting {current}.",
        "Previously received {previous} (cumulative dose {amount} mg/m2). Now taking {current}.",
        "Completed {previous} last year. Now starting {current}.",
        "Med reconciliation: previously took {previous}. Currently taking {current}.",
    ],
}


@lru_cache(maxsize=1)
def _aliases():
    """Only release-unique aliases with a matching source combination qualify."""
    with REGIMEN_TABLE_PATH.open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    sources = {(r["regimen_id"], r["regimen_name"]): json.loads(r["components_json"])
               for r in rows if r["projection_method"] == "lexical_name_projection"}
    aliases = {}
    for row in rows:
        if row["projection_method"] != "release_unique_terminal_acronym":
            continue
        name = row["regimen_name"]
        components = json.loads(row["components_json"])
        source = sources.get((row["regimen_id"], row["canonical_regimen_name"]))
        if (name in aliases or source != components or len(components) < 2
                or not row["canonical_regimen_name"].casefold().endswith(f" ({name.casefold()})")):
            raise ValueError(f"Ambiguous or unsupported regimen alias {name!r}")
        aliases[name] = tuple(components)
    return aliases


@lru_cache(maxsize=1)
def _unprojected_sources():
    # Some source IDs link to additional drugs outside the lexical combination.
    # Their condition links need not describe the named combination alone.
    with REGIMEN_PROJECTION_AUDIT_PATH.open(encoding="utf-8", newline="") as stream:
        return {
            row["regimen_name"] for row in csv.DictReader(stream)
            if row["benchmark_eligible"] == "true"
            and not json.loads(row["excluded_components_json"])
            and not json.loads(row["added_lexical_components_json"])
        }


def _eligible(reg_sampler, with_condition):
    return [
        name for name, drugs in _aliases().items()
        if tuple(reg_sampler.clean_table.get(name, ())) == drugs
        and (not with_condition or (
            reg_sampler.conditions_by_regimen.get(name) and name in _condition_aliases()
        ))
    ]


@lru_cache(maxsize=1)
def _condition_aliases():
    with REGIMEN_TABLE_PATH.open(encoding="utf-8", newline="") as stream:
        return {
            row["regimen_name"] for row in csv.DictReader(stream)
            if row["canonical_regimen_name"] in _unprojected_sources()
            and row["regimen_name"] in _aliases()
        }


def _pick_alias(reg_sampler, rng, with_condition=False):
    candidates = _eligible(reg_sampler, with_condition)
    if not candidates:
        raise ValueError("No verified regimen alias fits the requested context")
    return rng.choice(candidates)


def _pick_pair(reg_sampler, rng):
    names = _eligible(reg_sampler, True)
    conditions = reg_sampler.conditions_by_regimen
    pairs = [
        (a, b) for a in names for b in names
        if a != b and set(conditions[a]).intersection(conditions[b])
    ]
    if not pairs:
        raise ValueError("No pair of supported regimens shares a condition")
    return rng.choice(pairs)


@dataclass(frozen=True)
class Event:
    status: str
    explicit: tuple[str, ...] = ()
    alias: str | None = None
    uncertain: bool = False
    cycles: str | None = None
    intent: str | None = None
    # Partial expansions may establish administration only for the visible drug.
    inferred_status: str | None = None
    doses: tuple[dict, ...] = ()
    separator: str = " and "

    def __post_init__(self):
        if self.alias is not None:
            if self.alias not in _aliases() or not set(self.explicit) <= set(_aliases()[self.alias]):
                raise ValueError(f"Unsupported regimen or component for {self.alias!r}")
        elif not self.explicit:
            raise ValueError("An event needs a drug or a supported regimen")


def _render(template, **fields):
    """Offsets are half-open. Only unexpanded components use the alias span."""
    from generate_dataset import _parse_dose_sig

    text = ""
    drugs, regimens = [], []
    for literal, key, _, _ in Formatter().parse(template):
        text += literal
        if key is None:
            continue
        name, _, attr = key.partition(".")
        event = fields[name]
        if not isinstance(event, Event):
            text += str(event)
            continue
        if attr == "cycles":
            if not event.cycles:
                raise ValueError("Missing cycle information")
            text += event.cycles
            continue
        mapped = _aliases()[event.alias] if event.alias else ()
        implicit = [d for d in mapped if d not in event.explicit]
        if implicit and attr != "drugs":
            start = len(text)
            text += event.alias
            regimens.append(RegimenMention(
                regimen_surface=event.alias, regimen_normalized=event.alias,
                components_normalized=list(mapped), start_char=start, end_char=len(text),
                intent=event.intent, cycle_info=event.cycles,
            ).to_dict())
            for drug in implicit:
                drugs.append(DrugMention(
                    event.alias, drug, start, len(text), evidence_type="regimen_inference",
                    status=event.inferred_status or event.status, uncertain=event.uncertain,
                ).to_dict())
            continue
        for i, drug in enumerate(event.explicit):
            if i:
                text += (", " if event.separator == " and " and i < len(event.explicit) - 1
                         else event.separator)
            start = len(text)
            text += drug.lower()
            mention = DrugMention(text[start:], drug, start, len(text),
                                  status=event.status, uncertain=event.uncertain)
            if event.doses:
                dose = event.doses[i]
                value, unit = _parse_dose_sig(dose["dose"])
                mention.sig = {"dose_value": value, "dose_unit": unit, "route": dose["route"]}
                text += f" {dose['dose']} {dose['route']}"
            drugs.append(mention.to_dict())
        if event.alias and not implicit:
            text += f" ({event.alias.lower()})"
    return text, drugs, regimens


def _sample(subcategory, template, rng, idx, **fields):
    from generate_dataset import _note_type

    text, drugs, regimens = _render(template, **fields)
    category = "C4_CONTEXT_SAFETY" if subcategory == HISTORY else "C3_REGIMEN_ONCOLOGY"
    spec = CATEGORY_DISTRIBUTION[category]["subcategories"][subcategory]
    return BenchmarkSample(
        sample_id=f"ONCORX-{idx:04d}", clinical_text=text, category=category,
        subcategory=subcategory, difficulty=spec["difficulty"],
        drug_mentions=drugs, regimen_mentions=regimens,
        num_drugs=len({d["drug_normalized"].casefold() for d in drugs}),
        note_type=_note_type(rng, subcategory, text),
    )


def _template(subcategory, idx, rng):
    from generate_dataset import _pick_template

    # Each source contributes equally, even if a duplicate note needs resampling.
    templates = TEMPLATES[subcategory]
    position = (idx - 1) % len(templates)
    return position, _pick_template([templates[position]], rng)


def generate_c3_1(sampler, reg_sampler, conditions, rng, idx):
    i, template = _template(LIST, idx, rng)
    role = "planned" if "{planned}" in template else "previous" if "{previous}" in template else "current"
    status = "historical" if role == "previous" else role
    if i == 1:
        name = _pick_alias(reg_sampler, rng)
        event = Event(status, _aliases()[name], name)
    else:
        dosed = i in (3, 5, 8)
        _, components = reg_sampler.random_regimen(
            min_drugs=2, max_drugs=4, require_dose_profiles=dosed,
        )
        event = Event(status, tuple(components),
                      doses=tuple(sampler.random_dose(d) for d in components) if dosed else (),
                      separator=rng.choice((" and ", " + ", " / ")))
    return _sample(LIST, template, rng, idx, cycle=rng.randint(1, 8), **{role: event})


def generate_c3_2(reg_sampler, conditions, rng, idx):
    i, template = _template(ACRONYM, idx, rng)
    if i in (5, 9):
        previous, name = _pick_pair(reg_sampler, rng)
    else:
        previous = name = _pick_alias(reg_sampler, rng, "{condition}" in template)
    count = rng.randint(2, 8)
    return _sample(
        ACRONYM, template, rng, idx,
        condition=reg_sampler.condition_for(name) if "{condition}" in template else None,
        previous=Event("historical", alias=previous, cycles=f"{count} cycles" if i == 3 else None),
        current=Event("current", alias=name, cycles=f"cycle {count}" if i in (2, 8) else None),
        planned=Event("planned", alias=name, cycles=f"{count} cycles" if i == 6 else None),
    )


def generate_c3_3(sampler, reg_sampler, rng, idx):
    i, template = _template(PARTIAL, idx, rng)
    name = _pick_alias(reg_sampler, rng)
    course = Event(
        "current" if i < 6 else "planned", (rng.choice(_aliases()[name]),), name,
        inferred_status="unknown" if i < 6 else "planned",
    )
    return _sample(PARTIAL, template, rng, idx, course=course)


def generate_c3_4(reg_sampler, conditions, rng, idx):
    i, template = _template(CYCLES, idx, rng)
    total = rng.randint(4, 8)
    if "{previous}" in template:
        previous, name = _pick_pair(reg_sampler, rng)
        prior = Event("historical", alias=previous, cycles=f"{total} cycles",
                      intent="first_line" if i == 2 else "induction")
        intent = {0: "consolidation", 1: "maintenance", 2: "second_line",
                  6: "consolidation", 7: "maintenance"}[i]
        duration = f"{rng.randint(2, 4)} cycles" if intent == "consolidation" else None
        fields = {"previous": prior}
    else:
        intent = {3: "first_line", 4: "adjuvant", 5: "third_line_plus",
                  8: "second_line", 9: "salvage"}[i]
        duration = f"{total} cycles" if i == 4 else f"cycle {rng.randint(1, total)}/{total}"
        if i == 9:
            duration += f", q{rng.randint(2, 4)}w"
        name = _pick_alias(reg_sampler, rng, "{condition}" in template)
        fields = {"condition": reg_sampler.condition_for(name)} if "{condition}" in template else {}
    status = "planned" if "{planned}" in template else "current"
    fields[status] = Event(status, alias=name, cycles=duration, intent=intent)
    return _sample(CYCLES, template, rng, idx, **fields)


def generate_c4_4(sampler, reg_sampler, conditions, rng, idx):
    i, template = _template(HISTORY, idx, rng)
    if i in (0, 8):
        name = _pick_alias(reg_sampler, rng)
        current = Event("current", _aliases()[name], name)
        if i == 0:
            _, components = reg_sampler.random_regimen(min_drugs=2, max_drugs=3)
            previous = Event("historical", tuple(components))
        else:
            # The earlier acronym is a separate event, even for the same combination.
            previous = Event("historical", alias=name)
        return _sample(HISTORY, template, rng, idx, previous=previous,
                       current=current, cycles=rng.randint(4, 6))

    first, second = rng.sample(sampler.dosed_drugs, 2)
    amount = None
    if i == 7:
        first = rng.choice([d for d in CUMULATIVE_DOSE_LIMITS if d in sampler.drug_table and d != second])
        limit = int(CUMULATIVE_DOSE_LIMITS[first].split()[0])
        amount = rng.randint(limit // 2, limit * 9 // 10)
    return _sample(
        HISTORY, template, rng, idx, amount=amount,
        previous=Event("historical", (first,), uncertain=i in (1, 4)),
        current=Event("current", (first if i == 6 else second,)),
        planned=Event("planned", (second,)),
        tentative=Event("planned", (first,), uncertain=True),
    )
