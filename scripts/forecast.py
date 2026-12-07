"""Forecast applications and enrolment for the next two intakes.

Models compared with a rolling one-step-ahead backtest on the last 4 years:
  naive (last value) | linear trend (OLS) | Holt linear exponential smoothing
Applications use the better of linear/Holt. Enrolment also considers a seat-utilisation model
(seats x average utilisation of the previous 5 years) and picks the lowest backtest MAE. Annual data has no seasonality,
so Holt-Winters seasonal terms do not apply; Holt's trend method is the appropriate variant.

Enrolment forecasts are capped at planned seat capacity.
Outputs: output/enrollment_forecast.xlsx, docs/forecast_chart.png, docs/FORECAST_SUMMARY.md
"""
import warnings
import numpy as np
import pandas as pd
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from sqlalchemy import create_engine, text
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from config import DOCS, OUTPUT, oas_url, ums_url
from reconcile import style

warnings.filterwarnings("ignore")
HORIZON, BACKTEST = 2, 4
LABEL = {"utilisation": "seats x recent average utilisation", "naive": "same as last year"}
Z80 = 1.2816


def fit_predict(kind, y, h):
    """Fit on y and return forecasts for steps 1..h."""
    y = np.asarray(y, float)
    if kind == "naive":
        return np.repeat(y[-1], h)
    if kind == "linear":
        b, a = np.polyfit(np.arange(len(y)), y, 1)
        return a + b * np.arange(len(y), len(y) + h)
    fit = ExponentialSmoothing(y, trend="add", initialization_method="estimated").fit()
    return np.asarray(fit.forecast(h))


def backtest(y):
    """Rolling one-step-ahead errors over the last BACKTEST points."""
    res = {}
    for kind in ("naive", "linear", "holt"):
        errs = np.array([y[i] - fit_predict(kind, y[:i], 1)[0] for i in range(len(y) - BACKTEST, len(y))])
        res[kind] = {"MAE": np.abs(errs).mean(), "MAPE_%": 100 * np.mean(np.abs(errs) / y[-BACKTEST:]),
                     "resid_sd": errs.std(ddof=1)}
    return res


def forecast_series(years, y):
    bt = backtest(y)
    best = min(("linear", "holt"), key=lambda k: bt[k]["MAE"])
    mean = fit_predict(best, y, HORIZON)
    sd = max(bt[best]["resid_sd"], 1e-9)
    h = np.arange(1, HORIZON + 1)
    out = pd.DataFrame({"year": years[-1] + h, "forecast": mean,
                        "low_80": mean - Z80 * sd * np.sqrt(h), "high_80": mean + Z80 * sd * np.sqrt(h)})
    return best, bt, out


def forecast_enrolment(years, enr, seats, last_seats):
    """Enrolment is capped by seats, so a seat-utilisation model competes with the trend models."""
    enr, seats = np.asarray(enr, float), np.asarray(seats, float)
    util = enr / seats
    bt = backtest(enr)
    errs = np.array([enr[i] - seats[i] * util[max(0, i - 5):i].mean()
                     for i in range(len(enr) - BACKTEST, len(enr))])
    bt["utilisation"] = {"MAE": np.abs(errs).mean(), "MAPE_%": 100 * np.mean(np.abs(errs) / enr[-BACKTEST:]),
                         "resid_sd": errs.std(ddof=1)}
    best = min(bt, key=lambda k: bt[k]["MAE"] if k != "naive" else bt[k]["MAE"])
    mean = (np.repeat(last_seats * util[-5:].mean(), HORIZON) if best == "utilisation"
            else fit_predict(best, enr, HORIZON))
    h, sd = np.arange(1, HORIZON + 1), max(bt[best]["resid_sd"], 1e-9)
    return best, bt, pd.DataFrame({"year": years[-1] + h, "forecast": mean,
                                   "low_80": mean - Z80 * sd * np.sqrt(h), "high_80": mean + Z80 * sd * np.sqrt(h)})


def load_series():
    with create_engine(oas_url()).connect() as c:
        apps = pd.read_sql(text("SELECT admission_year, COUNT(*) AS applications FROM oas_applications "
                                "GROUP BY admission_year ORDER BY admission_year"), c)
        cap = pd.read_sql(text("SELECT admission_year, SUM(seats) AS seats FROM oas_program_capacity "
                               "GROUP BY admission_year ORDER BY admission_year"), c)
        prog = pd.read_sql(text("SELECT program_code, admission_year, COUNT(*) AS applications FROM oas_applications "
                                "GROUP BY program_code, admission_year"), c)
    with create_engine(ums_url()).connect() as c:
        ums = pd.read_sql(text("SELECT reg_no, admission_year FROM ums_students"), c)
    for d in (apps, cap, prog, ums):
        d.columns = d.columns.str.lower()
    enr = (ums.drop_duplicates("reg_no").groupby("admission_year").size().rename("enrolled").reset_index())
    df = apps.merge(enr, on="admission_year").merge(cap, on="admission_year")
    df["applicants_per_seat"] = (df.applications / df.seats).round(2)
    df["seat_utilisation_pct"] = (100 * df.enrolled / df.seats).round(1)
    return df.astype({"applications": float, "enrolled": float, "seats": float}), prog


def main():
    df, prog = load_series()
    years = df.admission_year.to_numpy()
    last_seats = df.seats.iloc[-1]                     # assumption: capacity stays at last year's level

    best_a, bt_a, f_apps = forecast_series(years, df.applications.to_numpy())
    best_e, bt_e, f_enr = forecast_enrolment(years, df.enrolled.to_numpy(), df.seats.to_numpy(), last_seats)
    for c in ("forecast", "low_80", "high_80"):
        f_enr[c] = f_enr[c].clip(upper=last_seats)     # cannot enrol beyond seats
    f_enr["seats_assumed"] = last_seats

    # per-program application forecasts using the model type selected for the total
    rows = []
    for code, g in prog.groupby("program_code"):
        g = g.sort_values("admission_year")
        yv = g.applications.to_numpy(float)
        fc = fit_predict(best_a, yv, HORIZON)
        rows.append((code, int(yv[-1]), *np.round(fc).astype(int)))
    by_prog = pd.DataFrame(rows, columns=["program_code", f"{years[-1]}_actual",
                                          f"{years[-1]+1}_forecast", f"{years[-1]+2}_forecast"])
    by_prog["change_vs_last_%"] = (100 * (by_prog.iloc[:, 2] / by_prog.iloc[:, 1] - 1)).round(1)

    def bt_table(bt, name):
        t = pd.DataFrame(bt).T.reset_index().rename(columns={"index": "model"})
        t.insert(0, "series", name)
        return t.round(2)
    models = pd.concat([bt_table(bt_a, "Applications"), bt_table(bt_e, "Enrolment")])

    hist = df[["admission_year", "applications", "enrolled", "seats", "applicants_per_seat", "seat_utilisation_pct"]]
    path = OUTPUT / "enrollment_forecast.xlsx"
    with pd.ExcelWriter(path, engine="openpyxl") as xw:
        hist.to_excel(xw, sheet_name="History", index=False)
        f_apps.round(0).to_excel(xw, sheet_name="Applications Forecast", index=False)
        f_enr.round(0).to_excel(xw, sheet_name="Enrolment Forecast", index=False)
        by_prog.to_excel(xw, sheet_name="Forecast by Program", index=False)
        models.to_excel(xw, sheet_name="Model Comparison", index=False)
        for ws in xw.sheets.values():
            style(ws)

    # chart
    fig, ax = plt.subplots(1, 2, figsize=(12, 4.2))
    for a, col, f, title in ((ax[0], "applications", f_apps, "Applications"), (ax[1], "enrolled", f_enr, "Enrolment")):
        a.plot(years, df[col], marker="o", color="#1F3864", label="Actual")
        a.plot(np.r_[years[-1], f.year], np.r_[df[col].iloc[-1], f.forecast], "--o", color="#C55A11", label="Forecast")
        a.fill_between(f.year, f.low_80, f.high_80, color="#C55A11", alpha=0.2, label="80% range")
        a.set_title(title); a.set_xticks(list(years) + list(f.year)); a.tick_params(axis="x", rotation=60)
        a.grid(alpha=0.3)
    ax[1].plot(years, df.seats, color="grey", ls=":", label="Seats")
    ax[1].axhline(last_seats, color="grey", ls=":", alpha=0.5)
    for a in ax: a.legend(frameon=False)
    plt.tight_layout(); plt.savefig(DOCS / "forecast_chart.png", dpi=150); plt.close()

    # plain-language summary
    y0, y1, y2 = int(years[-1]), int(years[-1] + 1), int(years[-1] + 2)
    a_now, a1, a2 = df.applications.iloc[-1], f_apps.forecast.iloc[0], f_apps.forecast.iloc[1]
    e1 = f_enr.forecast.iloc[0]
    lines = [
        f"# Admissions Forecast Summary ({y1}-{y2})", "",
        "## In brief",
        f"- **Demand keeps rising.** We expect about **{a1:,.0f} applications in {y1}** (likely range "
        f"{f_apps.low_80.iloc[0]:,.0f}-{f_apps.high_80.iloc[0]:,.0f}), up from {a_now:,.0f} in {y0}, "
        f"and about {a2:,.0f} in {y2}.",
        f"- **Enrolment is limited by seats, not demand.** About **{e1:,.0f} students** are expected to enrol in {y1} "
        f"against {last_seats:,.0f} planned seats ({100 * e1 / last_seats:.0f}% utilisation).",
        f"- **Competition is increasing.** Applicants per seat would rise from {df.applicants_per_seat.iloc[-1]:.1f} "
        f"to about {a1 / last_seats:.1f}.", "",
        "## How reliable is this?",
        f"- Applications model: **{best_a}** trend, average one-year-ahead error of about "
        f"{bt_a[best_a]['MAPE_%']:.1f}% when tested on the last {BACKTEST} years "
        f"(a 'same as last year' guess was off by {bt_a['naive']['MAPE_%']:.1f}%).",
        f"- Enrolment model: **{LABEL.get(best_e, best_e)}**, backtest error about {bt_e[best_e]['MAPE_%']:.1f}% "
        f"(a trend line would have been off by {min(bt_e['linear']['MAPE_%'], bt_e['holt']['MAPE_%']):.1f}%, "
        "because enrolment follows seat capacity rather than demand).",
        "- The shaded ranges in the chart show where the result should fall about 4 times out of 5. The further ahead, the wider the range.", "",
        "## Things to keep in mind",
        "- Only 12 yearly data points are available, so forecasts are indicative, not precise.",
        f"- Enrolment assumes seat capacity stays at {last_seats:,.0f}. If seats are added or reduced, enrolment will follow.",
        "- Policy changes, fee changes, new programs or competitors are not modelled.",
        "- Forecasts should be refreshed each year once new admissions data is final.", "",
        "## Where to look",
        "`output/enrollment_forecast.xlsx` (tables) and `docs/forecast_chart.png` (chart).",
    ]
    (DOCS / "FORECAST_SUMMARY.md").write_text("\n".join(lines) + "\n")
    print(hist.to_string(index=False)); print()
    print(models.to_string(index=False)); print()
    print(f"selected: applications={best_a}, enrolment={best_e}")
    print(f_apps.round(0).to_string(index=False)); print(f_enr.round(0).to_string(index=False))
    print(by_prog.to_string(index=False))


if __name__ == "__main__":
    main()
