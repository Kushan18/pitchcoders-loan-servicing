# Fix Plan for Eligibility and Document Agent

## Critical Fix A: Eligibility Status Determination

**Current bug (lines 956-1001):** The logic only checks `met_conditions` for `any_unmet` and `all_met`, completely ignoring `unmet_conditions`. This means a customer with DTI 55% (unmet) could be marked `eligible` if `met_conditions` happens to have items.

**Fix:** After the existing `any_unmet`/`all_met` check on `met_conditions`, also check `unmet_conditions`:
- If any condition in `unmet_conditions` has `met=False` → `ineligible`
- If any condition in `unmet_conditions` has `met=None` → `cannot_determine`
- If `all_met` is True and no unmet conditions → `eligible`
- If no conditions assessed → `cannot_determine`

## Fix B: Payment Date Rules

**Current issue:** `_check_new_date_min_gap` and `_check_request_advance` always return `met=True` with notes saying they're process rules, not eligibility conditions. But the user wants the 15-day minimum gap evaluated as a date-change condition when dates are available.

**Fix:** 
- When `loan_details` has the necessary date fields, evaluate the 15-day gap as a condition that can make a request `ineligible` if violated
- The 5-business-day requirement should also be checked when data is available
- Missing dates must not be assumed compliant → return `cannot_determine`

## Fix C: Missing Individual Fields Per Request Type

**Current issue:** Only checks if `loan_details` dict is empty, not individual fields within it.

**Fix:** For each request type, identify all required fields used by rules. If any required field is missing from `loan_details`, flag that specific rule as unable to evaluate and contribute to `cannot_determine`.

Required fields per request type:
- `loan_modification`: `age_months`, `on_time_emi_count`, `dti_ratio`, `payment_extensions_last_12m`
- `payment_deferral`: `has_continuous_payment_history`, `consecutive_deferred`, `total_deferrals`
- `payment_date_change`: `last_payment_date_change_monthsago`, `total_payment_date_changes`, plus date fields for 15-gap and 5-business-day
- `payment_change`: `payment_change_evidence`, `payment_change_informed_days`

## Fix D: Clean Up Tests

**Current issue:** `_quick_tests()` is embedded in the production file. Test code uses inconsistent `add_met`/`add_unmet` references.

**Fix:** 
- Move `_quick_tests()` to a separate test file
- Use consistent `add_condition()` approach throughout
- Remove old `add_met`/`add_unmet` references

## Fix E: Validate Policy Evidence

**Current issue:** Lines 680-684 silently replace missing RAG finding fields with `"unknown"` and page `0`.

**Fix:** 
- Validate that every RAG finding has genuine filename, page number and passage
- If evidence is incomplete, report the gap rather than presenting as valid citation
- Preserve exact PDF filenames, page numbers and verbatim passages

## Fix F: Required Regression Tests

Test these 10 scenarios:
1. Loan modification with DTI 55% → `ineligible`
2. Loan modification with DTI 50% and all other conditions satisfied → `eligible`
3. Loan modification with missing DTI → `cannot_determine`
4. Loan modification with empty loan details → `cannot_determine`
5. Payment deferral with missing required information → `cannot_determine`
6. Payment date change with new date violating 15-day minimum gap → `ineligible`
7. Payment date change with missing dates → `cannot_determine`
8. Payment change with missing documentary evidence → `cannot_determine`
9. Continuous payment history unavailable → `cannot_determine` if required
10. Documents-needed request → complete checklist without claiming submission/verification

## Fix G: Restrictions

- Do not modify Phase 1 or Phase 2 files
- Do not modify other agents
- Do not implement LangGraph orchestration
- Do not invent policy thresholds, definitions or regulatory checks
- Do not introduce new dependencies
- Keep human employees responsible for final decisions
