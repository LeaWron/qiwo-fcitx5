#!/usr/bin/env python3
import ast
from pathlib import Path
import re
import sys


def version(repo):
    module = ast.parse((repo / 'addon/system/package.py').read_text())
    current = next(ast.literal_eval(node.value) for node in module.body
                if isinstance(node, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id == 'VERSION' for t in node.targets))
    if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', current):
        raise ValueError('Use a major.minor.patch release version, for example 0.1.1')
    return current


if __name__ == '__main__':
    current = version(Path(__file__).resolve().parents[1])
    if len(sys.argv) > 1 and sys.argv[1] and sys.argv[1] != 'fcitx5-v' + current:
        raise SystemExit('Tag must match package version: fcitx5-v' + current)
    print(current)
