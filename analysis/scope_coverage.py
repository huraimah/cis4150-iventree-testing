"""Summarise statement/branch coverage for the in-scope stock functions.

Usage: python scope_coverage.py coverage.json out.csv
"""
import csv
import json
import sys

src_json, out_csv = sys.argv[1:3]
data = json.load(open(src_json))

# in-scope functions (see Section 3 of the report)
SCOPE = {
    "stock/models.py": ["splitStock", "move", "add_stock", "take_stock", "can_merge",
                        "merge_stock_items", "is_in_stock", "updateQuantity", "stocktake"],
    "stock/serializers.py": None,   # whole file: adjustment serializers live here
    "stock/api.py": None,
}

files = {k.replace("\\", "/"): v for k, v in data["files"].items()}
rows = []
for path, wanted in SCOPE.items():
    info = next((v for k, v in files.items() if k.endswith(path)), None)
    if info is None:
        print("WARNING: %s not in coverage data" % path)
        continue
    if wanted is None:
        s = info["summary"]
        rows.append((path, "(whole file)", s["num_statements"], s["covered_lines"],
                     s.get("num_branches", 0), s.get("covered_branches", 0)))
        continue
    for name, f in info.get("functions", {}).items():
        short = name.split(".")[-1]
        if short in wanted:
            s = f["summary"]
            rows.append((path, name, s["num_statements"], s["covered_lines"],
                         s.get("num_branches", 0), s.get("covered_branches", 0)))

def pct(a, b):
    return "%5.1f%%" % (100.0 * a / b) if b else "   n/a"

print("%-22s %-28s %9s %9s %9s %9s" % ("file", "function", "stmts", "stmt cov", "branches", "br cov"))
tot = [0, 0, 0, 0]
with open(out_csv, "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["file", "function", "statements", "statements_covered", "branches", "branches_covered"])
    for r in sorted(rows):
        w.writerow(r)
        print("%-22s %-28s %4d/%-4d %s %4d/%-4d %s" % (r[0], r[1], r[3], r[2], pct(r[3], r[2]), r[5], r[4], pct(r[5], r[4])))
        if r[1] != "(whole file)":
            tot = [tot[0] + r[2], tot[1] + r[3], tot[2] + r[4], tot[3] + r[5]]
print("-" * 100)
print("IN-SCOPE MODEL FUNCTIONS: statements %d/%d (%s), branches %d/%d (%s)" % (
    tot[1], tot[0], pct(tot[1], tot[0]).strip(), tot[3], tot[2], pct(tot[3], tot[2]).strip()))