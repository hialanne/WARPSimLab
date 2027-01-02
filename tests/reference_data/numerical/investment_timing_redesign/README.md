# Investment timing redesign references

Complete core outputs for the ten cases with investment returns, re-captured
after the approved redesign of Expense Mode and Withdrawal Mode: returns and fund
expenses apply to opening balances, distributions stay invested, and household
cash moves afterwards. `test_complete_core_matches_accepted_reference` compares
these cases with this directory.

**Pinned rules.** The capture pins every historical rule the comparison pins:
2026 federal, QCD and Medicare data, full federal inclusion of Social Security,
the pre-CF-02 withdrawal base, the pre-SURV-01 survivor deposits, schema 1 state
tax and rounded IRMAA thresholds.

**RMD rule.** Nine cases are captured under the universal age-73 starting age;
`manifest.json` records it per case as `pinned_rmd_start_age`. They are not
birth-cohort outputs. `test_cohort_rule_changes_only_the_spouse_rmd_years_of_pinned_references`
runs the current cohort rule against them, so never re-capture them without that pin.

**Earlier generations.** `v1`, `allocation_redesign` and
`market_assumptions_redesign` are unchanged and still read: v1 for the scenario
inputs and activation contract, and all three for the outputs this directory
replaces. The three `s3` cases have zero returns and no fund expenses, so the
redesign cannot change them; they keep `v1` and `tax_funding_closure`.

Capture is a separate, explicitly authorized action. The tool refuses to
overwrite existing data. From the project root, with a new output directory and
one `--case` argument per case:

```powershell
python -m tests.tools.capture_numerical_references --approved-financial-data --source-version 'accepted version' --case s1_single --output tests/reference_data/numerical/new_directory
```
