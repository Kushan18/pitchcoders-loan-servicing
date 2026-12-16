# Implementation Plan: Eligibility and Document Agent (Phase 3, Group 5)

## Overview
Creating `backend/app/agents/eligibility_document_agent.py` — the Eligibility and Document Agent for the Virtusa Jatayu Autonomous Loan Servicing project.

## Constraints & Requirements (from prompt)
1. Assess eligibility only using actual mock customer/loan data and evidence from existing fictional policy PDFs
2. Do not invent eligibility thresholds, financial rules, customer information, or policy requirements
3. If evidence or required data is missing, return `CANNOT_DETERMINE` and identify what is missing
4. Generate document checklists using actual retrieved policy requirements
5. Do not claim documents are submitted or verified unless actual submission data exists
6. Use existing tools and agents; do not duplicate calculations or policy retrieval
7. Return structured findings, evidence, missing information, and explanations
8. Do not approve or reject requests. Final decisions belong to human employees
9. Do not implement LangGraph orchestration or modify other agents
10. Do not modify Phase 1, Phase 2, Group 2, Group 3, or Group 4 files
11. Add focused unit tests using controlled synthetic inputs

## Policy Evidence (from PDFs)

### Deferral Policy (`deferral_policy.pdf`)
- Max 3 consecutive monthly EMI payments can be deferred
- Customer must have continuous payment history
- Deferred EMI(s) added to loan principal at term end
- Interest accrues on deferred amounts
- Max 2 deferrals allowed per loan term

### Loan Modification Policy (`loan_modification_policy.pdf`)
- Loan must be 12 months old
- Customer must have made 12 on-time EMI payments
- Debt-to-Income ratio ≤ 50% (fictional threshold)
- No more than 2 payment extensions in last 12 months

### Payment Change Explanations (`payment_change_explanations.pdf`)
- Reasons: interest rate revision, change in loan tenure, part-prepayment/foreclosure, floating-to-fixed conversion, scheduled step-up/down EMI changes
- Each reason must be supported by documentary evidence
- Calculation must show how new EMI is derived
- Policy references must be cited for each condition
- Customer must be informed of any change at least 15 days in advance

### Payment Date Change Policy (`payment_date_change_policy.pdf`)
- Payment date can be changed once every 6 months
- New date must be at least 15 days after original due date
- Change must be requested at least 5 business days before due date
- Max 3 date changes allowed per loan term

### Required Documents Policy (`required_documents_policy.pdf`)
- Customer ID proof (Aadhaar/PAN card copy)
- Address proof (utility bill, bank statement)
- Income verification: Latest 3 months salary slips, Form 16/IT return acknowledgment, Bank statement showing income flow
- Loan-related: Current loan statement, EMI payment history
- Collateral (if secured): Property documents, Valuation report
- Submission: Via portal or in-branch; verification within 5 business days; expired docs (>6 months) require resubmission

## Design
- **No LLM arithmetic** — eligibility rules implemented as code citing specific policy passages
- **Policy-first**: All rulings traced to retrieved RAG passages with filename, page, distance
- **CANNOT_DETERMINE** when required data (customer profile, loan details, payment history) is unavailable
- **Document checklists** generated from actual policy requirements, not invented
- **Structured output**: findings, evidence, missing_info, explanations

## Key Functions
1. `assess_eligibility(request_type, customer_id, loan_id)` — returns eligibility status with met/unmet conditions and evidence
2. `generate_document_checklist(request_type, customer_profile, loan_details)` — returns required vs submitted documents from policy
3. `retrieve_policy_evidence(query, request_type)` — uses Policy Agent RAG to find supporting passages
4. `_check_eligibility_rule(rule_name, conditions)` — code-based rule checking with policy citations

## Data Sources (existing, NOT reimplemented)
- `vector_store.search_policies()` — RAG policy search
- `policy_agent.retrieve_policy()` — structured policy findings
- `account_investigator.investigate_request()` — customer/loan/payment data (placeholder pending Member 2 CSV)
- `vector_store` — ChromaDB policy chunks

## What This Agent Does NOT Do
- ❌ Invent eligibility thresholds
- ❌ Invent customer information
- ❌ Approve/reject loan requests
- ❌ Implement LangGraph orchestration
- ❌ Modify existing agents or workflow state
- ❌ Assume real customer data integration is complete
- ❌ Claim documents are verified without submission data

## Unit Tests
- Controlled synthetic inputs only
- Test each request type with known policy evidence
- Test CANNOT_DETERMINE when data is missing
- Test document checklist generation from policy requirements