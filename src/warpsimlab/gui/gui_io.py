# gui_io.py

import json
from tkinter import filedialog, messagebox
import os
from pathlib import Path

from src.warpsimlab.dataClasses.person import Person
from src.warpsimlab.sim.simulation import run_simulation
from src.warpsimlab.utils.constants import *
from src.warpsimlab.dataClasses.portfolio import Portfolio  # import the new class
from src.warpsimlab.gui.gui_normalIncome import *
from src.warpsimlab.utils.io_utils import *
from src.warpsimlab.utils.utilities import *
from src.warpsimlab.gui.gui_validation import parse_finite_float
from src.warpsimlab.utils.market_statistics import validate_saved_market_period_selection
from src.warpsimlab.utils.person_labels import person_possessive_name

WARPSIMLAB_FINANCIAL_DATA_METADATA_KEY = "WARPSIMLAB_METADATA"
WARPSIMLAB_FINANCIAL_DATA_FILE_TYPE = "financial_data"
WARPSIMLAB_FINANCIAL_DATA_SCHEMA_VERSION = 4


class PortfolioSimulatorGUI_IOMixin:
    """Handles saving and loading GUI data to/from JSON."""

    def get_default_warpsimlab_dir(self):
        """Return the default WARPSimLab user data directory on the Desktop."""
        default_dir = Path.home() / "Desktop" / "WARPSimLab" / "Data"
        default_dir.mkdir(parents=True, exist_ok=True)
        return default_dir


    def _get_recent_data_dirs_file(self):
        return Path.home() / "Desktop" / "WARPSimLab" / "Administration" / "recent_data_directories.json"


    def _load_recent_data_dirs(self):
        recent_file = self._get_recent_data_dirs_file()

        try:
            if not recent_file.exists():
                return []

            data = json.loads(recent_file.read_text(encoding="utf-8"))
            directories = data.get("recent_data_directories", [])

            recent_dirs = []
            seen = set()

            for directory in directories:
                path = Path(directory)
                key = os.path.normcase(str(path))

                if path.is_dir() and key not in seen:
                    recent_dirs.append(path)
                    seen.add(key)

                if len(recent_dirs) == 5:
                    break

            return recent_dirs
        except Exception:
            return []


    def _save_recent_data_dirs(self, directories):
        recent_file = self._get_recent_data_dirs_file()

        try:
            recent_file.parent.mkdir(parents=True, exist_ok=True)
            data = {"recent_data_directories": [str(path) for path in directories[:5]]}
            recent_file.write_text(json.dumps(data, indent=4), encoding="utf-8")
        except Exception:
            pass


    def _remember_data_directory(self, file_path):
        self._set_preferred_data_directory(Path(file_path).parent)


    def _set_preferred_data_directory(self, directory):
        directory = Path(directory)

        if not directory.is_dir():
            return

        recent_dirs = self._load_recent_data_dirs()
        directory_key = os.path.normcase(str(directory))
        recent_dirs = [path for path in recent_dirs if os.path.normcase(str(path)) != directory_key]
        recent_dirs.insert(0, directory)
        self._save_recent_data_dirs(recent_dirs)

        if hasattr(self, "_rebuild_recent_data_dirs_menu"):
            self._rebuild_recent_data_dirs_menu()


    def _get_financial_data_initial_dir(self):
        recent_dirs = self._load_recent_data_dirs()
        return recent_dirs[0] if recent_dirs else self.get_default_warpsimlab_dir()


    def _reset_recent_data_dirs(self):
        recent_file = self._get_recent_data_dirs_file()

        try:
            if recent_file.exists():
                recent_file.unlink()
        except Exception:
            pass

        if hasattr(self, "_rebuild_recent_data_dirs_menu"):
            self._rebuild_recent_data_dirs_menu()


    def _validate_financial_data_metadata(self, data):
        if WARPSIMLAB_FINANCIAL_DATA_METADATA_KEY not in data:
            return 0

        metadata = data[WARPSIMLAB_FINANCIAL_DATA_METADATA_KEY]

        if not isinstance(metadata, dict):
            raise ValueError("WARPSimLab metadata is invalid.")

        if metadata.get("file_type") != WARPSIMLAB_FINANCIAL_DATA_FILE_TYPE:
            raise ValueError("This file is not a WARPSimLab financial data file.")

        schema_version = metadata.get("schema_version")
        if type(schema_version) is not int or schema_version < 1:
            raise ValueError("WARPSimLab financial data schema version is invalid.")

        if schema_version > WARPSIMLAB_FINANCIAL_DATA_SCHEMA_VERSION:
            raise ValueError(
                f"This financial data file uses schema version {schema_version}, but this version of WARPSimLab "
                f"supports through schema version {WARPSIMLAB_FINANCIAL_DATA_SCHEMA_VERSION}."
            )

        return schema_version


    def load_values_from_json(self):
        """
        Load financial data from the default location or allow user selection.
        """

        file_path = filedialog.askopenfilename(
            title="Select Financial Data JSON",
            initialdir=str(self._get_financial_data_initial_dir()),
            filetypes=[("JSON Files", "*.json")]
        )

        if not file_path:
            return

        self._load_from_json(file_path)


    def load_examples_from_json(self):
        """
        Load example financial data from src/dataFiles directory.
        """

        example_dir = self._get_examples_directory()

        file_path = filedialog.askopenfilename(
            title="Select Example Financial Data JSON",
            initialdir=example_dir,
            filetypes=[("JSON Files", "*.json")]
        )

        if not file_path:
            return

        self._load_from_json(file_path, remember_directory=False)


    def _get_examples_directory(self):
        """
        Return path to src/dataFiles
        Works for:
        - python WARPSimLab.py
        - PyInstaller one-folder
        - PyInstaller one-file
        """
        if hasattr(sys, "_MEIPASS"):
            base_path = sys._MEIPASS
        else:
            base_path = os.path.abspath(
                os.path.join(os.path.dirname(__file__), "..")
            )

        return os.path.join(base_path, "exampleFiles")



    def _parse_qcd_settings(self, data):
        raw = data.get("QCD_SETTINGS", {})
        if not isinstance(raw, dict):
            raise ValueError("QCD settings must be an object.")

        result = {}
        for person in ("husband", "wife"):
            values = raw.get(person, {})
            if not isinstance(values, dict):
                raise ValueError(f"{person_possessive_name(person)} QCD settings are invalid.")

            enabled = values.get("enabled", False)
            mode = values.get("mode", "Fixed Amount")
            if not isinstance(enabled, bool) or mode not in ("Fixed Amount", "Percent of RMD"):
                raise ValueError(f"{person_possessive_name(person)} QCD configuration is invalid.")

            numbers = {}
            defaults = {"amount": 0.0, "percent": 0.0, "start_age": 70.5, "end_age": None}
            for name, default in defaults.items():
                raw_value = values.get(name, default)
                if name == "end_age" and raw_value is None:
                    numbers[name] = None
                    continue

                if isinstance(raw_value, bool):
                    raise ValueError(f"{person_possessive_name(person)} QCD {name} is invalid.")

                number = parse_finite_float(
                    str(raw_value), allow_commas=False, allow_scientific=False, minimum=0
                )
                numbers[name] = number

            if numbers["percent"] > 100 or not 70.5 <= numbers["start_age"] <= 120:
                raise ValueError(f"{person_possessive_name(person)} QCD percentage or starting age is invalid.")

            if numbers["end_age"] is not None:
                if numbers["end_age"] > 120 or numbers["end_age"] < numbers["start_age"]:
                    raise ValueError(f"{person_possessive_name(person)} QCD ending age is invalid.")

            result[person] = {"enabled": enabled, "mode": mode, **numbers}

        return result


    def _parse_portfolio_settings(self, data):
        settings = {}

        for name, default in self.PORTFOLIO_SETTINGS_DEFAULTS.items():
            key = "DEFAULT_" + name.upper()
            settings[name] = data.get(key, default)

        for name in ("use_fund_expenses", "rebalance_every_year"):
            if not isinstance(settings[name], bool):
                raise ValueError(f"{name} must be true or false.")

        mode = settings["initial_allocation_mode"]
        if mode not in ("dont-rebalance", "30-30-40", "50-30-20", "70-20-10", "custom"):
            raise ValueError(f"Invalid initial allocation mode: {mode}")

        total = 0.0
        for name in ("custom_stock", "custom_bonds", "custom_cash"):
            key = "DEFAULT_" + name.upper()
            if mode == "custom" and key not in data:
                raise ValueError(f"Missing custom allocation: {key}")

            value = settings[name]
            if type(value) not in (int, float) or not 0 <= value <= 100:
                raise ValueError(f"{key} must be a number between 0 and 100.")

            settings[name] = float(value)
            total += settings[name]

        if mode == "custom" and abs(total - 100.0) > 1.0e-9:
            raise ValueError(f"Custom asset allocation must total 100%. Current total is {total:g}%.")

        return settings


    def _discard_household_editor(self):
        """
        Remove the current editor before replacing household data.
        """

        container = getattr(self, "edit_frame_container", None)

        if container is not None:
            for widget in container.winfo_children():
                widget.destroy()


    def _load_from_json(self, file_path, remember_directory=True):
        try:
            # Load JSON
            data = load_financial_data_from_json(file_path)
            if data is None:
                raise ValueError("Unable to read financial data file.")

            schema_version = self._validate_financial_data_metadata(data)

            # Restore saved market assumptions or initialize legacy files.
            market_discrepancies = []

            if schema_version < 3:
                market_period_selection = self.market_statistics.calculate_effective_statistics(
                    self.market_statistics.default_preset
                )
            else:
                market_period_selection = validate_saved_market_period_selection(
                    data.get("MARKET_PERIOD_SELECTION")
                )

                market_discrepancies = self.market_statistics.compare_market_period_selection(market_period_selection)

            # Validate file content before modifying the active configuration.
            longevity_mode = data.get("DEFAULT_LONGEVITY_MODE", "fixed_years")
            if longevity_mode not in {"fixed_years", "average", "longer_life", "custom_death_age"}:
                raise ValueError(f"Invalid longevity mode: {longevity_mode}")

            historical_magi = data.get("HISTORICAL_MAGI", {})
            if historical_magi is None:
                historical_magi = {}
            if not isinstance(historical_magi, dict):
                raise ValueError("Historical MAGI data is invalid.")

            qcd_settings = self._parse_qcd_settings(data)
            portfolio_settings = self._parse_portfolio_settings(data)
            include_rmd = data.get("INCLUDE_RMD", True)
            if not isinstance(include_rmd, bool):
                raise ValueError("Include RMD setting must be true or false.")

            second_person_flag = bool(data.get("DEFAULT_ENABLE_SECOND_PERSON", DEFAULT_ENABLE_SECOND_PERSON))

            # Restore sex or preserve legacy actuarial assumptions.
            husband_sex = "male"
            wife_sex = "female"

            if schema_version >= 4:
                husband_sex = data.get("DEFAULT_HUSBAND_SEX")
                if husband_sex not in ("male", "female"):
                    raise ValueError("Invalid or missing sex for You.")

                if second_person_flag:
                    wife_sex = data.get("DEFAULT_WIFE_SEX")
                    if wife_sex not in ("male", "female"):
                        raise ValueError("Invalid or missing sex for Spouse.")

            # Start with a financially empty household. Older financial
            # files may omit fields introduced in subsequent releases.
            self._discard_household_editor()
            self._initialize_empty_household()

            # --- Husband ---
            self.husband.sex = husband_sex
            self.wife.sex = wife_sex
            self.husband.age = data.get("DEFAULT_HUSBAND_AGE", self.husband.age)
            self.husband.retire_age = data.get("DEFAULT_HUSBAND_RETIRE", self.husband.retire_age)
            self.husband.income = data.get("DEFAULT_HUSBAND_INCOME", self.husband.income)
            self.husband.ss = data.get("DEFAULT_HUSBAND_SOC", self.husband.ss)
            self.husband.ss_age = data.get("DEFAULT_HUSBAND_SOC_AGE", self.husband.ss_age)
            self.husband.pension = data.get("DEFAULT_HUSBAND_PENSION", self.husband.pension)
            self.husband.pension_age = data.get("DEFAULT_HUSBAND_PENSION_AGE", self.husband.pension_age)
            self.husband.pension_inflation_adjustment_pct = data.get(
                "DEFAULT_HUSBAND_PENSION_INFLATION_ADJ", self.husband.pension_inflation_adjustment_pct
            )
            self.husband.annuity = data.get("DEFAULT_HUSBAND_ANNUITY", self.husband.annuity)
            self.husband.annuity_age = data.get("DEFAULT_HUSBAND_ANNUITY_AGE", self.husband.annuity_age)
            self.husband.annual_401k_contribution = data.get(
                "DEFAULT_HUSBAND_401K_CONTRIB", self.husband.annual_401k_contribution
            )
            self.husband.annual_employer_match = data.get(
                "DEFAULT_HUSBAND_401K_MATCH", self.husband.annual_employer_match
            )
            self.husband.annual_hsa_contribution = data.get(
                "DEFAULT_HUSBAND_HSA_CONTRIB", self.husband.annual_hsa_contribution
            )
            self.husband.annual_hsa_employer_contribution = data.get(
                "DEFAULT_HUSBAND_HSA_EMPLOYER_CONTRIB", self.husband.annual_hsa_employer_contribution
            )
            self.husband.modeled_death_age = data.get("DEFAULT_HUSBAND_MODELED_DEATH_AGE", None)
            self.husband.medicare_start_age = data.get("DEFAULT_HUSBAND_MEDICARE_START_AGE", 65)
            self.husband.medicare_annual_cost = data.get("DEFAULT_HUSBAND_MEDICARE_ANNUAL_COST", 0.0)

            # --- Husband Portfolio ---
            h_port = self.husband_portfolio
            # --- Husband Portfolio ---
            h_port = self.husband_portfolio

            h_port.equity_pre = data.get("DEFAULT_EQUITY_PRE_H", h_port.equity_pre)
            h_port.equity_post = data.get("DEFAULT_EQUITY_POST_H", h_port.equity_post)
            h_port.equity_roth = data.get("DEFAULT_EQUITY_ROTH_H", h_port.equity_roth)

            h_port.bond_pre = data.get("DEFAULT_BOND_PRE_H", h_port.bond_pre)
            h_port.bond_post = data.get("DEFAULT_BOND_POST_H", h_port.bond_post)
            h_port.bond_roth = data.get("DEFAULT_BOND_ROTH_H", h_port.bond_roth)

            h_port.cash_pre = data.get("DEFAULT_CASH_PRE_H", h_port.cash_pre)
            h_port.cash_post = data.get("DEFAULT_CASH_POST_H", h_port.cash_post)
            h_port.cash_roth = data.get("DEFAULT_CASH_ROTH_H", h_port.cash_roth)

            h_port.hsa_cash = data.get("DEFAULT_HSA_CASH_H", h_port.hsa_cash)
            h_port.hsa_equity = data.get("DEFAULT_HSA_EQUITY_H", h_port.hsa_equity)
            h_port.hsa_bond = data.get("DEFAULT_HSA_BOND_H", h_port.hsa_bond)

            h_port.real_estate = data.get("DEFAULT_REAL_ESTATE_H", h_port.real_estate)

            # --- Second person enabled? ---
            self.simulation_controls["second_person_enabled"] = second_person_flag
            self._sync_tax_status_from_second_person()

            if second_person_flag:
                # Ensure Tk updates GUI traces
                self.root.update_idletasks()

                # --- Wife ---
                self.wife.age = data.get("DEFAULT_WIFE_AGE", self.wife.age)
                self.wife.retire_age = data.get("DEFAULT_WIFE_RETIRE", self.wife.retire_age)
                self.wife.income = data.get("DEFAULT_WIFE_INCOME", self.wife.income)
                self.wife.ss = data.get("DEFAULT_WIFE_SOC", self.wife.ss)
                self.wife.ss_age = data.get("DEFAULT_WIFE_SOC_AGE", self.wife.ss_age)
                self.wife.pension = data.get("DEFAULT_WIFE_PENSION", self.wife.pension)
                self.wife.pension_age = data.get("DEFAULT_WIFE_PENSION_AGE", self.wife.pension_age)
                self.wife.pension_inflation_adjustment_pct = data.get(
                    "DEFAULT_WIFE_PENSION_INFLATION_ADJ", self.wife.pension_inflation_adjustment_pct
                )
                self.wife.annuity = data.get("DEFAULT_WIFE_ANNUITY", self.wife.annuity)
                self.wife.annuity_age = data.get("DEFAULT_WIFE_ANNUITY_AGE", self.wife.annuity_age)
                self.wife.annual_401k_contribution = data.get(
                    "DEFAULT_WIFE_401K_CONTRIB", self.wife.annual_401k_contribution
                )
                self.wife.annual_employer_match = data.get(
                    "DEFAULT_WIFE_401K_MATCH", self.wife.annual_employer_match
                )
                self.wife.annual_hsa_contribution = data.get(
                    "DEFAULT_WIFE_HSA_CONTRIB", self.wife.annual_hsa_contribution
                )
                self.wife.annual_hsa_employer_contribution = data.get(
                    "DEFAULT_WIFE_HSA_EMPLOYER_CONTRIB", self.wife.annual_hsa_employer_contribution
                )
                self.wife.modeled_death_age = data.get("DEFAULT_WIFE_MODELED_DEATH_AGE", None)
                self.wife.medicare_start_age = data.get("DEFAULT_WIFE_MEDICARE_START_AGE", 65)
                self.wife.medicare_annual_cost = data.get("DEFAULT_WIFE_MEDICARE_ANNUAL_COST", 0.0)

                # --- Wife Portfolio ---
                w_port = self.wife_portfolio
                # --- Wife Portfolio ---
                w_port = self.wife_portfolio

                w_port.equity_pre = data.get("DEFAULT_EQUITY_PRE_W", w_port.equity_pre)
                w_port.equity_post = data.get("DEFAULT_EQUITY_POST_W", w_port.equity_post)
                w_port.equity_roth = data.get("DEFAULT_EQUITY_ROTH_W", w_port.equity_roth)

                w_port.bond_pre = data.get("DEFAULT_BOND_PRE_W", w_port.bond_pre)
                w_port.bond_post = data.get("DEFAULT_BOND_POST_W", w_port.bond_post)
                w_port.bond_roth = data.get("DEFAULT_BOND_ROTH_W", w_port.bond_roth)

                w_port.cash_pre = data.get("DEFAULT_CASH_PRE_W", w_port.cash_pre)
                w_port.cash_post = data.get("DEFAULT_CASH_POST_W", w_port.cash_post)
                w_port.cash_roth = data.get("DEFAULT_CASH_ROTH_W", w_port.cash_roth)

                w_port.hsa_cash = data.get("DEFAULT_HSA_CASH_W", w_port.hsa_cash)
                w_port.hsa_equity = data.get("DEFAULT_HSA_EQUITY_W", w_port.hsa_equity)
                w_port.hsa_bond = data.get("DEFAULT_HSA_BOND_W", w_port.hsa_bond)

                w_port.real_estate = data.get("DEFAULT_REAL_ESTATE_W", w_port.real_estate)

            # --- Simulation / global settings ---

            loaded_years = data.get("DEFAULT_YEARS", DEFAULT_YEARS)
            fixed_years = data.get("DEFAULT_FIXED_YEARS", loaded_years)

            self.simulation_settings.update(portfolio_settings)
            self.simulation_settings["start_year"] = data.get("DEFAULT_START_YEAR", LEGACY_SIMULATION_START_YEAR)
            self.simulation_settings["longevity_mode"] = longevity_mode
            self.simulation_settings["fixed_years_to_simulate"] = fixed_years
            self.simulation_settings["years_to_simulate"] = loaded_years
            self.simulation_settings["num_sims"] = data.get("DEFAULT_SIMULATIONS", DEFAULT_SIMULATIONS)
            self.simulation_settings["fund_expense"] = data.get("DEFAULT_FUND_EXPENSE", DEFAULT_FUND_EXPENSE)
            if longevity_mode == "fixed_years":
                self.husband.modeled_death_age = None
                self.wife.modeled_death_age = None

            self.simulation_controls["irmaa_enabled"] = bool(data.get("IRMAA_ENABLED", False))

            self.simulation_controls["include_rmd"] = include_rmd
            self.qcd_settings = qcd_settings

            self.simulation_controls["state_of_residence"] = data.get(
                "STATE_OF_RESIDENCE", DEFAULT_STATE_OF_RESIDENCE
            )

            self.historical_magi["two_years_prior"] = historical_magi.get("two_years_prior")
            self.historical_magi["one_year_prior"] = historical_magi.get("one_year_prior")

            # Expenses
            for exp in data.get("EXPENSES", []):
                start_year = exp.get("start_year")
                end_year = exp.get("end_year")
                cost = exp.get("cost")
                comment = exp.get("comment", "")
                is_hsa_eligible = bool(exp.get("is_hsa_eligible", False))

                if start_year is not None and cost is not None:
                    self.expensesDict.add_expense(start_year, cost, end_year, comment, is_hsa_eligible)

            # Special income streams
            for stream in data.get("SPECIAL_INCOME_STREAMS", []):
                self.special_income_streams.append(dict(stream))

            # Scheduled Roth contributions and conversions
            for flow in data.get("ROTH_FLOWS", []):
                self.roth_flows.append(dict(flow))

            self.market_period_selection = market_period_selection

            self.loaded_data_file = str(file_path)
            if remember_directory:
                self._remember_data_directory(file_path)

            message = f"Financial data loaded successfully from:\n{file_path}"
            if schema_version == 0:
                message += (
                    "\n\nNote: This file does not contain WARPSimLab file identification metadata. "
                    "It may have been created by an earlier version of WARPSimLab."
                )

            if market_discrepancies:
                message += (
                    "\n\nThe saved historical market assumptions differ from "
                    "the currently distributed historical data.\n\n"
                    f"Saved preset: {market_period_selection['name']} "
                    f"({market_period_selection['first_year']}-"
                    f"{market_period_selection['last_year']})\n\n"
                )

                for discrepancy in market_discrepancies:
                    message += f"- {discrepancy}\n"

                message += (
                    "\nThe saved market assumptions have been retained for "
                    "deterministic and Monte Carlo simulations.\n\n"
                    "Historical Windows uses the currently distributed annual "
                    "observations. Results may differ if those observations "
                    "have changed.\n\n"
                    "To adopt current historical data or edit market assumptions, "
                    "open Simulation > Assumptions in Advanced mode and select "
                    "Adopt Current Historical Data."
                )

            if market_discrepancies:
                messagebox.showwarning("Market Assumptions Differ", message, parent=self.root)
            else:
                messagebox.showinfo("Loaded", message)

        except Exception as e:
            messagebox.showerror(
                "Failed to load financial data",
                "The financial file could not be loaded successfully.\n\n"
                "Some existing financial values may have been modified. "
                "Please reload a known good financial file before continuing.\n\n"
                f"Error: {e}",
                parent=self.root
            )


    def save_values_to_json(self):
        """
        Save all current GUI inputs (personal, portfolio, simulation, expenses)
        to a JSON file using the DEFAULT_ keys convention.
        """

        if not self.prepare_gui_action():
            return

        # --- Build the JSON structure using upper-case DEFAULT_ keys ---
        updated_values = {
            "WARPSIMLAB_METADATA": {
                "file_type": WARPSIMLAB_FINANCIAL_DATA_FILE_TYPE,
                "schema_version": WARPSIMLAB_FINANCIAL_DATA_SCHEMA_VERSION,
                "warpsimlab_version": self.warpsimlab_version,
            },

            "MARKET_PERIOD_SELECTION": self.market_period_selection,

            # Husband Personal Information
            "DEFAULT_HUSBAND_AGE": self.husband.age,
            "DEFAULT_HUSBAND_SEX": self.husband.sex,
            "DEFAULT_HUSBAND_RETIRE": self.husband.retire_age,
            "DEFAULT_HUSBAND_INCOME": parse_money_strict(self.husband.income, "husband.income"),
            "DEFAULT_HUSBAND_SOC": parse_money_strict(self.husband.ss, "husband.ss"),
            "DEFAULT_HUSBAND_SOC_AGE": self.husband.ss_age,
            "DEFAULT_HUSBAND_PENSION": parse_money_strict(self.husband.pension, "husband.pension"),
            "DEFAULT_HUSBAND_PENSION_AGE": self.husband.pension_age,
            "DEFAULT_HUSBAND_PENSION_INFLATION_ADJ": self.husband.pension_inflation_adjustment_pct,
            "DEFAULT_HUSBAND_ANNUITY": parse_money_strict(self.husband.annuity, "husband.annuity"),
            "DEFAULT_HUSBAND_ANNUITY_AGE": self.husband.annuity_age,
            "DEFAULT_HUSBAND_401K_CONTRIB": parse_money_strict(
                self.husband.annual_401k_contribution, "husband.annual_401k_contribution"
            ),
            "DEFAULT_HUSBAND_401K_MATCH": parse_money_strict(
                self.husband.annual_employer_match, "husband.annual_employer_match"
            ),
            "DEFAULT_HUSBAND_HSA_CONTRIB": parse_money_strict(
                self.husband.annual_hsa_contribution, "husband.annual_hsa_contribution"
            ),
            "DEFAULT_HUSBAND_HSA_EMPLOYER_CONTRIB": parse_money_strict(
                self.husband.annual_hsa_employer_contribution, "husband.annual_hsa_employer_contribution"
            ),
            "DEFAULT_HUSBAND_MODELED_DEATH_AGE": self.husband.modeled_death_age,
            "DEFAULT_HUSBAND_MEDICARE_START_AGE": self.husband.medicare_start_age,
            "DEFAULT_HUSBAND_MEDICARE_ANNUAL_COST": self.husband.medicare_annual_cost,

            # Husband Portfolio
            "DEFAULT_EQUITY_PRE_H": self.husband_portfolio.equity_pre,
            "DEFAULT_EQUITY_POST_H": self.husband_portfolio.equity_post,
            "DEFAULT_BOND_PRE_H": self.husband_portfolio.bond_pre,
            "DEFAULT_BOND_POST_H": self.husband_portfolio.bond_post,
            "DEFAULT_CASH_PRE_H": self.husband_portfolio.cash_pre,
            "DEFAULT_CASH_POST_H": self.husband_portfolio.cash_post,
            "DEFAULT_EQUITY_ROTH_H": self.husband_portfolio.equity_roth,
            "DEFAULT_BOND_ROTH_H": self.husband_portfolio.bond_roth,
            "DEFAULT_CASH_ROTH_H": self.husband_portfolio.cash_roth,

            "DEFAULT_HSA_CASH_H": self.husband_portfolio.hsa_cash,
            "DEFAULT_HSA_EQUITY_H": self.husband_portfolio.hsa_equity,
            "DEFAULT_HSA_BOND_H": self.husband_portfolio.hsa_bond,

            "DEFAULT_REAL_ESTATE_H": self.husband_portfolio.real_estate,
        }

        # Wife data (if enabled)
        if self.simulation_controls.get("second_person_enabled", 0):
            updated_values.update({
                "DEFAULT_ENABLE_SECOND_PERSON": True,
                "DEFAULT_WIFE_AGE": self.wife.age,
                "DEFAULT_WIFE_SEX": self.wife.sex,
                "DEFAULT_WIFE_RETIRE": self.wife.retire_age,
                "DEFAULT_WIFE_INCOME": parse_money_strict(self.wife.income, "wife.income"),
                "DEFAULT_WIFE_SOC": parse_money_strict(self.wife.ss, "wife.ss"),
                "DEFAULT_WIFE_SOC_AGE": self.wife.ss_age,
                "DEFAULT_WIFE_PENSION": parse_money_strict(self.wife.pension, "wife.pension"),
                "DEFAULT_WIFE_PENSION_AGE": self.wife.pension_age,
                "DEFAULT_WIFE_PENSION_INFLATION_ADJ": self.wife.pension_inflation_adjustment_pct,
                "DEFAULT_WIFE_ANNUITY": parse_money_strict(self.wife.annuity, "wife.annuity"),
                "DEFAULT_WIFE_ANNUITY_AGE": self.wife.annuity_age,
                "DEFAULT_WIFE_401K_CONTRIB": parse_money_strict(
                    self.wife.annual_401k_contribution, "wife.annual_401k_contribution"
                ),
                "DEFAULT_WIFE_401K_MATCH": parse_money_strict(
                    self.wife.annual_employer_match, "wife.annual_employer_match"
                ),
                "DEFAULT_WIFE_HSA_CONTRIB": parse_money_strict(
                    self.wife.annual_hsa_contribution, "wife.annual_hsa_contribution"
                ),
                "DEFAULT_WIFE_HSA_EMPLOYER_CONTRIB": parse_money_strict(
                    self.wife.annual_hsa_employer_contribution, "wife.annual_hsa_employer_contribution"
                ),
                "DEFAULT_WIFE_MODELED_DEATH_AGE": self.wife.modeled_death_age,
                "DEFAULT_WIFE_MEDICARE_START_AGE": self.wife.medicare_start_age,
                "DEFAULT_WIFE_MEDICARE_ANNUAL_COST": self.wife.medicare_annual_cost,

                # Wife Portfolio
                "DEFAULT_EQUITY_PRE_W": self.wife_portfolio.equity_pre,
                "DEFAULT_EQUITY_POST_W": self.wife_portfolio.equity_post,
                "DEFAULT_BOND_PRE_W": self.wife_portfolio.bond_pre,
                "DEFAULT_BOND_POST_W": self.wife_portfolio.bond_post,
                "DEFAULT_CASH_PRE_W": self.wife_portfolio.cash_pre,
                "DEFAULT_CASH_POST_W": self.wife_portfolio.cash_post,
                "DEFAULT_EQUITY_ROTH_W": self.wife_portfolio.equity_roth,
                "DEFAULT_BOND_ROTH_W": self.wife_portfolio.bond_roth,
                "DEFAULT_CASH_ROTH_W": self.wife_portfolio.cash_roth,

                "DEFAULT_HSA_CASH_W": self.wife_portfolio.hsa_cash,
                "DEFAULT_HSA_EQUITY_W": self.wife_portfolio.hsa_equity,
                "DEFAULT_HSA_BOND_W": self.wife_portfolio.hsa_bond,

                "DEFAULT_REAL_ESTATE_W": self.wife_portfolio.real_estate,
            })
        else:
            updated_values["DEFAULT_ENABLE_SECOND_PERSON"] = False

        updated_values.update({
            "DEFAULT_START_YEAR": int(self.simulation_settings["start_year"]),
            "DEFAULT_LONGEVITY_MODE": self.simulation_settings.get("longevity_mode", "fixed_years"),
            "DEFAULT_FIXED_YEARS": int(
                self.simulation_settings.get("fixed_years_to_simulate", DEFAULT_YEARS)
            ),
            "DEFAULT_YEARS": int(self.simulation_settings.get("years_to_simulate", DEFAULT_YEARS)),
            "DEFAULT_SIMULATIONS": int(self.simulation_settings.get("num_sims", DEFAULT_SIMULATIONS)),
            "DEFAULT_FUND_EXPENSE": float(self.simulation_settings.get("fund_expense", DEFAULT_FUND_EXPENSE)),
            "IRMAA_ENABLED": bool(self.simulation_controls.get("irmaa_enabled", False)),

            "INCLUDE_RMD": bool(self.simulation_controls["include_rmd"]),
            "QCD_SETTINGS": {
                person: dict(settings) for person, settings in self.qcd_settings.items()
            },

            "HISTORICAL_MAGI": dict(self.historical_magi),

            "SPECIAL_INCOME_STREAMS": [
                dict(stream)
                for stream in self.special_income_streams
            ],
            "ROTH_FLOWS": [
                dict(flow)
                for flow in self.roth_flows
            ],

            # Store dynamic expenses as a JSON array
            "EXPENSES": [
                {
                    "start_year": exp["start_year"],
                    "end_year": exp["end_year"],
                    "cost": exp["cost"],
                    "comment": exp["comment"],
                    "is_hsa_eligible": bool(exp.get("is_hsa_eligible", False))
                }
                for exp in getattr(self.expensesDict, "expenses", [])
            ],
            "STATE_OF_RESIDENCE": self.simulation_controls["state_of_residence"],
        })

        # Portfolio allocation, rebalancing and fund expense settings
        for name in self.PORTFOLIO_SETTINGS_DEFAULTS:
            updated_values["DEFAULT_" + name.upper()] = self.simulation_settings[name]

        # --- Ask user where to save ---
        file_path = filedialog.asksaveasfilename(
            title="Save Financial Data",
            initialdir=str(self._get_financial_data_initial_dir()),
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json")]
        )

        if not file_path:
            return  # user canceled

        # --- Save JSON to file ---
        try:
            save_financial_data_to_file(file_path, updated_values)
            self._remember_data_directory(file_path)
            messagebox.showinfo("Saved", "Financial data saved successfully.")
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save file:\n{e}")


def print_simulation_members(sim_obj):
    """
    Print all attributes and values of a Simulation object for debugging.
    """
    if sim_obj is None:
        print("Simulation object is None")
        return

    print("\n" + "="*60)
    print(f"Simulation object: {sim_obj}")
    print("="*60)

    # Print all instance variables
    print("\nInstance attributes:")
    for attr, value in vars(sim_obj).items():
        print(f"{attr:35} : {value}")

    # Print all class-level attributes (methods etc.)
    print("\nOther attributes (methods, class vars, etc.):")
    for attr in dir(sim_obj):
        if attr.startswith("__") and attr.endswith("__"):
            continue
        if attr not in vars(sim_obj):
            print(attr)

    print("="*60 + "\n")