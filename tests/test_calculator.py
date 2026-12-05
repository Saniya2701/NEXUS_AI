import pytest

from mcp_server.tools.calculator import calculate
from mcp_server.tools.errors import ToolInputError


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("2 + 3", "5"),
        ("10 - 4", "6"),
        ("6 * 7", "42"),
        ("20 / 8", "2.5"),
        ("(2 + 3) * 4", "20"),
        ("15% of 25000", "3750"),
        ("20 percent of 5000", "1000"),
        ("200 + 10%", "220"),
        ("100 - 15%", "85"),
        ("50%", "0.5"),
        ("0.1 + 0.2", "0.3"),
        ("25,000 * 2", "50000"),
        ("2^10", "1024"),
        ("-5 + 2", "-3"),
        ("10 divided by 4", "2.5"),
        ("50 x 4", "200"),
    ],
)
def test_expressions(expression, expected):
    assert calculate(expression)["result"] == expected


def test_division_by_zero():
    with pytest.raises(ToolInputError, match="Division by zero"):
        calculate("10 / (5 - 5)")


@pytest.mark.parametrize(
    "expression",
    ["", "   ", "__import__('os').system('ls')", "open('x')", "a + 1", "2 +", "[1, 2]", "True + 1",
     "9**99999", "(9**999)**999**9", "1" * 300, "percent(1, 2)", "5 % 3 3"],
)
def test_invalid_or_unsafe_expressions_are_rejected(expression):
    with pytest.raises(ToolInputError):
        calculate(expression)
