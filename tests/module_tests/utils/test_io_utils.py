# test_io_utils.py

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

import numpy as np

from src.warpsimlab.utils.io_utils import (
    get_data_file_path,
    load_financial_data_from_json,
    load_historical_asset_returns_json,
    load_historical_inflation_json,
    save_financial_data_to_file,
)


def test_load_financial_data_valid_json(tmp_path):
    file = tmp_path / "data.json"
    data = {"a": 1, "b": 2}

    file.write_text(json.dumps(data))

    result = load_financial_data_from_json(file)

    assert result == data


def test_load_financial_data_missing_file_returns_none(tmp_path):
    missing = tmp_path / "missing.json"

    result = load_financial_data_from_json(missing)

    assert result is None


def test_save_financial_data_to_file(tmp_path):
    file = tmp_path / "out.json"

    data = {"x": 123}

    save_financial_data_to_file(file, data)

    loaded = json.loads(file.read_text())

    assert loaded == data


def _write_dataset(path, rows):
    metadata = {"title": "test", "units": "percent"}
    path.write_text(json.dumps({"metadata": metadata, "data": rows}), encoding="utf-8")
    return metadata


def test_asset_return_json_converts_percent_to_decimal_and_keeps_missing_as_nan(tmp_path):
    # The legacy CSV loaders and load_market_data were replaced by JSON datasets in 4.7.0.
    path = tmp_path / "returns.json"
    metadata = _write_dataset(path, [[2024, 10.0, -5.0, 2.0, None], [2025, -20.0, 4.0, 1.0, 3.5]])

    result = load_historical_asset_returns_json(str(path))

    np.testing.assert_array_equal(result["years"], [2024, 2025])
    assert result["years"].dtype.kind == "i"
    np.testing.assert_allclose(result["eq"], [0.10, -0.20], rtol=0, atol=1e-15)
    np.testing.assert_allclose(result["bd"], [-0.05, 0.04], rtol=0, atol=1e-15)
    np.testing.assert_allclose(result["cs"], [0.02, 0.01], rtol=0, atol=1e-15)
    assert np.isnan(result["re"][0])
    assert result["re"][1] == pytest.approx(0.035, abs=1e-15)
    assert result["num_years"] == 2
    assert result["metadata"] == metadata
    assert result["file_path"] == str(path)


def test_inflation_json_converts_percent_to_decimal(tmp_path):
    path = tmp_path / "inflation.json"
    _write_dataset(path, [[2024, 5.0], [2025, -2.0]])

    result = load_historical_inflation_json(str(path))

    np.testing.assert_array_equal(result["years"], [2024, 2025])
    np.testing.assert_allclose(result["inflation"], [0.05, -0.02], rtol=0, atol=1e-15)
    assert result["num_years"] == 2


def test_default_historical_datasets_load_from_data_files():
    returns = load_historical_asset_returns_json()
    inflation = load_historical_inflation_json()

    assert returns["file_path"] == get_data_file_path("us_asset_returns.json")
    assert inflation["file_path"] == get_data_file_path("us_inflation.json")
    np.testing.assert_array_equal(returns["years"], inflation["years"])
    for filename, loaded, width in (
        ("us_asset_returns.json", returns, 5), ("us_inflation.json", inflation, 2),
    ):
        dataset = json.loads(Path(loaded["file_path"]).read_text(encoding="utf-8"))
        rows = dataset["data"]
        metadata = dataset["metadata"]
        assert rows, filename
        assert all(len(row) == width and type(row[0]) is int for row in rows), filename
        years = [row[0] for row in rows]
        assert years == list(range(years[0], years[-1] + 1)), filename
        assert (years[0], years[-1], len(years)) == (
            metadata["first_year"], metadata["last_year"], metadata["observations"],
        ), filename
        assert loaded["num_years"] == len(years), filename
        np.testing.assert_array_equal(loaded["years"], years)
    assert returns["num_years"] == 154


def test_get_data_file_path_uses_package_data_or_bundle(monkeypatch, tmp_path):
    from src.warpsimlab.utils import io_utils as mod

    expected = Path(mod.__file__).resolve().parents[1] / "dataFiles" / "file.json"
    assert Path(get_data_file_path("file.json")).resolve() == expected
    monkeypatch.setattr(mod.sys, "_MEIPASS", str(tmp_path), raising=False)
    assert Path(get_data_file_path("file.json")) == tmp_path / "dataFiles" / "file.json"


def test_load_financial_json_decode_error(tmp_path, capsys):
    path = tmp_path / "bad.json"
    path.write_text("{")
    assert load_financial_data_from_json(path) is None
    assert "JSON decode error" in capsys.readouterr().out

