from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from src.warpsimlab.reports import retirement_ss_comparison_report as mod
from src.warpsimlab.reports.report_common import COMPARISON_SAMPLE_NOTE


def make_case(
    retirement_age,
    ss_age,
    *,
    current=False,
    current_retirement=False,
    current_ss=False,
    ending_portfolio=100000.0,
    depletion_percent=10.0,
    husband_ss=24000.0,
    wife_ss=12000.0,
):
    return {
        "requested_retirement_age": int(retirement_age),
        "requested_social_security_age": int(ss_age),
        "is_current_timing": current,
        "is_current_retirement_timing": current_retirement,
        "is_current_social_security_timing": current_ss,
        "deterministic_portfolio_at_retirement": 200000.0,
        "deterministic_ending_portfolio": ending_portfolio,
        "deterministic_total_social_security": 500000.0,
        "deterministic_monthly_retirement_income": 5000.0,
        "deterministic_final_monthly_retirement_income": 6000.0,
        "deterministic_lifetime_taxes": 70000.0,
        "deterministic_lifetime_funding_gap": 0.0,
        "depletion": {
            "depletion_percent": depletion_percent,
        },
        "husband": {
            "current_age": 60,
            "retirement_age": int(retirement_age),
            "social_security_age": int(ss_age),
            "social_security_amount": husband_ss,
        },
        "wife": {
            "current_age": 58,
            "retirement_age": int(retirement_age) - 2,
            "social_security_age": max(62, int(ss_age) - 2),
            "social_security_amount": wife_ss,
        },
    }


def make_report_data(cases):
    return SimpleNamespace(
        baseline={
            "household_retirement_age": 67,
            "household_social_security_age": 67,
            "husband": {
                "current_age": 60,
                "retirement_age": 67,
                "social_security_age": 67,
                "social_security_amount": 24000.0,
            },
            "wife": {
                "current_age": 58,
                "retirement_age": 65,
                "social_security_age": 65,
                "social_security_amount": 12000.0,
            },
        },
        retirement_ages=[65, 67, 69],
        social_security_ages=[65, 67, 69],
        comparison_cases=cases,
        report_metadata={"Report ID": "timing"},
        report_options={
            "output": {
                "open_report_in_browser": False,
            },
        },
        warnings=[],
    )


def test_format_helpers():
    assert mod._fmt_currency(None) == "N/A"
    assert mod._fmt_currency(1234.0) == "$1,234"
    assert mod._fmt_currency(-1234.0) == "-$1,234"

    assert mod._fmt_percent(None) == "N/A"
    assert mod._fmt_percent(12.34) == "12%"

    assert mod._fmt_age(None) == "N/A"
    assert mod._fmt_age(67.9) == "67"


def test_find_case_uses_both_retirement_and_ss_age():
    report_data = make_report_data(
        [
            make_case(65, 67),
            make_case(67, 67),
            make_case(67, 69),
        ]
    )

    result = mod._find_case(
        report_data,
        67,
        69,
    )

    assert result["requested_retirement_age"] == 67
    assert result["requested_social_security_age"] == 69

    assert mod._find_case(
        report_data,
        69,
        65,
    ) is None


def test_timing_label_marks_current():
    assert mod._timing_label(67, True) == "67 - Current"
    assert mod._timing_label(65, False) == "65"


def test_current_row_class():
    assert (
        mod._current_row_class(
            {"is_current_timing": True}
        )
        == " class='current-row'"
    )

    assert (
        mod._current_row_class(
            {"is_current_timing": False}
        )
        == ""
    )


def test_household_age_definitions_appear_only_for_couples():
    report_data = make_report_data([])
    timing = mod._render_current_timing(report_data)
    methodology = " ".join(mod._render_methodology(report_data).split())

    assert "<th>You</th>" in timing
    assert "<th>Spouse</th>" in timing
    assert "Husband" not in timing
    assert "Wife" not in timing
    assert "Each change shifts both spouses' ages together" in methodology
    assert "Household ages refer to the last person to retire or claim, respectively." in methodology
    assert "the older person's age defines household retirement." in methodology
    assert "in the year the last person scheduled to retire turns 70, or would have turned 70." in methodology

    report_data.baseline["wife"] = None
    single = mod._render_methodology(report_data)
    assert "spouse" not in single.lower()
    assert "Household ages" not in single
    assert "would have turned 70" not in single


def test_render_retirement_comparison_marks_current_and_zero():
    report_data = make_report_data(
        [
            make_case(65, 67),
            make_case(
                67,
                67,
                current=True,
                current_retirement=True,
                ending_portfolio=0.0,
            ),
            make_case(69, 67),
        ]
    )

    html = mod._render_retirement_comparison(
        report_data
    )

    assert "Retirement Timing Comparison" in html
    assert "67 - Current" in html
    assert "current-row" in html
    assert "ending-portfolio-zero" in html
    assert "$0" in html

    assert "Scenarios That Depleted Portfolio" in html
    assert "10%" in html
    assert "10.0%" not in html


def test_render_social_security_comparison_uses_monthly_values():
    report_data = make_report_data(
        [
            make_case(
                67,
                67,
                current=True,
                current_ss=True,
                husband_ss=24000.0,
                wife_ss=12000.0,
            ),
        ]
    )

    html = mod._render_social_security_comparison(
        report_data
    )

    assert "Social Security Timing Comparison" in html
    assert "67 - Current" in html

    # Annual values are divided by 12 for this table.
    assert "$2,000" in html
    assert "$1,000" in html

    assert "Total SS Received" in html
    assert "Lifetime Taxes" in html
    assert "Lifetime Funding Gap" in html


def test_single_household_social_security_comparison_has_no_spouse_column():
    case = make_case(67, 67, current=True, current_ss=True, husband_ss=30000.0)
    case["wife"] = None
    report_data = make_report_data([case])
    report_data.baseline["wife"] = None

    html = _compact(mod._render_social_security_comparison(report_data))

    # Every remaining amount must still sit under its own heading.
    assert "Spouse" not in html
    assert "<th>YourMonthlySS</th><th>TotalSSReceived</th>" in html
    assert "<td>$2,500</td><td>$500,000</td>" in html
    assert "N/A" not in html
    assert html.count("<th>") == html.count("<td") == 7


def test_interaction_matrix_contains_all_ss_headers():
    cases = []

    for retirement_age in [65, 67, 69]:
        for ss_age in [65, 67, 69]:
            cases.append(
                make_case(
                    retirement_age,
                    ss_age,
                    current=(
                        retirement_age == 67
                        and ss_age == 67
                    ),
                )
            )

    report_data = make_report_data(cases)

    html = mod._render_interaction_matrix(
        report_data
    )

    assert "Retirement and Social Security Interaction" in html
    assert "SS 65" in html
    assert "SS 67" in html
    assert "SS 69" in html


def test_interaction_matrix_marks_current_cell():
    report_data = make_report_data(
        [
            make_case(67, 67),
        ]
    )

    report_data.retirement_ages = [67]
    report_data.social_security_ages = [67]

    html = mod._render_interaction_matrix(
        report_data
    )

    assert "class='current-cell'" in html


def test_interaction_matrix_marks_zero_portfolio():
    report_data = make_report_data(
        [
            make_case(
                67,
                67,
                ending_portfolio=0.0,
            ),
        ]
    )

    report_data.retirement_ages = [67]
    report_data.social_security_ages = [67]

    html = mod._render_interaction_matrix(
        report_data
    )

    assert "matrix-portfolio-zero" in html
    assert "$0" in html


def test_interaction_matrix_marks_positive_portfolio():
    report_data = make_report_data(
        [
            make_case(
                67,
                67,
                ending_portfolio=100000.0,
            ),
        ]
    )

    report_data.retirement_ages = [67]
    report_data.social_security_ages = [67]

    html = mod._render_interaction_matrix(
        report_data
    )

    assert "matrix-portfolio-positive" in html
    assert "$100,000" in html
    assert "<div class='matrix-depletion'>10%</div>" in html


def test_interaction_matrix_missing_case_renders_na():
    report_data = make_report_data([])

    report_data.retirement_ages = [67]
    report_data.social_security_ages = [67]

    html = mod._render_interaction_matrix(
        report_data
    )

    assert "<td>N/A</td>" in html


def test_methodology_contains_monte_carlo_sampling_explanation():
    report_data = make_report_data([])

    html = mod._render_methodology(
        report_data
    )

    assert "claiming age is limited to 62 through" in html
    assert COMPARISON_SAMPLE_NOTE in html
    assert "uses 250 Monte Carlo simulations" in html
    assert "the first 100 simulated market paths" in html
    assert "Depletion measures how often a positive" in html
    assert "portfolio reached zero or below" in html
    assert "Real estate is excluded." in html
    assert "historical" not in html.lower()


def _compact(html):
    return "".join(html.split())


def test_current_timing_rows_show_each_persons_own_values():
    html = _compact(mod._render_current_timing(make_report_data([])))

    assert "<tr><th>You</th><td>60</td><td>67</td><td>67</td><td>$24,000</td></tr>" in html
    assert "<tr><th>Spouse</th><td>58</td><td>65</td><td>65</td><td>$12,000</td></tr>" in html


def test_current_timing_omits_spouse_row_for_single_household():
    report_data = make_report_data([])
    report_data.baseline["wife"] = None

    html = mod._render_current_timing(report_data)

    assert "<th>You</th>" in html
    assert "<th>Spouse</th>" not in html


def test_social_security_comparison_places_monthly_amounts_under_matching_person():
    case = make_case(67, 67, current=True, current_ss=True, husband_ss=30000.0, wife_ss=9600.0)

    html = _compact(mod._render_social_security_comparison(make_report_data([case])))

    assert "<th>YourMonthlySS</th><th>Spouse'sMonthlySS</th>" in html
    assert "<td>$2,500</td><td>$800</td>" in html


@pytest.mark.parametrize("ages,current,shown", [
    ([62, 64, 66, 68, 70], 66, [64, 66, 68]),
    ([62, 64, 66, 68, 70], 62, [62, 64, 66]),      # At either end, the nearest three ages are shown.
    ([62, 64, 66, 68, 70], 70, [66, 68, 70]),
    ([62, 64, 65, 66, 68, 70], 65, [64, 65, 66]),
    ([65, 67], 67, [65, 67]),
    ([67], 67, [67]),
])
def test_highlights_show_the_current_age_and_its_nearest_alternatives(ages, current, shown):
    report_data = make_report_data([make_case(age, current, current=age == current) for age in ages])
    report_data.retirement_ages = ages
    report_data.baseline.update(household_retirement_age=current, household_social_security_age=current)
    html = mod._render_retirement_comparison(report_data, highlights=True)
    labels = [f"{age} - Current" if age == current else str(age) for age in shown]
    assert re.findall(r"<td>(\d+(?: - Current)?)</td>", html) == labels

    report_data.comparison_cases = [make_case(current, age, current=age == current) for age in ages]
    report_data.social_security_ages = ages
    html = mod._render_social_security_comparison(report_data, highlights=True)
    assert re.findall(r"<td>(\d+(?: - Current)?)</td>", html) == labels


def test_each_comparison_table_places_every_amount_under_its_heading():
    case = make_case(67, 67, current=True, ending_portfolio=310000.0, depletion_percent=12.0, husband_ss=30000.0, wife_ss=9600.0)
    case.update(deterministic_portfolio_at_retirement=420000.0, deterministic_total_social_security=530000.0,
                deterministic_monthly_retirement_income=4100.0, deterministic_final_monthly_retirement_income=4700.0,
                deterministic_lifetime_taxes=68000.0, deterministic_lifetime_funding_gap=1500.0)
    report_data = make_report_data([case])

    def table(html):
        text = [" ".join(cell.split()) for cell in re.findall(r"<t[hd](?: [^>]*)?>(.*?)</t[hd]>", html, re.S)]
        half = len(text) // 2
        return dict(zip(text[:half], text[half:], strict=True))

    retirement = {"Retirement Age": "67 - Current", "Portfolio in Retirement Year": "$420,000", "Ending Portfolio": "$310,000",
                  "Scenarios That Depleted Portfolio": "12%"}
    assert table(mod._render_retirement_comparison(report_data)) == retirement
    assert table(mod._render_retirement_comparison(report_data, highlights=True)) == retirement
    assert table(mod._render_social_security_comparison(report_data, highlights=True)) == {
        "Claiming Age": "67 - Current", "Monthly Retirement Income at Age 70": "$4,100", "Lifetime Funding Gap": "$1,500",
        "Scenarios That Depleted Portfolio": "12%"}
    assert table(mod._render_social_security_comparison(report_data)) == {
        "Claiming Age": "67 - Current", "Your Monthly SS": "$2,500", "Spouse's Monthly SS": "$800", "Total SS Received": "$530,000",
        "Monthly Income at Age 70": "$4,100", "Monthly Income in Final Year": "$4,700", "Lifetime Taxes": "$68,000",
        "Lifetime Funding Gap": "$1,500"}


@pytest.mark.parametrize("gap,marked", [(0.0, False), (1500.0, True)])
def test_only_a_positive_funding_gap_is_marked(gap, marked):
    case = make_case(67, 67, current=True)
    case["deterministic_lifetime_funding_gap"] = gap
    for highlights in (False, True):
        html = mod._render_social_security_comparison(make_report_data([case]), highlights=highlights)
        assert (f'<td class="funding-gap">${gap:,.0f}</td>' in html) is marked


@pytest.mark.parametrize("missing", [None, "deterministic_portfolio_at_retirement", "deterministic_monthly_retirement_income",
                                     "deterministic_final_monthly_retirement_income"])
def test_report_explains_na_exactly_when_an_amount_is_unavailable(tmp_path, monkeypatch, missing):
    monkeypatch.setattr(mod, "get_report_output_folder", lambda: str(tmp_path))
    case = make_case(67, 67, current=True, current_retirement=True, current_ss=True)
    if missing is not None:
        case[missing] = None
    report_data = make_report_data([case])
    report_data.retirement_ages = report_data.social_security_ages = [67]

    result = mod.generate_retirement_ss_comparison_report(report_data)

    assert result.success, result.errors
    with open(result.report_path, encoding="utf-8") as file:
        html = " ".join(file.read().split())
    assert ("N/A indicates that the event falls outside the modeled years." in html) is (missing is not None)
    body = html[html.index("What if I retire"):html.index("Current Household and Comparison Method")]
    assert (">N/A<" in body) is (missing is not None)
    assert "Totals cover the projection period." in html
    assert "Lifetime taxes include modeled federal and state income taxes and payroll taxes." in html


PAST_AGE_NOTE = "Comparisons involving past retirement or Social Security claiming ages are hypothetical."


@pytest.mark.parametrize("person,field,age,noted", [
    ("husband", "retirement_age", 59, True),
    ("husband", "retirement_age", 60, False),         # Retiring at the current age is not in the past.
    ("husband", "social_security_age", 59, True),
    ("husband", "social_security_age", 60, False),
    ("wife", "retirement_age", 57, True),
    ("wife", "retirement_age", 58, False),
    ("wife", "social_security_age", 57, True),
    ("wife", "social_security_age", 58, False),
])
def test_past_age_note_checks_each_person_against_their_own_current_age(person, field, age, noted):
    # The past age is in the last case only, so every combination has to be examined.
    cases = [make_case(67, 67, current=True), make_case(69, 69)]
    cases[1][person][field] = age
    html = " ".join(mod._render_methodology(make_report_data(cases)).split())
    assert html.count(PAST_AGE_NOTE) == int(noted)
    assert ("All scenarios begin with your current portfolio balance." in html) is noted


@pytest.mark.parametrize("current_age,noted", [(67, False), (68, True)])
def test_past_age_note_works_for_a_single_household(current_age, noted):
    case = make_case(67, 67, current=True)
    case["wife"] = None
    case["husband"]["current_age"] = current_age
    report_data = make_report_data([case])
    report_data.baseline["wife"] = None
    assert (PAST_AGE_NOTE in mod._render_methodology(report_data)) is noted


@pytest.mark.parametrize("note", ["", "Sequence Risk: Early downturn, severe <test>."])
def test_methodology_shows_the_downturn_note_only_when_supplied(note):
    report_data = make_report_data([make_case(67, 67, current=True)])
    report_data.report_metadata["Sequence Risk Note"] = note
    html = mod._render_methodology(report_data)
    assert ("<p>Sequence Risk: Early downturn, severe &lt;test&gt;.</p>" in html) is bool(note)
    assert "<p></p>" not in html
