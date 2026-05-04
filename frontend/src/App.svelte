<script lang="ts">
  import { onMount } from "svelte";
  import {
    Upload,
    Map as MapIcon,
    BarChart2,
    Shield,
    Settings,
    ChevronRight,
    X,
    Loader2,
    Download,
    Satellite,
  } from "lucide-svelte";
  import "leaflet/dist/leaflet.css";

  let map: any = $state();
  let activeTab = $state("dashboard");
  let isUploading = $state(false);
  let uploadProgress = $state(0);
  let isAnalyzing = $state(false);
  let statusMessage = $state("");
  let showGrid = $state(true);
  let activeBasemap = $state("dark");
  let baseTileLayer: any = null;

  onMount(() => {
    // Leaflet is loaded via CDN in index.html
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const L = (window as any).L;
    map = L.map("map", { zoomControl: false }).setView([-0.7893, 113.9213], 5);

    baseTileLayer = L.tileLayer(
      "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
      {
        attribution: "&copy; OpenStreetMap contributors",
      },
    ).addTo(map);

    L.control.zoom({ position: "bottomleft" }).addTo(map);
  });

  let results: any = $state(null);
  let currentFile: File | null = $state(null);
  let selectedInisiatif = $state("pantau_jejak");
  let selectedRentang = $state(1);
  let mapLayers: any[] = $state([]);
  let isMinimized = $state(false);
  let showPoints = $state(true); // Toggle alert point clusters
  let clusterLayer: any = $state(null); // Reference to MarkerCluster layer
  let gridGeoLayer: any = $state(null); // Reference to the grid GeoJSON layer

  let referenceLayers = $state({
    kawasan: { visible: false, layer: null },
    konsesi: { visible: false, layer: null },
    jalan: { visible: false, layer: null },
    tutupan: { visible: false, layer: null },
  });

  async function handleFileUpload(event) {
    currentFile = event.target.files[0];
    if (!currentFile) return;
    runAnalysis();
  }

  async function runAnalysis() {
    if (!currentFile) {
      alert("Silakan unggah file CSV terlebih dahulu melalui sidebar.");
      return;
    }

    isUploading = true;
    uploadProgress = 10;

    // Clear previous map layers
    mapLayers.forEach((layer) => map.removeLayer(layer));
    mapLayers = [];

    console.log(
      `DEBUG FRONTEND: Running analysis: inisiatif=${selectedInisiatif}, rentang=${selectedRentang}`,
    );
    const formData = new FormData();
    formData.append("file", currentFile);
    formData.append("inisiatif", selectedInisiatif);
    formData.append("rentang", selectedRentang.toString());

    try {
      const uploadRes = await fetch("http://localhost:8000/api/analyze", {
        method: "POST",
        body: formData,
      });

      if (!uploadRes.ok) throw new Error("Gagal mengunggah file");
      const { job_id } = await uploadRes.json();

      isAnalyzing = true;
      // Poll status
      const poll = setInterval(async () => {
        try {
          const statusRes = await fetch(
            `http://localhost:8000/api/status/${job_id}`,
          );
          const status = await statusRes.json();
          statusMessage = status.message || "Memproses...";

          if (status.status === "done") {
            clearInterval(poll);
            isAnalyzing = false;
            fetchResults(job_id);
          } else if (status.status === "error") {
            clearInterval(poll);
            isAnalyzing = false;
            alert(status.message);
          }
        } catch (e) {
          console.error("Polling error", e);
        }
      }, 1000);
    } catch (error: any) {
      isAnalyzing = false;
      alert("Terjadi kesalahan: " + error.message);
    } finally {
      isUploading = false;
    }
  }

  async function fetchResults(jobId) {
    const res = await fetch(`http://localhost:8000/api/result/${jobId}`);
    results = await res.json();
    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const L = (window as any).L;

    // ── 1. Render Grid polygons ──────────────────────────────────────────────
    if (results.geojson) {
      gridGeoLayer = L.geoJSON(results.geojson, {
        style: (feature) => ({
          fillColor: getPriorityColor(feature.properties.priority_class),
          weight: 1,
          opacity: 1,
          color: "rgba(255,255,255,0.4)",
          fillOpacity: feature.properties.alert_count > 0 ? 0.65 : 0.08,
        }),
        onEachFeature: (feature, layer) => {
          const p = feature.properties;
          const scoreLabel =
            p.luas_ilegal_ha > 0
              ? `Luas Ilegal: <b>${p.luas_ilegal_ha.toFixed(2)} Ha</b>`
              : `Final Score: <b>${(p.final_score || 0).toFixed(3)}</b>`;
          layer.bindPopup(`
            <div style="font-family:sans-serif;min-width:160px">
              <b>Grid #${p.grid_id}</b><br>
              Prioritas: <b style="color:${getPriorityColor(p.priority_class)}">${p.priority_class}</b><br>
              ${scoreLabel}<br>
              Jumlah Alert: ${p.alert_count || 0}<br>
              Alert Ilegal: ${p.alert_ilegal || "-"}
            </div>
          `);
        },
      }).addTo(map);
      mapLayers.push(gridGeoLayer);
      if (results.geojson.features.length > 0)
        map.fitBounds(gridGeoLayer.getBounds());
    }

    // ── 2. Render Alert Point Clusters ───────────────────────────────────────
    if (results.alert_points && (window as any).L?.MarkerClusterGroup) {
      if (clusterLayer) map.removeLayer(clusterLayer);

      clusterLayer = L.markerClusterGroup({
        maxClusterRadius: 40,
        iconCreateFunction: (cluster) => {
          const markers = cluster.getAllChildMarkers();
          const hasAccessible = markers.some((m: any) => {
            const p = m.feature_props; // We'll store props here
            return p && p.dist_road_m < 500;
          });

          const count = cluster.getChildCount();
          const size = count < 10 ? 28 : count < 100 ? 36 : 44;
          const pulseClass = hasAccessible ? "cluster-pulse" : "";

          return L.divIcon({
            html: `
              <div class="cluster-wrapper ${pulseClass}">
                <div class="cluster-icon" style="width:${size}px;height:${size}px;line-height:${size}px">
                  ${count}
                </div>
              </div>
            `,
            className: "",
            iconSize: [size, size],
          });
        },
      });

      results.alert_points.features.forEach((f) => {
        const [lon, lat] = f.geometry.coordinates;
        const p = f.properties;
        const isIlegal = p.status_legalitas === "Ilegal";
        const dotColor = isIlegal ? "#ef4444" : "#22c55e";

        const marker = L.marker([lat, lon], {
          icon: L.divIcon({
            html: `
              <div class="alert-marker-container">
                <div class="alert-dot" style="background-color: ${dotColor}"></div>
                ${p.dist_road_m < 500 ? `<div class="pulse-ring highlight" style="border-color: ${dotColor}"></div>` : ""}
              </div>
            `,
            className: "",
            iconSize: [16, 16],
            iconAnchor: [8, 8],
          }),
        }) as any;

        // Store properties on the marker instance for cluster check
        marker.feature_props = p;

        marker.bindPopup(`
          <div style="font-family:sans-serif;font-size:12px;min-width:180px">
            <b style="color:${dotColor};font-size:14px">${p.status_legalitas || "Unknown"}</b><br>
            <hr style="margin:4px 0;opacity:0.2">
            Tanggal: <b>${p.alert_date || "-"}</b><br>
            Luas: <b>${p.area_ha ? p.area_ha.toFixed(2) + " Ha" : "-"}</b><br>
            Confidence: <b>${p.confidence || "-"}</b><br>
            Deteksi Sensor: <b>${p.sensor_info || "Integrated"}</b><br>
            <hr style="margin:4px 0;opacity:0.2">
            Koordinat: <b>${lat.toFixed(5)}, ${lon.toFixed(5)}</b><br>
            Estimasi Jarak dengan Akses Jalan Terdekat: <b>${typeof p.dist_road_m === "number" ? p.dist_road_m.toFixed(0) + " m" : "-"}</b><br>
            Elevasi: <b>${typeof p.elevation_m === "number" ? p.elevation_m.toFixed(0) + " mdp" : "-"}</b><br>
            Kelerengan: <b>${typeof p.slope === "number" ? p.slope.toFixed(1) + "°" : "-"}</b>
          </div>
        `);
        clusterLayer.addLayer(marker);
      });

      if (showPoints) map.addLayer(clusterLayer);
    }
  }

  function togglePoints() {
    showPoints = !showPoints;
    if (!clusterLayer) return;
    if (showPoints) map.addLayer(clusterLayer);
    else map.removeLayer(clusterLayer);
  }

  function zoomToGrid(gridId: number) {
    if (!gridGeoLayer) return;

    let targetLayer: any = null;
    gridGeoLayer.eachLayer((layer: any) => {
      if (layer.feature.properties.grid_id === gridId) {
        targetLayer = layer;
      }
    });

    if (targetLayer) {
      map.fitBounds(targetLayer.getBounds(), {
        padding: [50, 50],
        maxZoom: 15,
      });
      targetLayer.openPopup();
    }
  }

  function exportGridKml(gridId: number) {
    if (!results || !results.geojson) return;

    // Find the feature
    const feature = results.geojson.features.find(
      (f: any) => f.properties.grid_id === gridId,
    );
    if (!feature) return;

    let polyCoords = feature.geometry.coordinates;
    if (feature.geometry.type === "MultiPolygon") {
      polyCoords = polyCoords[0][0];
    } else {
      polyCoords = polyCoords[0];
    }

    let kmlCoords = "";
    polyCoords.forEach(([lng, lat]: number[]) => {
      kmlCoords += `${lng},${lat},0 `;
    });
    kmlCoords = kmlCoords.trim();

    const p = feature.properties;
    const name = `GRID-${gridId} (${p.priority_class})`;
    const desc = `Final Score: ${p.final_score}<br>Alert Count: ${p.alert_count}<br>Area: ${p.area_ha} Ha`;

    const kml = `<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2">
  <Document>
    <name>${name}</name>
    <Placemark>
      <name>${name}</name>
      <description><![CDATA[${desc}]]></description>
      <Style>
        <LineStyle>
          <color>ff0000ff</color>
          <width>2</width>
        </LineStyle>
        <PolyStyle>
          <color>400000ff</color>
        </PolyStyle>
      </Style>
      <Polygon>
        <outerBoundaryIs>
          <LinearRing>
            <coordinates>${kmlCoords}</coordinates>
          </LinearRing>
        </outerBoundaryIs>
      </Polygon>
    </Placemark>
  </Document>
</kml>`;

    const blob = new Blob([kml], {
      type: "application/vnd.google-earth.kml+xml",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `Prioritas_Grid_${gridId}.kml`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }

  async function toggleReferenceLayer(
    name: "kawasan" | "konsesi" | "jalan" | "tutupan",
  ) {
    const L = (window as any).L;
    const ref = referenceLayers[name];

    if (ref.visible) {
      if (ref.layer) map.removeLayer(ref.layer);
      referenceLayers[name].visible = false;
    } else {
      if (!ref.layer) {
        try {
          const res = await fetch(
            `http://localhost:8000/api/reference/${name}`,
          );
          if (!res.ok) {
            const errData = await res.json();
            throw new Error(errData.detail || "Server error");
          }
          const geojson = await res.json();

          const styles = {
            kawasan: {
              color: "#22c55e",
              weight: 1.5,
              fillColor: "#22c55e",
              fillOpacity: 0.1,
            },
            konsesi: {
              color: "#eab308",
              weight: 1,
              fillColor: "#eab308",
              fillOpacity: 0.15,
            },
            jalan: { color: "#94a3b8", weight: 1, opacity: 0.5 },
            tutupan: (feature: any) => {
              const tl = feature.properties.tutupan_lahan;
              let color = "#94a3b8";
              if (tl?.includes("Primer")) color = "#064e3b";
              if (tl?.includes("Sekunder")) color = "#059669";
              if (tl?.includes("Semak")) color = "#b45309";
              if (tl?.includes("Permukiman")) color = "#ef4444";
              if (tl?.includes("Terbuka")) color = "#78350f";

              return {
                color: color,
                weight: 0.5,
                fillColor: color,
                fillOpacity: 0.4,
              };
            },
          };

          referenceLayers[name].layer = L.geoJSON(geojson, {
            style: styles[name],
            onEachFeature: (f: any, layer: any) => {
              const p = f.properties;
              let content = `<b>Layer: ${name}</b><br>`;
              if (p.fungsi) content += `Fungsi: ${p.fungsi}<br>`;
              if (p.jenis_izin) content += `Izin: ${p.jenis_izin}<br>`;
              if (p.nama_kawasan) content += `Nama: ${p.nama_kawasan}<br>`;
              if (p.tutupan_lahan) content += `Tutupan: ${p.tutupan_lahan}<br>`;
              layer.bindPopup(content);
            },
          });
        } catch (e) {
          console.error(`Failed to load ${name} layer`, e);
          return;
        }
      }
      referenceLayers[name].layer.addTo(map);
      referenceLayers[name].visible = true;
    }
  }

  function switchBasemap(type: "dark" | "satellite") {
    const L = (window as any).L;
    if (baseTileLayer) map.removeLayer(baseTileLayer);

    const configs = {
      dark: {
        url: "https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png",
        attr: "&copy; OpenStreetMap contributors",
      },
      satellite: {
        url: "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}",
        attr: "Tiles &copy; Esri &mdash; Source: Esri, i-cubed, USDA, USGS, AEX, GeoEye, Getmapping, Aerogrid, IGN, IGP, UPR-EBP, and the GIS User Community",
      },
    };

    const config = configs[type];
    baseTileLayer = L.tileLayer(config.url, { attribution: config.attr }).addTo(
      map,
    );
    activeBasemap = type;
  }

  function toggleGrid() {
    if (gridGeoLayer) {
      if (showGrid) {
        map.removeLayer(gridGeoLayer);
      } else {
        gridGeoLayer.addTo(map);
      }
      showGrid = !showGrid;
    }
  }

  function getPriorityColor(p) {
    switch (p) {
      case "Critical":
        return "#ef4444";
      case "High":
        return "#f97316";
      case "Medium":
        return "#eab308";
      case "Low":
        return "#22c55e";
      default:
        return "#3b82f6";
    }
  }

  let showReadmeModal = $state(false);
  let readmeContent = $state("");

  async function openReadme() {
    try {
      const res = await fetch("http://localhost:8000/api/readme");
      if (!res.ok) throw new Error("Gagal memuat README");
      const data = await res.json();
      readmeContent = data.content;
      showReadmeModal = true;
    } catch (e) {
      alert("Gagal memuat informasi sistem.");
      console.error(e);
    }
  }

  function formatMarkdown(text: string) {
    if (!text) return "";
    let html = text;
    // Headings
    html = html.replace(/^### (.*$)/gim, "<h3>$1</h3>");
    html = html.replace(/^## (.*$)/gim, "<h2>$1</h2>");
    html = html.replace(/^# (.*$)/gim, "<h1>$1</h1>");
    // Bold
    html = html.replace(/\*\*(.*?)\*\*/g, "<strong>$1</strong>");
    // Lists (simplified)
    html = html.replace(/^\* (.*$)/gim, "<li>$1</li>");
    html = html.replace(/^- (.*$)/gim, "<li>$1</li>");
    // Code blocks
    html = html.replace(
      /```([\s\S]*?)```/gim,
      '<pre class="readme-code">$1</pre>',
    );
    // Paragraphs
    html = html
      .split("\n\n")
      .map((p) => {
        if (
          p.trim().startsWith("<h") ||
          p.trim().startsWith("<li") ||
          p.trim().startsWith("<pre")
        )
          return p;
        return `<p>${p.replace(/\n/g, "<br>")}</p>`;
      })
      .join("");
    return html;
  }
</script>

<div class="sidebar glass-card">
  <div class="brand">
    <div class="logo-box">
      <Satellite size={24} color="#3b82f6" />
    </div>
    <div class="brand-text">
      <h2>Pantau Hutan</h2>
      <span>Priority Alert System</span>
    </div>
  </div>

  <div class="info-card glass-card">
    <p>
      Sistem informasi geografis berbasis web yang dirancang khusus untuk
      Kesatuan Pengelolaan Hutan (KPH) guna memprioritaskan penanganan alert
      deforestasi (seperti dari Global Forest Watch/GLAD). Sistem ini secara
      otomatis menganalisis, menambahkan atribut informasi, dan
      mengklasifikasikan titik alert berdasarkan status legalitas, aksesibilitas
      lapangan, dan kondisi topografi, membantu tim patroli dalam merencanakan
      operasi lapangan yang efektif.
      <button class="learn-more" on:click={openReadme}>Pelajari selengkapnya..</button>
    </p>
  </div>

  <nav>
    <button
      class:active={activeTab === "settings"}
      on:click={() => (activeTab = "settings")}
    >
      <Settings size={18} /> Settings
    </button>
  </nav>

  <div class="upload-section">
    <h3>Data Ingestion</h3>
    <p>Upload GFW CSV Alert</p>

    <label class="upload-area">
      <input type="file" hidden on:change={handleFileUpload} />
      <div class="upload-content">
        <Upload size={32} class="upload-icon" />
        <span>Drag & Drop CSV</span>
      </div>
    </label>

    {#if isUploading}
      <div class="progress-bar">
        <div class="progress-fill" style="width: {uploadProgress}%"></div>
      </div>
    {/if}
  </div>
</div>

<main class="main-content">
  <div id="map"></div>

  {#if isAnalyzing}
    <div class="map-overlay-loading">
      <div class="glass-card loading-card">
        <Loader2 size={32} class="spinner" />
        <div class="loading-text">
          <h3>Analisis Sedang Berjalan</h3>
          <p>{statusMessage}</p>
        </div>
      </div>
    </div>
  {/if}

  <div class="hud-top">
    <div class="glass-card hud-item filter-bar">
      <select bind:value={selectedInisiatif}>
        <option value="pantau_jejak">Pantau Jejak Pembalakan</option>
        <option value="lanskap">Pantau Lansekap</option>
      </select>
      <div class="divider"></div>
      <select bind:value={selectedRentang}>
        <option value={1}>Last 1 Month</option>
        <option value={2}>Last 2 Months</option>
        <option value={6}>Last 6 Months</option>
        <option value={12}>Last 12 Months</option>
      </select>
      <button class="btn-primary" on:click={runAnalysis}>Run Analysis</button>
      <button
        class="btn-toggle-points"
        on:click={togglePoints}
        title="Toggle titik alert"
      >
        {showPoints ? "● Titik ON" : "○ Titik OFF"}
      </button>
    </div>
  </div>

  {#if activeTab === "settings"}
    <div class="hud-left">
      <div class="glass-card settings-panel">
        <div class="panel-header">
          <div class="title">
            <Settings size={18} />
            <h3>Map Reference</h3>
          </div>
          <button class="btn-close" on:click={() => (activeTab = "dashboard")}>
            <X size={18} />
          </button>
        </div>
        <p class="panel-desc">Tampilkan data referensi geospasial di peta</p>

        <div class="settings-section">
          <h4>Basemap Style</h4>
          <div class="basemap-grid">
            <button
              class="basemap-btn {activeBasemap === 'dark' ? 'active' : ''}"
              on:click={() => switchBasemap("dark")}
            >
              <div class="preview dark"></div>
              <span>Dark Mode</span>
            </button>
            <button
              class="basemap-btn {activeBasemap === 'satellite'
                ? 'active'
                : ''}"
              on:click={() => switchBasemap("satellite")}
            >
              <div class="preview satellite"></div>
              <span>Satellite</span>
            </button>
          </div>
        </div>

        <div class="settings-section">
          <h4>Reference Layers</h4>
          <div class="settings-list">
            <div class="settings-item">
              <div class="info">
                <span>Kawasan Hutan</span>
                <small>Polygon fungsi hutan KPH</small>
              </div>
              <button
                class="toggle-btn {referenceLayers.kawasan.visible
                  ? 'active'
                  : ''}"
                on:click={() => toggleReferenceLayer("kawasan")}
              >
                {referenceLayers.kawasan.visible ? "ON" : "OFF"}
              </button>
            </div>

            <div class="settings-item">
              <div class="info">
                <span>Tutupan Lahan</span>
                <small>Kondisi tutupan vegetasi</small>
              </div>
              <button
                class="toggle-btn {referenceLayers.tutupan.visible
                  ? 'active'
                  : ''}"
                on:click={() => toggleReferenceLayer("tutupan")}
              >
                {referenceLayers.tutupan.visible ? "ON" : "OFF"}
              </button>
            </div>

            <div class="settings-item">
              <div class="info">
                <span>Izin Konsesi</span>
                <small>Batas IUPHHK-HA/HT/RE</small>
              </div>
              <button
                class="toggle-btn {referenceLayers.konsesi.visible
                  ? 'active'
                  : ''}"
                on:click={() => toggleReferenceLayer("konsesi")}
              >
                {referenceLayers.konsesi.visible ? "ON" : "OFF"}
              </button>
            </div>

            <div class="settings-item">
              <div class="info">
                <span>Jaringan Jalan</span>
                <small>Jalan utama & koridor</small>
              </div>
              <button
                class="toggle-btn {referenceLayers.jalan.visible
                  ? 'active'
                  : ''}"
                on:click={() => toggleReferenceLayer("jalan")}
              >
                {referenceLayers.jalan.visible ? "ON" : "OFF"}
              </button>
            </div>
          </div>
        </div>
      </div>
    </div>
  {/if}

  <div class="hud-bottom-right">
    <div class="glass-card priority-list" class:minimized={isMinimized}>
      <div class="list-header">
        <div
          class="title-area"
          on:click={() => (isMinimized = !isMinimized)}
          on:keydown={(e) =>
            (e.key === "Enter" || e.key === " ") &&
            (isMinimized = !isMinimized)}
          role="button"
          tabindex="0"
        >
          <h3>Top Priority Grids</h3>
          <ChevronRight
            size={16}
            class="toggle-icon {isMinimized ? 'rotated' : ''}"
          />
        </div>

        <button
          class="layer-toggle-mini {showGrid ? 'active' : ''}"
          on:click|stopPropagation={toggleGrid}
          title="Toggle visibility grid"
        >
          {showGrid ? "ON" : "OFF"}
        </button>
      </div>

      {#if !isMinimized}
        {#if results && results.summary}
          <div class="summary-stats">
            <span>Total Alert: <b>{results.summary.total_alerts}</b></span>
            <span class="ilegal-badge"
              >Ilegal: <b>{results.summary.ilegal_alerts ?? "-"}</b></span
            >
          </div>
        {/if}
        <div class="list-items">
          {#if results && results.summary && results.summary.top10}
            {#each results.summary.top10 as item, i}
              <div
                class="list-item clickable"
                on:click={() => zoomToGrid(item.grid_id)}
                on:keydown={(e) =>
                  (e.key === "Enter" || e.key === " ") &&
                  zoomToGrid(item.grid_id)}
                role="button"
                tabindex="0"
              >
                <div class="rank">{i + 1}</div>
                <div class="item-info">
                  <span class="grid-id">GRID-{item.grid_id}</span>
                  <span class="area"
                    >Score: {typeof item.concern_score === "number"
                      ? item.concern_score.toFixed(2)
                      : item.concern_score}</span
                  >
                </div>
                <div class="score {item.priority_class?.toLowerCase()}">
                  {item.priority_class}
                </div>
                <button
                  class="export-btn"
                  on:click|stopPropagation={() => exportGridKml(item.grid_id)}
                  title="Export Grid KML"
                >
                  <Download size={14} />
                </button>
              </div>
            {/each}
          {:else}
            <div class="empty-state">Belum ada data prioritas</div>
          {/if}
        </div>
      {/if}
    </div>
  </div>
</main>

{#if showReadmeModal}
  <div class="modal-backdrop" on:click={() => (showReadmeModal = false)}>
    <div class="modal-content glass-card" on:click|stopPropagation>
      <div class="modal-header">
        <h3>Informasi Sistem</h3>
        <button class="btn-close" on:click={() => (showReadmeModal = false)}>
          <X size={20} />
        </button>
      </div>
      <div class="modal-body readme-view">
        {@html formatMarkdown(readmeContent)}
      </div>
    </div>
  </div>
{/if}

<style>
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 40px;
  }

  .logo-box {
    background: rgba(59, 130, 246, 0.1);
    padding: 8px;
    border-radius: 12px;
    border: 1px solid rgba(59, 130, 246, 0.2);
  }

  .brand-text h2 {
    font-size: 1.2rem;
    letter-spacing: -0.5px;
  }

  .brand-text span {
    font-size: 0.75rem;
    color: var(--text-secondary);
  }

  .info-card {
    background: rgba(59, 130, 246, 0.05);
    border: 1px solid rgba(59, 130, 246, 0.15);
    padding: 12px;
    border-radius: 12px;
    margin-bottom: 20px;
  }

  .info-card p {
    margin: 0;
    font-size: 0.7rem;
    line-height: 1.5;
    color: var(--text-secondary);
    text-align: justify;
  }

  .learn-more {
    background: none;
    border: none;
    color: var(--accent-primary);
    font-size: 0.7rem;
    padding: 0;
    margin-left: 4px;
    cursor: pointer;
    text-decoration: underline;
    font-family: inherit;
  }

  .learn-more:hover {
    color: white;
  }

  /* ── Modal ────────────────────────────────────────────────────── */
  .modal-backdrop {
    position: fixed;
    top: 0;
    left: 0;
    width: 100vw;
    height: 100vh;
    background: rgba(0, 0, 0, 0.6);
    backdrop-filter: blur(8px);
    z-index: 2000;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 40px;
  }

  .modal-content {
    width: 100%;
    max-width: 800px;
    max-height: 85vh;
    display: flex;
    flex-direction: column;
    padding: 24px;
    box-shadow: 0 20px 50px rgba(0,0,0,0.5);
    border: 1px solid rgba(255,255,255,0.1);
  }

  .modal-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 20px;
    padding-bottom: 12px;
    border-bottom: 1px solid var(--border-glass);
  }

  .modal-header h3 {
    margin: 0;
    font-size: 1.2rem;
    color: var(--accent-primary);
  }

  .modal-body {
    overflow-y: auto;
    flex-grow: 1;
    padding-right: 12px;
  }

  .readme-view {
    color: var(--text-primary);
    font-size: 0.95rem;
    line-height: 1.7;
  }

  .readme-view :global(h1) {
    font-size: 1.8rem;
    margin: 24px 0 16px 0;
    color: white;
    border-bottom: 2px solid var(--accent-primary);
    padding-bottom: 8px;
  }

  .readme-view :global(h2) {
    font-size: 1.4rem;
    margin: 20px 0 12px 0;
    color: var(--accent-primary);
  }

  .readme-view :global(h3) {
    font-size: 1.1rem;
    margin: 16px 0 8px 0;
    color: var(--text-primary);
    font-weight: 600;
  }

  .readme-view :global(p) {
    margin-bottom: 16px;
  }

  .readme-view :global(strong) {
    color: white;
    font-weight: 700;
  }

  .readme-view :global(li) {
    margin-left: 20px;
    list-style-type: disc;
    margin-bottom: 4px;
  }

  .readme-view :global(.readme-code) {
    background: rgba(0, 0, 0, 0.3);
    padding: 16px;
    border-radius: 8px;
    font-family: "Fira Code", monospace;
    font-size: 0.85rem;
    overflow-x: auto;
    margin: 16px 0;
    border: 1px solid rgba(255, 255, 255, 0.1);
    color: #9cdcfe;
  }

  .modal-body::-webkit-scrollbar {
    width: 6px;
  }
  .modal-body::-webkit-scrollbar-track {
    background: rgba(255, 255, 255, 0.05);
  }
  .modal-body::-webkit-scrollbar-thumb {
    background: var(--accent-primary);
    border-radius: 3px;
  }

  nav {
    display: flex;
    flex-direction: column;
    gap: 8px;
    flex-grow: 1;
  }

  nav button {
    background: transparent;
    border: none;
    color: var(--text-secondary);
    padding: 12px 16px;
    text-align: left;
    border-radius: 10px;
    cursor: pointer;
    display: flex;
    align-items: center;
    gap: 12px;
    font-family: inherit;
    font-weight: 500;
    transition: all 0.2s;
  }

  nav button:hover {
    background: rgba(255, 255, 255, 0.05);
    color: var(--text-primary);
  }

  nav button.active {
    background: rgba(59, 130, 246, 0.1);
    color: var(--accent-primary);
    border: 1px solid rgba(59, 130, 246, 0.2);
  }

  .upload-section {
    margin-top: auto;
    padding: 20px;
    background: rgba(0, 0, 0, 0.2);
    border-radius: 12px;
    margin-bottom: 24px;
  }

  .upload-section h3 {
    font-size: 0.9rem;
    margin-bottom: 4px;
  }

  .upload-section p {
    font-size: 0.75rem;
    color: var(--text-secondary);
    margin-bottom: 16px;
  }

  .upload-area {
    display: block;
    border: 2px dashed var(--border-glass);
    border-radius: 10px;
    padding: 20px;
    text-align: center;
    cursor: pointer;
    transition: all 0.2s;
  }

  .upload-area:hover {
    border-color: var(--accent-primary);
    background: rgba(59, 130, 246, 0.05);
  }

  .upload-content {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
  }

  .upload-content span {
    font-size: 0.8rem;
  }

  .progress-bar {
    height: 4px;
    background: rgba(255, 255, 255, 0.1);
    border-radius: 2px;
    margin-top: 12px;
    overflow: hidden;
  }

  .progress-fill {
    height: 100%;
    background: var(--accent-primary);
    transition: width 0.1s;
  }

  .stats-footer {
    display: flex;
    flex-direction: column;
    gap: 8px;
    border-top: 1px solid var(--border-glass);
    padding-top: 16px;
  }

  .stat-item {
    display: flex;
    justify-content: space-between;
    font-size: 0.75rem;
    color: var(--text-secondary);
  }

  .status-indicator {
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }

  .status-indicator.online {
    background: #10b981;
    box-shadow: 0 0 8px #10b981;
  }

  .filter-bar {
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 12px 20px;
  }

  select {
    background: rgba(255, 255, 255, 0.05);
    color: white;
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 6px;
    padding: 4px 8px;
    font-family: inherit;
    font-size: 0.85rem;
    cursor: pointer;
    outline: none;
    transition: all 0.2s;
  }

  select:hover {
    background: rgba(255, 255, 255, 0.1);
    border-color: rgba(255, 255, 255, 0.2);
  }

  option {
    background: #1a1c23;
    color: white;
  }

  .divider {
    width: 1px;
    height: 24px;
    background: var(--border-glass);
  }

  .hud-bottom-right {
    position: absolute;
    bottom: 40px;
    right: 24px;
    z-index: 900;
  }

  .priority-list {
    width: 220px;
    padding: 12px 16px;
    transition: all 0.3s cubic-bezier(0.4, 0, 0.2, 1);
  }

  .priority-list.minimized {
    padding: 8px 12px;
    width: 160px;
  }

  .list-header h3 {
    font-size: 0.8rem;
  }

  .list-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 8px;
  }

  .title-area {
    display: flex;
    align-items: center;
    gap: 8px;
    cursor: pointer;
    flex-grow: 1;
  }

  .layer-toggle-mini {
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.1);
    color: var(--text-secondary);
    padding: 2px 8px;
    border-radius: 4px;
    font-size: 0.65rem;
    font-weight: 800;
    cursor: pointer;
    transition: all 0.2s;
  }

  .layer-toggle-mini.active {
    background: var(--accent-primary);
    border-color: var(--accent-primary);
    color: white;
  }

  .toggle-icon {
    transition: transform 0.3s;
  }

  .toggle-icon.rotated {
    transform: rotate(90deg);
  }

  .list-items {
    display: flex;
    flex-direction: column;
    gap: 12px;
    max-height: calc(100vh - 220px);
    overflow-y: auto;
    padding-right: 4px;
  }

  .list-items::-webkit-scrollbar {
    width: 4px;
  }

  .list-items::-webkit-scrollbar-track {
    background: rgba(255, 255, 255, 0.05);
    border-radius: 4px;
  }

  .list-items::-webkit-scrollbar-thumb {
    background: rgba(59, 130, 246, 0.5);
    border-radius: 4px;
  }

  .list-item {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px;
    background: rgba(255, 255, 255, 0.02);
    border-radius: 8px;
    margin-bottom: 8px;
    border: 1px solid rgba(255, 255, 255, 0.05);
    transition: all 0.2s;
  }

  .list-item.clickable {
    cursor: pointer;
  }

  .list-item.clickable:hover {
    background: rgba(59, 130, 246, 0.1);
    border-color: rgba(59, 130, 246, 0.3);
    transform: translateX(4px);
  }

  .export-btn {
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 6px;
    width: 28px;
    height: 28px;
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--text-secondary);
    cursor: pointer;
    transition: all 0.2s ease;
    padding: 0;
  }

  .export-btn:hover {
    background: rgba(59, 130, 246, 0.2);
    border-color: rgba(59, 130, 246, 0.5);
    color: var(--primary);
  }

  .rank {
    font-size: 0.8rem;
    font-weight: 700;
    color: var(--text-secondary);
  }

  .item-info {
    display: flex;
    flex-direction: column;
    flex-grow: 1;
  }

  .grid-id {
    font-size: 0.75rem;
    font-weight: 600;
  }

  .area {
    font-size: 0.65rem;
    color: var(--text-secondary);
  }

  .score {
    font-size: 0.7rem;
    font-weight: 700;
    padding: 2px 6px;
    border-radius: 4px;
  }

  .score.critical {
    background: rgba(239, 68, 68, 0.15);
    color: #ef4444;
  }
  .score.high {
    background: rgba(249, 115, 22, 0.15);
    color: #f97316;
  }
  .score.medium {
    background: rgba(234, 179, 8, 0.15);
    color: #eab308;
  }
  .score.low {
    background: rgba(34, 197, 94, 0.15);
    color: #22c55e;
  }
  .summary-stats {
    display: flex;
    justify-content: space-between;
    font-size: 0.65rem;
    color: var(--text-secondary);
    margin-bottom: 8px;
    padding-bottom: 6px;
    border-bottom: 1px solid var(--border-glass);
  }

  .ilegal-badge b {
    color: #ef4444;
  }

  .empty-state {
    font-size: 0.8rem;
    color: var(--text-secondary);
    text-align: center;
    padding: 20px;
  }

  .hud-left {
    position: absolute;
    top: 100px;
    left: 300px;
    z-index: 1000;
    pointer-events: none;
    display: flex;
    flex-direction: column;
    gap: 16px;
    width: 320px;
  }

  .settings-panel {
    pointer-events: auto;
    padding: 20px;
  }

  .panel-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 8px;
  }

  .panel-header .title {
    display: flex;
    align-items: center;
    gap: 10px;
    color: var(--accent-primary);
  }

  .panel-header h3 {
    margin: 0;
    font-size: 1rem;
    color: var(--text-primary);
  }

  .btn-close {
    background: transparent;
    border: none;
    color: var(--text-secondary);
    cursor: pointer;
    padding: 4px;
    display: flex;
    align-items: center;
    justify-content: center;
    border-radius: 6px;
    transition: all 0.2s;
  }

  .btn-close:hover {
    background: rgba(255, 255, 255, 0.08);
    color: var(--text-primary);
  }

  .panel-desc {
    font-size: 0.75rem;
    color: var(--text-secondary);
    margin: 0 0 20px 0;
  }

  .settings-list {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .settings-item {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding-bottom: 12px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.05);
  }

  .settings-item .info {
    display: flex;
    flex-direction: column;
  }

  .settings-item .info span {
    font-size: 0.85rem;
    font-weight: 600;
  }

  .settings-item .info small {
    font-size: 0.7rem;
    color: var(--text-secondary);
  }

  .toggle-btn {
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.1);
    color: var(--text-secondary);
    padding: 4px 12px;
    border-radius: 6px;
    font-size: 0.7rem;
    font-weight: 700;
    cursor: pointer;
    transition: all 0.2s;
    min-width: 50px;
  }

  .toggle-btn.active {
    background: var(--accent-primary);
    border-color: var(--accent-primary);
    color: white;
    box-shadow: 0 0 10px rgba(59, 130, 246, 0.3);
  }

  .settings-section {
    margin-bottom: 24px;
  }

  .settings-section h4 {
    font-size: 0.8rem;
    color: var(--text-secondary);
    text-transform: uppercase;
    letter-spacing: 0.5px;
    margin-bottom: 12px;
  }

  .basemap-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }

  .basemap-btn {
    background: rgba(255, 255, 255, 0.03);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 10px;
    padding: 8px;
    display: flex;
    flex-direction: column;
    gap: 8px;
    cursor: pointer;
    transition: all 0.2s;
    color: var(--text-secondary);
  }

  .basemap-btn:hover {
    background: rgba(255, 255, 255, 0.08);
    border-color: rgba(255, 255, 255, 0.2);
  }

  .basemap-btn.active {
    background: rgba(59, 130, 246, 0.1);
    border-color: var(--accent-primary);
    color: var(--text-primary);
  }

  .preview {
    height: 60px;
    width: 100%;
    border-radius: 6px;
    background-size: cover;
    background-position: center;
  }

  .preview.dark {
    background-color: #1a1c23;
    background-image: url("https://a.basemaps.cartocdn.com/dark_all/5/25/16.png");
  }

  .preview.satellite {
    background-image: url("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/5/16/25");
  }

  .basemap-btn span {
    font-size: 0.7rem;
    font-weight: 600;
  }

  .map-overlay-loading {
    position: absolute;
    top: 0;
    left: 0;
    width: 100%;
    height: 100%;
    z-index: 1001;
    background: rgba(0, 0, 0, 0.4);
    backdrop-filter: blur(4px);
    display: flex;
    align-items: center;
    justify-content: center;
    pointer-events: all;
  }

  .loading-card {
    display: flex;
    align-items: center;
    gap: 24px;
    padding: 24px 32px;
    min-width: 350px;
    border-radius: 20px;
    box-shadow: 0 20px 40px rgba(0, 0, 0, 0.4);
  }

  .loading-text h3 {
    margin: 0;
    font-size: 1.1rem;
    color: var(--text-primary);
  }

  .loading-text p {
    margin: 4px 0 0 0;
    font-size: 0.85rem;
    color: var(--accent-primary);
    font-weight: 500;
  }

  :global(.spinner) {
    animation: spin 2s linear infinite;
    color: var(--accent-primary);
  }

  @keyframes spin {
    from {
      transform: rotate(0deg);
    }
    to {
      transform: rotate(360deg);
    }
  }

  :global(.cluster-icon) {
    background: radial-gradient(circle at 40% 40%, #f97316, #ef4444);
    color: white;
    border-radius: 50%;
    text-align: center;
    font-weight: 700;
    font-size: 0.85rem;
    box-shadow: 0 4px 12px rgba(239, 68, 68, 0.4);
    border: 2px solid rgba(255, 255, 255, 0.3);
  }

  :global(.alert-marker-container) {
    position: relative;
    width: 12px;
    height: 12px;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  :global(.alert-dot) {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    border: 2px solid white;
    box-shadow: 0 2px 4px rgba(0, 0, 0, 0.3);
    z-index: 2;
  }

  :global(.pulse-ring) {
    position: absolute;
    width: 32px;
    height: 32px;
    border: 3px solid;
    border-radius: 50%;
    animation: alert-pulse-animation 1.2s ease-out infinite;
    opacity: 0;
    z-index: 1;
  }

  :global(.pulse-ring.highlight) {
    box-shadow: 0 0 15px currentColor;
  }

  @keyframes alert-pulse-animation {
    0% {
      transform: scale(0.2);
      opacity: 1;
    }
    100% {
      transform: scale(1.8);
      opacity: 0;
    }
  }

  /* ── Cluster Pulse ────────────────────────────────────────────── */
  :global(.cluster-wrapper) {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  :global(.cluster-pulse::before) {
    content: "";
    position: absolute;
    width: 130%;
    height: 130%;
    border: 4px solid #3b82f6;
    border-radius: 50%;
    animation: cluster-pulse-animation 2s infinite;
    opacity: 0;
  }

  @keyframes cluster-pulse-animation {
    0% {
      transform: scale(0.8);
      opacity: 0.8;
    }
    100% {
      transform: scale(1.4);
      opacity: 0;
    }
  }

  .btn-toggle-points {
    background: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.15);
    color: var(--text-secondary);
    border-radius: 8px;
    padding: 6px 12px;
    font-size: 0.72rem;
    cursor: pointer;
    transition: all 0.2s;
    white-space: nowrap;
  }
  .btn-toggle-points:hover {
    background: rgba(255, 255, 255, 0.14);
    color: var(--text-primary);
  }
</style>
