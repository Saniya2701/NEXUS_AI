import ast
import re
from decimal import Context, Decimal, DecimalException, DivisionByZero, localcontext

from mcp_server.tools.errors import ToolInputError

MAX_EXPRESSION_LENGTH = 200
MAX_EXPONENT = 1000
PERCENT_FUNCTION = "percent"

WORD_OPERATORS = (
    (r"\bmultiplied\s+by\b", "*"),
    (r"\bdivided\s+by\b", "/"),
    (r"\bplus\b", "+"),
    (r"\bminus\b", "-"),
    (r"\btimes\b", "*"),
)


def normalize_expression(expression: str) -> str:
    text = expression.strip().lower().rstrip("=?. ")
    for pattern, symbol in WORD_OPERATORS:
        text = re.sub(pattern, symbol, text)
    text = text.replace("×", "*").replace("÷", "/").replace("−", "-").replace("^", "**")
    text = re.sub(r"(?<=\d),(?=\d{2,3}\b)", "", text)
    text = re.sub(r"(?<=[\d\)])\s*x\s*(?=[\d\(])", "*", text)
    text = re.sub(r"(\d+(?:\.\d+)?)\s*(?:%|\bpercent\b)\s*of\b", rf"{PERCENT_FUNCTION}(\1) *", text)
    text = re.sub(r"(\d+(?:\.\d+)?)\s*(?:%|\bpercent\b)", rf"{PERCENT_FUNCTION}(\1)", text)
    return text.strip()


def _is_percent(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == PERCENT_FUNCTION
        and len(node.args) == 1
        and not node.keywords
    )


def _evaluate(node: ast.AST, source: str) -> Decimal:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(ast.get_source_segment(source, node))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _evaluate(node.operand, source)
        return -value if isinstance(node.op, ast.USub) else +value
    if _is_percent(node):
        return _evaluate(node.args[0], source) / Decimal(100)
    if isinstance(node, ast.BinOp):
        return _evaluate_binary(node, source)
    raise ToolInputError("Only numbers, + - * / ^, percentages and parentheses are supported.")


def _evaluate_binary(node: ast.BinOp, source: str) -> Decimal:
    left = _evaluate(node.left, source)
    right = _evaluate(node.right, source)
    if isinstance(node.op, (ast.Add, ast.Sub)):
        if _is_percent(node.right) and not _is_percent(node.left):
            right = left * right
        return left + right if isinstance(node.op, ast.Add) else left - right
    if isinstance(node.op, ast.Mult):
        return left * right
    if isinstance(node.op, (ast.Div, ast.FloorDiv)):
        if right == 0:
            raise ToolInputError("Division by zero is not allowed.")
        return left / right if isinstance(node.op, ast.Div) else left // right
    if isinstance(node.op, ast.Pow):
        if abs(right) > MAX_EXPONENT:
            raise ToolInputError(f"Exponents larger than {MAX_EXPONENT} are not supported.")
        return left ** right
    raise ToolInputError("Unsupported operator.")


def format_number(value: Decimal) -> str:
    if value == 0:
        return "0"
    if abs(value.adjusted()) > 30:
        return f"{value:.12E}"
    text = f"{value:f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


def calculate(expression: str) -> dict[str, str]:
    if not expression or not expression.strip():
        raise ToolInputError("The expression is empty.")
    if len(expression) > MAX_EXPRESSION_LENGTH:
        raise ToolInputError(f"The expression is longer than {MAX_EXPRESSION_LENGTH} characters.")
    normalized = normalize_expression(expression)
    try:
        tree = ast.parse(normalized, mode="eval")
        with localcontext(Context(prec=28)) as context:
            context.traps[DivisionByZero] = True
            value = +_evaluate(tree.body, normalized)
    except ToolInputError:
        raise
    except (SyntaxError, RecursionError) as error:
        raise ToolInputError(f"'{expression}' is not a valid mathematical expression.") from error
    except (DecimalException, ArithmeticError, ValueError) as error:
        raise ToolInputError("The calculation is undefined or too large to compute.") from error
    if not value.is_finite():
        raise ToolInputError("The result is not a finite number.")
    readable = re.sub(rf"{PERCENT_FUNCTION}\(([\d.]+)\)", r"\1%", normalized)
    return {"expression": expression.strip(), "interpreted_as": readable, "result": format_number(value)}
