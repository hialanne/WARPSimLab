# Investment distribution references

Complete core outputs for the ten cases with investment returns, re-captured on
2026-12-30 after the approved change of taxable investment distributions:
dividends, bond interest and cash interest are each reduced by their own fund
expense, never below zero, and bond interest is the average bond return of the
market period in every simulation method.
`test_complete_core_matches_accepted_reference` compares these cases with this
directory. It replaces `investment_timing_redesign` for that purpose.

**Pinned rules.** Identical to `investment_timing_redesign`: 2026 federal, QCD
and Medicare data, full federal inclusion of Social Security, the pre-CF-02
withdrawal base, the pre-SURV-01 survivor deposits, schema 1 state tax and
rounded IRMAA thresholds.

**RMD rule.** Nine cases are captured under the universal age-73 starting age;
`manifest.json` records it per case as `pinned_rmd_start_age`. Never re-capture
them without that pin.

**Schema.** These outputs contain every current result field, including the
scheduled withdrawal, reinvested RMD and Simulation Summary arrays that earlier
generations predate.

**Earlier generations.** All are unchanged and still read.
`test_investment_timing_preserves_everything_the_previous_references_fixed_before_growth`
verifies this change against `investment_timing_redesign`, and that generation
against the one before it. The three `s3` cases have zero returns and no fund
expenses, so they keep `v1` and `tax_funding_closure`.

Capture is a separate, explicitly authorized action. The tool refuses to
overwrite existing data. See `investment_timing_redesign/README.md` for the command.
