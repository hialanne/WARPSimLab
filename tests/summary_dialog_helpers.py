"""Read the Simulation Summary tabs without a display.

The production tab builders run unchanged against recording widgets. Values are returned by row label and displayed
column, so tests do not depend on the order in which widgets are created.
"""

from types import SimpleNamespace

from src.warpsimlab.outputDialogs.summaryDialog import (
    summaryCashFlow, summaryDialog, summaryIncome, summaryOverview, summaryPortfolio, summaryTaxes)


FONTS = dict(_report_header_font="header", _report_body_font="body", _report_body_bold_font="bold")


class RecordingWidget:
    """The parts of a ttk Frame, Label, Separator or Notebook that the tab builders use."""

    def __init__(self, parent=None, **options):
        self.options = options
        self.children = []
        self.placement = None
        self.bindings = {}
        self.tabs = {}
        if parent is not None:
            parent.children.append(self)

    def add(self, frame, text):
        self.tabs[text] = frame

    def grid(self, **placement):
        assert self.placement is None
        self.placement = placement

    def pack(self, **placement):
        assert self.placement is None
        self.placement = placement

    def configure(self, **options):
        self.options.update(options)

    def columnconfigure(self, column, **options):
        pass

    def bind(self, event, callback):
        self.bindings[event] = callback


RECORDING_TTK = SimpleNamespace(Frame=RecordingWidget, Label=RecordingWidget, Separator=RecordingWidget, Notebook=RecordingWidget)


def dollars(text):
    """Convert displayed whole dollars, such as $1,234 or $-1,234, to an integer."""
    assert text.startswith("$"), text
    return int(text[1:].replace(",", ""))


def make_dialog(results, husband, wife, sim_config):
    """A SummaryDialog with its real year selection and headers, but no window."""
    dialog = summaryDialog.SummaryDialog.__new__(summaryDialog.SummaryDialog)
    vars(dialog).update(results=results, husband=husband, wife=wife, sim_config=sim_config, **FONTS)
    dialog._set_display_years()
    return dialog


def build_tab(monkeypatch, build, dialog):
    """Run one production tab builder and return its recorded frame."""
    for module in (summaryCashFlow, summaryDialog, summaryIncome, summaryOverview, summaryPortfolio, summaryTaxes):
        monkeypatch.setattr(module, "ttk", RECORDING_TTK)
    return build(dialog, RecordingWidget())


def grid_rows(tab):
    """Return cell widgets by row label for a tab with a label column followed by one column per displayed year."""
    rows = {}
    for cell in tab.children:
        placement = cell.placement
        if placement["row"] == 0 or "columnspan" in placement:
            continue
        rows.setdefault(placement["row"], {})[placement["column"]] = cell
    labeled = {}
    for cells in rows.values():
        label = cells.pop(0).options["text"]
        assert label not in labeled, label
        assert list(cells) == list(range(1, len(cells) + 1)), label
        labeled[label] = list(cells.values())
    return labeled


def grid_texts(tab):
    """Return displayed texts by row label."""
    texts = {}
    for label, cells in grid_rows(tab).items():
        texts[label] = [cell.options["text"] for cell in cells]
    return texts


def headers(tab):
    """Return each displayed year heading on one line, in column order."""
    cells = sorted((cell.placement["column"], cell.options["text"]) for cell in tab.children if cell.placement["row"] == 0)
    assert cells[0] == (0, "")
    return [text.replace("\n", " ") for _, text in cells[1:]]


def notes(tab):
    """Return the text of every label that spans the tab."""
    return "\n".join(cell.options["text"] for cell in tab.children if "columnspan" in cell.placement and "text" in cell.options)


def lines(frame):
    """Return values by label for a frame of packed "Label: value" lines, without its headings."""
    values = {}
    for widget in frame.children:
        label, separator, value = widget.options.get("text", "").partition(":")
        if separator:
            assert label not in values, label
            values[label] = value.strip()
    return values


def portfolio_sections(tab):
    """Return the three Portfolio columns with their title, displayed years and values by label."""
    sections = []
    for frame in tab.children[:3]:
        texts = [widget.options["text"] for widget in frame.children if "text" in widget.options]
        balance = next(text for text in texts if text.startswith("Portfolio Value in "))
        activity = next(text for text in texts if text.startswith("Annual Portfolio Activity"))
        activity_year = None
        if "(" in activity:
            activity_year = int(activity.partition("(")[2].rstrip(")"))
        sections.append(SimpleNamespace(title=texts[0], balance_year=int(balance.rpartition(" ")[2]), activity_year=activity_year,
                                        rows=lines(frame)))
    return sections


def read_summary_tabs(monkeypatch, results, husband, wife, sim_config):
    """Build all five tabs and return what they display."""
    dialog = make_dialog(results, husband, wife, sim_config)
    income = build_tab(monkeypatch, summaryIncome.build_income_tab, dialog)
    cash = build_tab(monkeypatch, summaryCashFlow.build_cash_flow_tab, dialog)
    taxes = build_tab(monkeypatch, summaryTaxes.build_taxes_tab, dialog)
    portfolio = build_tab(monkeypatch, summaryPortfolio.build_portfolio_tab, dialog)
    overview = build_tab(monkeypatch, summaryOverview.build_summary_tab, dialog)
    assert headers(income) == headers(cash) == headers(taxes)
    years = []
    if dialog._get_display_indices():
        years = [int(text.rpartition("(")[2].rstrip(")")) for text in headers(income)]
    return SimpleNamespace(years=years, headers=headers(income), income=grid_texts(income), cash=grid_texts(cash), taxes=grid_texts(taxes),
                           cash_notes=notes(cash), portfolio=portfolio_sections(portfolio), summary=lines(overview.children[0]))
