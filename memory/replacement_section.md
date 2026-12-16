# Complete Replacement: Eligibility Status Determination Logic

## Replacement for lines 926-1016 in eligibility_document_agent.py

## Logic Specification

### Case 1: Unmet conditions (met=False)
- If at least one applicable policy condition is explicitly unmet (met=False), return `ineligible`
- Only conditions that are eligibility-grade (not informational/process findings) are considered
- The explanation lists the unmet eligibility conditions and states "Final decisions belong to human employees."

### Case 2: Unknown conditions (met=None)
- If no condition is unmet but one or more required conditions cannot be evaluated (met=None), return `cannot_determine`
- This handles cases where required data is present but incomplete, or a policy criterion is not explicitly defined

### Case 3: All conditions satisfied
- Return `eligible` only when all required eligibility conditions have been evaluated and satisfied (met=True for all)
- Must have at least one eligibility condition assessed

### Case 4: No assessable conditions
- Return `cannot_determine` when no eligibility conditions could be evaluated
- This covers the case where met_conditions and unmet_conditions are both empty, or all are informational

### Case 5: documents_needed
- Already returned early above (at line 914-924) with checklist
- Should not reach this logic section

### Key Design Decisions

1. **Classification of conditions**: Conditions are classified as either "eligibility-grade" or "informational/process" based on the presence of a `note` field containing keywords like "process requirement", "not eligibility", or "timeline assumption". Conditions without such notes are treated as eligibility-grade.

2. **Separate met_conditions and unmet_conditions lists**: The logic first combines both lists into `eligibility_conditions`, filtering out informational findings. Then it checks:
   - If any has `met=False` → `ineligible`
   - If all have `met=True` → `eligible`
   - Otherwise (some `met=None`) → `cannot_determine`

3. **Informational findings are excluded from status**: The 15-day gap rule, 5-business-day rule, banking compliance placeholder, and similar process findings are excluded from the eligibility status determination per the corrected interpretations.

4. **documents_needed already returned early**: This request type exits the function at line 914-924 with the checklist; it should never reach this logic section.

## Complete Replacement Text

Replace lines 926-1016 (the entire "Overall eligibility status determination" section) with the following:

```python
# ---- Determine eligibility status from assessed conditions ----
# Classify conditions into eligibility-grade vs informational/process findings.
# Conditions that are process requirements, timeline assumptions, or not automatic
# eligibility criteria per the policy are treated as informational and excluded from
# the status determination; only policy-explicit eligibility conditions drive the result.

eligibility_conditions = []
informational_findings = []

# Classify each condition from met_conditions
for c in met_conditions:
    note = c.get("note", "")
    # If the condition has a note indicating it's a process requirement,
    # not an automatic eligibility condition, or a timeline assumption,
    # treat it as informational.
    if ("process requirement" in note.lower() or
        "not eligibility" in note.lower() or
        "timeline assumption" in note.lower()):
        informational_findings.append(c)
    else:
        eligibility_conditions.append(c)

# Also classify unmet_conditions the same way
for c in unmet_conditions:
    note = c.get("note", "")
    if ("process requirement" in note.lower() or
        "not eligibility" in note.lower() or
        "timeline assumption" in note.lower()):
        informational_findings.append(c)
    else:
        eligibility_conditions.append(c)

# Now determine status based only on eligibility_conditions.
# Any condition with met=False ineligibilites the assessment.
# If all eligibility conditions have met=True and at least one exists → eligible.
# If any has met=False → ineligible.
# If some have met=None (unknown) and none have met=False → cannot_determine.

# Any eligibility condition explicitly unmet → ineligible
any_eligible_unmet = any(
    not c.get("met", True) and c.get("met") is not None
    for c in eligibility_conditions
)

# All eligibility conditions met (and at least one exists) → eligible
all_eligible_met = all(
    c.get("met", True) is True
    for c in eligibility_conditions
    if c.get("met") is not None
)

if any_eligible_unmet:
    # Build explanation from unmet eligibility conditions only
    unmet_reasons = []
    for uc in eligibility_conditions:
        if uc.get("met") is False and uc.get("reason"):
            unmet_reasons.append(uc["reason"])
    eligibility_status = "ineligible"
    explanation = (
        f"Eligibility assessment: ineligible. "
        f"The following conditions are not met: {'; '.join(unmet_reasons)}. "
        "Final decisions belong to human employees."
    )
# All eligibility conditions met → eligible
elif all_eligible_met and len(eligibility_conditions) > 0:
    met_reasons = []
    for mc in eligibility_conditions:
        if mc.get("reason"):
            met_reasons.append(mc["reason"])
    eligibility_status = "eligible"
    explanation = (
        f"Eligibility assessment: eligible. "
        f"The following conditions are met: {'; '.join(met_reasons)}. "
        "Final decisions belong to human employees."
    )
# No eligibility conditions were assessed, or some are unknown (met=None)
else:
    eligibility_status = "cannot_determine"
    explanation = (
        "Insufficient data to assess eligibility. "
        "No eligibility conditions could be evaluated with available information. "
        "Final decisions belong to human employees."
    )
```

## How It Handles Each Scenario

| Scenario | met_conditions | unmet_conditions | eligibility_conditions | Result |
|---|---|---|---|---|
| All policy conditions satisfied | met=True for all | empty | all met=True | `eligible` |
| One condition unmet (met=False) | some met=True | one met=False | one met=False → `ineligible` |
| One condition unknown (met=None) | some met=True | empty or met=None | has met=None → `cannot_determine` |
| Mix of met=True and met=None | some met=True | empty | has met=None → `cannot_determine` |
| No conditions assessed (empty) | empty | empty | empty → `cannot_determine` |
| documents_needed | N/A (returned early) | N/A | N/A | Returns checklist early |
| Informational findings only (e.g., 15-day gap rule, 5-business-day rule) | some with "note" flags | empty | filtered out → depends on remaining eligibility conditions | Based on what eligibility conditions remain |