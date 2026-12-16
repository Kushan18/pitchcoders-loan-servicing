# Final Implementation Plan: Eligibility and Document Agent (Phase 3, Group 5)
# With Corrected Interpretations from Policy Evidence

## Approved Policy Evidence (from exact PDF extractions, Page 1 of each file)

### 1. required_documents_policy.pdf  (Page 1)
- Customer ID proof: "Customer ID proof (Aadhaar/PAN card copy) – FICTIONAL EXAMPLE, not universal requirement"  (not universally mandatory)
- Address proof: "Address proof (utility bill, bank statement)"  (standard category)
- Income verification – salary slips: "Latest 3 months salary slips (fictional list – not universal for self-employed)"  (not universal for self-employed)
- Income verification – Form 16/IT return: "Form 16 / IT return acknowledgment (fictional list)"  (tax compliance doc)
- Income verification – bank statement: "Bank statement showing income flow (fictional list)"  (cash-flow doc)
- Loan-related – current loan statement: "Current loan statement (fictional list)"  (loan-status doc)
- Loan-related – EMI payment history: "EMI payment history (fictional list)"  (payment record doc)
- Collateral – property documents: "Property documents (if loan secured) (fictional – only if secured)"  (conditional on secured loan)
- Collateral – valuation report: "Valuation report (if required) (fictional – only if required)"  (conditional)
- Document submission: "Documents submitted via portal or in-branch (fictional process)"  (process description; does NOT prove submission)
- Document verification: "Verification completed within 5 business days (fictional timeline – not universal)"  (timeline; does NOT prove verification)
- Missing documents: "Missing documents communicated to customer (fictional process)"  (process; does NOT imply submitted data)
- Expired documents: "Expired documents (older than 6 months) require resubmission (fictional assumption)"  (assumption only)

### 2. loan_modification_policy.pdf  (Page 1)
- Minimum loan age: "Loan must be ≥ 12 months old (fictional assumption)"  (age threshold)
- On-time EMI count: "Customer must have made ≥ 12 on-time EMI payments (fictional assumption)"  (payment history)
- Debt-to-Income ratio: "Debt-to-Income ratio ≤ 50% (fictional threshold – not a universal requirement)"  (fictional threshold only)
- Payment extensions: "No more than 2 payment extensions in the last 12 months (fictional assumption)"  (extension count)

### 3. deferral_policy.pdf  (Page 1)
- Max consecutive deferrals: "Maximum 3 consecutive monthly EMI payments can be deferred (fictional assumption)"  (consecutive count)
- Continuous payment history: "Customer must have continuous payment history (fictional assumption – not a universal requirement)"  (NO DEFINITION IN PDF — do not invent one)
- Deferred EMI treatment: "Deferred EMI(s) will be added to the loan principal at term end (fictional assumption)"  (capitalization at term end)
- Interest on deferred amounts: "Interest continues to accrue on deferred amounts (fictional assumption)"  (interest accrual during deferral)
- Max total deferrals: "Maximum 2 deferrals allowed per loan term (fictional assumption)"  (total deferral count)

### 4. payment_date_change_policy.pdf  (Page 1)
- Change frequency: "Payment date can be changed once every 6 months (fictional frequency assumption)"  (6-month minimum interval)
- New date relative to due date: "New date must be at least 15 days after the original due date (fictional rule, not regulatory)"  (15-day minimum gap; NOT an eligibility condition per se)
- Request timeline: "Change must be requested at least 5 business days before the due date (fictional timeline assumption)"  (5-business-day advance request; process, not eligibility)
- Max total changes: "Maximum 3 date changes allowed per loan term (fictional assumption)"  (max 3 changes per term)

### 5. payment_change_explanations.pdf  (Page 1)
- Documentary evidence: "Each reason must be supported by documentary evidence (fictional requirement)"  (evidence-backed explanation required)
- EMI calculation derivation: "Calculation must show how the new EMI is derived (fictional process)"  (calculation must be shown)
- Policy references: "Policy references must be cited for each condition (fictional requirement)"  (must cite policy passages)
- Advance notice: "Customer must be informed of any change at least 15 days in advance (fictional assumption – not regulatory)"  (15-day notice; NOT an automatic eligibility condition)
- Banking compliance: "All changes must comply with applicable banking regulations (fictional – not actual regulations)"  (NO actual regulations specified — do not implement invented regulatory checks)
- Calculation breakdown right: "Customer has right to request detailed calculation breakdown (fictional right)"  (customer right; not an eligibility rule)
- Unauthorized changes: "Unauthorized changes or misrepresentation must be reported (fictional process)"  (reporting process)
- Dispute resolution: "Dispute resolution process documented (fictional process)"  (process documentation)

---

## Corrected Interpretations (from user feedback)

1. **Customer ID proof is explicitly a fictional example, not a universal mandatory requirement** — Do not treat Aadhaar/PAN as always required. Document it as "fictional example" per the PDF.

2. **Salary slips are not universally applicable to self-employed customers** — The PDF explicitly states "fictional list – not universal for self-employed." Eligibility rules must note this limitation.

3. **Continuous payment history has no definition in the PDF. Do not invent one.** — The deferral policy mentions it but does not define what "continuous" means. The agent must flag this as a limitation/gap and not invent a definition.

4. **The 15-day advance notification rule is a notification/process requirement, not an automatic eligibility condition** — Per the payment_change_explanations.pdf: "Customer must be informed of any change at least 15 days in advance (fictional assumption – not regulatory)." This is a process requirement, not a condition that makes a customer eligible or ineligible.

5. **The banking compliance passage does not specify actual regulations. Do not implement invented regulatory checks** — The PDF says "All changes must comply with applicable banking regulations (fictional – not actual regulations)." The agent must NOT implement any actual regulatory compliance checks. Cite the passage as-is and note the fictional nature.

6. **The five-business-day verification timeline does not prove that a document was submitted or verified** — The required_documents_policy.pdf says "Verification completed within 5 business days (fictional timeline – not universal)." This is a timeline description, not evidence of actual submission or verification. The agent must not claim documents are verified without submission data.

7. **Keep exact PDF filename, page number and verbatim passage in every policy finding** — Every finding in the agent output must include: filename, page number, and the exact quoted passage text from the evidence table above.

8. **Missing customer or loan data must produce CANNOT_DETERMINE, not an assumed eligible/ineligible result** — If customer_profile or loan_details are not available (which they won't be until Member 2's CSV schema is provided), the agent must return `eligibility_status: "cannot_determine"` with a clear listing of what missing information is needed.

9. **Human employees retain final approval and rejection authority** — The agent's output must always include the statement: "Final decisions belong to human employees." The agent may return an evidence-based assessment (eligible/ineligible/cannot_determine) but must never make the final decision.

---

## Agent Design Summary

### `assess_eligibility(request_type, customer_id, loan_id)` — Main Entry Point

**Input validation:**
- If request_type not in VALID_REQUEST_TYPES → return `cannot_determine` with "Invalid request type"
- If customer_id empty/missing → return `cannot_determine` with "Customer ID required"

**Data retrieval (using existing interfaces, no duplication):**
- Call `policy_agent.retrieve_policy(query, request_type)` → gets policy passages with filenames, pages, distances
- Call `account_investigator.investigate_request(request_type, customer_id, loan_id)` → gets customer_profile, loan_details, payment_history, missing_information
- If loan_details is empty/missing AND request_type requires loan data → return `cannot_determine` with missing_info listing

**Rule checking (code-based, no LLM arithmetic, each citing exact PDF evidence):**
Each rule checker returns `(met: bool, evidence_list: List[Dict], reason: str | None)` where each evidence dict includes:
- `text`: the rule assessment
- `filename`: exact PDF filename (e.g., "loan_modification_policy.pdf")
- `page`: page number (always 1 for these docs)
- `distance`: RAG distance from vector store
- `metadata`: `{"chunk_index": 0}` or relevant chunk index

**Request-type-specific rule sets:**

**loan_modification:**
- `_check_loan_age_rule(loan_details, policy_evidence)` → cites `loan_modification_policy.pdf:1` "Loan must be ≥ 12 months old"
- `_check_on_time_emi_rule(loan_details, policy_evidence)` → cites `loan_modification_policy.pdf:1` "Customer must have made ≥ 12 on-time EMI payments"
- `_check_dti_rule(loan_details, policy_evidence)` → cites `loan_modification_policy.pdf:1` "Debt-to-Income ratio ≤ 50% (fictional threshold)"
- `_check_payment_extension_rule(loan_details, policy_evidence)` → cites `loan_modification_policy.pdf:1` "No more than 2 payment extensions in last 12 months"

**payment_deferral:**
- `_check_continuous_payment_history(loan_details, policy_evidence)` → cites `deferral_policy.pdf:1` "Customer must have continuous payment history" — with LIMITATION: "No definition in PDF; gap identified"
- `_check_deferral_max_consecutive(loan_details, policy_evidence)` → cites `deferral_policy.pdf:1` "Maximum 3 consecutive monthly EMI payments can be deferred"
- `_check_deferral_max_total(loan_details, policy_evidence)` → cites `deferral_policy.pdf:1` "Maximum 2 deferrals allowed per loan term"

**payment_date_change:**
- `_check_payment_date_change_frequency(loan_details, policy_evidence)` → cites `payment_date_change_policy.pdf:1` "Payment date can be changed once every 6 months"
- `_check_new_date_min_gap(loan_details, policy_evidence)` → cites `payment_date_change_policy.pdf:1` "New date must be at least 15 days after the original due date" — noted as process rule, not eligibility condition
- `_check_request_advance(loan_details, policy_evidence)` → cites `payment_date_change_policy.pdf:1` "Change must be requested at least 5 business days before the due date" — noted as timeline assumption
- `_check_max_total_changes(loan_details, policy_evidence)` → cites `payment_date_change_policy.pdf:1` "Maximum 3 date changes allowed per loan term"

**payment_change:**
- `_check_documentary_evidence(loan_details, policy_evidence)` → cites `payment_change_explanations.pdf:1` "Each reason must be supported by documentary evidence (fictional requirement)"
- `_check_advance_notice(loan_details, policy_evidence)` → cites `payment_change_explanations.pdf:1` "Customer must be informed of any change at least 15 days in advance (fictional assumption – not regulatory)" — noted as process requirement

**documents_needed:**
- Early return with document checklist generated from `required_documents_policy.pdf` categories
- Do NOT claim any documents are submitted or verified without actual submission records
- List all required document categories from the PDF, with submitted=False and verified=False since no submission data exists

**Overall eligibility status determination:**
- If any required data missing (loan_details, customer_profile) → `eligibility_status: "cannot_determine"`
- If any assessed condition is unmet → `eligibility_status: "ineligible"` 
- If all assessed conditions are met → `eligibility_status: "eligible"`
- If no conditions could be assessed (no data) → `eligibility_status: "cannot_determine"`

**Explanation format:**
- Evidence-backed, citing exact PDF filename, page number, and verbatim passage
- ends with: "Final decisions belong to human employees."
- Limitations and gaps explicitly stated
- Never invent policy conditions or customer information

**Document checklist (for non-documents_needed types):**
- Generated from `required_documents_policy.pdf` categories
- Each doc item: `{"category": "Address proof", "description": "Utility bill, bank statement", "submitted": False, "verified": False, "reason": "Required per policy; submission status pending customer data"}`
- Never claim submitted=True or verified=True without actual data

**Missing information handling:**
- If loan_details not available → add to missing_information: "loan_details: required for eligibility assessment per [policy PDF citation]"
- If customer_profile not available → add to missing_information: "customer_profile: required for customer context"
- If specific field (e.g., dti_ratio, on_time_emi_count) missing from loan_details → add to missing_information with field name and PDF citation

---

## Unit Tests (10 tests, synthetic fixtures only)

All test customer/loan records are clearly labeled as test fixtures, NOT integrated data.

1. **loan_modification_eligible** — Synthetic loan: age_months=18, on_time_emi_count=15, dti_ratio=45, payment_extensions_last_12m=1 → expect `eligibility_status: "eligible"` with all 4 conditions met, each evidence item citing `loan_modification_policy.pdf:1` verbatim passage.

2. **loan_modification_ineligible_dti** — Synthetic loan: age_months=18, on_time_emi_count=15, dti_ratio=55, payment_extensions_last_12m=1 → expect `eligibility_status: "ineligible"` with DTI condition unmet, reason "DTI ratio 55% exceeds 50% threshold per loan_modification_policy.pdf:1"

3. **loan_modification_missing_data** — Synthetic request with no loan_id → expect `eligibility_status: "cannot_determine"` with missing_information listing "loan_details: required for eligibility assessment per loan_modification_policy.pdf:1"

4. **payment_deferral_eligible** — Synthetic loan: has_continuous_payment_history=True, consecutive_deferred=0, total_deferrals=0 → expect `eligibility_status: "eligible"` with 3 deferral conditions met, each citing `deferral_policy.pdf:1` verbatim. Note: continuous payment history flag acknowledged as undefined in PDF.

5. **payment_deferral_missing_continuous_history** — Synthetic loan: has_continuous_payment_history not set, consecutive_deferred=0, total_deferrals=0 → expect `eligibility_status: "cannot_determine"` with limitation "Continuous payment history has no definition in the PDF; gap identified per deferral_policy.pdf:1"

6. **payment_date_change_eligible** — Synthetic loan: age_months=12, last_payment_date_change_monthsago=12, total_payment_date_changes=0 → expect `eligibility_status: "eligible"` with frequency and max-change conditions met, citing `payment_date_change_policy.pdf:1` passages. 15-day gap and 5-business-day notice noted as process rules.

7. **payment_date_change_ineligible_frequency** — Synthetic loan: last_payment_date_change_monthsago=2 (only 2 months ago, less than 6 required) → expect `eligibility_status: "ineligible"` with reason "Must wait 4 more months before next payment date change; last change was 2 months ago per payment_date_change_policy.pdf:1"

8. **payment_change_missing_evidence** — Synthetic request with loan_details having no payment_change_evidence → expect `eligibility_status: "cannot_determine"` with reason "Documentary evidence required per payment_change_explanations.pdf:1 but not provided"

9. **documents_needed_checklist** — request_type="documents_needed" → early return with document_checklist containing 13 items from required_documents_policy.pdf categories, all with submitted=False, verified=False, and explanation noting "Documents listed are required per policy; submission status pending customer data. Final decisions belong to human employees."

10. **invalid_request_type** — request_type="invalid_type" → expect `eligibility_status: "cannot_determine"` with explanation "Invalid request type: invalid_type. Must be one of: payment_change, payment_deferral, payment_date_change, loan_modification, documents_needed. Final decisions belong to human employees."

---

## What the Agent Does NOT Do

❌ Invent eligibility thresholds (all from PDF evidence only)
❌ Invent customer information (all data from account_investigator or missing)
❌ Approve or reject loan requests (always defers to human employees)
❌ Implement LangGraph orchestration (separate agent, not modified)
❌ Modify Phase 1, Phase 2, Group 2, Group 3, or Group 4 files
❌ Implement actual regulatory compliance checks (banking compliance passage is fictional)
❌ Invent definitions for "continuous payment history" (no definition in PDF)
❌ Claim documents are submitted or verified without actual submission data
❌ Assume real customer-data integration is complete (CSV schema pending Member 2)
❌ Use LLM arithmetic for any calculations (all rules code-based)

## What the Agent DOES

✅ Returns structured findings, evidence, missing information, and explanations
✅ Generates document checklists from actual retrieved policy passages
✅ Cites exact PDF filename, page number, and verbatim passage in every finding
✅ Returns `CANNOT_DETERMINE` when required data is missing
✅ Uses existing tools and agents (policy_agent, account_investigator, vector_store) — no duplication
✅ Labels synthetic test fixtures clearly as test data, not integrated data
✅ Includes disclaimer "Final decisions belong to human employees" in all explanations
✅ Flags PDF limitations/gaps (e.g., no definition for continuous payment history)
✅ Does not invent policy conditions or financial rules