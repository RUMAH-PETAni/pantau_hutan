from fastapi import FastAPI, UploadFile, File, BackgroundTasks, HTTPException, Form
from fastapi.middleware.cors import CORSMiddleware
import uuid
import os

app = FastAPI(title="KPH Alert Prioritization API")

# Enable CORS for frontend integration
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory job status (for development, should move to SQLite/aiosqlite)
jobs = {}

@app.post("/api/analyze", status_code=202)
async def analyze_csv(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    inisiatif: str = Form("pantau_jejak"),
    rentang: int = Form(6)
):
    if inisiatif not in ["pantau_jejak", "lanskap"]:
        raise HTTPException(status_code=400, detail="Inisiatif tidak valid")
    print(f"DEBUG: analyze_csv received rentang={rentang} (type: {type(rentang)})")
    if rentang not in [1, 2, 6, 12]:
        raise HTTPException(status_code=400, detail="Rentang waktu tidak valid. Pilih 1, 2, 6, atau 12 bulan.")

    job_id = str(uuid.uuid4())
    temp_path = os.path.join(DATA_DIR, f"temp_{job_id}.csv")
    
    with open(temp_path, "wb") as f:
        f.write(await file.read())

    jobs[job_id] = {"status": "queued", "progress": 0, "message": "Memulai analisis..."}
    
    background_tasks.add_task(analyze_process, job_id, temp_path, inisiatif, rentang)
    
    return {"job_id": job_id, "status": "queued"}

@app.get("/api/status/{job_id}")
async def get_status(job_id: str):
    if job_id not in jobs:
        raise HTTPException(status_code=404, detail="Job ID tidak ditemukan")
    return jobs[job_id]

@app.get("/api/result/{job_id}")
async def get_result(job_id: str):
    if job_id not in jobs or jobs[job_id]["status"] != "done":
        raise HTTPException(status_code=404, detail="Hasil belum tersedia atau Job ID salah")
    return jobs[job_id].get("result", {})

@app.get("/api/export/{job_id}")
async def export_result(job_id: str, format: str = "kml"):
    if format not in ["kml", "pdf"]:
        raise HTTPException(status_code=400, detail="Format export tidak didukung")
    # Placeholder for export logic
    return {"message": f"Export {format} akan diimplementasikan"}

import asyncio
from utils.spatial import process_alerts, create_grid_prioritization
import pandas as pd
import json

DATA_DIR = os.getenv("DATA_DIR", "C:/Prioritisasi_Alert/data")

async def analyze_process(job_id: str, file_path: str, inisiatif: str, rentang: int):
    try:
        jobs[job_id]["status"] = "processing"
        jobs[job_id]["progress"] = 10
        jobs[job_id]["message"] = "Menganalisis tumpang susun lapisan..."

        # Paths to reference data (should exist in DATA_DIR)
        kawasan_path = os.path.join(DATA_DIR, "kawasan_hutan_kph.gpkg")
        konsesi_path = os.path.join(DATA_DIR, "izin_konsesi.gpkg")
        road_path = os.path.join(DATA_DIR, "jaringan_jalan.gpkg")
        dem_path = os.path.join(DATA_DIR, "srtm_elevasi.tif")
        tutupan_path = os.path.join(DATA_DIR, "tutupan_lahan.gpkg")

        # Basic check for reference data
        for p in [kawasan_path, konsesi_path, road_path]:
            if not os.path.exists(p):
                # For demo purposes, we might want to skip or fail
                jobs[job_id]["status"] = "error"
                jobs[job_id]["message"] = f"Data referensi tidak ditemukan: {os.path.basename(p)}"
                return

        # 1. Overlay & Enrichment (Run in separate thread to avoid blocking)
        print(f"Starting overlay for job {job_id} with range {rentang} months...")
        alerts_enriched = await asyncio.to_thread(
            process_alerts, file_path, kawasan_path, konsesi_path, road_path, dem_path, rentang
        )
        print(f"Overlay complete for job {job_id}. Rows: {len(alerts_enriched)}")
        jobs[job_id]["progress"] = 60
        jobs[job_id]["message"] = "Menghitung skor prioritas grid..."

        # 2. Grid Prioritization (Run in separate thread)
        # Load kawasan for lanskap concern score weighting
        import geopandas as gpd
        import fiona
        kawasan_gdf = None
        konsesi_gdf = None
        tutupan_gdf = None
        if inisiatif == "lanskap":
            if os.path.exists(kawasan_path):
                layers = fiona.listlayers(kawasan_path)
                kawasan_gdf = gpd.read_file(kawasan_path, layer=layers[0])
            if os.path.exists(konsesi_path):
                layers = fiona.listlayers(konsesi_path)
                konsesi_gdf = gpd.read_file(konsesi_path, layer=layers[0])
            if os.path.exists(tutupan_path):
                layers = fiona.listlayers(tutupan_path)
                tutupan_gdf = gpd.read_file(tutupan_path, layer=layers[0])

        print(f"Starting grid prioritization for job {job_id} (mode: {inisiatif})...")
        grid_result = await asyncio.to_thread(
            create_grid_prioritization, alerts_enriched, 5, inisiatif, kawasan_gdf, konsesi_gdf, tutupan_gdf
        )
        print(f"Grid prioritization complete for job {job_id}.")
        
        # 3. Format Output
        jobs[job_id]["progress"] = 100
        jobs[job_id]["status"] = "done"
        jobs[job_id]["message"] = "Analisis selesai."

        # Determine ranking column based on mode
        score_col = "luas_ilegal_ha" if inisiatif == "pantau_jejak" else "final_score"
        if score_col not in grid_result.columns:
            score_col = "final_score"

        # Build top10 summary
        top10_cols = ['grid_id', score_col, 'priority_class', 'alert_count']
        if inisiatif == "pantau_jejak" and 'luas_ilegal_ha' in grid_result.columns:
            top10_cols.append('luas_ilegal_ha')
        
        # Use set for uniqueness then convert back to list while preserving order
        seen = set()
        top10_cols = [c for c in top10_cols if c in grid_result.columns and not (c in seen or seen.add(c))]

        top10 = (
            grid_result[grid_result[score_col] > 0]
            .sort_values(score_col, ascending=False)
            .head(10)[top10_cols]
            .rename(columns={score_col: 'concern_score'})
            .to_dict('records')
        )

        # Count illegal alerts
        ilegal_count = int((alerts_enriched['status_legalitas'] == 'Ilegal').sum()) \
            if 'status_legalitas' in alerts_enriched.columns else 0

        # Build alert points GeoJSON (for marker clustering in frontend)
        point_cols = ['geometry', 'alert_date', 'confidence', 'area_ha', 'status_legalitas', 'dist_road_m', 'elevation_m', 'slope', 'sensor_info']
        point_cols = [c for c in point_cols if c in alerts_enriched.columns]
        alerts_points_gdf = alerts_enriched[point_cols].copy()
        alerts_points_gdf['alert_date'] = alerts_points_gdf['alert_date'].astype(str)

        jobs[job_id]["result"] = {
            "geojson": json.loads(grid_result.to_json()),
            "alert_points": json.loads(alerts_points_gdf.to_json()),
            "summary": {
                "total_alerts": len(alerts_enriched),
                "ilegal_alerts": ilegal_count,
                "mode": inisiatif,
                "rentang_bulan": rentang,
                "top10": top10
            }
        }
    except Exception as e:
        jobs[job_id]["status"] = "error"
        jobs[job_id]["message"] = f"Terjadi kesalahan: {str(e)}"

@app.get("/api/reference/{layer_name}")
async def get_reference_layer(layer_name: str):
    paths = {
        "kawasan": os.path.join(DATA_DIR, "kawasan_hutan_kph.gpkg"),
        "konsesi": os.path.join(DATA_DIR, "izin_konsesi.gpkg"),
        "jalan": os.path.join(DATA_DIR, "jaringan_jalan.gpkg"),
        "tutupan": os.path.join(DATA_DIR, "tutupan_lahan.gpkg"),
    }
    
    print(f"DEBUG: Received request for reference layer: '{layer_name}'")
    if layer_name not in paths:
        raise HTTPException(status_code=404, detail="Layer not found")
        
    path = paths[layer_name]
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail=f"File {path} not found")
        
    try:
        from utils.spatial import _read_gpkg
        gdf = _read_gpkg(path).to_crs("EPSG:4326")
        return json.loads(gdf.to_json())
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/api/readme")
async def get_readme():
    readme_path = os.path.join(os.path.dirname(DATA_DIR), "frontend", "README.md")
    if not os.path.exists(readme_path):
        # Try root as fallback
        readme_path = os.path.join(os.path.dirname(DATA_DIR), "README.md")
        
    if not os.path.exists(readme_path):
        raise HTTPException(status_code=404, detail="README.md not found")
        
    with open(readme_path, "r", encoding="utf-8") as f:
        return {"content": f.read()}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
