"""Export the notebook's reusable functions for the local CompWise demo."""

import ast
from pathlib import Path

import nbformat

ROOT = Path(__file__).resolve().parent
NOTEBOOK = ROOT / "CompWise.ipynb"
OUTPUT = ROOT / "compwise_runtime.py"
CELLS = (6, 8, 10, 14, 18, 25, 26, 28, 30, 36, 37, 39)
SKIP = {"_s", "_c", "_r", "_old", "_chk"}

HEADER = '''"""Notebook-derived CompWise workflow. Regenerate with export_runtime.py."""
from __future__ import annotations
import json, math, os, re, time
from collections import Counter
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from statistics import median
from types import FunctionType
from typing import Any
import duckdb
import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parent
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
RESULTS_DIR = PROJECT_ROOT / "results"
DATA_YEAR = 2026
CON = duckdb.connect(str(PROCESSED_DIR / "compwise_2026.duckdb"), read_only=True)
'''


def export():
    notebook = nbformat.read(NOTEBOOK, as_version=4)
    pieces = [HEADER]
    for number in CELLS:
        tree = ast.parse(notebook.cells[number].source)
        kept = []
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                kept.append(node)
            elif isinstance(node, ast.Assign):
                names = {target.id for target in node.targets if isinstance(target, ast.Name)}
                if not names.intersection(SKIP) and node.targets and not isinstance(node.targets[0], ast.Subscript):
                    kept.append(node)
        pieces.append(f"\n# Source notebook cell {number}\n")
        pieces.extend(ast.unparse(node) + "\n\n" for node in kept)
    OUTPUT.write_text("".join(pieces), encoding="utf-8")
    ast.parse(OUTPUT.read_text(encoding="utf-8"))
    print(f"Exported {OUTPUT.name} from {len(CELLS)} notebook cells")


if __name__ == "__main__":
    export()
