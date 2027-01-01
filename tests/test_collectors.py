import argparse
import datetime as dt

import pytest

import holiday_collection
import trip_collection
import weather_collection  # noqa: F401  (a broken import fails the test run)


def test_month_range_crosses_year():
    months = trip_collection.month_range(dt.date(2023, 12, 1), dt.date(2024, 2, 1))
    assert months == [dt.date(2023, 12, 1), dt.date(2024, 1, 1), dt.date(2024, 2, 1)]


def test_parse_month_rejects_old_schema():
    with pytest.raises(argparse.ArgumentTypeError):
        trip_collection.parse_month("2021-01")


def test_year_range_rejects_reversed():
    with pytest.raises(ValueError):
        holiday_collection.year_range(2025, 2024)
