# Exact PDF Evidence Table — Virtusa Jatayu Policy Documents

All content extracted from `backend/data/policies/` using `load_policy_pdf()` from `rag.pdf_loader`.
Each passage is from Page 1 of its respective PDF.  No general banking knowledge is used.

---

## 1. required_documents_policy.pdf  (Page 1)

| # | Category | Exact Verbatim Passage | Meaning for Eligibility/Document Check |
|---|----------|-----------------------|----------------------------------------|
| 1 | Customer ID proof | "Customer ID proof (Aadhaar/PAN card copy) – FICTIONAL EXAMPLE, not universal requirement" | Document is an illustrative example only; not a universal requirement. Eligibility must not assume this doc is always required. |
| 2 | Address proof | "Address proof (utility bill, bank statement)" | Standard address-verification document category. Required per policy document list. |
| 3 | Income verification – salary slips | "Latest 3 months salary slips (fictional list – not universal for self-employed)" | Income verification category; limited to salary-earning customers. Self-employed may have different requirements. |
| 4 | Income verification – Form 16/IT return | "Form 16 / IT return acknowledgment (fictional list)" | Income-verification document for tax compliance. |
| 5 | Income verification – bank statement | "Bank statement showing income flow (fictional list)" | Income-verification document showing cash flow. |
| 6 | Loan-related – current loan statement | "Current loan statement (fictional list)" | Loan-status document. Confirms existing loan terms and status. |
| 7 | Loan-related – EMI payment history | "EMI payment history (fictional list)" | Document showing past EMI payment record. |
| 8 | Collateral – property documents | "Property documents (if loan secured) (fictional – only if secured)" | Only required if the loan is secured by property. Conditional on loan security type. |
| 9 | Collateral – valuation report | "Valuation report (if required) (fictional – only if required)" | Only required if a valuation is needed for the collateral. Conditional. |
| 10 | Document submission | "Documents submitted via portal or in-branch (fictional process)" | Describes submission method; does not confirm actual submission records exist. |
| 11 | Document verification | "Verification completed within 5 business days (fictional timeline – not universal)" | Timeline for verification; not a universal rule. Actual verification status must be checked against real data. |
| 12 | Missing documents | "Missing documents communicated to customer (fictional process)" | Process for communicating gaps; does not imply actual submission or verification data exists. |
| 13 | Expired documents | "Expired documents (older than 6 months) require resubmission (fictional assumption)" | Documents older than 6 months must be resubmitted. Assumption; actual policy may vary. |

---

## 2. loan_modification_policy.pdf  (Page 1)

| # | Rule | Exact Verbatim Passage | Meaning for Eligibility |
|---|------|-----------------------|------------------------|
| 1 | Minimum loan age | "Loan must be ≥ 12 months old (fictional assumption)" | Customer's loan must be at least 12 months old to be eligible for modification. |
| 2 | On-time EMI count | "Customer must have made ≥ 12 on-time EMI payments (fictional assumption)" | Customer must have a history of at least 12 on-time EMI payments. |
| 3 | Debt-to-Income ratio | "Debt-to-Income ratio ≤ 50% (fictional threshold – not a universal requirement)" | DTI must be at or below 50%. This is a fictional threshold and may not apply universally. |
| 4 | Payment extensions | "No more than 2 payment extensions in the last 12 months (fictional assumption)" | Customer may have had at most 2 payment extensions in the preceding 12 months. |

---

## 3. deferral_policy.pdf  (Page 1)

| # | Rule | Exact Verbatim Passage | Meaning for Eligibility |
|---|------|-----------------------|------------------------|
| 1 | Max consecutive deferrals | "Maximum 3 consecutive monthly EMI payments can be deferred (fictional assumption)" | Customer may defer up to 3 EMI payments in a row. |
| 2 | Continuous payment history | "Customer must have continuous payment history (fictional assumption – not a universal requirement)" | Customer must have an uninterrupted payment history. Not a universal requirement. |
| 3 | Deferred EMI treatment | "Deferred EMI(s) will be added to the loan principal at term end (fictional assumption)" | Deferred EMI amounts are capitalized (added to principal) at the end of the loan term. |
| 4 | Interest on deferred amounts | "Interest continues to accrue on deferred amounts (fictional assumption)" | Interest continues to accrue on any deferred EMI amounts during the deferral period. |
| 5 | Max total deferrals | "Maximum 2 deferrals allowed per loan term (fictional assumption)" | Customer may have at most 2 deferrals over the entire loan term. |

---

## 4. payment_date_change_policy.pdf  (Page 1)

| # | Rule | Exact Verbatim Passage | Meaning for Eligibility |
|---|------|-----------------------|------------------------|
| 1 | Change frequency | "Payment date can be changed once every 6 months (fictional frequency assumption)" | A payment date may only be changed once in any 6-month period. |
| 2 | New date relative to due date | "New date must be at least 15 days after the original due date (fictional rule, not regulatory)" | The new payment date must be no earlier than 15 days after the original due date. |
| 3 | Request timeline | "Change must be requested at least 5 business days before the due date (fictional timeline assumption)" | Request to change the payment date must be submitted at least 5 business days before the due date. |
| 4 | Max total changes | "Maximum 3 date changes allowed per loan term (fictional assumption)" | Customer may have at most 3 payment date changes over the life of the loan. |

---

## 5. payment_change_explanations.pdf  (Page 1)

| # | Rule | Exact Verbatim Passage | Meaning for Eligibility/Assessment |
|---|------|-----------------------|------------------------------------|
| 1 | Documentary evidence | "Each reason must be supported by documentary evidence (fictional requirement)" | Any payment-change reason must be backed by documented evidence. |
| 2 | EMI calculation derivation | "Calculation must show how the new EMI is derived (fictional process)" | The new EMI amount must be calculated and the derivation shown. |
| 3 | Policy references | "Policy references must be cited for each condition (fictional requirement)" | Each condition in the explanation must reference the relevant policy. |
| 4 | Advance notice | "Customer must be informed of any change at least 15 days in advance (fictional assumption – not regulatory)" | The customer must receive at least 15 days' advance notice of any payment change. |
| 5 | Banking compliance | "All changes must comply with applicable banking regulations (fictional – not actual regulations)" | Changes must comply with banking regulations (note: this is fictional, not actual regulations). |
| 6 | Calculation breakdown right | "Customer has right to request detailed calculation breakdown (fictional right)" | Customer may request a detailed breakdown of the EMI calculation. |
| 7 | Unauthorized changes | "Unauthorized changes or misrepresentation must be reported (fictional process)" | Any unauthorized changes or misrepresentation must be reported through the fictional process. |
| 8 | Dispute resolution | "Dispute resolution process documented (fictional process)" | A dispute-resolution process is documented (fictional). |

---

## Summary of Evidence Usage Rules

1. **Every eligibility rule must cite the exact PDF filename, page number, and passage text** (as shown above).
2. **No policy content is invented**. If a required field (e.g., customer DTI, EMI count) is not available in the customer/loan data, the agent returns `CANNOT_DETERMINE` and lists the missing information.
3. **Document checklists** are generated from `required_documents_policy.pdf` categories. The agent must NOT claim documents are submitted or verified unless actual submission data exists (from the customer's record).
4. **Final decisions belong to human employees**. The agent's output includes an explanation citing evidence, but the explanation must end with: "Final decisions belong to human employees."
5. **Synthetic test fixtures** may be used in unit tests only, clearly labeled as test data, not integrated real customer data.