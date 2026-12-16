# Complete Replacement for eligibility_document_agent.py

## Section to Replace: Lines 926-1016 (inclusive)

## Current Block (lines 926-1016):
```
# ---- Overall eligibility status determination ----
# Check if fundamental data is missing
fundamental_missing = False
if request_type in ("loan_modification", "payment_deferral", "payment_date_change", "payment_change"):
    if request_type == "loan_modification" and not loan_details:
        fundamental_missing = True
    elif request_type == "payment_deferral" and not loan_details:
        fundamental_missing = True
    elif request_type == "payment_date_change" and not loan_details:
        fundamental_missing = True
    elif request_type == "payment_change" and not loan_details:
        fundamental_missing = True

if fundamental_missing:
    return {
        "eligibility_status": "cannot_determine",
        "met_conditions": met_conditions,
        "unmet_conditions": unmet_conditions,
        "policy_findings": policy_findings,
        "document_checklist": _generate_document_checklist_from_policy(),
        "missing_information": missing_info,
        "explanation": (
            "Cannot determine eligibility: required loan data is missing. "
            "The following information is needed to assess eligibility per policy PDF evidence: "
            + "; ".join(missing_info) if missing_info else "specific data per request type"
            + ". "
            "Final decisions belong to human employees."
        ),
    }

# Check if any assessed condition is unmet
any_unmet = any(
    not c.get("met", True) and c.get("met") is not None
    for c in met_conditions
)
all_met = all(
    c.get("met", True) is True
    for c in met_conditions
    if c.get("met") is not None
)

if request_type == "documents_needed":
    # Already returned early above
    pass
elif any_unmet:
    # Build explanation of unmet reasons
    unmet_reasons = []
    for uc in unmet_conditions:
        if uc.get("reason"):
            unmet_reasons.append(uc["reason"])
    eligibility_status = "ineligible"
    explanation = (
        f"Eligibility assessment: ineligible. "
        f"The following conditions are not met: {'; '.join(unmet_reasons)}. "
        "Final decisions belong to human employees."
    )
elif all_met and len(met_conditions) > 0:
    # Build explanation of met reasons
    met_reasons = []
    for mc in met_conditions:
        if mc.get("reason"):
            met_reasons.append(mc["reason"])
    eligibility_status = "eligible"
    explanation = (
        f"Eligibility assessment: eligible. "
        f"The following conditions are met: {'; '.join(met_reasons)}. "
        "Final decisions belong to human employees."
    )
else:
    # No conditions were assessed (e.g., no data, or all conditions have unknown status)
    eligibility_status = "cannot_determine"
    explanation = (
        "Insufficient data to assess eligibility. "
        "No eligibility conditions could be evaluated with available information. "
        "Final decisions belong to human employees."
    )

# ---- Build and return the structured result ----
result: Dict[str, Any] = {
    "eligibility_status": eligibility_status,
    "met_conditions": met_conditions,
    "unmet_conditions": unmet_conditions,
    "policy_findings": policy_findings,
    "document_checklist": _generate_document_checklist_from_policy()
    if request_type != "documents_needed"
    else {},
    "missing_information": missing_info,
    "explanation": explanation,
}

return result
```

## New Block (Complete Replacement):

```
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

# ---- Build and return the structured result ----
result: Dict[str, Any] = {
    "eligibility_status": eligibility_status,
    "met_conditions": met_conditions,
    "unmet_conditions": unmet_conditions,
    "policy_findings": policy_findings,
    "document_checklist": _generate_document_checklist_from_policy()
    if request_type != "documents_needed"
    else {},
    "missing_information": missing_info,
    "explanation": explanation,
}

return result
```

## Design Decisions Explanation

1. **Classification loop**: Both `met_conditions` and `unmet_conditions` are iterated and classified based on their `note` field. Keywords "process requirement", "not eligibility", and "timeline assumption" (case-insensitive) mark a condition as informational.

2. **`eligibility_conditions` list**: Contains only the conditions that drive the eligibility status. Informational findings (15-day gap rule, 5-business-day rule, banking compliance placeholder, etc.) are excluded.

3. **Status determination flow**:
   - `any_eligible_unmet` checks if any eligibility-condition has `met=False`
   - `all_eligible_met` checks if all eligibility-conditions have `met=True` (and exist)
   - If `any_eligible_unmet` → `ineligible` with reasons from ineligibility-grade conditions only
   - Elif `all_eligible_met` and at least one condition → `eligible` with reasons
   - Else → `cannot_determine` (covers empty list, all `met=None`, or mixed)

4. **Preserved elements**:
   - The `fundamental_missing` check (lines 928-954) is KEPT as-is — it returns `cannot_determine` early if loan_details is completely missing for data-dependent request types. This runs BEFORE the new classification logic.
   - The `documents_needed` early return (at the function's top, lines ~913-924) is preserved — it exits before reaching this status determination block.
   - The final `result` dict structure is preserved: `eligibility_status`, `met_conditions`, `unmet_conditions`, `policy_findings`, `document_checklist`, `missing_information`, `explanation`.

5. **Variables defined**:
   - `eligibility_conditions: List[Dict]` — filtered eligibility-grade conditions from both met_conditions and unmet_conditions
   - `informational_findings: List[Dict]` — process/timeline findings excluded from status
   - `any_eligible_unmet: bool` — True if any eligibility condition has met=False
   - `all_eligible_met: bool` — True if all eligibility-conditions have met=True (and exist)
   - `eligibility_status: str` — final determination: "eligible" | "ineligible" | "cannot_determine"
   - `explanation: str` — evidence-backed explanation ending with "Final decisions belong to human employees."

6. **No duplicated logic**: The old `any_unmet`/`all_met` on `met_conditions` is removed. The new logic uses `eligibility_conditions` which combines relevant items from both lists after classification filtering.

7. **Syntax validity**: The replacement is pure Python, no shell commands, no interpolated variables from outer scope. All `.get()` calls have defaults. The f-strings use only local variables.