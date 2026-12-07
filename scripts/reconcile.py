"""Reconcile enrolled students between OAS (MySQL) and UMS (Oracle) and write an Excel report.

Match key : reg_no.   Program codes are translated with data/reference/program_code_map.csv.
Outputs   : output/reconciliation_report.xlsx, output/exceptions.csv
"""
from datetime import datetime

import pandas as pd
from sqlalchemy import create_engine, text
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from config import OUTPUT, REFERENCE, oas_url, ums_url

SEVERITY = {"MISSING_IN_UMS": "High", "MISSING_IN_OAS": "High", "FEE_STATUS_MISMATCH": "High",
            "FEE_AMOUNT_MISMATCH": "High", "PROGRAM_MISMATCH": "Medium", "YEAR_MISMATCH": "Medium",
            "DUPLICATE_IN_UMS": "Medium", "DUPLICATE_IN_OAS": "Medium", "UNMAPPED_PROGRAM_CODE": "Low"}
ACTION = {
    "MISSING_IN_UMS": "Enrolled in OAS but no UMS record. Registrar to create the student record or confirm withdrawal.",
    "MISSING_IN_OAS": "UMS record with no matching enrolled application in OAS. Verify manual or legacy entry.",
    "FEE_STATUS_MISMATCH": "OAS shows fee paid, UMS shows unpaid. Finance to confirm payment and correct UMS.",
    "FEE_AMOUNT_MISMATCH": "Tuition differs between systems. Finance to confirm the correct fee schedule.",
    "PROGRAM_MISMATCH": "Program differs between systems. Admissions to confirm the admitted program.",
    "YEAR_MISMATCH": "Admission year differs between systems. Registrar to confirm intake year.",
    "DUPLICATE_IN_UMS": "Same reg_no appears more than once in UMS. Registrar to merge or remove the duplicate.",
    "DUPLICATE_IN_OAS": "Same reg_no appears more than once in OAS. Admissions to review.",
    "UNMAPPED_PROGRAM_CODE": "UMS program code not in the code map. Update data/reference/program_code_map.csv.",
}


def extract():
    """Dialect-neutral SQL, so the same queries run on MySQL and Oracle."""
    oas_sql = text("""SELECT reg_no, program_code, admission_year, fee_paid, fee_amount
                      FROM oas_applications
                      WHERE application_status = 'Enrolled'""")
    ums_sql = text("""SELECT reg_no, program_code, admission_year, fee_status, tuition_fee
                      FROM ums_students""")
    with create_engine(oas_url()).connect() as c:
        oas = pd.read_sql(oas_sql, c)
    with create_engine(ums_url()).connect() as c:
        ums = pd.read_sql(ums_sql, c)
    for df in (oas, ums):
        df.columns = df.columns.str.lower()          # Oracle returns upper-case names
        df["reg_no"] = df["reg_no"].astype(str).str.strip().str.upper()
    for col in ("fee_amount", "tuition_fee"):
        for df in (oas, ums):
            if col in df:
                df[col] = pd.to_numeric(df[col])
    return oas, ums


def reconcile(oas, ums):
    code_map = pd.read_csv(REFERENCE / "program_code_map.csv")
    to_oas = dict(zip(code_map.ums_code, code_map.oas_code))
    ums = ums.assign(program_std=ums.program_code.map(to_oas))
    issues = []

    def add(df, issue, **cols):
        if df.empty:
            return
        out = pd.DataFrame({"issue_type": issue, "reg_no": df.reg_no.values})
        for k, v in cols.items():
            out[k] = v if not callable(v) else v(df)
        issues.append(out)

    # duplicates (flag once per reg_no, then keep the first row)
    for name, df in (("OAS", oas), ("UMS", ums)):
        d = df[df.reg_no.duplicated(keep=False)].drop_duplicates("reg_no")
        add(d, f"DUPLICATE_IN_{name}", detail=lambda x, n=name, f=df: [
            f"{(f.reg_no == r).sum()} rows in {n}" for r in x.reg_no])
    oas_u, ums_u = oas.drop_duplicates("reg_no"), ums.drop_duplicates("reg_no")

    m = oas_u.merge(ums_u, on="reg_no", how="outer", suffixes=("_oas", "_ums"), indicator=True)
    left, right, both = m[m._merge == "left_only"], m[m._merge == "right_only"], m[m._merge == "both"]

    add(left, "MISSING_IN_UMS", oas_program=left.program_code_oas, oas_year=left.admission_year_oas,
        oas_fee_amount=left.fee_amount, detail="No UMS record for enrolled OAS student")
    add(right, "MISSING_IN_OAS", ums_program=right.program_code_ums, ums_year=right.admission_year_ums,
        ums_fee_amount=right.tuition_fee, detail="No enrolled OAS application for UMS record")

    unm = both[both.program_std.isna()]
    add(unm, "UNMAPPED_PROGRAM_CODE", ums_program=unm.program_code_ums, detail="UMS code not in map")
    pm = both[both.program_std.notna() & (both.program_code_oas != both.program_std)]
    add(pm, "PROGRAM_MISMATCH", oas_program=pm.program_code_oas, ums_program=pm.program_std,
        detail=lambda x: "OAS " + x.program_code_oas + " vs UMS " + x.program_std)
    ym = both[both.admission_year_oas != both.admission_year_ums]
    add(ym, "YEAR_MISMATCH", oas_year=ym.admission_year_oas, ums_year=ym.admission_year_ums,
        detail=lambda x: "OAS " + x.admission_year_oas.astype(str) + " vs UMS " + x.admission_year_ums.astype(str))
    oas_paid = both.fee_paid.eq("Y")
    ums_paid = both.fee_status.eq("PAID")
    fs = both[oas_paid != ums_paid]
    add(fs, "FEE_STATUS_MISMATCH", oas_fee_paid=fs.fee_paid, ums_fee_status=fs.fee_status,
        oas_fee_amount=fs.fee_amount, detail="OAS paid vs UMS " + fs.fee_status.astype(str))
    fa = both[(both.fee_amount - both.tuition_fee).abs() > 0.005]
    add(fa, "FEE_AMOUNT_MISMATCH", oas_fee_amount=fa.fee_amount, ums_fee_amount=fa.tuition_fee,
        detail=lambda x: "Difference " + (x.tuition_fee - x.fee_amount).map("{:+,.0f}".format))

    exc = pd.concat(issues, ignore_index=True) if issues else pd.DataFrame(columns=["issue_type", "reg_no"])
    exc["severity"] = exc.issue_type.map(SEVERITY)
    exc["suggested_action"] = exc.issue_type.map(ACTION)
    cols = ["severity", "issue_type", "reg_no", "oas_program", "ums_program", "oas_year", "ums_year",
            "oas_fee_paid", "ums_fee_status", "oas_fee_amount", "ums_fee_amount", "detail", "suggested_action"]
    exc = exc.reindex(columns=cols).sort_values(["severity", "issue_type", "reg_no"],
                                                key=lambda s: s.map({"High": 0, "Medium": 1, "Low": 2}) if s.name == "severity" else s)

    counts = (oas_u.groupby(["program_code", "admission_year"]).size().rename("oas_enrolled").reset_index()
              .merge(ums_u.groupby(["program_std", "admission_year"]).size().rename("ums_enrolled").reset_index()
                     .rename(columns={"program_std": "program_code"}), how="outer",
                     on=["program_code", "admission_year"]).fillna(0))
    counts[["oas_enrolled", "ums_enrolled"]] = counts[["oas_enrolled", "ums_enrolled"]].astype(int)
    counts["difference"] = counts.ums_enrolled - counts.oas_enrolled
    counts["status"] = counts.difference.map(lambda d: "OK" if d == 0 else "CHECK")
    counts = counts.sort_values(["admission_year", "program_code"])

    bad_regs = exc.reg_no.nunique()
    fee_gap = (fa.tuition_fee - fa.fee_amount).abs().sum()
    summary = pd.DataFrame([
        ("Report generated", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("OAS enrolled records (unique reg_no)", len(oas_u)),
        ("UMS student records (raw rows)", len(ums)),
        ("UMS student records (unique reg_no)", len(ums_u)),
        ("Matched on reg_no", len(both)),
        ("Records with at least one issue", bad_regs),
        ("Fully clean matched records", len(both) - both.reg_no.isin(exc.reg_no).sum()),
        ("Match rate (clean matches / OAS enrolled)", f"{100 * (len(both) - both.reg_no.isin(exc.reg_no).sum()) / len(oas_u):.1f}%"),
        ("Total issues logged", len(exc)),
        ("High-severity issues", int((exc.severity == "High").sum())),
        ("Absolute tuition difference on amount mismatches (PKR)", f"{fee_gap:,.0f}"),
        ("Program-years with count differences", int((counts.status == "CHECK").sum())),
    ], columns=["Metric", "Value"])
    by_type = (exc.groupby(["severity", "issue_type"]).size().rename("count").reset_index()
               .sort_values("count", ascending=False))
    return summary, by_type, counts, exc


def style(ws, widths=None, flag_col=None):
    head = PatternFill("solid", fgColor="1F3864")
    for c in ws[1]:
        c.font, c.fill = Font(bold=True, color="FFFFFF"), head
        c.alignment = Alignment(vertical="center", wrap_text=True)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    for i, col in enumerate(ws.columns, 1):
        longest = max((len(str(c.value)) if c.value is not None else 0) for c in col[:200])
        ws.column_dimensions[get_column_letter(i)].width = min(max(12, longest + 2), (widths or {}).get(i, 60))
    if flag_col:
        for row in ws.iter_rows(min_row=2):
            v = row[flag_col - 1].value
            fill = {"High": "F8CBAD", "Medium": "FFE699", "Low": "E2EFDA", "CHECK": "F8CBAD"}.get(v)
            if fill:
                row[flag_col - 1].fill = PatternFill("solid", fgColor=fill)


def main():
    oas, ums = extract()
    summary, by_type, counts, exc = reconcile(oas, ums)
    path = OUTPUT / "reconciliation_report.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        summary.to_excel(xw, sheet_name="Summary", index=False)
        by_type.to_excel(xw, sheet_name="Issues by Type", index=False)
        counts.to_excel(xw, sheet_name="Program-Year Counts", index=False)
        exc.to_excel(xw, sheet_name="Exceptions", index=False)
        style(xw.sheets["Summary"], {1: 55, 2: 30})
        style(xw.sheets["Issues by Type"], flag_col=1)
        style(xw.sheets["Program-Year Counts"], flag_col=6)
        style(xw.sheets["Exceptions"], {13: 70, 12: 40}, flag_col=1)
    exc.to_csv(OUTPUT / "exceptions.csv", index=False)
    print(summary.to_string(index=False)); print(); print(by_type.to_string(index=False))
    print(f"\nwrote {path}")


if __name__ == "__main__":
    main()
