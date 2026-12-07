"""Simulate two institutional systems that should agree but don't quite.

OAS (MySQL)  : every application 2015-2026, plus seat capacity per program-year.
UMS (Oracle) : one record per enrolled student.

Known discrepancies are injected into UMS and written to injected_issues_truth.csv so the
reconciliation logic can be validated against ground truth (see tests/validate_detection.py).
"""
import numpy as np
import pandas as pd
from config import GENERATED, REFERENCE

rng = np.random.default_rng(7)
YEARS = range(2015, 2027)

# oas_code, ums_code, name, department, seats(2015), applicants/seat, tuition(2015, PKR/yr)
PROGRAMS = [
    ("BSCS", "BS-CS", "BS Computer Science", "Computer Science", 100, 5.0, 150000),
    ("BSSE", "BS-SE", "BS Software Engineering", "Computer Science", 70, 4.2, 150000),
    ("BSDS", "BS-DS", "BS Data Science", "Computer Science", 40, 4.0, 160000),
    ("BBA", "BBA", "BBA", "Business", 140, 3.8, 140000),
    ("BSAF", "BS-AF", "BS Accounting & Finance", "Business", 90, 3.2, 140000),
    ("BSEC", "BS-EC", "BS Economics", "Social Sciences", 60, 2.8, 120000),
    ("MBA", "MBA", "MBA", "Business", 80, 3.0, 210000),
    ("MSCS", "MS-CS", "MS Computer Science", "Computer Science", 35, 3.2, 230000),
]


def build_truth():
    app_rows, cap_rows, ums_rows = [], [], []
    app_id, student_id = 1, 100000
    for y in YEARS:
        for oas, ums, name, dept, seats0, dps, fee0 in PROGRAMS:
            seats = seats0 * (1.25 if (dept == "Computer Science" and y >= 2022) else 1.0)
            seats = int(round(seats))
            cap_rows.append((oas, y, seats))
            demand = (1 + 0.06 * (y - 2015)) * (0.92 if y == 2020 else 1.0)
            n = int(seats * dps * demand * rng.normal(1, 0.04))
            enrolled_n = min(n, int(round(seats * rng.uniform(0.88, 0.97))))
            enrolled_idx = set(rng.choice(n, enrolled_n, replace=False))
            dates = pd.to_datetime(f"{y}-03-01") + pd.to_timedelta(rng.integers(0, 120, n), "D")
            fee = round(fee0 * 1.05 ** (y - 2015), -2)
            seq = 0
            for i in range(n):
                if i in enrolled_idx:
                    seq += 1
                    reg = f"{y % 100:02d}-{oas}-{seq:04d}"
                    status, paid, amt = "Enrolled", "Y", fee
                    ums_rows.append((student_id, reg, ums, y,
                                     "Withdrawn" if rng.random() < 0.03 else "Active", "PAID", fee))
                    student_id += 1
                else:
                    reg, paid, amt = None, None, None
                    status = rng.choice(["Rejected", "Offer Declined", "Withdrawn"], p=[0.72, 0.2, 0.08])
                app_rows.append((app_id, reg, oas, y, dates[i].date(), status, paid, amt))
                app_id += 1
    oas_apps = pd.DataFrame(app_rows, columns=["application_id", "reg_no", "program_code", "admission_year",
                                               "application_date", "application_status", "fee_paid", "fee_amount"])
    cap = pd.DataFrame(cap_rows, columns=["program_code", "admission_year", "seats"])
    ums = pd.DataFrame(ums_rows, columns=["student_id", "reg_no", "program_code", "admission_year",
                                          "student_status", "fee_status", "tuition_fee"])
    return oas_apps, cap, ums


def inject(ums):
    ums = ums.copy().set_index("reg_no", drop=False)
    regs = rng.permutation(ums.index.to_numpy())
    N = len(regs)
    sizes = {"MISSING_IN_UMS": 0.008, "PROGRAM_MISMATCH": 0.006, "FEE_STATUS_MISMATCH": 0.012,
             "FEE_AMOUNT_MISMATCH": 0.007, "YEAR_MISMATCH": 0.003, "DUPLICATE_IN_UMS": 0.0025}
    truth, pos, picks = [], 0, {}
    for k, frac in sizes.items():           # disjoint samples: one injected issue per student
        m = max(1, int(N * frac))
        picks[k] = regs[pos:pos + m]
        pos += m
        truth += [(r, k) for r in picks[k]]

    all_codes = [p[1] for p in PROGRAMS]
    for r in picks["PROGRAM_MISMATCH"]:
        ums.loc[r, "program_code"] = rng.choice([c for c in all_codes if c != ums.loc[r, "program_code"]])
    ums.loc[picks["FEE_STATUS_MISMATCH"], "fee_status"] = "UNPAID"
    ums.loc[picks["FEE_AMOUNT_MISMATCH"], "tuition_fee"] += rng.choice([-10000, -5000, 5000, 10000],
                                                                       len(picks["FEE_AMOUNT_MISMATCH"]))
    ums.loc[picks["YEAR_MISMATCH"], "admission_year"] += 1
    dups = ums.loc[picks["DUPLICATE_IN_UMS"]].copy()
    ums = ums.drop(index=picks["MISSING_IN_UMS"])

    # records that exist only in UMS (manual entries / legacy)
    n_extra = max(1, int(N * 0.005))
    sid = ums.student_id.max() + 1
    extra = []
    for k in range(n_extra):
        y = int(rng.choice(list(YEARS)))
        reg = f"MAN-{y % 100:02d}-{k + 1:03d}"
        extra.append((sid + k, reg, rng.choice(all_codes), y, "Active", "PAID", 150000.0))
        truth.append((reg, "MISSING_IN_OAS"))
    extra = pd.DataFrame(extra, columns=ums.columns)
    dups["student_id"] = np.arange(sid + n_extra, sid + n_extra + len(dups))
    out = pd.concat([ums, dups, extra], ignore_index=True).sample(frac=1, random_state=5).reset_index(drop=True)
    return out, pd.DataFrame(truth, columns=["reg_no", "issue_type"])


if __name__ == "__main__":
    oas_apps, cap, ums_clean = build_truth()
    ums, truth = inject(ums_clean)
    oas_apps.to_csv(GENERATED / "oas_applications.csv", index=False)
    cap.to_csv(GENERATED / "oas_program_capacity.csv", index=False)
    ums.to_csv(GENERATED / "ums_students.csv", index=False)
    truth.to_csv(GENERATED / "injected_issues_truth.csv", index=False)
    pd.DataFrame([(p[0], p[1], p[2], p[3]) for p in PROGRAMS],
                 columns=["oas_code", "ums_code", "program_name", "department"]
                 ).to_csv(REFERENCE / "program_code_map.csv", index=False)
    print(f"OAS applications: {len(oas_apps):,} (enrolled: {(oas_apps.application_status=='Enrolled').sum():,})")
    print(f"UMS students    : {len(ums):,}")
    print("Injected issues :\n" + truth.issue_type.value_counts().to_string())
