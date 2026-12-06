"""
OncoRx-Bench: Clinical text templates for benchmark generation.

Each template is a string with placeholders (wrapped in {braces}) that get
filled by the generator from the drug/regimen knowledge base.

Templates are grouped by category/subcategory and indexed for selection.
"""
from regimen_events import TEMPLATES as EVENT_TEMPLATES

# ═══════════════════════════════════════════════════════════════════════
# C1 — Core Medication Extraction
# ═══════════════════════════════════════════════════════════════════════

# C1.1 — Single drug, simple mention
C1_1_TEMPLATES = [
    "Patient is currently taking {drug1}.",
    "Continue {drug1} as previously prescribed.",
    "Start {drug1} today.",
    "The patient was started on {drug1}.",
    "Recommend initiation of {drug1}.",
    "{drug1} was administered during today's visit.",
    "Plan: begin {drug1}.",
    "Patient reports taking {drug1}.",
    "Per oncology, continue {drug1}.",
    "Patient will start {drug1} next Monday.",
    "Assessment/Plan: {drug1} for treatment.",
    "Patient seen in clinic today, currently on {drug1}.",
    "Pt currently receiving {drug1}.",
    "Treatment: {drug1}.",
    "Medications: {drug1}.",
    "{drug1} initiated per protocol.",
    "Oncology recommends {drug1}.",
    "Patient tolerating {drug1} well.",
    "Please continue {drug1}.",
    "Will proceed with {drug1}.",
    "Current medications include {drug1}.",
    "Current therapy: {drug1}.",
    "Active medication: {drug1}.",
    "Patient has been on {drug1} since last visit.",
    "Resume {drug1} after hold period.",
    "Initiate therapy with {drug1} as discussed.",
    "Patient to continue on {drug1} per treatment plan.",
    "Currently maintained on {drug1}.",
    "Ongoing treatment: {drug1}.",
    "The patient is scheduled to receive {drug1}.",
]

# C1.2 — Single drug with dose and/or route
C1_2_TEMPLATES = [
    "Start {drug1} {dose1} {route1}.",
    "{drug1} {dose1} {route1} {freq1}.",
    "Administer {drug1} {dose1} {route1}.",
    "Patient receiving {drug1} {dose1} {route1} {freq1}.",
    "Rx: {drug1} {dose1} {route1} {freq1}.",
    "Give {drug1} {dose1} {route1} {freq1}.",
    "Continue {drug1} at {dose1} {route1} {freq1}.",
    "Plan: {drug1} {dose1} {route1} {freq1}.",
    "{drug1} {dose1} given {route1} today.",
    "Order: {drug1} {dose1} {route1} {freq1}.",
    "Medication list: {drug1} {dose1} {route1} {freq1}.",
    "Chart confirms {drug1} {dose1} {route1} {freq1}.",
    "Started {drug1} {dose1} {route1} per protocol.",
    "Dose: {drug1} {dose1} {route1}. Verify with pharmacy.",
    "Current dose: {drug1} {dose1} {route1}.",
    "Adjusted {drug1} to {dose1} {route1} {freq1}.",
    "Increase {drug1} to {dose1} {route1} {freq1}.",
    "Order from clinic: {drug1} {dose1} {route1} {freq1}.",
    "Pre-medications followed by {drug1} {dose1} {route1}.",
    "Infuse {drug1} {dose1} {route1} over {infusion_time}.",
    "Patient received {drug1} {dose1} {route1} without adverse reaction.",
    "Begin {drug1} at {dose1} {route1} {freq1}.",
    "Prescribe {drug1} {dose1} {route1} {freq1}; follow up in 2 weeks.",
    "Pharmacy to dispense {drug1} {dose1} for {route1} administration.",
    "Treatment initiated: {drug1} {dose1} {route1} {freq1}.",
]

# C1.3 — Two drugs mentioned together
C1_3_TEMPLATES = [
    "Patient is on {drug1} and {drug2}.",
    "Start {drug1} and {drug2}.",
    "Continue {drug1} and {drug2} as prescribed.",
    "Current medications include {drug1} and {drug2}.",
    "The patient was started on {drug1} along with {drug2}.",
    "Administer {drug1} followed by {drug2}.",
    "Treatment: {drug1} and {drug2}.",
    "Plan: {drug1} {dose1} {route1}, {drug2} {dose2} {route2}.",
    "Patient receiving {drug1} in combination with {drug2}.",
    "Rx: {drug1} {dose1} and {drug2} {dose2}.",
    "Today's medications: {drug1} and {drug2}.",
    "{drug1} and {drug2} administered per protocol.",
    "Plan: start {drug1} and {drug2} next week.",
    "Initiate {drug1} and {drug2} concurrently.",
    "Begin {drug1} {dose1} {route1} and {drug2} {dose2} {route2}.",
    "The medication list includes {drug1} and {drug2}.",
    "Active medications: {drug1}, {drug2}.",
    "Dual therapy with {drug1} and {drug2}.",
    "Combination therapy: {drug1} + {drug2}.",
    "Patient was given {drug1} and {drug2} on Day 1.",
    "Will add {drug2} to current {drug1}.",
    "Medication list reviewed: {drug1}, {drug2}.",
    "Both {drug1} and {drug2} to continue.",
    "Started on {drug1} {dose1} and {drug2} {dose2} today.",
    "Give {drug1} then {drug2} sequentially.",
]

# C1.4 — Supportive care medications (antiemetics, growth factors, etc.)
C1_4_TEMPLATES = [
    "Pre-medicate with {drug1} {dose1} {route1} 30 minutes prior to chemotherapy.",
    "Symptom relief: {drug1} {dose1} {route1} PRN.",
    "Give {drug1} {dose1} {route1} as prophylaxis before chemo.",
    "Supportive care: {drug1} {dose1} {route1} and {drug2} {dose2} {route2}.",
    "Patient to receive {drug1} for supportive care starting day 2.",
    "{drug1} {dose1} {route1} as supportive care during chemotherapy.",
    "Post chemo: {drug1} {dose1} {route1} PRN.",
    "Administer {drug1} {dose1} {route1} as premedication.",
    "Prescribe {drug1} {dose1} {route1} for prophylaxis.",
    "Supportive medication: {drug1} {dose1} {route1} starting 24 hours after chemo.",
    "PRN medications: {drug1} {dose1} and {drug2} {dose2}.",
    "Supportive care includes {drug1} and {drug2}.",
    "Patient taking {drug1} {dose1} {route1} for supportive care.",
    "Start {drug1} {dose1} {route1} for supportive care during chemotherapy.",
    "Continue {drug1} {dose1} {route1} for prophylaxis.",
    "PRN: {drug1} {dose1} {route1} as needed.",
    "Supportive: {drug1} {dose1} {route1} daily.",
    "Give {drug1} {dose1} and {drug2} {dose2} before treatment with {drug3}.",
    "Continue supportive care with {drug1} {dose1} {route1}.",
    "Prescribe {drug1} {dose1} {route1} PRN for symptom management.",
]


# ═══════════════════════════════════════════════════════════════════════
# C2 — Attributes & Instruction Complexity
# ═══════════════════════════════════════════════════════════════════════

# C2.1 — Full dose + route + frequency
C2_1_TEMPLATES = [
    "{drug1} {dose1} {route1} {freq1}. Follow CBC weekly.",
    "Order: {drug1} {dose1} via {route1} {freq1}. Administer over {infusion_time}.",
    "{drug1} {dose1} {route1} {freq1}. Also taking {drug2} {dose2} {route2}.",
    "Current regimen: {drug1} {dose1} {route1} {freq1}.",
    "Give {drug1} {dose1} {route1}. Repeat {freq1}.",
    "Pharmacy: Please prepare {drug1} {dose1} {route1} {freq1}.",
    "Cycle {cycle_num}, Day {cycle_day}: {drug1} {dose1} {route1} {freq1}.",
    "Orders: {drug1} {dose1} {route1} {freq1}, then {drug2} {dose2} {route2}.",
    "{drug1} {dose1} {route1} {freq1}. Hold if ANC < 1000.",
    "Treatment plan: {drug1} {dose1} {route1} {freq1} for 6 cycles.",
    "Begin {drug1} at {dose1} {route1} {freq1}. Pharmacy review requested.",
    "Infuse {drug1} {dose1} {route1} over {infusion_time}, {freq1}.",
    "Rx: {drug1} {dose1} {route1} {freq1}. Confirmed by pharmacy.",
    "{drug1} {dose1} {route1} {freq1} on treatment days only.",
    "Dose adjusted to {drug1} {dose1} {route1} {freq1} due to toxicity.",
    "Recorded dose: {drug1} {dose1} {route1} {freq1}.",
    "Patient to receive {drug1} {dose1} {route1} {freq1}; infuse over {infusion_time}.",
    "Verified order: {drug1} {dose1} {route1} {freq1}. BSA = 1.85m2.",
    "Per protocol: {drug1} {dose1} {route1} x{num_doses} doses {freq1}.",
    "Medication reconciliation: {drug1} {dose1} {route1} {freq1}, confirmed with patient.",
]

# C2.2 — Titration and taper instructions
C2_2_TEMPLATES = [
    "Start {drug1} {dose1_high} {route1} daily x 5 days, then {dose1_med} daily x 5 days, then {dose1_low} daily x 5 days, then stop.",
    "Taper {drug1}: {dose1_high} x 1 week, {dose1_med} x 1 week, {dose1_low} x 1 week, then discontinue.",
    "{drug1} taper: {dose1_high} {route1} daily for 3 days, decrease to {dose1_med} for 3 days, then {dose1_low} for 3 days.",
    "Initiate {drug1} at {dose1_low} {route1} daily, increase to {dose1_med} after 1 week if tolerated, then {dose1_high} at week 3.",
    "Titrate {drug1} up: Week 1: {dose1_low}, Week 2: {dose1_med}, Week 3: {dose1_high} {route1}.",
    "Ramp-up schedule for {drug1}: {dose1_low} daily x 7 days → {dose1_med} daily x 7 days → {dose1_high} daily ongoing.",
    "Dexamethasone taper following {drug1} treatment: 40 mg PO day 1, 20 mg day 2-3, 10 mg day 4, then stop.",
    "{drug1} dose escalation: Start {dose1_low} {route1}, increase by {dose1_increment} every 2 weeks to target {dose1_high}.",
    "Gradually taper {drug1} from {dose1_high} to {dose1_med}, then {dose1_low}.",
    "Start {drug1} at {dose1_low} {route1} daily; if no grade ≥2 toxicity by day 14, escalate to {dose1_med}; if tolerated, escalate to {dose1_high} at day 28.",
    "{drug1} taper: {dose1_high} {route1} daily x 4d, then {dose1_med} daily x 4d, then {dose1_low} daily x 4d.",
    "Slow taper: {drug1} {dose1_high} {route1} x2 weeks, then decrease by {dose1_increment} every week until off.",
    "{drug1} taper post-chemo: {dose1_high} daily x 3 days, {dose1_med} daily x 3 days, {dose1_low} daily x 3 days, then off.",
    "Step-wise increase of {drug1}: {dose1_low} for cycle 1, {dose1_med} for cycle 2, {dose1_high} for subsequent cycles if tolerated.",
    "Reduce {drug1} from {dose1_high} to {dose1_low} over 3 weeks while initiating {drug2} at {dose2}.",
]

# C2.3 — PRN / conditional dosing
C2_3_TEMPLATES = [
    "{drug1} {dose1} {route1} every {prn_interval} PRN {prn_reason}.",
    "Give {drug1} {dose1} {route1} as needed for {prn_reason}. Max {max_daily} per day.",
    "{drug1} {dose1} {route1} PRN {prn_reason}. Do not exceed {max_daily} in 24 hours.",
    "If {prn_reason}, administer {drug1} {dose1} {route1}.",
    "{drug1} {dose1} {route1} PRN {prn_reason}; call MD if more than {max_doses} doses needed.",
    "Breakthrough {prn_reason}: {drug1} {dose1} {route1} q{prn_interval} PRN.",
    "Use {drug1} {dose1} {route1} only if {prn_reason}.",
    "PRN orders: {drug1} {dose1} {route1} for {prn_reason}, {drug2} {dose2} {route2} for {prn_reason2}.",
    "{drug1} {dose1} {route1} as needed. Use {drug2} {dose2} {route2} if the first dose is ineffective.",
    "Rescue medication: {drug1} {dose1} {route1} PRN {prn_reason}.",
    "Administer {drug1} if patient develops {prn_reason}.",
    "{drug1} {dose1} {route1} q{prn_interval} PRN, not to exceed {max_daily} daily.",
    "For mild {prn_reason}: {drug1} {dose1} {route1}. For severe: {drug2} {dose2} {route2}.",
    "Standing: {drug1} {dose1} {route1} {freq1}. PRN: {drug2} {dose2} {route2} q{prn_interval} for {prn_reason}.",
    "Rescue order for {prn_reason}: {drug1} {dose1} {route1} only as needed.",
]

# C2.4 — Duration and stop instructions
C2_4_TEMPLATES = [
    "{drug1} {dose1} {route1} {freq1} x {duration}.",
    "Start {drug1} {dose1} {route1}. Continue for {duration}, then reassess.",
    "{drug1} to be given for {duration} total. Review at end of course.",
    "Complete {duration} course of {drug1} {dose1} {route1}.",
    "Give {drug1} for {num_cycles} cycles, then stop and restage.",
    "Continue {drug1} until disease progression or unacceptable toxicity.",
    "{drug1} {dose1} {route1} {freq1} for {duration}. Stop if {stop_condition}.",
    "Treatment duration: {drug1} x {num_cycles} cycles, then maintenance with {drug2}.",
    "Time-limited therapy: {drug1} {dose1} {route1} {freq1} for {duration}.",
    "Discontinue {drug1} after {duration} regardless of response.",
    "{drug1} {dose1} {route1} {freq1} x {duration}. If CR achieved, stop. If not, continue for additional {duration}.",
    "Give {drug1} for {duration} or until relapse, whichever comes first.",
    "Stop {drug1} on {stop_date}. Begin {drug2} the following week.",
    "Administer {drug1} {dose1} {route1} for {num_cycles} cycles. Review the CBC before each cycle.",
    "{drug1} to be completed by {stop_date}. Total planned duration: {duration}.",
]




# ═══════════════════════════════════════════════════════════════════════
# C4 — Context & Safety
# ═══════════════════════════════════════════════════════════════════════

# C4.1 — Discontinued / on hold
C4_1_TEMPLATES = [
    "{drug1} was discontinued due to {reason}.",
    "Hold {drug1} pending lab results.",
    "{drug1} stopped on {stop_date} because of {reason}.",
    "Discontinue {drug1}; start {drug2} instead.",
    "{drug1} held secondary to {reason}. Will reassess next visit.",
    "Patient no longer taking {drug1}. Stopped 2 weeks ago for {reason}.",
    "Therapeutic change: D/C {drug1}, begin {drug2}.",
    "{drug1} on hold until ANC > 1500.",
    "Held {drug1} this cycle due to {reason}. Will resume if resolved.",
    "Per patient, stopped {drug1} self due to {reason}.",
    "Status: {drug1} DISCONTINUED. Reason: {reason}.",
    "{drug1} permanently discontinued secondary to {reason}.",
    "Temporarily holding {drug1}. Continue {drug2} as scheduled.",
    "Cycle {cycle_num} held: {drug1} withheld for {reason}.",
    "{drug1} was held and then re-initiated at a reduced dose of {dose1_low}.",
    "Provider discontinued {drug1} and transitioned to {drug2} {dose2} {route2}.",
    "{drug1} held x 2 weeks. Labs improving. Will resume at 75% dose.",
    "D/C {drug1} per patient request secondary to {reason}.",
    "Treatment modification: omit {drug1} from treatment due to {reason}.",
    "Stopped {drug1}. Switched to {drug2}.",
]

# C4.2 — Allergy / adverse drug reaction
C4_2_TEMPLATES = [
    "ALLERGY: {drug1} – {reaction}.",
    "Patient reports allergy to {drug1} (reaction: {reaction}).",
    "Known allergy to {drug1}: {reaction}. Avoid re-exposure.",
    "Allergies: {drug1} ({reaction}), {drug2} ({reaction2}).",
    "Patient developed {reaction} to {drug1} during cycle {cycle_num}. {drug1} discontinued.",
    "Drug allergy: {drug1} → {reaction}. Documented in chart.",
    "History of {reaction} with {drug1}. Alternative therapy will be selected after review.",
    "{drug1} contraindicated due to prior {reaction}.",
    "ADR: {drug1} caused {reaction}. The reaction was documented during follow-up.",
    "Intolerance to {drug1}: {reaction}. Therapy changed after review.",
    "Patient reports prior anaphylactic reaction to {drug1}.",
    "ALLERGY LIST: {drug1} ({reaction}). No other known drug allergies.",
    "Adverse reaction to {drug1}: {reaction}. Added to the chart.",
    "Recorded allergy: {drug1} – {reaction}.",
    "Hypersensitivity to {drug1} documented at the last visit.",
    "Patient allergic to {drug1}. Previous treatment with {drug1} resulted in {reaction}.",
]

# C4.3 — Negated drug mentions
C4_3_TEMPLATES = [
    "Patient is not on {drug1}.",
    "No {drug1} at this time.",
    "Denied taking {drug1}.",
    "Patient is not currently receiving {drug1}.",
    "Not a candidate for {drug1} due to {reason}.",
    "{drug1} was considered but not started.",
    "We will not be using {drug1} in this regimen.",
    "Patient declined {drug1}.",
    "No indication for {drug1} at this time.",
    "{drug1} is not recommended for this patient.",
    "{drug1} was NOT administered today.",
    "Defer {drug1}. Not appropriate for current clinical scenario.",
    "Patient has never received {drug1}.",
    "No history of {drug1} use.",
    "Treatment plan does not include {drug1}.",
    "Discussed {drug1} but patient opted against it.",
    "No {drug1} in the current regimen.",
    "Ruled out {drug1} due to {reason}.",
    "{drug1} not given this cycle.",
    "Did not administer {drug1}; {drug2} given instead.",
]

# ═══════════════════════════════════════════════════════════════════════
# C5 — Noise, Ambiguity & Domain Messiness
# ═══════════════════════════════════════════════════════════════════════

# C5.1 — Abbreviations and shortened forms
C5_1_TEMPLATES = [
    "Start {drug_abbrev} {dose1} {route1} {freq1}.",
    "Patient receiving {drug_abbrev} as part of chemo regimen.",
    "Give {drug_abbrev} {dose1} {route1}.",
    "Day 1: {drug_abbrev} {dose1} IV. Day 2: {drug_abbrev2} {dose2} IV.",
    "{drug_abbrev} infusing now. {drug_abbrev2} to follow.",
    "Chemo: {drug_abbrev} + {drug_abbrev2}.",
    "{drug_abbrev} given, {drug_abbrev2} held due to toxicity.",
    "Premedicate, then {drug_abbrev} {dose1} {route1}.",
    "Treatment includes {drug_abbrev} and {drug_abbrev2}.",
    "Pt on {drug_abbrev} this cycle.",
    "Received {drug_abbrev} without incident.",
    "Cycle 2: {drug_abbrev} {dose1}, {drug_abbrev2} {dose2}.",
    "Tolerated {drug_abbrev} well. Will continue.",
    "D/C {drug_abbrev}. Start {drug_abbrev2}.",
    "Order: {drug_abbrev} {dose1} {route1} {freq1}. Verify with pharmacy.",
]

# C5.2 — Brand name usage
C5_2_TEMPLATES = [
    "Patient is currently on {brand_name}.",
    "Start {brand_name} {dose1} {route1} {freq1}.",
    "{brand_name} administered per protocol.",
    "Continue {brand_name} as previously prescribed.",
    "Switch from {brand_name} to {brand_name2}.",
    "Active medications: {brand_name} {dose1} {route1}.",
    "Rx: {brand_name} {dose1} {route1} {freq1}.",
    "{brand_name} ongoing. Tolerating well.",
    "Started {brand_name} at the last visit.",
    "Patient reports ongoing treatment with {brand_name}.",
    "Medications: {brand_name} ({drug1_generic}) {dose1}, {brand_name2} ({drug2_generic}) {dose2}.",
    "Added {brand_name} to regimen.",
    "Patient agreed to start {brand_name} next week.",
    "{brand_name} covered by insurance. Will proceed.",
    "Infusion: {brand_name} {dose1} {route1} over {infusion_time}.",
]

# C5.3 — Misspellings / typos
C5_3_TEMPLATES = [
    "Start {drug_misspelled} {dose1} {route1}.",
    "Pt on {drug_misspelled} and {drug2}.",
    "Continue {drug_misspelled} as directed.",
    "Administer {drug_misspelled} {dose1} {route1} {freq1}.",
    "Received {drug_misspelled} today without incident.",
    "{drug_misspelled} and {drug_misspelled2} given per chemo protocol.",
    "Current meds include {drug_misspelled}.",
    "Medications: {drug_misspelled} + {drug2}.",
    "Pt tolerating {drug_misspelled}.",
    "Order for {drug_misspelled} {dose1}.",
    "Rx: {drug_misspelled} {dose1} {route1} {freq1}.",
    "Infused {drug_misspelled} {dose1} IV.",
    "Treatment: {drug_misspelled} monotherapy.",
    "Plan: {drug_misspelled} {dose1} {route1} for {duration}.",
    "Please dispense {drug_misspelled} {dose1}.",
]

# C5.4 — High-noise clinical text (multiple drugs, labs, vitals mixed in)
C5_4_TEMPLATES = [
    "Progress note: C{cycle}, day 1. WBC 3.2, plt 145, Hgb 10.1. Current meds: {active} {dose} {route}, {other}, Aspirin and Famotidine. Hold {held} pending repeat CBC. RTC 1 week.",
    "Telephone encounter: Pt reports fatigue x2 days. Continues {active} and {other}. Prior treatment: {prior}. Confirmed {held} remains on hold. CBC scheduled for Friday.",
    "Med reconciliation: {active} {dose} {route}, {other}, Atenolol, Amlodipine, Metformin and Lisinopril. Allergy: {allergy} (rash). BP 112/70. Weight stable. List reviewed with pt.",
    "Oncology consult: Age {age}. Pathology reviewed. ECOG {ecog}. Plan to start {future} and {next}. Consent obtained. Baseline labs ordered. Start date pending. Continue {active} for now.",
    "Discharge summary: Admitted with fever after cycle {cycle}. Prior therapy: {prior}. Cultures negative at 48 h. Continue {active}, Famotidine and Aspirin. {held} on hold until follow-up.",
    "Infusion center note: C{cycle}D1. HR 84, BP 122/74. Port accessed. Received {active} {dose} IV. No reaction. Prior treatment: {prior}. Allergy: {allergy} (rash). RTC in 7 days.",
    "Progress note: Age {age}, ECOG {ecog}. Previous treatment: {prior}. Current medications include {active}, {other} and Metformin. Labs reviewed. Will start {future} next week.",
    "Med reconciliation: Outside list reviewed by phone. Stopped {stopped} last month. Taking {active} {dose} {route} and {other}. {held} held pending labs. Allergy: {allergy} (rash).",
]

TEMPLATES_BY_SUBCATEGORY = {
    "C1.1_single_drug_simple":     C1_1_TEMPLATES,
    "C1.2_single_drug_dose":       C1_2_TEMPLATES,
    "C1.3_two_drugs":              C1_3_TEMPLATES,
    "C1.4_supportive_care":        C1_4_TEMPLATES,
    "C2.1_dose_route_freq":        C2_1_TEMPLATES,
    "C2.2_titration_taper":        C2_2_TEMPLATES,
    "C2.3_prn_conditional":        C2_3_TEMPLATES,
    "C2.4_duration_stop":          C2_4_TEMPLATES,
    "C3.1_multi_drug_explicit":    EVENT_TEMPLATES["C3.1_multi_drug_explicit"],
    "C3.2_regimen_acronym_only":   EVENT_TEMPLATES["C3.2_regimen_acronym_only"],
    "C3.3_regimen_partial":        EVENT_TEMPLATES["C3.3_regimen_partial"],
    "C3.4_cycles_lines_intent":    EVENT_TEMPLATES["C3.4_cycles_lines_intent"],
    "C4.1_discontinued_hold":      C4_1_TEMPLATES,
    "C4.2_allergy_adr":            C4_2_TEMPLATES,
    "C4.3_negated":                C4_3_TEMPLATES,
    "C4.4_med_history_conflict":   EVENT_TEMPLATES["C4.4_med_history_conflict"],
    "C5.1_abbreviations":          C5_1_TEMPLATES,
    "C5.2_brand_names":            C5_2_TEMPLATES,
    "C5.3_misspellings":           C5_3_TEMPLATES,
    "C5.4_high_noise":             C5_4_TEMPLATES,
}
