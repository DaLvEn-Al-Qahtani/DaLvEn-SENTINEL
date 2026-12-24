import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, Clock, Compass, Download, Edit3, Globe2, Link2, MapPin, Plus, RefreshCw, ScanSearch, ShieldAlert,
  Trash2, Upload, XCircle, ZoomIn, ZoomOut,
} from "lucide-react";
import { geoGraticule10, geoNaturalEarth1, geoPath } from "d3-geo";
import { select } from "d3-selection";
import { zoom, zoomIdentity, type ZoomBehavior } from "d3-zoom";
import { feature as topoFeature } from "topojson-client";
import worldData from "world-atlas/countries-110m.json";
import { api, downloadFrom } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { asList, fmtDateTime, fromLocalInput, toLocalInput } from "../lib/format";
import { Badge, Banner, ConfirmDialog, Empty, Field, Modal, PageHead, Panel, SearchInput, Tabs } from "../components/ui";
import { GEO_CATEGORIES, GEO_CATEGORY_LABELS, GEO_COLORS } from "../lib/labels";
import type { CaseRecord } from "../lib/types";

const MAP_W = 1000;
const MAP_H = 500;

const projection = geoNaturalEarth1().fitExtent([[12, 12], [MAP_W - 12, MAP_H - 12]], { type: "Sphere" } as any);
const pathGen = geoPath(projection);
const world = worldData as unknown as { objects: { countries: any } };
const countriesGeo = topoFeature(world as any, world.objects.countries) as any;
const countryPath = pathGen(countriesGeo) || "";
const graticulePath = pathGen(geoGraticule10()) || "";
const spherePath = pathGen({ type: "Sphere" } as any) || "";

function project(lon: number, lat: number): [number, number] | null {
  const p = projection([lon, lat]);
  return p && Number.isFinite(p[0]) && Number.isFinite(p[1]) ? [p[0], p[1]] : null;
}

function fmtKm(km: number): string {
  if (!Number.isFinite(km)) return "—";
  if (km < 1) return `${Math.round(km * 1000)} m`;
  if (km < 100) return `${km.toFixed(2)} km`;
  return `${Math.round(km).toLocaleString()} km`;
}

function fmtCoord(lat: number, lon: number): string {
  return `${Number(lat).toFixed(5)}, ${Number(lon).toFixed(5)}`;
}

export function GeointPage() {
  const { t } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const caseData = activeCase as CaseRecord;
  const features: any[] = useMemo(() => caseData?.geo_features || [], [caseData]);
  const evidence: any[] = caseData?.evidence || [];
  const entities: any[] = caseData?.entities || [];
  const timeline: any[] = caseData?.timeline || [];

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rightTab, setRightTab] = useState("feature");
  const [query, setQuery] = useState("");
  const [catFilter, setCatFilter] = useState("all");
  const [form, setForm] = useState<{ feature: any | null } | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState<any | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [proximityKm, setProximityKm] = useState("5");
  const [analyzing, setAnalyzing] = useState(false);
  const [analysis, setAnalysis] = useState<any | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);

  const svgRef = useRef<SVGSVGElement | null>(null);
  const zoomRef = useRef<ZoomBehavior<SVGSVGElement, unknown> | null>(null);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });

  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const sel = select(el);
    const zb = zoom<SVGSVGElement, unknown>()
      .scaleExtent([1, 18])
      .extent([[0, 0], [MAP_W, MAP_H]])
      .translateExtent([[0, 0], [MAP_W, MAP_H]])
      .on("zoom", (ev) => setView({ x: ev.transform.x, y: ev.transform.y, k: ev.transform.k }));
    zoomRef.current = zb;
    sel.call(zb);
    sel.on("dblclick.zoom", null);
    return () => { sel.on(".zoom", null); };
  }, []);

  const applyTransform = (k: number, tx: number, ty: number) => {
    const el = svgRef.current;
    if (!el || !zoomRef.current) return;
    const kk = Math.max(1, Math.min(18, k));
    const x = Math.max(MAP_W * (1 - kk), Math.min(0, tx));
    const y = Math.max(MAP_H * (1 - kk), Math.min(0, ty));
    select(el).call(zoomRef.current.transform, zoomIdentity.translate(x, y).scale(kk));
  };
  const zoomBy = (factor: number) => {
    const el = svgRef.current;
    if (el && zoomRef.current) select(el).call(zoomRef.current.scaleBy, factor);
  };
  const resetView = () => applyTransform(1, 0, 0);
  const flyTo = (lon: number, lat: number, k = 7) => {
    const p = project(lon, lat);
    if (!p) return;
    applyTransform(k, MAP_W / 2 - p[0] * k, MAP_H / 2 - p[1] * k);
  };
  const fitAll = () => {
    const pts = features.map((f) => project(f.longitude, f.latitude)).filter(Boolean) as [number, number][];
    if (!pts.length) { resetView(); return; }
    if (pts.length === 1) { flyTo(features[0].longitude, features[0].latitude, 6); return; }
    const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
    const minX = Math.min(...xs), maxX = Math.max(...xs), minY = Math.min(...ys), maxY = Math.max(...ys);
    const dx = Math.max(60, maxX - minX), dy = Math.max(40, maxY - minY);
    const k = Math.max(1.2, Math.min(12, Math.min((MAP_W * 0.62) / dx, (MAP_H * 0.62) / dy)));
    const cx = (minX + maxX) / 2, cy = (minY + maxY) / 2;
    applyTransform(k, MAP_W / 2 - cx * k, MAP_H / 2 - cy * k);
  };

  useEffect(() => {
    if (selectedId && !features.some((f) => f.id === selectedId)) setSelectedId(null);
  }, [features, selectedId]);

  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    for (const f of features) c[f.category] = (c[f.category] || 0) + 1;
    return c;
  }, [features]);

  const byCategory = useMemo(() => features.filter((f) => catFilter === "all" || f.category === catFilter), [features, catFilter]);
  const listed = useMemo(() => {
    const q = query.trim().toLowerCase();
    return byCategory.filter((f) => !q || `${f.id} ${f.name} ${f.description || ""} ${f.source || ""} ${(f.evidence_ids || []).join(" ")}`.toLowerCase().includes(q));
  }, [byCategory, query]);

  const selected = features.find((f) => f.id === selectedId) || null;
  const selectFeature = (id: string | null, focus = false) => {
    setSelectedId(id);
    if (id) {
      setRightTab("feature");
      if (focus) { const f = features.find((x) => x.id === id); if (f) flyTo(f.longitude, f.latitude, Math.max(view.k, 5)); }
    }
  };

  const isolatedCount = useMemo(() => features.filter((f) => !(f.evidence_ids || []).length && !(f.entity_ids || []).length && !(f.timeline_event_ids || []).length).length, [features]);
  const ipCount = counts.ip_geolocation || 0;

  const runAnalysis = async () => {
    const km = Number(proximityKm);
    if (!Number.isFinite(km) || km < 0.1 || km > 20000) { setAnalysisError(t("Proximity must be between 0.1 and 20,000 km.")); return; }
    setAnalyzing(true); setAnalysisError(null);
    try {
      const res = await api.post<any>(`/cases/${cid}/geoint/analyze`, { proximity_km: km });
      setAnalysis(res);
      setRightTab("analysis");
      const total = (res.proximity_pairs || []).length + (res.shared_evidence_pairs || []).length + (res.shared_entity_pairs || []).length + (res.shared_event_pairs || []).length;
      toast(total ? "ok" : "warn", total ? `${total} ${t("geographic lead(s) found for review")}` : t("No proximity or shared-reference pairs within these settings"));
    } catch (e: any) { setAnalysisError(e?.message || "Analysis failed"); } finally { setAnalyzing(false); }
  };

  const exportGeo = async () => {
    try { await downloadFrom(`/cases/${cid}/geoint/export?download=true`, `${cid}_geoint.geojson`); }
    catch (e) { handleError(e); }
  };

  const doDelete = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      const c = await api.del<CaseRecord>(`/cases/${cid}/geoint/features/${confirmDelete.id}`);
      applyCase(c);
      setConfirmDelete(null);
      setSelectedId(null);
      toast("ok", t("Location deleted"));
    } catch (e) { handleError(e); } finally { setDeleting(false); }
  };

  const sortedMarkers = useMemo(() => {
    return [...byCategory].sort((a, b) => (a.id === selectedId ? 1 : 0) - (b.id === selectedId ? 1 : 0));
  }, [byCategory, selectedId]);

  const markerCount = byCategory.length;

  return (
    <div className="page" style={{ maxWidth: "none" }}>
      <PageHead
        title="GEOINT — Geographic Intelligence"
        sub={t("Plot located features on an offline world map and examine spatial proximity and shared references. Coordinates are analyst-supplied or source-derived; an IP geolocation estimate is a rough infrastructure location and is never a person's location.")}
        actions={
          <>
            <button className="btn" onClick={() => void refreshCase()}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn" onClick={() => void exportGeo()}><Download size={13} />{t("Export GeoJSON")}</button>
            <button className="btn" onClick={() => setImportOpen(true)}><Upload size={13} />{t("Import GeoJSON")}</button>
            <button className="btn primary" onClick={() => setForm({ feature: null })}><Plus size={13} />{t("Add location")}</button>
          </>
        }
      />

      <div className="grid c5">
        <div className="metric info"><div className="metric-label"><MapPin size={12} />{t("Features")}</div><div className="metric-value">{features.length}</div><div className="metric-sub">{byCategory.length} {t("shown on map")}</div></div>
        <div className="metric"><div className="metric-label"><Globe2 size={12} />{t("Categories used")}</div><div className="metric-value">{Object.keys(counts).length}<small>/ {GEO_CATEGORIES.length}</small></div><div className="metric-sub">{GEO_CATEGORIES.filter((c) => counts[c]).map((c) => t(GEO_CATEGORY_LABELS[c])).join(" · ") || t("none yet")}</div></div>
        <div className={`metric ${isolatedCount ? "warn" : "ok"}`}><div className="metric-label"><Link2 size={12} />{t("Unlinked features")}</div><div className="metric-value">{isolatedCount}</div><div className="metric-sub">{t("no evidence, entity or event link")}</div></div>
        <div className={`metric ${ipCount ? "bad" : ""}`}><div className="metric-label"><ShieldAlert size={12} />{t("IP geolocation est.")}</div><div className="metric-value">{ipCount}</div><div className="metric-sub">{t("approximate infrastructure only")}</div></div>
        <div className="metric"><div className="metric-label"><ScanSearch size={12} />{t("Last analysis")}</div><div className="metric-value" style={{ fontSize: 17 }}>{analysis ? `${(analysis.proximity_pairs || []).length + (analysis.shared_evidence_pairs || []).length + (analysis.shared_entity_pairs || []).length + (analysis.shared_event_pairs || []).length}` : "—"}</div><div className="metric-sub">{analysis ? `${t("leads within")} ${analysis.proximity_km} km · ${fmtDateTime(analysis.generated_at)}` : t("not run yet")}</div></div>
      </div>

      {ipCount > 0 ? (
        <Banner tone="warn" icon={<ShieldAlert size={15} />}>
          {t("This case contains IP geolocation features. IP geolocation can reflect VPNs, proxies, NAT or carrier routing and must never be presented as a person's actual location. Such markers are drawn as diamonds.")}
        </Banner>
      ) : null}

      <section className="card" style={{ overflow: "hidden" }}>
        <div className="card-head">
          <h3><Compass size={14} />{t("Offline map")}<span className="muted small" style={{ fontWeight: 400 }}>{markerCount} {t("located feature(s)")}</span></h3>
          <div className="actions">
            <button className="btn sm icon" title={t("Zoom out")} onClick={() => zoomBy(0.8)}><ZoomOut size={13} /></button>
            <button className="btn sm icon" title={t("Zoom in")} onClick={() => zoomBy(1.25)}><ZoomIn size={13} /></button>
            <button className="btn sm" onClick={fitAll} title={t("Fit all mapped features")}>{t("Fit features")}</button>
            <button className="btn sm" onClick={resetView}>{t("World")}</button>
          </div>
        </div>
        <div className="map-stage">
          <svg
            ref={svgRef} className="map-svg" viewBox={`0 0 ${MAP_W} ${MAP_H}`} preserveAspectRatio="xMidYMid meet" role="img"
            aria-label={t("Offline world map with located case features")}
          >
            <rect x={0} y={0} width={MAP_W} height={MAP_H} fill="transparent" onClick={() => selectFeature(null)} />
            <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
              <path d={spherePath} className="map-sphere" />
              <path d={graticulePath} className="map-graticule" />
              <path d={countryPath} className="map-land" />
              {sortedMarkers.map((f) => {
                const p = project(f.longitude, f.latitude);
                if (!p) return null;
                const color = GEO_COLORS[f.category] || "#9b8ec4";
                const sel = f.id === selectedId;
                const r = (sel ? 7.5 : 5.2) / view.k;
                const isIp = f.category === "ip_geolocation";
                const showLabel = sel || view.k >= 2.4;
                return (
                  <g
                    key={f.id} className="map-marker" transform={`translate(${p[0]},${p[1]})`}
                    onClick={(e) => { e.stopPropagation(); selectFeature(f.id); }}
                  >
                    <title>{`${f.name} — ${GEO_CATEGORY_LABELS[f.category] || f.category} — ${fmtCoord(f.latitude, f.longitude)}`}</title>
                    {sel ? <circle r={15 / view.k} fill="none" stroke={color} strokeWidth={1.4 / view.k} opacity={0.85} /> : null}
                    {isIp ? (
                      <rect x={-r} y={-r} width={r * 2} height={r * 2} transform="rotate(45)" fill={color} stroke="#0b0d10" strokeWidth={1.4 / view.k} />
                    ) : (
                      <circle r={r} fill={color} stroke="#0b0d10" strokeWidth={1.4 / view.k} />
                    )}
                    {showLabel ? (
                      <text className="map-label" x={9 / view.k} y={3.5 / view.k} style={{ fontSize: 11.5 / view.k }}>
                        {f.name.length > 38 ? `${f.name.slice(0, 36)}…` : f.name}
                      </text>
                    ) : null}
                  </g>
                );
              })}
            </g>
          </svg>
          <div className="map-legend">
            {GEO_CATEGORIES.map((c) => (
              <span key={c}><i style={{ background: GEO_COLORS[c], borderRadius: c === "ip_geolocation" ? 0 : 6, transform: c === "ip_geolocation" ? "rotate(45deg)" : undefined }} />{t(GEO_CATEGORY_LABELS[c])} <span className="mono muted">{counts[c] || 0}</span></span>
            ))}
          </div>
          {features.length === 0 ? (
            <div className="map-empty">
              <Empty icon={<MapPin size={26} />} title={t("No located features yet")} action={<button className="btn primary sm" onClick={() => setForm({ feature: null })}><Plus size={12} />{t("Add the first location")}</button>}>
                {t("Add coordinates manually, or import a GeoJSON file from another tool. Nothing is fetched from the internet; the base map is bundled offline.")}
              </Empty>
            </div>
          ) : null}
        </div>
      </section>

      <div className="grid side-l">
        <Panel
          flush title={<>{t("Located features")} <span className="muted mono" style={{ fontWeight: 400 }}>{listed.length}/{features.length}</span></>} icon={<MapPin size={14} />}
        >
          <div style={{ padding: 10, display: "flex", flexDirection: "column", gap: 8, borderBottom: "1px solid var(--line)" }}>
            <SearchInput value={query} onChange={setQuery} placeholder={t("Search by name, source, coordinates…")} />
            <select className="select sm" value={catFilter} onChange={(e) => setCatFilter(e.target.value)} aria-label={t("Category")}>
              <option value="all">{t("All categories")} ({features.length})</option>
              {GEO_CATEGORIES.map((c) => <option key={c} value={c}>{t(GEO_CATEGORY_LABELS[c])} ({counts[c] || 0})</option>)}
            </select>
          </div>
          {features.length === 0 ? (
            <Empty icon={<MapPin size={24} />} title={t("Nothing plotted yet")} />
          ) : listed.length === 0 ? (
            <Empty icon={<MapPin size={24} />} title={t("No features match the filters")} />
          ) : (
            <div style={{ maxHeight: "calc(100vh - 440px)", minHeight: 220, overflowY: "auto" }}>
              {listed.map((f) => {
                const color = GEO_COLORS[f.category] || "#9b8ec4";
                const links = (f.evidence_ids || []).length + (f.entity_ids || []).length + (f.timeline_event_ids || []).length;
                return (
                  <div key={f.id} className={`list-item clickable${f.id === selectedId ? " selected" : ""}`} onClick={() => selectFeature(f.id)}>
                    <span className="geo-swatch" style={{ background: color, borderRadius: f.category === "ip_geolocation" ? 1 : 7, transform: f.category === "ip_geolocation" ? "rotate(45deg)" : undefined, marginTop: 4 }} />
                    <div className="grow">
                      <div className="strong break" style={{ fontSize: 12.5 }}>{f.name}</div>
                      <div className="row wrap mt-4" style={{ gap: 5 }}>
                        <Badge tone={f.category === "ip_geolocation" ? "bad" : "neutral"}>{t(GEO_CATEGORY_LABELS[f.category] || f.category)}</Badge>
                        {links ? <Badge tone="info">{links} {t("link(s)")}</Badge> : <Badge tone="warn">{t("unlinked")}</Badge>}
                      </div>
                      <div className="mono muted tiny mt-4" dir="ltr" style={{ textAlign: "start" }}>{fmtCoord(f.latitude, f.longitude)}</div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Panel>

        <aside className="card" style={{ minHeight: 420, display: "flex", flexDirection: "column" }}>
          <div style={{ padding: "6px 8px 0", borderBottom: "1px solid var(--line)" }}>
            <Tabs
              value={rightTab} onChange={(id) => { setRightTab(id); if (id === "feature" && !selected) setSelectedId(features[0]?.id || null); }}
              tabs={[{ id: "feature", label: "Feature" }, { id: "analysis", label: "Spatial analysis", count: analysis ? (analysis.proximity_pairs || []).length : undefined }]}
            />
          </div>
          <div style={{ padding: 13, overflowY: "auto", maxHeight: "calc(100vh - 250px)" }}>
            {rightTab === "feature" ? (
              !selected ? (
                <Empty icon={<MapPin size={26} />} title={t("Select a feature")}>
                  {t("Choose a marker on the map or an item from the list to inspect its coordinates, accuracy, source, observation time and linked records.")}
                </Empty>
              ) : (
                <FeatureInspector
                  feature={selected} evidence={evidence} entities={entities} timeline={timeline}
                  onCenter={() => flyTo(selected.longitude, selected.latitude, Math.max(view.k, 6))}
                  onEdit={() => setForm({ feature: selected })}
                  onDelete={() => setConfirmDelete(selected)}
                />
              )
            ) : (
              <div className="col gap-12" style={{ gap: 10 }}>
                <Banner tone="neutral" icon={<ScanSearch size={14} />}>
                  {t("Analysis computes great-circle distances between mapped features and lists pairs closer than the threshold, plus pairs sharing evidence, entities or timeline events. Proximity is a lead, not proof of a link.")}
                </Banner>
                <div className="row wrap" style={{ alignItems: "flex-end", gap: 8 }}>
                  <Field label={t("Proximity threshold (km)")} hint={t("0.1 – 20,000 km")}>
                    <input className="input" style={{ width: 150 }} type="number" min={0.1} max={20000} step={0.5} value={proximityKm} onChange={(e) => setProximityKm(e.target.value)} />
                  </Field>
                  <button className="btn primary" onClick={() => void runAnalysis()} disabled={analyzing || features.length < 2}><ScanSearch size={13} />{analyzing ? t("Analyzing…") : t("Run analysis")}</button>
                </div>
                {features.length < 2 ? <div className="muted small">{t("At least two located features are needed for spatial analysis.")}</div> : null}
                {analysisError ? <Banner tone="bad">{analysisError}</Banner> : null}
                {analysis ? (
                  <>
                    <div className="row wrap" style={{ gap: 6 }}>
                      <Badge tone="info">{analysis.feature_count} {t("features")}</Badge>
                      <Badge tone="neutral">{t("threshold")}: {analysis.proximity_km} km</Badge>
                      <span className="muted tiny">{t("Run at")} {fmtDateTime(analysis.generated_at)}</span>
                    </div>
                    {(analysis.warnings || []).map((w: string, i: number) => (
                      <Banner key={i} tone={i === 0 && (analysis.ip_geolocation_feature_ids || []).length ? "warn" : "neutral"} icon={<AlertTriangle size={13} />}>{w}</Banner>
                    ))}
                    <div className="grid c4">
                      <div className="metric"><div className="metric-label">{t("Proximity")}</div><div className="metric-value">{analysis.proximity_pairs?.length || 0}</div></div>
                      <div className="metric"><div className="metric-label">{t("Shared evidence")}</div><div className="metric-value">{analysis.shared_evidence_pairs?.length || 0}</div></div>
                      <div className="metric"><div className="metric-label">{t("Shared entities")}</div><div className="metric-value">{analysis.shared_entity_pairs?.length || 0}</div></div>
                      <div className="metric"><div className="metric-label">{t("Shared events")}</div><div className="metric-value">{analysis.shared_event_pairs?.length || 0}</div></div>
                    </div>

                    {(analysis.proximity_pairs || []).length ? (
                      <div>
                        <div className="label">{t("Pairs within threshold")} ({(analysis.proximity_pairs || []).length})</div>
                        <div className="col gap-4 mt-4" style={{ gap: 5 }}>
                          {(analysis.proximity_pairs as any[]).map((p, i) => (
                            <div key={i} className="card" style={{ padding: "7px 9px", background: "var(--bg-2)" }}>
                              <div className="row wrap" style={{ gap: 6 }}>
                                <button className="btn ghost xs" onClick={() => selectFeature(p.a.id, true)}>{p.a.name}</button>
                                <span className="muted tiny">↔</span>
                                <button className="btn ghost xs" onClick={() => selectFeature(p.b.id, true)}>{p.b.name}</button>
                                <Badge tone="info" style={{ marginInlineStart: "auto" }}>{fmtKm(p.distance_km)}</Badge>
                              </div>
                              {p.uncertainty_note ? <div className="muted tiny mt-4">{p.uncertainty_note}</div> : null}
                            </div>
                          ))}
                        </div>
                      </div>
                    ) : null}

                    {[
                      { key: "shared_evidence_pairs", label: "Shared evidence pairs" },
                      { key: "shared_entity_pairs", label: "Shared entity pairs" },
                      { key: "shared_event_pairs", label: "Shared timeline event pairs" },
                    ].map(({ key, label }) => {
                      const rows = analysis[key] || [];
                      if (!rows.length) return null;
                      return (
                        <div key={key}>
                          <div className="label">{t(label)} ({rows.length})</div>
                          <div className="col gap-4 mt-4" style={{ gap: 5 }}>
                            {(rows as any[]).map((p, i) => (
                              <div key={i} className="card" style={{ padding: "7px 9px", background: "var(--bg-2)" }}>
                                <div className="row wrap" style={{ gap: 6 }}>
                                  <button className="btn ghost xs" onClick={() => selectFeature(p.a, true)}>{p.a_name}</button>
                                  <span className="muted tiny">↔</span>
                                  <button className="btn ghost xs" onClick={() => selectFeature(p.b, true)}>{p.b_name}</button>
                                </div>
                                <div className="row wrap mt-4" style={{ gap: 4 }}>{(p.shared || []).map((s: string) => <Badge key={s} tone="neutral"><span className="mono">{s}</span></Badge>)}</div>
                              </div>
                            ))}
                          </div>
                        </div>
                      );
                    })}
                    <div className="muted tiny">{t("Method")}: {analysis.method}</div>
                  </>
                ) : (
                  <Empty icon={<ScanSearch size={26} />} title={t("No spatial analysis run yet")}>
                    {t("Set a proximity threshold and run analysis to see nearby pairs and shared-reference pairs. Results are computed from the current features and are not stored until regenerated.")}
                  </Empty>
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      {form ? (
        <FeatureModal
          open cid={cid} feature={form.feature} caseData={caseData}
          onClose={() => setForm(null)}
          onDone={(c, f, created) => {
            applyCase(c); setForm(null); setSelectedId(f.id); setRightTab("feature");
            toast("ok", created ? t("Location added") : t("Location updated"));
          }}
        />
      ) : null}

      {importOpen ? (
        <ImportModal
          open cid={cid} onClose={() => setImportOpen(false)}
          onDone={(c, summary) => {
            applyCase(c); setImportOpen(false);
            const added = summary?.added || 0;
            toast(added ? "ok" : "warn", `${t("GeoJSON import")}: ${added} ${t("added")}${summary?.skipped ? `, ${summary.skipped} ${t("skipped")}` : ""}`);
            if (added) { setCatFilter("all"); }
            void refreshCase();
          }}
        />
      ) : null}

      <ConfirmDialog
        open={!!confirmDelete} title={t("Delete location")}
        message={<>{t("Delete")} <b>{confirmDelete?.name}</b> ({fmtCoord(confirmDelete?.latitude ?? 0, confirmDelete?.longitude ?? 0)})? {t("Linked evidence and entities are not deleted; only the geographic feature is removed. This cannot be undone.")}</>}
        confirmLabel={t("Delete")} danger busy={deleting} onConfirm={() => void doDelete()} onCancel={() => setConfirmDelete(null)}
      />
    </div>
  );
}

/* ====================================================================== inspector */

function FeatureInspector({ feature, evidence, entities, timeline, onCenter, onEdit, onDelete }: {
  feature: any; evidence: any[]; entities: any[]; timeline: any[]; onCenter: () => void; onEdit: () => void; onDelete: () => void;
}) {
  const { t } = useI18n();
  const { navigate } = useStore();
  const color = GEO_COLORS[feature.category] || "#9b8ec4";
  const evIds: string[] = feature.evidence_ids || [];
  const entIds: string[] = feature.entity_ids || [];
  const tlIds: string[] = feature.timeline_event_ids || [];
  return (
    <div className="col gap-10" style={{ gap: 10 }}>
      <div className="card" style={{ padding: 10, background: "var(--bg-2)", borderColor: "var(--line-2)" }}>
        <div className="row" style={{ gap: 8, alignItems: "flex-start" }}>
          <span className="geo-swatch" style={{ background: color, borderRadius: feature.category === "ip_geolocation" ? 1 : 7, transform: feature.category === "ip_geolocation" ? "rotate(45deg)" : undefined, marginTop: 4 }} />
          <div className="grow">
            <div className="strong break" style={{ fontSize: 14 }}>{feature.name}</div>
            <div className="row wrap mt-4" style={{ gap: 5 }}>
              <Badge tone={feature.category === "ip_geolocation" ? "bad" : "neutral"}>{t(GEO_CATEGORY_LABELS[feature.category] || feature.category)}</Badge>
              <span className="mono muted tiny">{feature.id}</span>
            </div>
          </div>
        </div>
        {feature.description ? <div className="small dim pre-wrap mt-8">{feature.description}</div> : null}
      </div>

      {feature.category === "ip_geolocation" ? (
        <Banner tone="warn" icon={<ShieldAlert size={14} />}>{t("This is an IP geolocation estimate for an infrastructure address. It may reflect a VPN, proxy, NAT or carrier routing and is never evidence of a person's location.")}</Banner>
      ) : null}

      <div className="row wrap">
        <button className="btn sm" onClick={onCenter}><Compass size={12} />{t("Center on map")}</button>
        <button className="btn sm" onClick={onEdit}><Edit3 size={12} />{t("Edit")}</button>
        <button className="btn sm danger" onClick={onDelete}><Trash2 size={12} />{t("Delete")}</button>
      </div>

      <dl className="kv tight">
        <dt>{t("Latitude")}</dt><dd className="mono" dir="ltr">{Number(feature.latitude).toFixed(6)}</dd>
        <dt>{t("Longitude")}</dt><dd className="mono" dir="ltr">{Number(feature.longitude).toFixed(6)}</dd>
        <dt>{t("Accuracy radius")}</dt><dd>{feature.accuracy_m != null ? `${feature.accuracy_m} m` : <span className="muted">{t("not stated — treat as approximate")}</span>}</dd>
        <dt>{t("Observed at")}</dt><dd>{feature.observed_at ? fmtDateTime(feature.observed_at) : <span className="muted">{t("not recorded")}</span>}</dd>
        <dt>{t("Source")}</dt><dd>{feature.source || "—"}</dd>
        <dt>{t("Category")}</dt><dd>{t(GEO_CATEGORY_LABELS[feature.category] || feature.category)}</dd>
        <dt>{t("Recorded")}</dt><dd>{fmtDateTime(feature.created_at)}{feature.created_by ? ` · ${feature.created_by}` : ""}</dd>
        {feature.updated_at && feature.updated_at !== feature.created_at ? <><dt>{t("Updated")}</dt><dd>{fmtDateTime(feature.updated_at)}</dd></> : null}
      </dl>

      <div>
        <div className="label">{t("Linked evidence")} ({evIds.length})</div>
        {evIds.length === 0 ? <div className="muted tiny mt-4">{t("None.")}</div> : (
          <div className="row wrap mt-4" style={{ gap: 5 }}>
            {evIds.map((id) => { const ev = evidence.find((e) => e.id === id); return (
              <button key={id} type="button" className="btn ghost xs" onClick={() => navigate("/evidence")} title={ev?.original_filename || id}><span className="mono">{id}</span>{ev ? ` ${ev.original_filename}` : ""}</button>
            ); })}
          </div>
        )}
      </div>
      <div>
        <div className="label">{t("Linked entities")} ({entIds.length})</div>
        {entIds.length === 0 ? <div className="muted tiny mt-4">{t("None.")}</div> : (
          <div className="row wrap mt-4" style={{ gap: 5 }}>
            {entIds.map((id) => { const en = entities.find((e) => e.id === id); return (
              <button key={id} type="button" className="btn ghost xs" onClick={() => navigate(`/graph?entity=${encodeURIComponent(id)}`)}>{en?.name || id}</button>
            ); })}
          </div>
        )}
      </div>
      <div>
        <div className="label">{t("Linked timeline events")} ({tlIds.length})</div>
        {tlIds.length === 0 ? <div className="muted tiny mt-4">{t("None.")}</div> : (
          <div className="row wrap mt-4" style={{ gap: 5 }}>
            {tlIds.map((id) => { const te = timeline.find((e) => e.id === id); return (
              <button key={id} type="button" className="btn ghost xs" onClick={() => navigate(`/timeline?event=${encodeURIComponent(id)}`)} title={te?.title || id}><span className="mono">{id}</span>{te ? ` ${te.title}` : ""}</button>
            ); })}
          </div>
        )}
      </div>
      {feature.notes ? <div><div className="label">{t("Analyst notes")}</div><div className="small dim pre-wrap mt-4">{feature.notes}</div></div> : null}
    </div>
  );
}

/* ====================================================================== feature modal */

function FeatureModal({ open, cid, feature, caseData, onClose, onDone }: {
  open: boolean; cid: string; feature: any | null; caseData: CaseRecord;
  onClose: () => void; onDone: (c: CaseRecord, f: any, created: boolean) => void;
}) {
  const { t } = useI18n();
  const evidence = caseData.evidence || [];
  const entities = caseData.entities || [];
  const timeline = caseData.timeline || [];
  const [name, setName] = useState("");
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [category, setCategory] = useState("evidence");
  const [description, setDescription] = useState("");
  const [source, setSource] = useState("Analyst entry");
  const [accuracy, setAccuracy] = useState("");
  const [observed, setObserved] = useState("");
  const [evIds, setEvIds] = useState<string[]>([]);
  const [entIds, setEntIds] = useState<string[]>([]);
  const [tlIds, setTlIds] = useState<string[]>([]);
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (feature) {
      setName(feature.name || ""); setLat(String(feature.latitude ?? "")); setLon(String(feature.longitude ?? ""));
      setCategory(feature.category || "evidence"); setDescription(feature.description || ""); setSource(feature.source || "");
      setAccuracy(feature.accuracy_m != null ? String(feature.accuracy_m) : ""); setObserved(feature.observed_at ? toLocalInput(feature.observed_at) : "");
      setEvIds([...(feature.evidence_ids || [])]); setEntIds([...(feature.entity_ids || [])]); setTlIds([...(feature.timeline_event_ids || [])]); setNotes(feature.notes || "");
    } else {
      setName(""); setLat(""); setLon(""); setCategory("evidence"); setDescription(""); setSource("Analyst entry"); setAccuracy(""); setObserved("");
      setEvIds([]); setEntIds([]); setTlIds([]); setNotes("");
    }
  }, [open, feature]);

  const submit = async () => {
    if (!name.trim()) { setError(t("Name is required.")); return; }
    const latN = Number(lat), lonN = Number(lon);
    if (lat.trim() === "" || !Number.isFinite(latN) || latN < -90 || latN > 90) { setError(t("Latitude must be a number between -90 and 90.")); return; }
    if (lon.trim() === "" || !Number.isFinite(lonN) || lonN < -180 || lonN > 180) { setError(t("Longitude must be a number between -180 and 180.")); return; }
    let acc: number | null = null;
    if (accuracy.trim() !== "") {
      acc = Number(accuracy);
      if (!Number.isFinite(acc) || acc <= 0 || acc > 50_000_000) { setError(t("Accuracy must be a positive number of metres (max 50,000,000).")); return; }
    }
    let observedIso: string | null = null;
    if (observed) {
      observedIso = fromLocalInput(observed);
      if (!observedIso) { setError(t("Observation time is invalid.")); return; }
    }
    const payload: any = {
      name: name.trim(), latitude: latN, longitude: lonN, category, description, source: source.trim() || "Analyst entry",
      accuracy_m: acc, observed_at: observedIso, evidence_ids: evIds, entity_ids: entIds, timeline_event_ids: tlIds, notes,
    };
    setBusy(true); setError(null);
    try {
      if (feature) {
        const c = await api.patch<CaseRecord>(`/cases/${cid}/geoint/features/${feature.id}`, payload);
        onDone(c, c.geo_features.find((f: any) => f.id === feature.id) || { ...feature, ...payload }, false);
      } else {
        const res = await api.post<{ feature: any; case: CaseRecord }>(`/cases/${cid}/geoint/features`, payload);
        onDone(res.case, res.feature, true);
      }
    } catch (e: any) { setError(e?.message || "Failed to save location"); } finally { setBusy(false); }
  };

  const toggle = (list: string[], setList: (v: string[]) => void, id: string) => setList(list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);

  return (
    <Modal
      open={open} title={feature ? `${t("Edit location")} · ${feature.id}` : t("Add geographic feature")} icon={<MapPin size={15} />} onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy}>{busy ? t("Saving…") : feature ? t("Save changes") : t("Add location")}</button></>}
    >
      {error ? <Banner tone="bad"><XCircle size={13} /> {error}</Banner> : null}
      <Banner tone="info">{t("Enter decimal degrees (WGS84). Positive latitude is north, negative south; positive longitude is east, negative west. Do not guess coordinates: record where the number came from in Source.")}</Banner>
      <div className="form-grid">
        <Field label={t("Name")} required span><input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} placeholder={t("e.g. Warehouse on Airport Road, or 'IP 203.0.113.10 (approx.)'")} autoFocus /></Field>
        <Field label={t("Latitude")} required hint={t("-90 to 90")}><input className="input mono" dir="ltr" value={lat} onChange={(e) => setLat(e.target.value)} inputMode="decimal" placeholder="33.89379" /></Field>
        <Field label={t("Longitude")} required hint={t("-180 to 180")}><input className="input mono" dir="ltr" value={lon} onChange={(e) => setLon(e.target.value)} inputMode="decimal" placeholder="35.50178" /></Field>
        <Field label={t("Category")} hint={category === "ip_geolocation" ? t("Approximate infrastructure location only — never a person's location") : undefined}>
          <select className="select" value={category} onChange={(e) => setCategory(e.target.value)}>
            {GEO_CATEGORIES.map((c) => <option key={c} value={c}>{t(GEO_CATEGORY_LABELS[c] || c)}</option>)}
          </select>
        </Field>
        <Field label={t("Source")} hint={t("Where do these coordinates come from? e.g. photo EXIF, witness, court record, OSINT geolocation provider (approximate)")}>
          <input className="input" value={source} onChange={(e) => setSource(e.target.value)} maxLength={300} />
        </Field>
        <Field label={t("Accuracy radius (metres)")} hint={t("Optional. Leave empty if unknown. IP geolocation is typically accurate only to city or region level.")}>
          <input className="input mono" dir="ltr" value={accuracy} onChange={(e) => setAccuracy(e.target.value)} inputMode="decimal" placeholder={t("e.g. 50")} />
        </Field>
        <Field label={t("Observed at (local, optional)")} hint={t("When the feature was observed there — not when it was recorded.")}>
          <input className="input" type="datetime-local" value={observed} onChange={(e) => setObserved(e.target.value)} />
        </Field>
        <Field label={t("Description")} span><textarea className="textarea" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={4000} /></Field>
        {evidence.length > 0 ? (
          <Field label={t("Linked evidence")} span>
            <div className="row wrap" style={{ gap: 5, maxHeight: 96, overflowY: "auto" }}>
              {evidence.map((ev) => { const on = evIds.includes(ev.id); return (
                <label key={ev.id} className="chip" style={{ cursor: "pointer", borderColor: on ? "var(--red-line)" : undefined, background: on ? "var(--red-dim)" : undefined }} title={ev.original_filename}>
                  <input type="checkbox" checked={on} onChange={() => toggle(evIds, setEvIds, ev.id)} style={{ margin: 0 }} /><span className="mono tiny">{ev.id}</span> {ev.original_filename}
                </label>
              ); })}
            </div>
          </Field>
        ) : null}
        {entities.length > 0 ? (
          <Field label={t("Linked entities")} span>
            <div className="row wrap" style={{ gap: 5, maxHeight: 96, overflowY: "auto" }}>
              {entities.map((en) => { const on = entIds.includes(en.id); return (
                <label key={en.id} className="chip" style={{ cursor: "pointer", borderColor: on ? "var(--red-line)" : undefined, background: on ? "var(--red-dim)" : undefined }}>
                  <input type="checkbox" checked={on} onChange={() => toggle(entIds, setEntIds, en.id)} style={{ margin: 0 }} />{en.name}
                </label>
              ); })}
            </div>
          </Field>
        ) : null}
        {timeline.length > 0 ? (
          <Field label={t("Linked timeline events")} span>
            <div className="row wrap" style={{ gap: 5, maxHeight: 96, overflowY: "auto" }}>
              {timeline.map((te) => { const on = tlIds.includes(te.id); return (
                <label key={te.id} className="chip" style={{ cursor: "pointer", borderColor: on ? "var(--red-line)" : undefined, background: on ? "var(--red-dim)" : undefined }} title={te.title}>
                  <input type="checkbox" checked={on} onChange={() => toggle(tlIds, setTlIds, te.id)} style={{ margin: 0 }} /><span className="mono tiny">{te.id}</span> {te.title}
                </label>
              ); })}
            </div>
          </Field>
        ) : null}
        <Field label={t("Analyst notes")} span><textarea className="textarea" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} /></Field>
      </div>
    </Modal>
  );
}

/* ====================================================================== import modal */

function ImportModal({ open, cid, onClose, onDone }: {
  open: boolean; cid: string; onClose: () => void; onDone: (c: CaseRecord, summary: any) => void;
}) {
  const { t } = useI18n();
  const [text, setText] = useState("");
  const [fileName, setFileName] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { if (open) { setText(""); setFileName(null); setError(null); } }, [open]);

  const readFile = async (file: File) => {
    setError(null);
    try {
      const content = await file.text();
      if (content.length > 3_000_000) { setError(t("File is too large (limit about 3 MB of GeoJSON text).")); return; }
      setText(content); setFileName(file.name);
    } catch { setError(t("Could not read the file.")); }
  };

  const submit = async () => {
    let parsed: any;
    try { parsed = JSON.parse(text); } catch (e: any) { setError(`${t("Invalid JSON")}: ${e?.message || ""}`); return; }
    if (!parsed || typeof parsed !== "object") { setError(t("GeoJSON must be a JSON object.")); return; }
    setBusy(true); setError(null);
    try {
      const res = await api.post<{ summary: any; case: CaseRecord }>(`/cases/${cid}/geoint/import`, { geojson: parsed });
      onDone(res.case, res.summary);
    } catch (e: any) { setError(e?.message || "Import failed"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={t("Import GeoJSON")} icon={<Upload size={15} />} onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy || !text.trim()}><Upload size={13} />{busy ? t("Importing…") : t("Import features")}</button></>}
    >
      {error ? <Banner tone="bad"><XCircle size={13} /> {error}</Banner> : null}
      <Banner tone="info">{t("Accepts a GeoJSON FeatureCollection, a single Feature, or a Point geometry. Only Point geometries can be plotted; other geometry types are skipped with a warning. Up to 500 features per import. Imported features are recorded as added by GeoJSON import.")}</Banner>
      <div className="row wrap" style={{ gap: 8 }}>
        <label className="btn sm" style={{ cursor: "pointer" }}>
          <Upload size={12} />{t("Choose .geojson or .json file")}
          <input type="file" accept=".geojson,.json,application/geo+json,application/json" style={{ display: "none" }} onChange={(e) => { const f = e.target.files?.[0]; if (f) void readFile(f); e.target.value = ""; }} />
        </label>
        {fileName ? <span className="mono small muted">{fileName} · {text.length.toLocaleString()} {t("characters")}</span> : <span className="muted small">{t("or paste the GeoJSON below")}</span>}
      </div>
      <Field label={t("GeoJSON content")}>
        <textarea className="textarea mono" dir="ltr" rows={12} value={text} onChange={(e) => { setText(e.target.value); setFileName(null); }} placeholder={'{"type":"FeatureCollection","features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[35.5018,33.8938]},"properties":{"name":"Example"}}]}'} />
      </Field>
    </Modal>
  );
}

void Clock; void asList;
