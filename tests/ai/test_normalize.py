import pytest

from agent.ai import normalize as n


@pytest.mark.parametrize("raw,expected", [
    ("MC#774-502", "774502"), ("948210", "948210"), ("mc 690 412", "690412"),
    ("no digits", None), ("123456789", None), (None, None),
])
def test_normalize_mc(raw, expected):
    assert n.normalize_mc(raw) == expected


@pytest.mark.parametrize("raw,expected", [
    ("ld8848", "LD-8848"), ("LD 8848", "LD-8848"), ("LD-8848", "LD-8848"), ("Load #LD-8842", "LD-8842"),
    ("8848", None), (None, None),
])
def test_normalize_load_id(raw, expected):
    assert n.normalize_load_id(raw) == expected


def test_load_ids_in_dedupes_in_order():
    assert n.load_ids_in("LD-8851 and ld 8849, also LD-8851") == ["LD-8851", "LD-8849"]


@pytest.mark.parametrize("raw,expected", [
    ("$2,150", 2150.0), ("2.7k", 2700.0), ("1250", 1250.0), ("$1.85/mi x 1,050 mi", 1942.5),
    ("$3,100 for the run", 3100.0), ("", None), ("no money here", None),
    ("We can cover LD-8842 for $2,300 all in.", 2300.0), ("Can do LD-8851 for 1250", 1250.0),
    ("MC 948210, $1,500", 1500.0), ("LD-8851 only", None),
])
def test_parse_amount(raw, expected):
    assert n.parse_amount(raw) == expected


def test_amounts_close():
    assert n.amounts_close(1942.5, 1942.0)
    assert not n.amounts_close(1942.5, 1940.0)
    assert n.amounts_close(None, None)
    assert not n.amounts_close(None, 5)
