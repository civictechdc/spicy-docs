"""Native repeated values and exact money pass source declarations unchanged."""

from decimal import Decimal

import pytest

from spicy_docs.schemas.native_types import is_value_of, parse_type
from spicy_docs.schemas.tables import TableContractError, table_contract


def contract(kind):
    return table_contract(
        "native_example",
        grain="One native example.",
        identity=("id",),
        version_column=None,
        columns={"id": "Stable key.", "values": "Native values."},
        types={"values": kind},
    )


@pytest.mark.parametrize(
    "kind,value",
    [
        ("INTEGER[]", [2024, None, 2024]),
        ("VARCHAR[]", ["x", None, "x"]),
        ("STRUCT(name VARCHAR, cycles INTEGER[])[]", [{"name": "x", "cycles": [2024, None]}, None]),
        ("DECIMAL(20,2)", Decimal("9999999999999999.99")),
        ('STRUCT("source label" VARCHAR, amount DECIMAL(20,2))', {"source label": None, "amount": Decimal("1.20")}),
    ],
)
def test_native_acceptance(kind, value):
    row = {"id": "one", "values": value}
    assert contract(kind).checked(row) is row


@pytest.mark.parametrize(
    "kind,value",
    [
        ("INTEGER[]", "[2024]"),
        ("INTEGER[]", [True]),
        ("STRUCT(name VARCHAR)[]", [{"name": "x", "extra": "silently dropped?"}]),
        ("DECIMAL(20,2)", 0.1),
        ("DECIMAL(20,2)", Decimal("0.001")),
        ("DECIMAL(3,2)", Decimal("99.99")),
    ],
)
def test_native_refusal(kind, value):
    with pytest.raises(TableContractError):
        contract(kind).checked({"id": "one", "values": value})


@pytest.mark.parametrize(
    "kind", ["INTEGER);DROP TABLE x", "STRUCT(x VARCHAR,x BIGINT)", "DECIMAL(39,2)", "DECIMAL(2,3)"]
)
def test_invalid_grammar(kind):
    with pytest.raises((ValueError, TableContractError)):
        contract(kind)


def test_literal_precision_and_struct_shape():
    assert is_value_of("DECIMAL(4,2)", Decimal("1.2300"))
    assert not is_value_of("DECIMAL(4,2)", Decimal("1.2301"))
    assert not is_value_of("STRUCT(x VARCHAR)", {})
    assert parse_type("INTEGER[][]") == ("LIST", ("LIST", ("INTEGER",)))
