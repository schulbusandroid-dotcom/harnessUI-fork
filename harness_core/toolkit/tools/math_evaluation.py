"""
toolkit/tools/math_evaluation.py — Safe arithmetic evaluator tool.

Uses Python's ast module to evaluate numeric expressions without calling eval()
on arbitrary code. Only numeric literals, basic arithmetic operators, and a
small set of safe names (pi, e, abs, round, min, max) are allowed.
"""
from __future__ import annotations
import ast
import math
import operator as op

from harness_core.toolkit.base_tool import BaseTool
from harness_core.toolkit.permission import PermissionLevel
from harness_core.toolkit.tool_result import ToolResult

_SAFE_NAMES = {
    "pi": math.pi,
    "e": math.e,
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "sqrt": math.sqrt,
    "pow": math.pow,
}

_BINARY_OPS = {
    ast.Add:  op.add,
    ast.Sub:  op.sub,
    ast.Mult: op.mul,
    ast.Div:  op.truediv,
    ast.Mod:  op.mod,
    ast.Pow:  op.pow,
    ast.FloorDiv: op.floordiv,
}

_UNARY_OPS = {
    ast.USub: op.neg,
    ast.UAdd: op.pos,
}


def _eval_node(node):
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in _SAFE_NAMES:
            return _SAFE_NAMES[node.id]
        raise ValueError(f"Unknown name: '{node.id}'")
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY_OPS:
        left  = _eval_node(node.left)
        right = _eval_node(node.right)
        return _BINARY_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    if isinstance(node, ast.Call):
        func = _eval_node(node.func)
        if not callable(func):
            raise ValueError("Not callable")
        args = [_eval_node(a) for a in node.args]
        if node.keywords:
            raise ValueError("Keyword arguments are not allowed")
        return func(*args)
    raise ValueError(f"Unsupported expression type: {type(node).__name__}")


class MathEvaluationTool(BaseTool):
    name        = "math_evaluate"
    description = "Evaluates a safe arithmetic expression and returns the numeric result."
    parameters_schema = {
        "expression": {
            "type": "string",
            "description": "Arithmetic expression to evaluate, e.g. '2 + 3 * 4' or 'sqrt(16)'.",
        },
    }
    default_permission = PermissionLevel.ALWAYS_ALLOW

    def permission_detail(self, args: dict) -> str:
        return f"Expression: {args.get('expression', '')}"

    def run(self, args: dict) -> ToolResult:
        expression = args.get("expression", "").strip()
        if not expression:
            return ToolResult.fail("No expression provided.")
        try:
            tree = ast.parse(expression, mode="eval")
        except SyntaxError as exc:
            return ToolResult.fail(f"Syntax error: {exc}")
        try:
            result = _eval_node(tree)
        except (ValueError, TypeError, ZeroDivisionError) as exc:
            return ToolResult.fail(f"Evaluation error: {exc}")
        return ToolResult.ok(str(result))
