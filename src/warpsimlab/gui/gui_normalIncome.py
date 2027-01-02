# gui_normalIncome.py

import tkinter.font as tkfont
from tkinter import ttk, messagebox

from src.warpsimlab.gui.gui_validation import TrackedStringVar, mark_validation_failed, parse_finite_float, parse_integer
from src.warpsimlab.utils.tooltip import Tooltip
from src.warpsimlab.gui.gui_utils import bind_entry_commit_on_return
from src.warpsimlab.gui.gui_scaling import ScalableFrameMixin
from src.warpsimlab.utils.person_labels import person_display_name

class NormalIncomeEditFrame(ScalableFrameMixin, ttk.Frame):
    """
    Edit personal data for Husband and optional Wife.
    This frame owns all Tkinter StringVars and writes changes
    directly back to the Person objects on Save.

    persons = {
        "husband": Person,
        "wife": Person   # optional
    }
    """

    def __init__(self, parent, persons, title="Edit Person", mode="Basic", **kwargs):
        super().__init__(parent, padding=10, **kwargs)
        self.persons = persons
        self.title = title
        self.mode = mode

        self._body_font = tkfont.nametofont("TkDefaultFont").copy()
        self._header_font = self._body_font.copy()
        self._header_font.configure(weight="bold")
        self._header_text_font = self._body_font.copy()
        self._person_header_font = self._body_font.copy()
        self._person_header_font.configure(size=int(self._body_font.cget("size")) + 1, weight="bold")
        self._tooltip_font = self._body_font.copy()

        self._initialize_frame_scaling()
        self._register_scalable_font(self._body_font)
        self._register_scalable_font(self._header_font)
        self._register_scalable_font(self._header_text_font)
        self._register_scalable_font(self._person_header_font)
        self._register_scalable_font(self._tooltip_font)
        self._apply_gui_scale()

        def fmt_money(value):
            return f"{float(value):,.0f}"

        # Build internal StringVars from Person objects
        self.vars = {}
        for key, person in persons.items():
            self.vars[key] = {
                "income": TrackedStringVar(value=fmt_money(person.income)),
                "retire_age": TrackedStringVar(value=str(person.retire_age)),
                "ss": TrackedStringVar(value=fmt_money(person.ss)),
                "ss_age": TrackedStringVar(value=str(person.ss_age)),
                "pension": TrackedStringVar(value=fmt_money(person.pension)),
                "pension_age": TrackedStringVar(value=str(person.pension_age)),
                "annuity": TrackedStringVar(value=fmt_money(person.annuity)),
                "annuity_age": TrackedStringVar(value=str(person.annuity_age)),
                "annual_401k_contribution": TrackedStringVar(
                    value=fmt_money(person.annual_401k_contribution)
                ),
                "annual_employer_match": TrackedStringVar(
                    value=fmt_money(person.annual_employer_match)
                ),
                "annual_hsa_contribution": TrackedStringVar(
                    value=fmt_money(person.annual_hsa_contribution)
                ),
                "annual_hsa_employer_contribution": TrackedStringVar(
                    value=fmt_money(person.annual_hsa_employer_contribution)
                ),
                "pension_inflation_adjustment_pct": TrackedStringVar(
                    value=str(getattr(person, "pension_inflation_adjustment_pct", 0.0))
                ),
            }

        header_frame = ttk.Frame(self)
        header_frame.grid(
            row=0,
            column=0,
            columnspan=6,
            sticky="w",
            pady=(0, 8),
        )

        ttk.Label(
            header_frame,
            text="Household > Normal Income",
            font=self._header_font,
        ).pack(side="left")

        ttk.Label(
            header_frame,
            text=" - Defines each person's income and retirement timeline used in the simulation.",
        font=self._header_text_font,
        ).pack(side="left")

        self._build_fields()


    def _build_fields(self):
        husband_vars = self.vars["husband"]
        wife_vars = self.vars.get("wife")

        row = 1

        # Left block headers
        ttk.Label(self, text="You", font=self._person_header_font).grid(
            row=row, column=1, sticky="w", pady=(10, 5), padx=(30, 0)
        )
        if wife_vars:
            ttk.Label(self, text="Spouse", font=self._person_header_font).grid(
                row=row, column=2, sticky="w", pady=(10, 5), padx=(30, 0)
            )

        # Right block headers (Full mode only)
        if self.mode != "Basic":
            ttk.Label(self, text="You", font=self._person_header_font).grid(
                row=row, column=4, sticky="w", pady=(10, 5), padx=(30, 0)
            )
            if wife_vars:
                ttk.Label(self, text="Spouse", font=self._person_header_font).grid(
                    row=row, column=5, sticky="w", pady=(10, 5), padx=(30, 0)
                )

        row += 1

        fields_full_left = [
            ("Income ($)", "income", "Annual gross earned income"),
            ("Retirement Age", "retire_age", "Age at which earned income stops"),
            (
                "401k / IRA Contribution ($/yr)",
                "annual_401k_contribution",
                "Annual retirement account contribution",
            ),
            (
                "Employer Match ($/yr)",
                "annual_employer_match",
                "Annual employer retirement contribution",
            ),
            (
                "HSA Contribution ($/yr)",
                "annual_hsa_contribution",
                "Annual employee HSA contribution",
            ),
            (
                "Employer HSA Contribution ($/yr)",
                "annual_hsa_employer_contribution",
                "Annual employer HSA contribution",
            ),
        ]

        social_security_tooltip = "Annual Social Security benefit."

        if wife_vars:
            social_security_tooltip += (
                "\n\nFollowing the death of a spouse, the survivor receives the larger "
                "of the two modeled benefits, beginning no earlier than the survivor's "
                "selected Social Security start age.\n\n"
                "Separate survivor benefit claiming strategies are not modeled."
            )

        fields_full_right = [
            ("Social Security ($)", "ss", social_security_tooltip),
            ("Social Security Start Age", "ss_age", "Age Social Security payments begin."),
            (
                "Pension ($)", "pension",
                "Enter the annual dollar amount of your first pension payment, without adjusting "
                "for inflation before payments begin.\n\n"
                "If already receiving a pension, enter your current annual amount.\n\n"
                "Pension payments end at death. Survivor benefits are not modeled.",
            ),
            ("Pension Start Age", "pension_age", "Age pension payments begin."),
            (
                "Pension COLA (% of Inflation)", "pension_inflation_adjustment_pct",
                "Percentage of annual inflation applied to the pension beginning the year "
                "after payments start.\n\n"
                "0% = no COLA, 50% = half of inflation, 100% = full inflation adjustment.",
            ),
            (
                "Annuity ($)", "annuity",
                "Annual annuity income. Payments remain fixed in nominal dollars and end "
                "at death. Survivor benefits are not modeled.",
            ),
            ("Annuity Start Age", "annuity_age", "Age annuity payments begin."),
        ]

        fields_basic = [
            ("Income ($)", "income", "Annual gross earned income"),
            ("Retirement Age", "retire_age", "Age at which earned income stops"),
            ("Social Security ($)", "ss", social_security_tooltip),
        ]


        def _add_row(r, label_text, key, tooltip_text, col_offset):
            if col_offset == 3:
                label_padx = (25, 5)
            else:
                label_padx = 5

            ttk.Label(self, text=label_text, font=self._body_font).grid(
                row=r, column=0 + col_offset, sticky="w", padx=label_padx, pady=2
            )

            vcmd_h = (
                self.register(self._validate_person_field_on_focusout),
                "%P",
                "husband",
                key,
            )

            entry_h = ttk.Entry(self, textvariable=husband_vars[key], width=14, font=self._body_font,
                                validate="focusout", validatecommand=vcmd_h)

            entry_h.grid(row=r, column=1 + col_offset, sticky="w", padx=5)
            bind_entry_commit_on_return(entry_h)
            Tooltip(entry_h, tooltip_text, font=self._tooltip_font)
            
            if wife_vars:
                vcmd_w = (
                    self.register(self._validate_person_field_on_focusout),
                    "%P",
                    "wife",
                    key,
                )

                entry_w = ttk.Entry(self, textvariable=wife_vars[key], width=14, font=self._body_font,
                                    validate="focusout", validatecommand=vcmd_w)
                entry_w.grid(row=r, column=2 + col_offset, sticky="w", padx=5)
                bind_entry_commit_on_return(entry_w)
                Tooltip(entry_w, tooltip_text, font=self._tooltip_font)

        if self.mode == "Basic":
            for label_text, key, tooltip_text in fields_basic:
                _add_row(row, label_text, key, tooltip_text, col_offset=0)
                row += 1
        else:
            # Draw left block
            left_start_row = row
            for label_text, key, tooltip_text in fields_full_left:
                _add_row(row, label_text, key, tooltip_text, col_offset=0)
                row += 1

            # Draw right block starting at same row as left
            right_row = left_start_row
            for label_text, key, tooltip_text in fields_full_right:
                _add_row(right_row, label_text, key, tooltip_text, col_offset=3)
                right_row += 1

            # Continue after whichever block is taller
            row = max(row, right_row)


    def _parse_person_field(self, field_key, raw_value):
        int_fields = {"retire_age", "ss_age", "pension_age", "annuity_age"}

        nonnegative_float_fields = {
            "income",
            "ss",
            "pension",
            "annuity",
            "annual_401k_contribution",
            "annual_employer_match",
            "annual_hsa_contribution",
            "annual_hsa_employer_contribution",
        }

        if field_key in int_fields:
            return parse_integer(raw_value, allow_commas=True, minimum=0, maximum=120)

        if field_key in nonnegative_float_fields:
            return parse_finite_float(
                raw_value, allow_commas=True, allow_scientific=False, minimum=0
            )

        if field_key == "pension_inflation_adjustment_pct":
            return parse_finite_float(raw_value, allow_commas=True, allow_scientific=False)

        raise ValueError(f"Unknown field: {field_key}")


    def _person_field_label(self, field_key):
        labels = {
            "income": "Income",
            "retire_age": "Retirement Age",
            "ss": "Social Security",
            "ss_age": "Social Security Start Age",
            "pension": "Pension",
            "pension_age": "Pension Start Age",
            "annuity": "Annuity",
            "annuity_age": "Annuity Start Age",
            "annual_401k_contribution": "401k / IRA Contribution",
            "annual_employer_match": "Employer Match",
            "annual_hsa_contribution": "HSA Contribution",
            "annual_hsa_employer_contribution": "Employer HSA Contribution",
            "pension_inflation_adjustment_pct": "Pension COLA",
        }
        return labels.get(field_key, field_key)


    def _format_person_field(self, field_key, value):
        int_fields = {"retire_age", "ss_age", "pension_age", "annuity_age"}

        money_fields = {
            "income",
            "ss",
            "pension",
            "annuity",
            "annual_401k_contribution",
            "annual_employer_match",
            "annual_hsa_contribution",
            "annual_hsa_employer_contribution",
        }

        if field_key in int_fields:
            return str(int(value))

        if field_key in money_fields:
            return f"{float(value):,.0f}"

        if field_key == "pension_inflation_adjustment_pct":
            return str(value)

        return str(value)


    def _validate_person_field_on_focusout(self, proposed_value, person_key, field_key):
        var = self.vars[person_key][field_key]

        # Preserve the original financial value when the user has not edited it.
        if not var.dirty:
            return True

        person = self.persons[person_key]
        person_label = person_display_name(person_key)
        field_label = self._person_field_label(field_key)

        try:
            parsed = self._parse_person_field(field_key, proposed_value)
            setattr(person, field_key, parsed)

            formatted_value = self._format_person_field(field_key, parsed)
            var.schedule_display_value(self, formatted_value)

            return True

        except ValueError as exc:
            current_value = getattr(person, field_key)
            formatted_value = self._format_person_field(field_key, current_value)
            var.schedule_display_value(self, formatted_value)

            mark_validation_failed(self)
            messagebox.showerror(
                "Invalid Input",
                f"Normal Income / {person_label} / {field_label}: {exc}",
                parent=self.winfo_toplevel(),
            )
            return True

