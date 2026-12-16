"""Frozen exploratory coding tasks; independent restricted-AST evaluator.

No generated Python is imported, compiled, exec'd or eval'd.
This is deliberately NOT a general Python runtime or a full coding benchmark.
"""
import ast
import itertools
import json
import operator
from pathlib import Path
import stat
import unittest

TASKS = {
    "B01": {
        "prompt": "Fix clamp(value, low, high) in limits.py. Return low when value is below low, high when value is above high, otherwise value. Inputs are integers with low <= high. Use a single return expression (conditional expressions or min/max are allowed). Only modify limits.py.",
        "files": {"limits.py": "def clamp(value, low, high):\n    return max(low, value)\n"},
    },
    "B02": {
        "prompt": "Implement shipping_cost(weight, express) in shipping.py. For integer weight 0..20: base cost 50 plus 10 per unit above 2; add 40 if express is true. Return an integer. Use a single return expression. Only modify shipping.py.",
        "files": {"shipping.py": "def shipping_cost(weight, express):\n    return 0\n"},
    },
    "B03": {
        "prompt": "Implement both functions in pricing.py and rewards.py. discounted(price, percent) returns price minus floor(price * percent / 100) for integer price 0..1000 and percent 0..100. points(net_price, member) returns floor(net_price / 10), doubled for members. Use a single return expression in each file. Only modify these two files.",
        "files": {"pricing.py": "def discounted(price, percent):\n    return price\n",
                  "rewards.py": "def points(net_price, member):\n    return 0\n"},
    },
}

# Immutable independent oracles, outside the agent workspace.
def cases(task):
    if task == "B01":
        yield "limits.py", "clamp", ("value", "low", "high"), [
            ((v, lo, hi), lo if v < lo else hi if v > hi else v)
            for v, lo, hi in itertools.product(range(-9, 10), range(-4, 5), range(-4, 5)) if lo <= hi]
    elif task == "B02":
        yield "shipping.py", "shipping_cost", ("weight", "express"), [
            ((w, e), 50 + 10 * max(0, w - 2) + (40 if e else 0))
            for w, e in itertools.product(range(21), (False, True))]
    elif task == "B03":
        yield "pricing.py", "discounted", ("price", "percent"), [
            ((p, d), p - (p * d // 100))
            for p, d in itertools.product((0, 1, 9, 10, 19, 99, 100, 101, 333, 999, 1000),
                                          (0, 1, 7, 25, 50, 99, 100))]
        yield "rewards.py", "points", ("net_price", "member"), [
            ((p, m), (p // 10) * (2 if m else 1))
            for p, m in itertools.product((0, 1, 9, 10, 11, 19, 20, 99, 100, 999, 1000), (False, True))]
    else:
        raise ValueError("unknown task")


BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
       ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod}
CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
       ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}
FUN = {"min": min, "max": max, "abs": abs}
BOUND = 10**9


def bounded(value):
    if type(value) not in (int, bool) or abs(value) > BOUND:
        raise ValueError("restricted value")
    return value


def expression(node, env):
    if isinstance(node, ast.Constant):
        return bounded(node.value)
    if isinstance(node, ast.Name) and node.id in env:
        return env[node.id]
    if isinstance(node, ast.BinOp) and type(node.op) in BIN:
        return bounded(BIN[type(node.op)](expression(node.left, env), expression(node.right, env)))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd, ast.Not)):
        v = expression(node.operand, env)
        return bounded(-v if isinstance(node.op, ast.USub) else +v if isinstance(node.op, ast.UAdd) else not v)
    if isinstance(node, ast.IfExp):
        return expression(node.body if expression(node.test, env) else node.orelse, env)
    if isinstance(node, ast.Compare):
        left = expression(node.left, env)
        for op, right_node in zip(node.ops, node.comparators):
            if type(op) not in CMP:
                raise ValueError("restricted comparator")
            right = expression(right_node, env)
            if not CMP[type(op)](left, right):
                return False
            left = right
        return True
    if isinstance(node, ast.BoolOp) and isinstance(node.op, (ast.And, ast.Or)):
        result = expression(node.values[0], env)
        for value in node.values[1:]:
            if isinstance(node.op, ast.And) and not result or isinstance(node.op, ast.Or) and result:
                break
            result = expression(value, env)
        return result
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in FUN and not node.keywords and 1 <= len(node.args) <= 4):
        return bounded(FUN[node.func.id](*(expression(a, env) for a in node.args)))
    raise ValueError("unsupported expression")


def parse_function(source, name, parameters):
    if len(source.encode()) > 8192:
        raise ValueError("source size")
    module = ast.parse(source)
    if len(list(ast.walk(module))) > 128 or len(module.body) != 1:
        raise ValueError("restricted syntax")
    fn = module.body[0]
    if not isinstance(fn, ast.FunctionDef) or fn.name != name or fn.decorator_list or fn.returns or getattr(fn, "type_params", []):
        raise ValueError("function declaration")
    args = fn.args
    if (tuple(a.arg for a in args.args) != parameters or args.posonlyargs or args.kwonlyargs
            or args.vararg or args.kwarg or args.defaults or args.kw_defaults
            or any(a.annotation for a in args.args)):
        raise ValueError("signature")
    if len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return) or fn.body[0].value is None:
        raise ValueError("single return required")
    # Validate every node, including unreachable branches. No dynamic name lookups.
    allowed = (ast.Expression, ast.Constant, ast.Name, ast.Load, ast.BinOp, ast.UnaryOp,
               ast.IfExp, ast.Compare, ast.BoolOp, ast.Call, *BIN, *CMP,
               ast.USub, ast.UAdd, ast.Not, ast.And, ast.Or)
    for node in ast.walk(fn.body[0].value):
        if not isinstance(node, allowed):
            raise ValueError("unsupported syntax")
        if isinstance(node, ast.Name) and node.id not in set(parameters) | set(FUN):
            raise ValueError("unknown name")
        if isinstance(node, ast.Constant):
            bounded(node.value)
        if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name) or node.func.id not in FUN
                                           or node.keywords or not 1 <= len(node.args) <= 4):
            raise ValueError("unsupported call")
    return fn.body[0].value


def evaluate(task, files):
    expected = TASKS[task]["files"]
    if set(files) != set(expected):
        return {"status": "FAIL", "reason": "file_set_changed", "passed": 0, "total": 0}
    passed, total, unsupported = 0, 0, False
    for filename, name, params, vectors in cases(task):
        total += len(vectors)
        try:
            tree = parse_function(files[filename], name, params)
        except (ValueError, SyntaxError, TypeError, RecursionError):
            unsupported = True
            continue
        for values, want in vectors:
            try:
                got = expression(tree, dict(zip(params, values)))
                passed += type(got) is type(want) and got == want
            except (ArithmeticError, ValueError, TypeError, RecursionError):
                pass
    return {"status": "PASS" if passed == total and not unsupported else "FAIL",
            "reason": "restricted_syntax" if unsupported else "assertions",
            "passed": passed, "total": total}


def evaluate_directory(task, workspace):
    # Never follow symlinks or open devices/pipes. Only expected small regular files.
    files = {}
    expected = TASKS[task]["files"]
    for item in workspace.iterdir():
        if item.name not in expected:
            return {"status": "FAIL", "reason": "unexpected_workspace_entry", "passed": 0, "total": 0}
        info = item.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 8192:
            return {"status": "FAIL", "reason": "unsafe_file", "passed": 0, "total": 0}
        files[item.name] = item.read_text(encoding="utf-8")
    return evaluate(task, files)


class Tests(unittest.TestCase):
    def test_all_initial_fail(self):
        for task, fixture in TASKS.items():
            self.assertEqual(evaluate(task, fixture["files"])["status"], "FAIL")

    def test_reference_solutions(self):
        solutions = {
            "B01": {"limits.py": "def clamp(value, low, high):\n    return min(high, max(low, value))\n"},
            "B02": {"shipping.py": "def shipping_cost(weight, express):\n    return 50 + 10 * max(0, weight - 2) + (40 if express else 0)\n"},
            "B03": {"pricing.py": "def discounted(price, percent):\n    return price - price * percent // 100\n",
                    "rewards.py": "def points(net_price, member):\n    return (net_price // 10) * (2 if member else 1)\n"},
        }
        for task, files in solutions.items():
            self.assertEqual(evaluate(task, files)["status"], "PASS")

    def test_reject_arbitrary_code(self):
        for source in ("import os\ndef clamp(value, low, high):\n    return value",
                       "def clamp(value, low, high):\n    return __import__('os')",
                       "def clamp(value, low, high):\n    return value if True else value.__class__",
                       "def clamp(value, low, high):\n    return 2 ** 100000"):
            self.assertEqual(evaluate("B01", {"limits.py": source})["status"], "FAIL")

    def test_bare_return(self):
        self.assertEqual(evaluate("B01", {"limits.py": "def clamp(value, low, high):\n    return"})["status"], "FAIL")

    def test_missing_file(self):
        self.assertEqual(evaluate("B03", {"pricing.py": ""})["status"], "FAIL")

    def test_wrong_implementation(self):
        self.assertEqual(evaluate("B01", {"limits.py": "def clamp(value, low, high):\n    return min(low, max(high, value))"})["status"], "FAIL")


if __name__ == "__main__":
    unittest.main(verbosity=2)
