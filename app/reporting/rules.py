"""
Safe rule engine for alert / insight conditions.

conditions are tiny expressions from yaml ("consecutive_payment_failures >= 3 and mrr_usd > 0").
they are parsed with `ast` and walked by an allow-list evaluator: no eval(), no calls, no attributes.
a missing / null value makes a comparison false instead of raising.
"""

import ast
import math
import operator
import string
from typing import Any, Iterable, Optional

_CMP = {
    ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt, ast.LtE: operator.le,
    ast.Gt: operator.gt, ast.GtE: operator.ge,
}
_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


class RuleError(ValueError):
    pass


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, float) and math.isnan(value):
        return None
    try:
        import pandas as pd

        if value is pd.NaT or value is pd.NA:
            return None
    except ImportError:  # pragma: no cover
        pass
    return value


def compile_expr(expr: str) -> ast.Expression:
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise RuleError(f"invalid expression {expr!r}: {exc}") from exc

    allowed = (
        ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.Compare, ast.Name, ast.Load, ast.Constant, ast.UnaryOp,
        ast.Not, ast.USub, ast.UAdd, ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Eq, ast.NotEq, ast.Lt,
        ast.LtE, ast.Gt, ast.GtE, ast.Is, ast.IsNot, ast.In, ast.NotIn, ast.List, ast.Tuple,
    )
    for node in ast.walk(tree):
        if not isinstance(node, allowed):
            raise RuleError(f"{type(node).__name__} is not allowed in rule expressions: {expr!r}")
    return tree


def names_in(tree: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and n.id not in ("True", "False", "None")}


def evaluate(node: ast.AST, ctx: dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return evaluate(node.body, ctx)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return _clean(ctx.get(node.id))
    if isinstance(node, (ast.List, ast.Tuple)):
        return [evaluate(e, ctx) for e in node.elts]
    if isinstance(node, ast.UnaryOp):
        v = evaluate(node.operand, ctx)
        if isinstance(node.op, ast.Not):
            return not v
        if v is None:
            return None
        return -v if isinstance(node.op, ast.USub) else +v
    if isinstance(node, ast.BinOp):
        a, b = evaluate(node.left, ctx), evaluate(node.right, ctx)
        if a is None or b is None:
            return None
        try:
            return _BIN[type(node.op)](a, b)
        except ZeroDivisionError:
            return None
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            return all(bool(evaluate(v, ctx)) for v in node.values)
        return any(bool(evaluate(v, ctx)) for v in node.values)
    if isinstance(node, ast.Compare):
        left = evaluate(node.left, ctx)
        for op, comparator in zip(node.ops, node.comparators):
            right = evaluate(comparator, ctx)
            if isinstance(op, ast.Is):
                ok = left is right
            elif isinstance(op, ast.IsNot):
                ok = left is not right
            elif left is None or right is None:
                return False
            elif isinstance(op, ast.In):
                ok = left in right
            elif isinstance(op, ast.NotIn):
                ok = left not in right
            else:
                try:
                    ok = _CMP[type(op)](left, right)
                except TypeError:
                    return False
            if not ok:
                return False
            left = right
        return True
    raise RuleError(f"cannot evaluate {type(node).__name__}")


class _SafeFormatter(string.Formatter):
    """{field:.0f} that never raises: missing / null -> 'n/a'."""

    def get_value(self, key, args, kwargs):
        return _clean(kwargs.get(key)) if isinstance(key, str) else None

    def format_field(self, value, format_spec):
        if value is None:
            return "n/a"
        try:
            return format(value, format_spec)
        except (ValueError, TypeError):
            return str(value)


_formatter = _SafeFormatter()


def render(template: str, ctx: dict[str, Any]) -> str:
    try:
        return _formatter.vformat(template, (), ctx)
    except (KeyError, IndexError, ValueError):
        return template
