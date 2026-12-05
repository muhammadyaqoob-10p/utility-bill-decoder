"""A safe arithmetic evaluator the answering model can call as a tool."""

from __future__ import annotations

import ast
import operator
from statistics import mean
from typing import Any

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_COMPARE = {
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}


def _count_if(values: list[float], op: str, threshold: float) -> int:
    fn = {">": operator.gt, ">=": operator.ge, "<": operator.lt, "<=": operator.le, "==": operator.eq}[op]
    return sum(1 for v in values if fn(v, threshold))


_FUNCS = {
    "sum": sum,
    "min": min,
    "max": max,
    "abs": abs,
    "round": round,
    "len": len,
    "avg": mean,
    "mean": mean,
    "count_if": _count_if,
}


class CalcError(ValueError):
    pass


def _eval(node: ast.AST) -> Any:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if (
        isinstance(node, ast.Constant)
        and isinstance(node.value, (int, float, str))
        and not isinstance(node.value, bool)
    ):
        return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval(e) for e in node.elts]
    if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
        left, right = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 10:
            raise CalcError("exponent too large")
        return _BINOPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY:
        return _UNARY[type(node.op)](_eval(node.operand))
    if isinstance(node, ast.Compare) and len(node.ops) == 1 and type(node.ops[0]) in _COMPARE:
        return _COMPARE[type(node.ops[0])](_eval(node.left), _eval(node.comparators[0]))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in _FUNCS and not node.keywords:
        return _FUNCS[node.func.id](*[_eval(a) for a in node.args])
    raise CalcError(f"unsupported expression element: {type(node).__name__}")


def calculate(expression: str) -> float | int | bool:
    """Evaluate e.g. '569.62 / 3430.24 * 100' or 'count_if([239, 203, 151], ">", 200)'."""
    if len(expression) > 2000:
        raise CalcError("expression too long")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise CalcError(f"invalid expression: {exc.msg}") from exc
    try:
        result = _eval(tree)
    except ZeroDivisionError as exc:
        raise CalcError("division by zero") from exc
    except (TypeError, ValueError) as exc:
        raise CalcError(str(exc)) from exc
    if isinstance(result, float):
        result = round(result, 6)
        if result.is_integer():
            result = int(result)
    return result


TOOL_DEFINITION = {
    "name": "calculate",
    "description": (
        "Evaluate an arithmetic expression exactly. Use it for every sum, difference, average, "
        "percentage, count or estimate. Supports + - * / // % **, parentheses, comparisons, lists "
        "like [239, 203, 151], and the functions sum, min, max, abs, round, len, avg, "
        "count_if(list, op, threshold) where op is one of '>', '>=', '<', '<=', '=='. "
        "Example: 'round(569.62 / 3430.24 * 100, 1)'."
    ),
    "strict": True,
    "input_schema": {
        "type": "object",
        "properties": {"expression": {"type": "string", "description": "The expression to evaluate"}},
        "required": ["expression"],
        "additionalProperties": False,
    },
}
