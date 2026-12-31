# test_run_sim_summary.py

from __future__ import annotations

from typing import Any, Dict


class DummySimConfig:
    pass


class DummyPerson:
    pass


class DummyPortfolio:
    pass


class DummyExpenses:
    pass


def _fake_pipeline_result() -> Dict[str, Any]:
    return {
        "summary_results": {"year": [0, 1], "net_income": [100, 110]},
    }


def test_run_sim_summary_calls_pipeline_and_creates_dialog(monkeypatch):
    """
    Verifies:
      - run_pipeline called with force_num_sims=1
      - SummaryDialog instantiated with (summary_results, husband, wife, sim_config, title="Simulation Summary")
      - returns summary_results
    """
    from src.warpsimlab.sim import run_sim_summary as mod

    captured = {
        "pipeline_kwargs": None,
        "dialog_args": None,
        "dialog_kwargs": None,
    }

    def fake_run_pipeline(*args, **kwargs):
        captured["pipeline_kwargs"] = kwargs
        return _fake_pipeline_result()

    class FakeSummaryDialog:
        def __init__(self, *args, **kwargs):
            captured["dialog_args"] = args
            captured["dialog_kwargs"] = kwargs

    monkeypatch.setattr(mod, "run_pipeline", fake_run_pipeline, raising=True)
    monkeypatch.setattr(mod, "SummaryDialog", FakeSummaryDialog, raising=True)

    sim_config = DummySimConfig()
    husband = DummyPerson()
    wife = DummyPerson()

    result = mod.run_sim_summary(DummyPortfolio(), DummyPortfolio(), husband, wife, DummyExpenses(), sim_config)

    assert captured["pipeline_kwargs"] is not None
    assert captured["pipeline_kwargs"].get("force_num_sims") == 1

    assert captured["dialog_args"] is not None
    # Expected positional args: (summary_results, husband, wife, sim_config)
    assert captured["dialog_args"][0] == _fake_pipeline_result()["summary_results"]
    assert captured["dialog_args"][1] is husband
    assert captured["dialog_args"][2] is wife
    assert captured["dialog_args"][3] is sim_config
    assert captured["dialog_kwargs"] == {"title": "Simulation Summary", "root": None}

    assert result == _fake_pipeline_result()["summary_results"]
