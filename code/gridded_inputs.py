"""
gridded_inputs.py
=================
Builds the two commune-level inputs added in the second revision:

  data/processed/commune_nightlights_2012_2019_ldmask.csv
      Sums of VIIRS VNL v2.1 average-masked radiance for 2012 and 2019 over each commune
      polygon, computed as code/nightlights.py does (15 arc-second grid, pixel-centre rule,
      no area weighting, pixels within 3 km of a gas-flare site set to zero), with one flare
      mask for both years: all Algerian sites active in 2012 or 2019 in the World Bank GFMR
      flare-location release of June 2026 (data/processed/flare_sites_dza_2012_2019.csv).

  data/processed/commune_worldpop_2019.csv
      WorldPop 2019 population (1 km, UN-adjusted, unconstrained) summed over each commune
      polygon (pixel-centre rule), and summed over circular buffers of 10, 25 and 50 km
      around the commune centroid, with the land area of each buffer inside Algeria.

Raw inputs (not redistributed; put them in data/raw/):
  VNL_v21_npp_2012_global_vcmcfg_c202205302300.average_masked.dat.tif.gz   (Earth Observation Group)
  VNL_v21_npp_2019_global_vcmslcfg_c202205302300.average_masked.dat.tif.gz (Earth Observation Group)
  dza_ppp_2019_1km_Aggregated_UNadj.tif                                    (WorldPop)
  dza_admin_boundaries.shp.zip                                             (OCHA COD-AB, HDX cod-ab-dza)

Polygons are linked to census communes through boundary_adm2_pcode in the master file,
the link verified in v1.2 (code/build_geography.py).

Run:  python code/gridded_inputs.py
Requires: numpy pandas geopandas shapely pyproj rasterio rasterstats openpyxl
"""
import glob
import os
import zipfile
import numpy as np
import pandas as pd
import geopandas as gpd
import rasterio
from rasterio.windows import from_bounds
from rasterstats import zonal_stats

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW = os.path.join(ROOT, "data", "raw")
PRO = os.path.join(ROOT, "data", "processed")
ALBERS = "+proj=aea +lat_1=20 +lat_2=35 +lat_0=28 +lon_0=3 +datum=WGS84 +units=m +no_defs"
FLARE_RADIUS_KM = 3.0

G = pd.read_csv(os.path.join(PRO, "rgph2008_communes_master_1541_geo_physical_enriched.csv"),
                dtype={"rgph2008_commune_id": str})

with zipfile.ZipFile(os.path.join(RAW, "dza_admin_boundaries.shp.zip")) as z:
    z.extractall(os.path.join(RAW, "dza_admin_boundaries"))
shp = glob.glob(os.path.join(RAW, "dza_admin_boundaries", "**", "*admin2*.shp"), recursive=True)[0]
poly = gpd.read_file(shp).to_crs(4326)
pcode = [c for c in poly.columns if c.lower() == "adm2_pcode"][0]
poly = poly.rename(columns={pcode: "adm2_pcode"})
P = G[["rgph2008_commune_id", "boundary_adm2_pcode", "commune_area_sqkm",
       "commune_centroid_lat", "commune_centroid_lon"]].merge(
    poly[["adm2_pcode", "geometry"]], left_on="boundary_adm2_pcode", right_on="adm2_pcode", how="left")
assert P.geometry.notna().all(), "some census communes have no polygon"
P = gpd.GeoDataFrame(P, geometry="geometry", crs=4326)
# Check that the polygons are the ones used in v1.2 (areas agree with the stored area).
area_now = P.to_crs(ALBERS).area / 1e6
dev = np.abs(area_now / P.commune_area_sqkm - 1)
print(f"Polygon area check against v1.2 master: median deviation {dev.median():.4f}, max {dev.max():.4f}")

# ---------------------------------------------------------------- 1. lights 2012 (and 2019 with the same mask)
# Flare mask for the long difference: every Algerian site active in 2012 or in 2019 in the
# World Bank GFMR release of June 2026 (data/processed/flare_sites_dza_2012_2019.csv). The same
# mask is applied to both years so that masked pixels do not differ between them.
FL = pd.read_csv(os.path.join(PRO, "flare_sites_dza_2012_2019.csv"))
FL = FL[(FL.active_2012 == 1) | (FL.active_2019 == 1)]


def lights(vnl):
    src = rasterio.open(("/vsigzip/" if vnl.endswith(".gz") else "") + vnl)
    win = from_bounds(-9.0, 18.9, 12.2, 37.2, src.transform)
    arr = src.read(1, window=win).astype("float32")
    T = src.window_transform(win)
    H, Wd = arr.shape
    lat_c = T.f + T.e * (np.arange(H) + 0.5)
    lon_c = T.c + T.a * (np.arange(Wd) + 0.5)
    k = int(np.ceil(FLARE_RADIUS_KM / (abs(T.e) * 111))) + 1
    for _, f in FL.iterrows():
        r = int((T.f - f.Latitude) / -T.e)
        c = int((f.Longitude - T.c) / T.a)
        r0, c0 = max(r - k, 0), max(c - k, 0)
        yy = lat_c[r0:r + k + 1][:, None]
        xx = lon_c[c0:c + k + 1][None, :]
        m = (((yy - f.Latitude) * 111) ** 2
             + ((xx - f.Longitude) * 111 * np.cos(np.radians(f.Latitude))) ** 2) <= FLARE_RADIUS_KM ** 2
        arr[r0:r + k + 1, c0:c + k + 1][m] = 0
    zs = zonal_stats(P.geometry, arr, affine=T, stats=["sum"], nodata=-999)
    return [s["sum"] or 0.0 for s in zs]


out = pd.DataFrame({"rgph2008_commune_id": P.rgph2008_commune_id})
for yr in (2012, 2019):
    f = glob.glob(os.path.join(RAW, f"VNL_v21_npp_{yr}*_global*average_masked*.tif*"))
    if f:
        out[f"viirs{yr}_sum_radiance_ldmask"] = lights(f[0])
        print(f"Lights {yr}: {len(FL)} flare sites masked, from {os.path.basename(f[0])}")
if out.shape[1] > 1:
    pt = gpd.GeoDataFrame(FL, geometry=gpd.points_from_xy(FL.Longitude, FL.Latitude), crs=4326)
    nf = gpd.sjoin(pt, P[["rgph2008_commune_id", "geometry"]], predicate="within").groupby("rgph2008_commune_id").size()
    out["flare_sites_2012_2019"] = out.rgph2008_commune_id.map(nf).fillna(0).astype(int)
    out.to_csv(os.path.join(PRO, "commune_nightlights_2012_2019_ldmask.csv"), index=False)
    print("Wrote commune_nightlights_2012_2019_ldmask.csv")
else:
    print("No 2012 or 2019 VNL raster in data/raw; skipping the long-difference light totals")

# ---------------------------------------------------------------- 2. WorldPop 2019
wpf = glob.glob(os.path.join(RAW, "dza_ppp_2019_1km_Aggregated_UNadj.tif"))[0]
with rasterio.open(wpf) as w:
    wp = w.read(1, masked=True).filled(0).astype("float64")
    wp[wp < 0] = 0
    WT = w.transform
P["wp2019_pop"] = [s["sum"] or 0.0 for s in zonal_stats(P.geometry, wp, affine=WT, stats=["sum"], nodata=-1)]

nation = P.to_crs(ALBERS).unary_union
cent = gpd.GeoSeries(gpd.points_from_xy(P.commune_centroid_lon, P.commune_centroid_lat), crs=4326).to_crs(ALBERS)
for r in [10, 25, 50]:
    buf = cent.buffer(r * 1000, resolution=32)
    P[f"land_area_buffer{r}km"] = buf.intersection(nation).area.values / 1e6
    P[f"wp2019_pop_buffer{r}km"] = [s["sum"] or 0.0 for s in
                                    zonal_stats(buf.to_crs(4326), wp, affine=WT, stats=["sum"], nodata=-1)]
cols = ["rgph2008_commune_id", "wp2019_pop"] + [f"{a}{r}km" for r in [10, 25, 50]
                                                for a in ("wp2019_pop_buffer", "land_area_buffer")]
P[cols].to_csv(os.path.join(PRO, "commune_worldpop_2019.csv"), index=False)
print(f"Wrote commune_worldpop_2019.csv; national WorldPop 2019 total {P.wp2019_pop.sum():,.0f}")
