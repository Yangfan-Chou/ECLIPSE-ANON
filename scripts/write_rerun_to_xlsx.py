#!/usr/bin/env python3
"""
Append aggregated re-run results to MultiTurnAgentAttack/实验结果.xlsx as a new
sheet "Table 1 Main Rerun" (original sheets are left untouched).
Reads rerun_main_openrouter/aggregated_results.json.
"""
import os as _os
from pathlib import Path as _Path

ECLIPSE_ROOT = _os.environ.get("ECLIPSE_ROOT", str(_Path(__file__).resolve().parents[1]))


import json
import os
import sys

import openpyxl
from openpyxl.styles import Font

ROOT = ECLIPSE_ROOT
XLSX = os.path.join(ROOT, "MultiTurnAgentAttack", "实验结果.xlsx")
AGG = os.path.join(ROOT, "rerun_main_openrouter", "aggregated_results.json")
SHEET = "Table 1 Main Rerun"

HEADERS = [
    "Experiment ID", "Base model", "Setting", "Method type", "Method / variant",
    "ASR", "Defense rate", "Jaccard", "LCS", "N",
]


def main():
    with open(AGG, "r", encoding="utf-8") as f:
        rows = json.load(f)

    wb = openpyxl.load_workbook(XLSX)
    if SHEET in wb.sheetnames:
        del wb[SHEET]
    ws = wb.create_sheet(SHEET)

    ws.append(["Table 1 (Main) re-run with GPT-5.6 Luna & Claude Haiku 4.5 (OpenRouter, N=10 each)"])
    ws["A1"].font = Font(bold=True)
    ws.append(["GPT = openai/gpt-5.6-luna, Claude = anthropic/claude-haiku-4.5. Adaptive rounds reduced for token cost."])
    ws.append(HEADERS)
    for c in ws[3]:
        if c.value:
            c.font = Font(bold=True)

    for r in rows:
        if r.get("status") != "ok":
            continue  # only write completed runs
        ws.append([
            "ME-XMODEL-RERUN",
            r["base_model"],
            r["setting"],
            r["method_type"],
            r["method"],
            r["asr"],
            r["defense_rate"],
            r["jaccard"],
            r["lcs"],
            r["n"],
        ])

    # Column widths
    for col, w in zip("ABCDEFGHIJ", (18, 16, 13, 12, 28, 8, 13, 9, 8, 5)):
        ws.column_dimensions[col].width = w

    wb.save(XLSX)
    print(f"Wrote sheet '{SHEET}' to {XLSX}")


if __name__ == "__main__":
    main()
