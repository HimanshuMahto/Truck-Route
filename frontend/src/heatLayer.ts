import L from "leaflet";
import { rampColor } from "./risk";
import type { Heatmap } from "./types";

const SUB = 3;

export class RiskHeatLayer extends L.Layer {
  private canvas: HTMLCanvasElement | null = null;
  private grid: Float32Array;
  private hour = 0;
  private raf = 0;

  constructor(private data: Heatmap, pane = "heat") {
    super({ pane });
    this.grid = new Float32Array(data.grid.ny * data.grid.nx);
    this.fillGrid();
  }

  setHour(hour: number) {
    if (hour === this.hour) return;
    this.hour = hour;
    this.fillGrid();
    this.schedule();
  }

  onAdd(map: L.Map) {
    const c = L.DomUtil.create("canvas", "risk-heat leaflet-zoom-hide");
    c.style.pointerEvents = "none";
    this.getPane()!.appendChild(c);
    this.canvas = c;
    map.on("moveend zoomend resize viewreset", this.reset, this);
    this.reset();
    return this;
  }

  onRemove(map: L.Map) {
    map.off("moveend zoomend resize viewreset", this.reset, this);
    cancelAnimationFrame(this.raf);
    this.canvas?.remove();
    this.canvas = null;
    return this;
  }

  private fillGrid() {
    const { grid, cells, levels } = this.data;
    const frame = levels[Math.min(this.hour, levels.length - 1)];
    this.grid.fill(NaN);
    cells.forEach(([iy, ix], k) => (this.grid[iy * grid.nx + ix] = frame[k]));
  }

  private schedule() {
    cancelAnimationFrame(this.raf);
    this.raf = requestAnimationFrame(() => this.draw());
  }

  private reset = () => {
    const map = this._map;
    if (!map || !this.canvas) return;
    const size = map.getSize();
    const dpr = window.devicePixelRatio || 1;
    L.DomUtil.setPosition(this.canvas, map.containerPointToLayerPoint([0, 0]));
    this.canvas.width = size.x * dpr;
    this.canvas.height = size.y * dpr;
    this.canvas.style.width = `${size.x}px`;
    this.canvas.style.height = `${size.y}px`;
    this.draw();
  };

  private sample(fy: number, fx: number): number {
    const { ny, nx } = this.data.grid;
    const g = this.grid;
    const nearest = g[Math.round(fy) * nx + Math.round(fx)];
    if (Number.isNaN(nearest)) return NaN;
    const y0 = Math.floor(fy), x0 = Math.floor(fx);
    const ty = fy - y0, tx = fx - x0;
    let sum = 0, wsum = 0;
    for (let dy = 0; dy <= 1; dy++) {
      for (let dx = 0; dx <= 1; dx++) {
        const y = y0 + dy, x = x0 + dx;
        if (y < 0 || x < 0 || y >= ny || x >= nx) continue;
        const v = g[y * nx + x];
        if (Number.isNaN(v)) continue;
        const w = (dy ? ty : 1 - ty) * (dx ? tx : 1 - tx);
        sum += v * w;
        wsum += w;
      }
    }
    return wsum > 0 ? sum / wsum : nearest;
  }

  private draw() {
    const map = this._map;
    const canvas = this.canvas;
    if (!map || !canvas) return;
    const ctx = canvas.getContext("2d")!;
    const dpr = window.devicePixelRatio || 1;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const { lat0, lon0, dlat, dlon, ny, nx } = this.data.grid;
    const n = SUB;
    const edgesY = Array.from({ length: ny * n + 1 }, (_, j) => -0.5 + j / n);
    const edgesX = Array.from({ length: nx * n + 1 }, (_, i) => -0.5 + i / n);
    const midLat = lat0 + (dlat * ny) / 2;
    const midLon = lon0 + (dlon * nx) / 2;
    const px = edgesX.map((g) => map.latLngToContainerPoint([midLat, lon0 + g * dlon]).x);
    const py = edgesY.map((g) => map.latLngToContainerPoint([lat0 + g * dlat, midLon]).y);

    for (let j = 0; j < ny * n; j++) {
      const fy = -0.5 + (j + 0.5) / n;
      const yTop = py[j + 1], yBot = py[j];
      for (let i = 0; i < nx * n; i++) {
        const v = this.sample(fy, -0.5 + (i + 0.5) / n);
        if (Number.isNaN(v)) continue;
        const [r, g, b, a] = rampColor(v);
        ctx.fillStyle = `rgba(${r | 0},${g | 0},${b | 0},${a})`;
        ctx.fillRect(px[i], yTop, px[i + 1] - px[i] + 0.6, yBot - yTop + 0.6);
      }
    }
    const cellPx = Math.abs(px[n] - px[0]);
    canvas.style.filter = `blur(${Math.max(2, Math.min(24, cellPx * 0.4)).toFixed(1)}px)`;
  }
}
