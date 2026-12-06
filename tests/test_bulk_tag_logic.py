from __future__ import annotations

from trustgrid.services.column_match import match_columns as _match_columns, parse_fqn as _parse_fqn


def _cols(*names):
    return [{"name": n, "type": "string"} for n in names]


def test_parse_fqn_three_parts():
    assert _parse_fqn("cat.sch.tbl") == ("cat", "sch", "tbl")


def test_parse_fqn_partial():
    assert _parse_fqn("only_table") == ("only_table", "", "")
    assert _parse_fqn("") == ("", "", "")


def test_match_literal_case_insensitive():
    cols = _cols("CustomerId", "name", "Email")
    assert _match_columns(cols, "customerid", use_regex=False) == ["CustomerId"]
    assert _match_columns(cols, "name", use_regex=False) == ["name"]


def test_match_regex_id_pattern():
    cols = _cols("customer_id", "order_id", "name")
    out = _match_columns(cols, ".*_id$", use_regex=True)
    assert set(out) == {"customer_id", "order_id"}


def test_match_regex_invalid_returns_empty():
    cols = _cols("a", "b")
    assert _match_columns(cols, "[unclosed", use_regex=True) == []


def test_match_empty_pattern():
    cols = _cols("a")
    assert _match_columns(cols, "", use_regex=False) == []
