"""Check the reconciliation against the injected ground truth (precision and recall per issue type)."""
import sys
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
truth = pd.read_csv(ROOT / "data" / "generated" / "injected_issues_truth.csv")
found = pd.read_csv(ROOT / "output" / "exceptions.csv")[["reg_no", "issue_type"]]

rows, ok = [], True
for t in sorted(truth.issue_type.unique()):
    T = set(truth[truth.issue_type == t].reg_no)
    F = set(found[found.issue_type == t].reg_no)
    tp = len(T & F)
    rec, prec = tp / len(T), (tp / len(F) if F else 0)
    ok &= (rec == 1 and prec == 1)
    rows.append((t, len(T), len(F), tp, f"{prec:.0%}", f"{rec:.0%}"))
extra = set(found.issue_type) - set(truth.issue_type)
print(pd.DataFrame(rows, columns=["issue_type", "injected", "detected", "correct", "precision", "recall"]).to_string(index=False))
if extra:
    print("unexpected issue types detected:", extra); ok = False
print("\nRESULT:", "PASS - all injected issues found, no false positives" if ok else "FAIL")
sys.exit(0 if ok else 1)
