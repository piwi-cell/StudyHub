"""Rechenausdrücke aus Musterlösungen nachrechnen. Nur Zahlen, Namen und Grundfunktionen, nie `eval`."""

import ast
import math
import operator

MAX_LENGTH = 300
BINARY = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
FUNCTIONS = {"sqrt": math.sqrt, "exp": math.exp, "ln": math.log, "abs": abs, "min": min, "max": max,
             "round": lambda value, digits=0: round(value, int(digits))}


class CalcError(ValueError):
    pass


def _power(base: float, exponent: float) -> float:
    if abs(exponent) > 1000:
        raise CalcError("Exponent zu groß")
    result = float(base) ** float(exponent)
    if isinstance(result, complex):
        raise CalcError("Wurzel aus negativer Zahl")
    return result


def _node(node: ast.AST, names: dict[str, float]) -> float:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return float(node.value)
    if isinstance(node, ast.Name):
        if node.id not in names:
            raise CalcError(f"Unbekannter Name {node.id}")
        return names[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _node(node.operand, names)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        left, right = _node(node.left, names), _node(node.right, names)
        if isinstance(node.op, ast.Pow):
            return _power(left, right)
        if type(node.op) in BINARY:
            return BINARY[type(node.op)](left, right)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCTIONS
            and not node.keywords):
        return FUNCTIONS[node.func.id](*(_node(arg, names) for arg in node.args))
    raise CalcError("Erlaubt sind Zahlen, frühere Namen, + - * / ** und " + ", ".join(FUNCTIONS))


def value(expression: str, names: dict[str, float] | None = None) -> float:
    """Wert eines Ausdrucks wie `(erloes - kosten) / 1.19`. `names` enthält früher berechnete Werte."""
    if len(expression) > MAX_LENGTH:
        raise CalcError("Ausdruck zu lang")
    try:
        result = _node(ast.parse(expression.strip(), mode="eval").body, names or {})
    except CalcError:
        raise
    except ZeroDivisionError:
        raise CalcError("Division durch null") from None
    except (SyntaxError, ValueError, TypeError, OverflowError, RecursionError):
        raise CalcError("Ausdruck nicht berechenbar") from None
    if not math.isfinite(result):
        raise CalcError("Ergebnis ist keine endliche Zahl")
    return result
