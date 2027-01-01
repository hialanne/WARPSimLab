# Final death snapshot without an additional year of inflation

These two real-dollar cases replace the `investment_distribution_redesign` references, which stay unchanged. The final
death snapshot now carries the preceding balance forward without another year of inflation. Alan authorized the update
on 2026-12-31.

Only the affected asset balances in the 2034 death snapshot were replaced, with simulator output under the same pins.
`replaced_cells` in the manifest lists each one as [path, year index]. Every other value is an exact copy.
`test_death_snapshot_change_removes_only_its_own_year_of_inflation` verifies this.
