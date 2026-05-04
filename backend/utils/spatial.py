"""
spatial.py — KPH Guard Geospatial Analysis Engine
Metodologi: Nathania et al. (2022), TN_GLAD Use Cases v5, WRI Indonesia.
"""

import geopandas as gpd
import pandas as pd
from shapely.geometry import Point
import numpy as np
import os
import fiona

import jenkspy
from scipy.stats import zscore


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: Read first layer from GeoPackage (handles multi-layer files)
# ─────────────────────────────────────────────────────────────────────────────
def _read_gpkg(path: str) -> gpd.GeoDataFrame:
    layers = fiona.listlayers(path)
    return gpd.read_file(path, layer=layers[0])


# ─────────────────────────────────────────────────────────────────────────────
# HELPER: Determine legalitas based on TN_GLAD v5 Table 2 (UU No. 18/2013)
# ─────────────────────────────────────────────────────────────────────────────
def _tentukan_legalitas(row) -> str:
    """
    Ref: Tabel 2, TN_GLAD Use Cases v5 (WRI Indonesia, 2022)
    - HK / HL: ILEGAL (kecuali IPPKH di HL yang izinkan tebang)
    - HP: LEGAL jika dalam konsesi, ILEGAL jika di luar konsesi
    """
    fungsi     = str(row.get('fungsi', '')).strip()
    jenis_izin = row.get('jenis_izin', None)
    dalam_konsesi = pd.notnull(jenis_izin) and str(jenis_izin).strip() != ''

    if fungsi in ['Hutan Konservasi']:
        return 'Ilegal'  # Semua penebangan di HK = ilegal

    if fungsi in ['Hutan Lindung']:
        if dalam_konsesi and str(jenis_izin) == 'IPPKH':
            return 'Legal'  # IPPKH mengizinkan penebangan di HL
        return 'Ilegal'

    # Hutan Produksi (HP, HPT, HPK)
    if dalam_konsesi:
        return 'Legal'
    return 'Ilegal'


# ─────────────────────────────────────────────────────────────────────────────
# STEP 1: Load, filter, and enrich alerts from GFW CSV
# ─────────────────────────────────────────────────────────────────────────────
def process_alerts(csv_path, kawasan_path, konsesi_path, road_path, dem_path,
                   rentang_bulan=3):
    """
    Load GFW CSV → spatial join kawasan + konsesi → enrich with road dist & elevation.
    Returns enriched GeoDataFrame with status_legalitas column.

    rentang_bulan: default 3 (standar operasional Pantau Jejak per TN_GLAD v5)
    """

    # ── 1. Load CSV ──────────────────────────────────────────────────────────
    df = pd.read_csv(csv_path)

    # Map GFW column names → internal names
    df = df.rename(columns={
        'gfw_integrated_dist_alerts__date':       'alert_date',
        'gfw_integrated_dist_alerts__confidence': 'confidence',
    })

    # Estimate luas if missing: integrated GFW pixel (resampled to 10m) = 10m x 10m = 100m2 = 0.01 ha
    if 'area_ha' not in df.columns:
        df['area_ha'] = 0.01

    # Extract sensor information
    def get_sensors(row):
        s = []
        if str(row.get('umd_glad_landsat_alerts__confidence', 'not_detected')) != 'not_detected':
            s.append('GLAD-L')
        if str(row.get('umd_glad_sentinel2_alerts__confidence', 'not_detected')) != 'not_detected':
            s.append('GLAD-S2')
        if str(row.get('wur_radd_alerts__confidence', 'not_detected')) != 'not_detected':
            s.append('RADD')
        return ', '.join(s) if s else 'Integrated'

    if 'umd_glad_landsat_alerts__confidence' in df.columns:
        df['sensor_info'] = df.apply(get_sensors, axis=1)
    else:
        df['sensor_info'] = 'Integrated'

    geometry = [Point(xy) for xy in zip(df.longitude, df.latitude)]
    alerts = gpd.GeoDataFrame(df, geometry=geometry, crs="EPSG:4326")

    # ── 2. Filter: Confidence ─────────────────────────────────────────────────
    print(f"Total alerts in CSV: {len(alerts)}")
    alerts = alerts[alerts['confidence'].isin(['high', 'highest'])]
    print(f"After confidence filter (high/highest): {len(alerts)}")

    # ── 3. Filter: Date window ────────────────────────────────────────────────
    alerts['alert_date'] = pd.to_datetime(alerts['alert_date'])
    if rentang_bulan == 0:
        print(f"Date filter: DISABLED — memproses semua {len(alerts)} alert.")
    else:
        cutoff = pd.Timestamp.now() - pd.DateOffset(months=rentang_bulan)
        alerts = alerts[alerts['alert_date'] >= cutoff]
        print(f"After date filter (last {rentang_bulan} months, cutoff {cutoff.date()}): {len(alerts)}")

    if len(alerts) == 0:
        raise ValueError(
            f"Tidak ada alert dalam {rentang_bulan} bulan terakhir dengan confidence high/highest. "
            f"Coba gunakan rentang waktu lebih panjang (2 atau 6 bulan)."
        )

    # ── 4. Load reference data ────────────────────────────────────────────────
    kawasan = _read_gpkg(kawasan_path).to_crs("EPSG:4326")
    konsesi = _read_gpkg(konsesi_path).to_crs("EPSG:4326")
    roads   = _read_gpkg(road_path).to_crs("EPSG:4326")

    # ── 5. Filter: Kawasan Hutan (inner join → only inside forest) ────────────
    kawasan_slim = kawasan[['fungsi', 'geometry']].copy()
    if 'nama_kawasan' in kawasan.columns:
        kawasan_slim['nama_kawasan'] = kawasan['nama_kawasan']

    alerts_in_forest = gpd.sjoin(alerts, kawasan_slim,
                                 how="inner", predicate="within")
    # Drop join artifacts and any duplicate suffix columns
    drop_cols = [c for c in alerts_in_forest.columns
                 if c.endswith('_left') or c.endswith('_right') or c == 'index_right']
    alerts_in_forest = alerts_in_forest.drop(columns=drop_cols, errors='ignore')
    print(f"Alerts inside kawasan hutan: {len(alerts_in_forest)}")

    if len(alerts_in_forest) == 0:
        raise ValueError(
            "Tidak ada alert yang jatuh di dalam kawasan hutan. "
            "Pastikan file kawasan_hutan_kph.gpkg mencakup wilayah area CSV Anda."
        )

    # ── 6. Legalitas: Overlay with konsesi (left join) ────────────────────────
    konsesi_slim = konsesi[['jenis_izin', 'geometry']].copy()
    if 'pemegang_izin' in konsesi.columns:
        konsesi_slim = konsesi[['jenis_izin', 'pemegang_izin', 'geometry']].copy()

    alerts_legalitas = gpd.sjoin(alerts_in_forest, konsesi_slim,
                                 how="left", predicate="within",
                                 lsuffix='left', rsuffix='konsesi')
    # Drop join artifacts
    drop_cols = [c for c in alerts_legalitas.columns
                 if c == 'index_konsesi' or c.endswith('_left') or c.endswith('_right')]
    alerts_legalitas = alerts_legalitas.drop(columns=drop_cols, errors='ignore')
    # Normalize jenis_izin column name (sjoin may suffix it)
    if 'jenis_izin_konsesi' in alerts_legalitas.columns and 'jenis_izin' not in alerts_legalitas.columns:
        alerts_legalitas = alerts_legalitas.rename(columns={'jenis_izin_konsesi': 'jenis_izin'})

    # Apply legalitas rule per row
    alerts_legalitas['status_legalitas'] = alerts_legalitas.apply(
        _tentukan_legalitas, axis=1
    )

    # ── 7. Enrich: Distance to nearest road ───────────────────────────────────
    alerts_proj  = alerts_legalitas.to_crs("EPSG:3857")
    roads_proj   = roads.to_crs("EPSG:3857")

    # Use spatial index for efficiency
    roads_sindex = roads_proj.sindex
    def _min_road_dist(point):
        # nearest() returns indices; use return_all=False for single nearest
        try:
            idx = list(roads_sindex.nearest(point, return_all=False))
            return roads_proj.iloc[idx].distance(point).min()
        except Exception:
            return roads_proj.distance(point).min()

    alerts_legalitas = alerts_legalitas.copy()
    alerts_legalitas['dist_road_m'] = alerts_proj.geometry.apply(_min_road_dist)
    alerts_legalitas['risiko_akses'] = alerts_legalitas['dist_road_m'].apply(
        lambda d: 'Tinggi' if d <= 500 else ('Sedang' if d <= 2000 else 'Rendah')
    )
    print(f"Road enrichment done. Avg dist: {alerts_legalitas['dist_road_m'].mean():.0f}m")

    # ── 8. Enrich: Elevation & Slope from SRTM (optional) ─────────────────────
    if dem_path and os.path.exists(dem_path):
        import rasterio
        from rasterio.windows import Window
        
        with rasterio.open(dem_path) as src:
            transform = src.transform
            # Detect if CRS is in degrees or meters
            res_x, res_y = transform[0], -transform[4]
            if src.crs and src.crs.is_geographic:
                # Approx conversion from degrees to meters for Indonesia
                res_m = res_x * 111320
            else:
                # Already in meters (e.g. UTM)
                res_m = res_x
            
            print(f"DEBUG Slope: CRS={src.crs}, res_x={res_x}, res_m={res_m}")
            
            coord_list = list(zip(alerts_legalitas.geometry.x,
                                  alerts_legalitas.geometry.y))
            
            elevs = []
            slopes = []
            
            for lon, lat in coord_list:
                r, c = src.index(lon, lat)
                # Read 3x3 window around point
                window = Window(c - 1, r - 1, 3, 3)
                # Read data, handle edges by filling with center value
                data = src.read(1, window=window, boundless=True, fill_value=0)
                
                z = data.astype(float)
                # If window is mostly 0 (outside raster), set center to 0
                center_val = z[1, 1]
                elevs.append(center_val)
                
                # Horn's Slope Algorithm (approximate)
                # [z1 z2 z3]
                # [z4 z5 z6]
                # [z7 z8 z9]
                dz_dx = ((z[0,2] + 2*z[1,2] + z[2,2]) - (z[0,0] + 2*z[1,0] + z[2,0])) / (8 * res_m)
                dz_dy = ((z[0,0] + 2*z[0,1] + z[0,2]) - (z[2,0] + 2*z[2,1] + z[2,2])) / (8 * res_m)
                
                slope_rad = np.arctan(np.sqrt(dz_dx**2 + dz_dy**2))
                slopes.append(np.degrees(slope_rad))
                
            alerts_legalitas['elevation_m'] = elevs
            alerts_legalitas['slope'] = slopes
        print("Elevation & Slope calculated from SRTM.")
    else:
        alerts_legalitas['elevation_m'] = 0
        alerts_legalitas['slope'] = 0
        print("SRTM file not found — elevation/slope set to 0.")

    return alerts_legalitas


# ─────────────────────────────────────────────────────────────────────────────
# STEP 2: Build 5×5 km fishnet grid and calculate priority scores
# ─────────────────────────────────────────────────────────────────────────────
def create_grid_prioritization(alerts_gdf: gpd.GeoDataFrame,
                               grid_size_km: int = 5,
                               method: str = "pantau_jejak",
                               kawasan_gdf: gpd.GeoDataFrame = None,
                               konsesi_gdf: gpd.GeoDataFrame = None,
                               tutupan_gdf: gpd.GeoDataFrame = None) -> gpd.GeoDataFrame:
    """
    Build 5×5 km grid and rank cells by priority.

    Mode `pantau_jejak` (TN_GLAD v5, hal. 5):
        - Rank by TOTAL LUAS ILEGAL per grid (no concern score)
        - Status legalitas is binary; area size is the ranking criterion

    Mode `lanskap` (TN_GLAD v5, hal. 10-11):
        - Final Score = Jumlah Alert × Concern Score
        - Concern Score = Σ(Luas_Kawasan_Berbobot) / Luas_Grid
        - Bobot: HK/HL = 2×, HP = 1×
        - Classify by Jenks Natural Breaks → 5 classes
    """

    # ── 1. Project to local UTM for accurate metric grid ─────────────────────
    utm_crs = alerts_gdf.estimate_utm_crs()
    alerts_utm = alerts_gdf.to_crs(utm_crs)
    xmin, ymin, xmax, ymax = alerts_utm.total_bounds

    # ── 2. Build fishnet grid ─────────────────────────────────────────────────
    grid_m = grid_size_km * 1000
    from shapely.geometry import box as shapely_box

    xs = np.arange(xmin, xmax + grid_m, grid_m)
    ys = np.arange(ymin, ymax + grid_m, grid_m)

    cells = [shapely_box(x, y, x + grid_m, y + grid_m)
             for x in xs[:-1] for y in ys[:-1]]

    grid = gpd.GeoDataFrame({'geometry': cells}, crs=utm_crs)
    grid['grid_id'] = range(len(grid))

    # ── 3. Spatial join: alerts → grid ───────────────────────────────────────
    joined = gpd.sjoin(alerts_utm, grid, how="inner", predicate="within")

    if len(joined) == 0:
        print("Warning: No alerts fell within any grid cell.")
        grid['alert_count']     = 0
        grid['area_ha']         = 0
        grid['concern_score']   = 0
        grid['final_score']     = 0
        grid['priority_class']  = 'No Alerts'
        return grid.to_crs("EPSG:4326")

    print(f"Grid cells with alerts: {joined['index_right'].nunique()} of {len(grid)} total cells")
    print(f"Alert distribution: min={joined.groupby('index_right').size().min()}, "
          f"max={joined.groupby('index_right').size().max()}, "
          f"mean={joined.groupby('index_right').size().mean():.1f}")

    # ── 4. Aggregate stats per grid ───────────────────────────────────────────
    agg_base = joined.groupby('index_right').agg(
        alert_count=('alert_date', 'count'),
        area_ha=('area_ha', 'sum'),
    ).reset_index().rename(columns={'index_right': 'grid_id'})

    if method == "pantau_jejak":
        # Luas ILEGAL sebagai primary ranking (TN_GLAD v5, hal. 5)
        illegal = joined[joined['status_legalitas'] == 'Ilegal']
        agg_illegal = illegal.groupby('index_right').agg(
            luas_ilegal_ha=('area_ha', 'sum'),
            alert_ilegal=('alert_date', 'count'),
        ).reset_index().rename(columns={'index_right': 'grid_id'})
        agg_base = agg_base.merge(agg_illegal, on='grid_id', how='left').fillna(0)

    grid = grid.merge(agg_base, on='grid_id', how='left').fillna(0)

    # ── 5. Mode-specific scoring ──────────────────────────────────────────────
    if method == "pantau_jejak":
        _score_pantau_jejak(grid)
    else:
        _score_lanskap(grid, alerts_utm, kawasan_gdf, utm_crs, tutupan_gdf)

    # ── 6. Jenks classification ───────────────────────────────────────────────
    grid = _klasifikasi_jenks(grid, score_col='final_score')

    # ── 7. Grid 1x1 km (Tahap Kedua — Mode Lanskap) ──────────────────────────
    if method == "lanskap" and konsesi_gdf is not None:
        grid = _refine_to_1x1_grid(grid, alerts_utm, konsesi_gdf, utm_crs)

    return grid.to_crs("EPSG:4326")


# ─────────────────────────────────────────────────────────────────────────────
# Scoring: Pantau Jejak — rank by total illegal area (TN_GLAD v5 hal. 5)
# ─────────────────────────────────────────────────────────────────────────────
def _score_pantau_jejak(grid: gpd.GeoDataFrame) -> None:
    """
    Pantau Jejak does NOT use Concern Score.
    Ranking criterion: total illegal forest area (Ha) per grid.
    Z-Score is computed for statistical clustering identification only.
    """
    if 'luas_ilegal_ha' not in grid.columns:
        grid['luas_ilegal_ha'] = 0
    if 'alert_ilegal' not in grid.columns:
        grid['alert_ilegal'] = 0

    # Z-Score for clustering identification (TN_GLAD v5, hal. 4)
    if grid['alert_ilegal'].std() > 0:
        grid['z_score'] = pd.Series(zscore(grid['alert_ilegal']), index=grid.index).fillna(0)
    else:
        grid['z_score'] = 0.0

    # Final score = luas ilegal (ranking primary criterion)
    grid['concern_score'] = 0.0  # Not used in pantau_jejak
    grid['final_score']   = grid['luas_ilegal_ha']


# ─────────────────────────────────────────────────────────────────────────────
# Scoring: Lanskap — Concern Score × Alert Count (TN_GLAD v5 hal. 10-11)
# ─────────────────────────────────────────────────────────────────────────────
def _score_lanskap(grid: gpd.GeoDataFrame,
                   alerts_utm: gpd.GeoDataFrame,
                   kawasan_gdf,
                   utm_crs: str,
                   tutupan_gdf=None) -> None:
    """
    Concern Score = ((Σ(Luas_Kawasan_Berbobot) / Luas_Grid) + (Σ(Luas_Tutupan_Berbobot) / Luas_Grid)) / 2
    Final Score   = Jumlah Alert × Concern Score

    Bobot Kawasan:
        HK/HL → 2.0
        HP    → 1.0
    Bobot Tutupan:
        Primer   → 3.0
        Sekunder → 2.0
        Lainnya  → 1.0
    """
    def _bobot(fungsi: str) -> float:
        return 2.0 if str(fungsi) in ['Hutan Konservasi', 'Hutan Lindung'] else 1.0
        
    def _bobot_tutupan(tutupan: str) -> float:
        t = str(tutupan).lower()
        if 'primer' in t: return 3.0
        if 'sekunder' in t: return 2.0
        return 1.0

    concern_scores = []

    kaw_utm = kawasan_gdf.to_crs(utm_crs) if kawasan_gdf is not None else None
    kaw_sindex = kaw_utm.sindex if kaw_utm is not None else None
    
    tut_utm = tutupan_gdf.to_crs(utm_crs) if tutupan_gdf is not None else None
    tut_sindex = tut_utm.sindex if tut_utm is not None else None

    for _, cell in grid.iterrows():
        cell_geom = cell.geometry
        cell_area = cell_geom.area
        if cell_area == 0:
            concern_scores.append(0.0)
            continue
            
        kaw_score = 1.0
        if kaw_utm is not None:
            candidates = list(kaw_sindex.intersection(cell_geom.bounds))
            if candidates:
                kaw_subset = kaw_utm.iloc[candidates]
                weighted_sum = 0.0
                for _, kaw_row in kaw_subset.iterrows():
                    inter = kaw_row.geometry.intersection(cell_geom)
                    weighted_sum += inter.area * _bobot(kaw_row.get('fungsi', ''))
                kaw_score = weighted_sum / cell_area
                
        tut_score = 1.0
        if tut_utm is not None:
            candidates_tut = list(tut_sindex.intersection(cell_geom.bounds))
            if candidates_tut:
                tut_subset = tut_utm.iloc[candidates_tut]
                tut_weighted = 0.0
                for _, t_row in tut_subset.iterrows():
                    inter = t_row.geometry.intersection(cell_geom)
                    tut_weighted += inter.area * _bobot_tutupan(t_row.get('tutupan_lahan', ''))
                tut_score = tut_weighted / cell_area

        # Combine scores (average of kaw_score and tut_score)
        concern_scores.append((kaw_score + tut_score) / 2.0)

    grid['concern_score'] = concern_scores
    grid['final_score']   = grid['alert_count'] * grid['concern_score']


# ─────────────────────────────────────────────────────────────────────────────
# Jenks Natural Breaks classification → 5 classes
# ─────────────────────────────────────────────────────────────────────────────
def _klasifikasi_jenks(grid: gpd.GeoDataFrame,
                       score_col: str = 'final_score') -> gpd.GeoDataFrame:
    """
    5 Kelas (TN_GLAD v5, hal. 11):
        Very Low  = Tidak Genting
        Low       = Kurang Genting
        Medium    = Cukup Genting
        High      = Genting
        Critical  = Sangat Genting
    """
    labels = ['Very Low', 'Low', 'Medium', 'High', 'Critical']
    scores = grid[score_col].fillna(0)
    active = scores[scores > 0]

    if len(active.unique()) >= 5:
        try:
            breaks = jenkspy.jenks_breaks(scores, n_classes=5)
            grid['priority_class'] = pd.cut(
                scores, bins=breaks, labels=labels, include_lowest=True
            ).astype(str)
            return grid
        except Exception as e:
            print(f"Jenks failed ({e}), falling back to quantile split.")

    # Fallback: simple threshold classification
    grid['priority_class'] = 'Very Low'
    if len(active) > 0:
        q75 = active.quantile(0.75)
        q50 = active.quantile(0.50)
        q25 = active.quantile(0.25)
        grid.loc[scores >= q75, 'priority_class'] = 'Critical'
        grid.loc[(scores >= q50) & (scores < q75), 'priority_class'] = 'High'
        grid.loc[(scores >= q25) & (scores < q50), 'priority_class'] = 'Medium'
        grid.loc[(scores > 0)   & (scores < q25), 'priority_class'] = 'Low'

    return grid

def _read_gpkg(path: str) -> gpd.GeoDataFrame:
    """Read a GPKG file safely, handling multiple layers by taking the first one."""
    import fiona
    layers = fiona.listlayers(path)
    if not layers:
        raise ValueError(f"No layers found in {path}")
    return gpd.read_file(path, layer=layers[0])

# ─────────────────────────────────────────────────────────────────────────────
# Grid 1x1 km Refinement (Tahap Kedua - Mode Lanskap)
# ─────────────────────────────────────────────────────────────────────────────
def _refine_to_1x1_grid(grid_5x5: gpd.GeoDataFrame,
                        alerts_utm: gpd.GeoDataFrame,
                        konsesi_gdf: gpd.GeoDataFrame,
                        utm_crs: str) -> gpd.GeoDataFrame:
    """
    1. Terapkan grid 1×1 km hanya di dalam 10-20 sel grid 5×5 km tergenting
    2. Eliminasi sel 1×1 km yang bertampalan dengan area konsesi
    3. Hitung kepadatan (densitas) alert dalam setiap sel 1×1 km
    4. Sel dengan kepadatan tertinggi = Area Verifikasi
    """
    # 1. Pilih top grids (Critical / High)
    top_grids = grid_5x5[grid_5x5['priority_class'].isin(['Critical', 'High'])]
    if len(top_grids) == 0:
        # Fallback to top 10 by final_score
        top_grids = grid_5x5.sort_values('final_score', ascending=False).head(10)
    
    if len(top_grids) == 0:
        return grid_5x5 # Nothing to refine

    # 2. Build 1x1 km fishnet inside top grids
    grid_1km_m = 1000
    from shapely.geometry import box as shapely_box
    cells_1x1 = []
    
    for _, top_row in top_grids.iterrows():
        bounds = top_row.geometry.bounds # xmin, ymin, xmax, ymax
        xs = np.arange(bounds[0], bounds[2], grid_1km_m)
        ys = np.arange(bounds[1], bounds[3], grid_1km_m)
        for x in xs:
            for y in ys:
                cells_1x1.append(shapely_box(x, y, x + grid_1km_m, y + grid_1km_m))
                
    grid_1x1 = gpd.GeoDataFrame({'geometry': cells_1x1}, crs=utm_crs)
    
    # 3. Eliminasi sel yang bertampalan dengan konsesi
    if konsesi_gdf is not None:
        konsesi_utm = konsesi_gdf.to_crs(utm_crs)
        # Find intersecting grids
        intersects = gpd.sjoin(grid_1x1, konsesi_utm[['geometry']], how="inner", predicate="intersects")
        # Drop them
        if not intersects.empty:
            grid_1x1 = grid_1x1.drop(intersects.index.unique())
            
    if len(grid_1x1) == 0:
        print("Warning: All 1x1 grids eliminated by konsesi.")
        return grid_5x5
        
    # Reset index so that index_right in sjoin matches grid_id perfectly
    grid_1x1 = grid_1x1.reset_index(drop=True)
    grid_1x1['grid_id'] = range(len(grid_1x1))
    
    # 4. Hitung kepadatan (jumlah alert per sel)
    joined = gpd.sjoin(alerts_utm, grid_1x1, how="inner", predicate="within")
    
    if len(joined) == 0:
        grid_1x1['alert_count'] = 0
        grid_1x1['area_ha'] = 0
        grid_1x1['final_score'] = 0
        grid_1x1['priority_class'] = 'Very Low'
        return grid_1x1
        
    agg_base = joined.groupby('index_right').agg(
        alert_count=('alert_date', 'count'),
        area_ha=('area_ha', 'sum')
    ).reset_index().rename(columns={'index_right': 'grid_id'})
    
    grid_1x1 = grid_1x1.merge(agg_base, on='grid_id', how='left').fillna(0)
    
    # Score for 1x1 grid is just the density (alert_count)
    grid_1x1['final_score'] = grid_1x1['alert_count']
    
    # Klasifikasi ulang menggunakan Jenks (atau simple ranking)
    grid_1x1 = _klasifikasi_jenks(grid_1x1, score_col='final_score')
    
    print(f"Refined {len(top_grids)} 5x5 grids into {len(grid_1x1)} 1x1 grids (after konsesi elimination).")
    return grid_1x1
