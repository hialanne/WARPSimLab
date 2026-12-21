from types import SimpleNamespace
from unittest.mock import Mock

import matplotlib
matplotlib.use("Agg")

import pytest
import tkinter as tk

from src.warpsimlab.plots import plotUtils
from src.warpsimlab.plots.plotUtils import center_plot_window_on_main


def test_center_uses_main_window_position_and_both_sizes():
    root, window = Mock(), Mock()
    root.winfo_rootx.return_value = 100
    root.winfo_rooty.return_value = 200
    root.winfo_width.return_value = 1000
    root.winfo_height.return_value = 800
    window.winfo_width.return_value = 400
    window.winfo_height.return_value = 300
    fig = SimpleNamespace(canvas=SimpleNamespace(manager=SimpleNamespace(window=window)))
    center_plot_window_on_main(fig, root)
    window.geometry.assert_called_once_with("+400+450")


@pytest.mark.parametrize("error", [tk.TclError("closed"), AttributeError("no geometry")])
def test_missing_or_destroyed_window_is_safe(error):
    fig = SimpleNamespace(canvas=SimpleNamespace(manager=None))
    center_plot_window_on_main(fig, None)
    root = Mock()
    root.update_idletasks.side_effect = error
    window = Mock()
    fig.canvas.manager = SimpleNamespace(window=window)
    center_plot_window_on_main(fig, root)
    window.geometry.assert_not_called()


@pytest.mark.parametrize("timing", [False, True])
def test_show_interactive_plot_draws_shows_and_centers_in_order(monkeypatch, capsys, timing):
    events = []
    root = object()
    monkeypatch.setattr(plotUtils, "TIME_PLOTTING", timing)
    monkeypatch.setattr(plotUtils.plt, "show", lambda **kwargs: events.append(("show", kwargs)))
    monkeypatch.setattr(plotUtils, "center_plot_window_on_main", lambda fig, main: events.append(("center", fig, main)))

    def draw_example(ax, value, *, label):
        events.append(("draw", ax.figure, value, label))

    try:
        plotUtils.show_interactive_plot(root, (5, 3), draw_example, 42, label="example")
        fig = plotUtils.plt.gcf()
        assert tuple(fig.get_size_inches()) == (5, 3)
        # A nonblocking show keeps the main window responsive.
        assert events == [("draw", fig, 42, "example"), ("show", {"block": False}), ("center", fig, root)]
        assert ("Total plotting" in capsys.readouterr().out) is timing
    finally:
        plotUtils.plt.close("all")
