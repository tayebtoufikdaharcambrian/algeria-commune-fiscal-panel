"""
revision2_analysis.py
=====================
Analyses added in the second revision (Journal of Regional Science, minor revision).

  R1.1  Lights against population: concentration and the shape of the relationship.
  R1.2  Long difference 2012-2019: changes in receipts against changes in lights.
  R1.3  Upper-tail ordering: z-statistics for the differences in tail exponents.
  R1.4  Table 6 without the Saharan belt and above the density turning point.
  R1.5  Gridded population (WorldPop 2019) as denominator; buffer-based
        neighbourhood densities.

Inputs in data/processed/ (all in the repository):
  algeria_commune_fiscal_panel_2010_2020.csv, rgph2008_communes_master_1541_geo_physical_enriched.csv,
  crosswalk_fiscal_to_rgph2008.csv, commune_nightlights_2019.csv,
  commune_nightlights_2012_2019_ldmask.csv and commune_worldpop_2019.csv (built by code/gridded_inputs.py).

Run:  python code/revision2_analysis.py
Requires: pandas numpy statsmodels scipy
Writes results to output/revision2_results.json and prints them with labels.
"""
import json
import os
import runpy
import io
import contextlib
import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy.stats import norm, spearmanr

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(ROOT, "data", "processed")
OUT = os.path.join(ROOT, "output")
os.makedirs(OUT, exist_ok=True)

# Reuse the data preparation of the first-revision script (same joins, same samples).
with contextlib.redirect_stdout(io.StringIO()):
    base = runpy.run_path(os.path.join(ROOT, "code", "revision_analysis.py"))
cs, cl, PANEL, W = base["cs"], base["cl"], base["PANEL"], base["W"]
R = {}


def section(t):
    print("\n" + "=" * 72 + "\n" + t + "\n" + "=" * 72)


def coef(m, v):
    return {"b": round(float(m.params[v]), 3), "se": round(float(m.bse[v]), 3),
            "p": round(float(m.pvalues[v]), 4), "n": int(m.nobs)}


d19 = cs(2019)
LIGHTS = pd.read_csv(os.path.join(D, "commune_nightlights_2019.csv"), dtype={"rgph2008_commune_id": str})

# --------------------------------------------------------------------------
# R1.1 Lights against population
# --------------------------------------------------------------------------
section("R1.1  Night lights against population (2019 lights, 2008 population)")
v = d19.merge(LIGHTS[["rgph2008_commune_id", "viirs2019_sum_radiance_flaremasked"]], on="rgph2008_commune_id")
v = v[v.viirs2019_sum_radiance_flaremasked > 0].copy()
v["llight"] = np.log(v.viirs2019_sum_radiance_flaremasked)
m_lin = cl("llight ~ lpop", v)
m_lin_fe = cl("llight ~ lpop + C(wilaya_code)", v)
m_q = cl("llight ~ lpop + I(lpop**2)", v)
m_q_fe = cl("llight ~ lpop + I(lpop**2) + C(wilaya_code)", v)
q10, q90 = np.percentile(v.lpop, [10, 90])
slope = lambda m, x: float(m.params["lpop"] + 2 * m.params["I(lpop ** 2)"] * x)
R["R1_1"] = {
    "elasticity": coef(m_lin, "lpop"), "elasticity_fe": coef(m_lin_fe, "lpop"),
    "quad_fe_linear": coef(m_q_fe, "lpop"), "quad_fe_square": coef(m_q_fe, "I(lpop ** 2)"),
    "quad_square_nofe": coef(m_q, "I(lpop ** 2)"),
    "slope_fe_p10_pop": round(slope(m_q_fe, q10), 2), "slope_fe_p90_pop": round(slope(m_q_fe, q90), 2),
    "pop_p10": int(round(np.exp(q10), -2)), "pop_p90": int(round(np.exp(q90), -2)),
    "n": int(len(v)),
}
for k, x in R["R1_1"].items():
    print(f"  {k}: {x}")

# --------------------------------------------------------------------------
# R1.3 Upper tail: z-statistics for differences in exponents
# --------------------------------------------------------------------------
section("R1.3  Gabaix-Ibragimov exponents and z-statistics of differences")


def gi(x, n):
    x = np.sort(np.asarray(x, float))[::-1][:n]
    rank = np.arange(1, n + 1) - 0.5
    a = -np.polyfit(np.log(x), np.log(rank), 1)[0]
    return a, a * np.sqrt(2.0 / n)


popv = base["G"].pop_total.dropna()
tap = d19.tax_professional_activity
lig = LIGHTS.viirs2019_sum_radiance_flaremasked
R["R1_3"] = []
for n in [50, 100, 200, 300, 500, 750, 1000]:
    ap, sp = gi(popv, n)
    al, sl = gi(lig[lig > 0], n)
    at, st = gi(tap, n)
    zp = (ap - at) / np.hypot(sp, st)
    zl = (al - at) / np.hypot(sl, st)
    R["R1_3"].append({"N": n, "pop": round(ap, 3), "lights": round(al, 3), "tap": round(at, 3),
                      "z_vs_pop": round(zp, 2), "z_vs_lights": round(zl, 2)})
    print(f"  N={n:5d}  pop {ap:.3f}  lights {al:.3f}  TAP {at:.3f}   z(pop-TAP)={zp:5.2f}  z(lights-TAP)={zl:5.2f}")

# --------------------------------------------------------------------------
# R1.4 Table 6 without the Saharan belt and above the turning point
# --------------------------------------------------------------------------
section("R1.4  Table 6: full sample, without the Saharan belt, above the turning point")
mq = cl("ltap_pc ~ ldens + I(ldens**2)", d19)
tp = -mq.params["ldens"] / (2 * mq.params["I(ldens ** 2)"])
F = {"col1": "ltap_pc ~ ldens", "col2": "ltap_pc ~ ldens + coast + elev",
     "col3": "ltap_pc ~ ldens + coast + elev + C(wilaya_code)",
     "col4_own": "lown_pc ~ ldens + coast + elev + C(wilaya_code)"}
S = {"all": d19, "no_sahara": d19[d19.macro_physical_region != "Saharan belt"],
     "above_tp": d19[d19.ldens >= tp]}
R["R1_4"] = {"turning_point_density": round(float(np.exp(tp)), 1), "n_below": int((d19.ldens < tp).sum()),
             "n_sahara": int((d19.macro_physical_region == "Saharan belt").sum())}
for s, x in S.items():
    for k, f in F.items():
        R["R1_4"][f"{s}_{k}"] = coef(cl(f, x), "ldens")
    print(f"  {s:10s} N={len(x)}  " + "  ".join(f"{k} {R['R1_4'][f'{s}_{k}']['b']:.3f} [{R['R1_4'][f'{s}_{k}']['se']:.3f}]" for k in F))
ns = S["no_sahara"]
R["R1_4"]["no_sahara_quad_nocontrols"] = coef(cl("ltap_pc ~ ldens + I(ldens**2)", ns), "I(ldens ** 2)")
R["R1_4"]["no_sahara_quad_fe"] = coef(cl("ltap_pc ~ ldens + I(ldens**2) + coast + elev + C(wilaya_code)", ns), "I(ldens ** 2)")
R["R1_4"]["all_quad_fe"] = coef(cl("ltap_pc ~ ldens + I(ldens**2) + coast + elev + C(wilaya_code)", d19), "I(ldens ** 2)")
for k in ["no_sahara_quad_nocontrols", "no_sahara_quad_fe", "all_quad_fe"]:
    print(f"  {k}: {R['R1_4'][k]}")

# --------------------------------------------------------------------------
# R1.2 Long difference 2012-2019 (needs commune_nightlights_2012.csv)
# --------------------------------------------------------------------------
f12 = os.path.join(D, "commune_nightlights_2012_2019_ldmask.csv")
if os.path.exists(f12):
    section("R1.2  Long difference 2012-2019: change in log receipts on change in log lights")
    L = pd.read_csv(f12, dtype={"rgph2008_commune_id": str})
    if "viirs2019_sum_radiance_ldmask" not in L:   # 2019 raster not re-processed: use the main 2019 totals
        L = L.merge(LIGHTS[["rgph2008_commune_id", "viirs2019_sum_radiance_flaremasked"]], on="rgph2008_commune_id")
        L["viirs2019_sum_radiance_ldmask"] = L.viirs2019_sum_radiance_flaremasked
        print("  note: 2019 lights use the main flare mask, not the common mask")
    t12 = PANEL[(PANEL.YEAR == 2012) & (PANEL.tax_professional_activity > 0)][["rgph2008_commune_id", "tax_professional_activity"]]
    ld = (d19[["rgph2008_commune_id", W, "tax_professional_activity", "lpop", "pop_total", "macro_physical_region"]]
          .merge(t12, on="rgph2008_commune_id", suffixes=("19", "12"))
          .merge(L, on="rgph2008_commune_id"))
    ld = ld[(ld.viirs2019_sum_radiance_ldmask > 0) & (ld.viirs2012_sum_radiance_ldmask > 0)].copy()
    ld["dtap"] = np.log(ld.tax_professional_activity19) - np.log(ld.tax_professional_activity12)
    ld["dlight"] = np.log(ld.viirs2019_sum_radiance_ldmask) - np.log(ld.viirs2012_sum_radiance_ldmask)
    ld["l12"] = np.log(ld.viirs2012_sum_radiance_ldmask)
    ld["t12"] = np.log(ld.tax_professional_activity12)
    R["R1_2"] = {
        "n": int(len(ld)),
        "plain": coef(cl("dtap ~ dlight", ld), "dlight"),
        "fe": coef(cl("dtap ~ dlight + C(wilaya_code)", ld), "dlight"),
        "fe_no_flare": coef(cl("dtap ~ dlight + C(wilaya_code)", ld[ld.flare_sites_2012_2019 == 0]), "dlight"),
        "n_no_flare": int((ld.flare_sites_2012_2019 == 0).sum()),
        "fe_no_sahara": coef(cl("dtap ~ dlight + C(wilaya_code)", ld[ld.macro_physical_region != "Saharan belt"]), "dlight"),
        "n_no_sahara": int((ld.macro_physical_region != "Saharan belt").sum()),
        "spearman_changes": round(float(spearmanr(ld.dtap, ld.dlight)[0]), 3),
        "sd_dtap": round(float(ld.dtap.std()), 3), "sd_dlight": round(float(ld.dlight.std()), 3),
        "median_dtap": round(float(ld.dtap.median()), 3), "median_dlight": round(float(ld.dlight.median()), 3),
        "level2012_fe": coef(cl("t12 ~ l12 + lpop + C(wilaya_code)", ld), "l12"),
        "rank_corr_lights_2012_2019": round(float(spearmanr(ld.viirs2012_sum_radiance_ldmask, ld.viirs2019_sum_radiance_ldmask)[0]), 3),
        "rank_corr_tap_2012_2019": round(float(spearmanr(ld.tax_professional_activity12, ld.tax_professional_activity19)[0]), 3),
    }
    # robustness of the long difference
    q = ld.dtap.quantile([0.01, 0.99])
    R["R1_2"]["fe_trim1"] = coef(cl("dtap ~ dlight + C(wilaya_code)", ld[(ld.dtap > q.iloc[0]) & (ld.dtap < q.iloc[1])]), "dlight")
    mw = smf.wls("dtap ~ dlight + C(wilaya_code)", ld, weights=ld.pop_total).fit(cov_type="cluster", cov_kwds={"groups": ld[W]})
    R["R1_2"]["fe_popweighted"] = {"b": round(float(mw.params["dlight"]), 3), "se": round(float(mw.bse["dlight"]), 3),
                                   "p": round(float(mw.pvalues["dlight"]), 4), "n": int(mw.nobs)}
    R["R1_2"]["fe_above_median_pop"] = coef(cl("dtap ~ dlight + C(wilaya_code)", ld[ld.pop_total > ld.pop_total.median()]), "dlight")
    PV = ld.groupby(W).agg(t12=("tax_professional_activity12", "sum"), t19=("tax_professional_activity19", "sum"),
                           l12=("viirs2012_sum_radiance_ldmask", "sum"), l19=("viirs2019_sum_radiance_ldmask", "sum")).reset_index()
    PV["dt"], PV["dl"] = np.log(PV.t19 / PV.t12), np.log(PV.l19 / PV.l12)
    mp = smf.ols("dt ~ dl", PV).fit(cov_type="HC1")
    R["R1_2"]["province_level"] = {"b": round(float(mp.params["dl"]), 3), "se": round(float(mp.bse["dl"]), 3),
                                   "p": round(float(mp.pvalues["dl"]), 4), "n": int(mp.nobs)}
    for y0, y1 in [(2011, 2019), (2014, 2019), (2012, 2018)]:
        a0 = PANEL[(PANEL.YEAR == y0) & (PANEL.tax_professional_activity > 0)][["rgph2008_commune_id", "tax_professional_activity"]].rename(columns={"tax_professional_activity": "ta"})
        a1 = PANEL[(PANEL.YEAR == y1) & (PANEL.tax_professional_activity > 0)][["rgph2008_commune_id", "tax_professional_activity"]].rename(columns={"tax_professional_activity": "tb"})
        x = ld.merge(a0, on="rgph2008_commune_id").merge(a1, on="rgph2008_commune_id")
        x["dd"] = np.log(x.tb / x.ta)
        R["R1_2"][f"fe_tap_{y0}_{y1}"] = coef(cl("dd ~ dlight + C(wilaya_code)", x), "dlight")
    for k, x in R["R1_2"].items():
        print(f"  {k}: {x}")
else:
    print("\n[R1.2 skipped: data/processed/commune_nightlights_2012_2019_ldmask.csv not found]")

# --------------------------------------------------------------------------
# R1.5 Gridded population denominator (needs commune_worldpop_2019.csv)
# --------------------------------------------------------------------------
fwp = os.path.join(D, "commune_worldpop_2019.csv")
if os.path.exists(fwp):
    section("R1.5  WorldPop 2019 as denominator and buffer-based neighbourhood density")
    WP = pd.read_csv(fwp, dtype={"rgph2008_commune_id": str})
    g = d19.merge(WP, on="rgph2008_commune_id")
    g = g[g.wp2019_pop > 0].copy()
    g["ltap_pcw"] = np.log(g.tax_professional_activity / g.wp2019_pop)
    g["ldensw"] = np.log(g.wp2019_pop / g.commune_area_sqkm)
    g["lgrowth"] = np.log(g.wp2019_pop / g.pop_total)
    R["R1_5"] = {
        "n": int(len(g)),
        "corr_log_wp2019_census2008": round(float(np.corrcoef(np.log(g.wp2019_pop), g.lpop)[0, 1]), 3),
        "ratio_total_wp2019_to_census2008": round(float(g.wp2019_pop.sum() / g.pop_total.sum()), 3),
        "growth_on_density_fe": coef(cl("lgrowth ~ ldens + C(wilaya_code)", g), "ldens"),
        "wp_col1": coef(cl("ltap_pcw ~ ldensw", g), "ldensw"),
        "wp_col2": coef(cl("ltap_pcw ~ ldensw + coast + elev", g), "ldensw"),
        "wp_col3": coef(cl("ltap_pcw ~ ldensw + coast + elev + C(wilaya_code)", g), "ldensw"),
        "census_col3_same_sample": coef(cl("ltap_pc ~ ldens + coast + elev + C(wilaya_code)", g), "ldens"),
    }
    for r in [10, 25, 50]:
        g[f"lnb{r}"] = np.log(g[f"wp2019_pop_buffer{r}km"] / g[f"land_area_buffer{r}km"])
        R["R1_5"][f"buffer{r}"] = coef(cl(f"ltap_pcw ~ lnb{r} + elev + C(wilaya_code)", g), f"lnb{r}")
        R["R1_5"][f"buffer{r}_with_own"] = coef(cl(f"ltap_pcw ~ ldensw + lnb{r} + elev + C(wilaya_code)", g), f"lnb{r}")
    for k, x in R["R1_5"].items():
        print(f"  {k}: {x}")
else:
    print("\n[R1.5 skipped: data/processed/commune_worldpop_2019.csv not found]")

with open(os.path.join(OUT, "revision2_results.json"), "w") as fh:
    json.dump(R, fh, indent=1)
print(f"\nWrote {os.path.join(OUT, 'revision2_results.json')}")
