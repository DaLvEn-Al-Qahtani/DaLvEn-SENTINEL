import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle, CalendarClock, Clock, Download, FileJson, GitMerge, Layers3, List, Pencil, Plus, RefreshCw,
  Table2, Trash2, Waypoints, X, XCircle,
} from "lucide-react";
import { api, downloadFrom } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { asList, fmtDate, fmtDateTime, fmtTime, fromLocalInput, humanize, toLocalInput } from "../lib/format";
import { Badge, Banner, ConfirmDialog, Empty, Field, Modal, PageHead, Panel, SearchInput, Segmented, Tabs } from "../components/ui";
import { CERTAINTIES, SOURCE_TYPES, SOURCE_TYPE_LABELS } from "../lib/labels";
import type { CaseRecord } from "../lib/types";

const CERTAINTY_LABELS: Record<string, string> = { exact: "Exact", approximate: "Approximate", uncertain: "Uncertain" };
const CERTAINTY_TONE: Record<string, "ok" | "warn" | "neutral"> = { exact: "ok", approximate: "warn", uncertain: "neutral" };
const CERTAINTY_COLOR: Record<string, string> = { exact: "#5aae82", approximate: "#c9a15a", uncertain: "#8b929c" };
const SOURCE_COLOR: Record<string, string> = {
  manual: "#8b929c", evidence: "#b07fd0", file: "#b07fd0", system_log: "#5fa8d3", network: "#4fb6b0",
  osint: "#c9a15a", public: "#7f9fd0", hypothesis: "#d08a5a", other: "#6b7280",
};

function ts(iso: string | undefined | null): number {
  if (!iso) return NaN;
  const t = Date.parse(iso);
  return Number.isFinite(t) ? t : NaN;
}

export function TimelinePage() {
  const { t, lang } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, route, navigate, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const caseData = activeCase as CaseRecord;
  const rawEvents: any[] = caseData?.timeline || [];
  const entities: any[] = caseData?.entities || [];
  const evidence: any[] = caseData?.evidence || [];

  const events = useMemo(() => [...rawEvents].sort((a, b) => (ts(a.event_time) - ts(b.event_time)) || String(a.id).localeCompare(String(b.id))), [rawEvents]);

  const [view, setView] = useState<"list" | "lanes">("list");
  const [query, setQuery] = useState("");
  const [sourceFilter, setSourceFilter] = useState("all");
  const [certaintyFilter, setCertaintyFilter] = useState("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rightTab, setRightTab] = useState("event");
  const [modal, setModal] = useState<{ event: any | null } | null>(null);
  const [confirmDelete, setConfirmDelete] = useState<any | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [corrOpen, setCorrOpen] = useState(false);
  const [corr, setCorr] = useState<any | null>(null);
  const [corrWindow, setCorrWindow] = useState(15);
  const [corrDiffSources, setCorrDiffSources] = useState(true);
  const [corrBusy, setCorrBusy] = useState(false);
  const [corrError, setCorrError] = useState<string | null>(null);

  useEffect(() => {
    const m = /[?&]event=([^&]+)/.exec(route);
    if (m) {
      const id = decodeURIComponent(m[1]);
      if (rawEvents.some((e) => e.id === id)) { setSelectedId(id); setRightTab("event"); }
      navigate("/timeline", { replace: true });
    }
  }, [route, rawEvents, navigate]);

  useEffect(() => {
    if (selectedId && !rawEvents.some((e) => e.id === selectedId)) setSelectedId(null);
  }, [rawEvents, selectedId]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return events.filter((e) => {
      if (sourceFilter !== "all" && e.source_type !== sourceFilter) return false;
      if (certaintyFilter !== "all" && e.certainty !== certaintyFilter) return false;
      if (!q) return true;
      return `${e.id} ${e.title} ${e.description} ${e.source_label} ${(e.correlation_keys || []).join(" ")} ${(e.notes || "")}`.toLowerCase().includes(q);
    });
  }, [events, query, sourceFilter, certaintyFilter]);

  const selected = events.find((e) => e.id === selectedId) || null;
  const sourceTypesPresent = useMemo(() => {
    const s = new Set(events.map((e) => e.source_type || "manual"));
    return SOURCE_TYPES.filter((x) => s.has(x));
  }, [events]);

  const stats = useMemo(() => ({
    exact: events.filter((e) => e.certainty === "exact").length,
    approximate: events.filter((e) => e.certainty === "approximate").length,
    uncertain: events.filter((e) => e.certainty === "uncertain").length,
    derived: events.filter((e) => e.origin && e.origin !== "manual").length,
    sources: new Set(events.map((e) => e.source_type || "manual")).size,
    spanStart: events.length ? events[0].event_time : null,
    spanEnd: events.length ? events[events.length - 1].event_time : null,
  }), [events]);

  const select = (id: string) => { setSelectedId(id); setRightTab("event"); };

  const exportTimeline = async (format: "json" | "csv") => {
    try {
      await downloadFrom(`/cases/${cid}/timeline/export?format=${format}`, `${cid}_timeline.${format}`);
    } catch (e) { handleError(e); }
  };

  const runCorrelate = async () => {
    setCorrBusy(true); setCorrError(null);
    try {
      const res = await api.post<any>(`/cases/${cid}/timeline/correlate`, { window_minutes: corrWindow, require_different_sources: corrDiffSources });
      setCorr(res);
      setCorrOpen(false);
      setRightTab("correlation");
      toast(res.clusters?.length ? "ok" : "warn", res.clusters?.length ? `${res.clusters.length} ${t("temporal cluster(s) found")}` : t("No temporal clusters found with these settings"));
    } catch (e: any) { setCorrError(e?.message || "Correlation failed"); } finally { setCorrBusy(false); }
  };

  const doDelete = async () => {
    if (!confirmDelete) return;
    setDeleting(true);
    try {
      const c = await api.del<CaseRecord>(`/cases/${cid}/timeline/${confirmDelete.id}`);
      applyCase(c);
      setSelectedId(null); setConfirmDelete(null);
      toast("ok", t("Timeline event deleted"));
    } catch (e) { handleError(e); } finally { setDeleting(false); }
  };

  const entityName = (id: string) => entities.find((e) => e.id === id)?.name || id;
  const evidenceName = (id: string) => evidence.find((e) => e.id === id)?.original_filename || id;

  // chronological grouping for list view
  const grouped = useMemo(() => {
    const map = new Map<string, any[]>();
    for (const e of filtered) {
      const key = fmtDate(e.event_time) || "—";
      if (!map.has(key)) map.set(key, []);
      map.get(key)!.push(e);
    }
    return [...map.entries()];
  }, [filtered]);

  // lane geometry
  const laneRange = useMemo(() => {
    const times = filtered.map((e) => ts(e.event_time)).filter((n) => Number.isFinite(n));
    if (!times.length) return { min: 0, max: 1 };
    let min = Math.min(...times), max = Math.max(...times);
    if (min === max) { min -= 3600_000; max += 3600_000; }
    const pad = (max - min) * 0.04;
    return { min: min - pad, max: max + pad };
  }, [filtered]);

  const pctPos = (iso: string) => {
    const v = ts(iso);
    if (!Number.isFinite(v) || laneRange.max === laneRange.min) return 50;
    return Math.max(1, Math.min(99, ((v - laneRange.min) / (laneRange.max - laneRange.min)) * 100));
  };
  const axisTicks = useMemo(() => [0, 0.25, 0.5, 0.75, 1].map((f) => new Date(laneRange.min + (laneRange.max - laneRange.min) * f)), [laneRange]);

  return (
    <div className="page" style={{ maxWidth: "none" }}>
      <PageHead
        title="Timeline Reconstruction"
        sub={t("Events are kept distinct by event time and collection time, with an explicit certainty level and source. Evidence-derived events cannot be deleted; manual entries can be corrected as the investigation develops.")}
        actions={
          <>
            <button className="btn" onClick={() => void refreshCase()}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn" onClick={() => void exportTimeline("json")}><FileJson size={13} />JSON</button>
            <button className="btn" onClick={() => void exportTimeline("csv")}><Download size={13} />CSV</button>
            <button className="btn" onClick={() => { setCorrError(null); setCorrOpen(true); }}><GitMerge size={13} />{t("Correlate")}</button>
            <button className="btn primary" onClick={() => setModal({ event: null })}><Plus size={13} />{t("Add event")}</button>
          </>
        }
      />

      <div className="grid c6">
        <div className="metric info"><div className="metric-label"><CalendarClock size={12} />{t("Events")}</div><div className="metric-value">{events.length}</div><div className="metric-sub">{filtered.length} {t("shown")}</div></div>
        <div className="metric ok"><div className="metric-label"><Clock size={12} />{t("Exact time")}</div><div className="metric-value">{stats.exact}</div><div className="metric-sub">{t("timestamp stated by source")}</div></div>
        <div className="metric warn"><div className="metric-label">{t("Approximate")}</div><div className="metric-value">{stats.approximate}</div><div className="metric-sub">{t("time window or rounded")}</div></div>
        <div className="metric"><div className="metric-label">{t("Uncertain")}</div><div className="metric-value">{stats.uncertain}</div><div className="metric-sub">{t("time not reliably known")}</div></div>
        <div className="metric"><div className="metric-label"><Waypoints size={12} />{t("Sources")}</div><div className="metric-value">{stats.sources}</div><div className="metric-sub">{stats.derived} {t("derived events")}</div></div>
        <div className="metric"><div className="metric-label"><Layers3 size={12} />{t("Span")}</div><div className="metric-value" style={{ fontSize: 14 }}>{stats.spanStart ? fmtDate(stats.spanStart) : "—"}</div><div className="metric-sub">{stats.spanEnd ? `→ ${fmtDate(stats.spanEnd)}` : t("no events yet")}</div></div>
      </div>

      <Banner tone="neutral" icon={<AlertTriangle size={15} />}>
        {t("An event's time is when it happened, not when it was collected. Collection time is recorded separately for derived events. Co-occurrence in time is an investigative lead, not proof that one event caused another.")}
      </Banner>

      <div className="grid side">
        <div className="col gap-12" style={{ gap: 12 }}>
          <Panel
            flush
            title={<span className="row" style={{ gap: 8 }}>{t("Timeline")} <span className="muted mono" style={{ fontWeight: 400 }}>{filtered.length}/{events.length}</span></span>}
            icon={<CalendarClock size={14} />}
            actions={<Segmented value={view} onChange={setView} options={[{ value: "list", label: "List" }, { value: "lanes", label: "Lanes" }]} />}
          >
            <div style={{ padding: 10, display: "flex", flexWrap: "wrap", gap: 8, borderBottom: "1px solid var(--line)", alignItems: "center" }}>
              <SearchInput value={query} onChange={setQuery} placeholder={t("Search events, sources, keys…")} style={{ flex: "1 1 220px" }} />
              <select className="select sm" style={{ width: 160 }} value={sourceFilter} onChange={(e) => setSourceFilter(e.target.value)} aria-label={t("Source type")}>
                <option value="all">{t("All sources")}</option>
                {SOURCE_TYPES.map((s) => <option key={s} value={s}>{t(SOURCE_TYPE_LABELS[s] || s)}</option>)}
              </select>
              <select className="select sm" style={{ width: 150 }} value={certaintyFilter} onChange={(e) => setCertaintyFilter(e.target.value)} aria-label={t("Certainty")}>
                <option value="all">{t("All certainty")}</option>
                {CERTAINTIES.map((c) => <option key={c} value={c}>{t(CERTAINTY_LABELS[c] || c)}</option>)}
              </select>
            </div>

            {events.length === 0 ? (
              <Empty icon={<CalendarClock size={28} />} title={t("No timeline events yet")} action={<button className="btn primary" onClick={() => setModal({ event: null })}><Plus size={13} />{t("Add the first event")}</button>}>
                {t("Events arrive from three places: manual analyst entries; forensic runs imported from the Forensics Lab (system logs, network captures, file timestamps); and OSINT collection records. Each keeps its source and collection time.")}
              </Empty>
            ) : filtered.length === 0 ? (
              <Empty icon={<CalendarClock size={26} />} title={t("No events match the filters")} />
            ) : view === "list" ? (
              <div style={{ maxHeight: "calc(100vh - 420px)", minHeight: 320, overflowY: "auto" }}>
                {grouped.map(([day, dayEvents]) => (
                  <div key={day}>
                    <div style={{ position: "sticky", top: 0, zIndex: 2, padding: "6px 12px", background: "var(--bg-2)", borderBottom: "1px solid var(--line)", borderTop: "1px solid var(--line)", fontSize: 11.5, fontWeight: 650, letterSpacing: "0.03em", color: "var(--txt-2)", display: "flex", justifyContent: "space-between" }}>
                      <span>{day}</span><span className="muted mono" style={{ fontWeight: 400 }}>{dayEvents.length} {t("event(s)")}</span>
                    </div>
                    {dayEvents.map((e) => {
                      const sel = e.id === selectedId;
                      return (
                        <div key={e.id} className={`tl-row${sel ? " selected" : ""}`} onClick={() => select(e.id)}>
                          <div className="tl-time">
                            <span className="mono">{fmtTime(e.event_time)}</span>
                            {e.event_time_end ? <span className="muted tiny mono">→ {fmtTime(e.event_time_end)}</span> : null}
                          </div>
                          <div className="tl-rail"><i style={{ background: CERTAINTY_COLOR[e.certainty] || "#8b929c" }} /></div>
                          <div className="tl-body">
                            <div className="row wrap" style={{ gap: 6 }}>
                              <span className="strong" style={{ fontSize: 12.5 }}>{e.title}</span>
                              {e.certainty !== "exact" ? <Badge tone={CERTAINTY_TONE[e.certainty] || "neutral"}>{t(CERTAINTY_LABELS[e.certainty] || e.certainty)}</Badge> : null}
                              {e.edited_by ? <Badge tone="neutral">{t("edited")}</Badge> : null}
                            </div>
                            {e.description ? <div className="muted small mt-4" style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{e.description}</div> : null}
                            <div className="row wrap mt-4" style={{ gap: 5 }}>
                              <Badge tone="neutral"><span style={{ width: 6, height: 6, borderRadius: 6, background: SOURCE_COLOR[e.source_type] || "#8b929c" }} />{t(SOURCE_TYPE_LABELS[e.source_type] || e.source_type)}</Badge>
                              <span className="muted tiny">{e.source_label}</span>
                              {(e.evidence_ids || []).slice(0, 3).map((id: string) => <span key={id} className="mono tiny muted">{id}</span>)}
                              {(e.evidence_ids || []).length > 3 ? <span className="muted tiny">+{(e.evidence_ids || []).length - 3}</span> : null}
                              {(e.correlation_keys || []).length ? <span className="muted tiny">· {t("keys")}: {(e.correlation_keys || []).slice(0, 4).join(", ")}{(e.correlation_keys || []).length > 4 ? "…" : ""}</span> : null}
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                ))}
              </div>
            ) : (
              <div style={{ padding: "12px 14px 16px", overflowX: "auto" }}>
                <div style={{ minWidth: 680 }}>
                  <div className="tl-axis">
                    <div style={{ width: 164, flex: "none" }} />
                    <div style={{ position: "relative", flex: 1, height: 18 }}>
                      {axisTicks.map((d, i) => (
                        <span key={i} className="mono tiny muted" style={{ position: "absolute", left: `${i * 25}%`, transform: i === 0 ? "translateX(0)" : i === 4 ? "translateX(-100%)" : "translateX(-50%)", whiteSpace: "nowrap" }}>
                          {fmtDateTime(d.toISOString())}
                        </span>
                      ))}
                    </div>
                  </div>
                  {sourceTypesPresent.map((src) => {
                    const laneEvents = filtered.filter((e) => (e.source_type || "manual") === src);
                    if (!laneEvents.length) return null;
                    const color = SOURCE_COLOR[src] || "#8b929c";
                    return (
                      <div key={src} className="tl-lane">
                        <div className="tl-lane-label">
                          <span className="row" style={{ gap: 6 }}><i style={{ width: 8, height: 8, borderRadius: 8, background: color, flex: "none" }} /><span className="small strong">{t(SOURCE_TYPE_LABELS[src] || src)}</span></span>
                          <span className="muted tiny mono">{laneEvents.length}</span>
                        </div>
                        <div className="tl-lane-track">
                          <div className="tl-lane-line" />
                          {laneEvents.map((e, idx) => {
                            const sel = e.id === selectedId;
                            // stagger vertically when events are close together
                            const top = 10 + (idx % 3) * 22;
                            return (
                              <button
                                key={e.id} type="button" className={`tl-marker${sel ? " selected" : ""}`} style={{ left: `${pctPos(e.event_time)}%`, top }}
                                title={`${fmtDateTime(e.event_time)} — ${e.title}`} onClick={() => select(e.id)}
                              >
                                <i style={{ background: CERTAINTY_COLOR[e.certainty] || "#8b929c" }} />
                              </button>
                            );
                          })}
                        </div>
                      </div>
                    );
                  })}
                  <div className="row wrap mt-8" style={{ gap: 14 }}>
                    {Object.entries(CERTAINTY_LABELS).map(([k, label]) => (
                      <span key={k} className="row muted tiny" style={{ gap: 5 }}><i style={{ width: 8, height: 8, borderRadius: 8, background: CERTAINTY_COLOR[k] }} />{t(label)}</span>
                    ))}
                    <span className="muted tiny">· {t("Each lane is a source type; horizontal position is event time on the shared axis. Hover a marker for details.")}</span>
                  </div>
                </div>
              </div>
            )}
          </Panel>
        </div>

        <aside className="card" style={{ minHeight: 420, display: "flex", flexDirection: "column" }}>
          <div style={{ padding: "6px 8px 0", borderBottom: "1px solid var(--line)" }}>
            <Tabs value={rightTab} onChange={setRightTab} tabs={[{ id: "event", label: "Event" }, { id: "correlation", label: "Correlation", count: corr?.clusters?.length }]} />
          </div>
          <div style={{ padding: 12, overflowY: "auto", maxHeight: "calc(100vh - 250px)" }}>
            {rightTab === "event" ? (
              !selected ? (
                <Empty icon={<CalendarClock size={26} />} title={t("Select an event")}>{t("Inspect its source, certainty, event time versus collection time, linked evidence and entities, and the reasoning recorded with it.")}</Empty>
              ) : (
                <EventInspector
                  event={selected} entityName={entityName} evidenceName={evidenceName}
                  onEdit={() => setModal({ event: selected })}
                  onDelete={() => setConfirmDelete(selected)}
                  onSelect={(id) => select(id)}
                />
              )
            ) : (
              <div className="col gap-10" style={{ gap: 10 }}>
                {!corr ? (
                  <Empty icon={<GitMerge size={26} />} title={t("No correlation run yet")} action={<button className="btn primary" onClick={() => setCorrOpen(true)}><GitMerge size={13} />{t("Configure correlation")}</button>}>
                    {t("Correlation groups events that share a correlation key (evidence, entity or keyword) and fall within a time window, optionally requiring different sources. It suggests leads to examine — it never asserts causation.")}
                  </Empty>
                ) : (
                  <>
                    <div className="row wrap" style={{ gap: 6 }}>
                      <Badge tone="info">{corr.clusters?.length || 0} {t("cluster(s)")}</Badge>
                      <Badge tone="neutral">{t("window")}: {corr.window_minutes} {t("min")}</Badge>
                      <Badge tone="neutral">{corr.event_count} {t("event(s)")}</Badge>
                    </div>
                    <div className="muted tiny">{t("Run at")} {fmtDateTime(corr.generated_at)}</div>
                    {corr.caveat ? <Banner tone="warn" icon={<AlertTriangle size={13} />}>{corr.caveat}</Banner> : null}
                    {(corr.clusters || []).length === 0 ? <div className="muted small">{t("No clusters with shared keys were found within the window. Try a wider window or allow same-source events.")}</div> : null}
                    {(corr.clusters || []).map((c: any, i: number) => (
                      <div key={c.id} className="card" style={{ padding: 10, background: "var(--bg-2)" }}>
                        <div className="row wrap" style={{ gap: 6 }}>
                          <Badge tone="accent">{t("Cluster")} {i + 1}</Badge>
                          <span className="muted tiny">{fmtDateTime(c.start)} → {fmtDateTime(c.end)}</span>
                        </div>
                        <div className="muted tiny mt-4">{c.span_minutes} {t("minute(s) span")} · {c.events?.length} {t("events")} · {t("sources")}: {(c.sources || []).map((s: string) => t(SOURCE_TYPE_LABELS[s] || s)).join(", ")}</div>
                        {(c.shared_keys || []).length ? (
                          <div className="row wrap mt-8" style={{ gap: 4 }}>
                            <span className="muted tiny">{t("shared keys")}:</span>
                            {(c.shared_keys as string[]).slice(0, 10).map((k) => <Badge key={k} tone="warn">{k}</Badge>)}
                            {(c.shared_keys || []).length > 10 ? <span className="muted tiny">+{c.shared_keys.length - 10}</span> : null}
                          </div>
                        ) : null}
                        <div className="col gap-4 mt-8" style={{ gap: 4 }}>
                          {(c.events || []).map((ev: any) => (
                            <button key={ev.id} type="button" className="btn ghost sm" style={{ justifyContent: "flex-start", height: "auto", padding: "4px 6px", alignItems: "flex-start" }} onClick={() => select(ev.id)}>
                              <span className="mono tiny muted" style={{ marginTop: 2 }}>{fmtTime(ev.event_time)}</span>
                              <span className="small break" style={{ textAlign: "start" }}>{ev.title}</span>
                            </button>
                          ))}
                        </div>
                      </div>
                    ))}
                    <button className="btn sm" onClick={() => setCorrOpen(true)}><GitMerge size={12} />{t("Run again with other settings")}</button>
                  </>
                )}
              </div>
            )}
          </div>
        </aside>
      </div>

      {modal ? (
        <EventModal
          open cid={cid} event={modal.event} caseData={caseData}
          onClose={() => setModal(null)}
          onDone={(c, ev, created) => {
            applyCase(c); setModal(null);
            if (ev?.id) { setSelectedId(ev.id); setRightTab("event"); }
            toast("ok", created ? t("Timeline event added") : t("Timeline event updated"));
          }}
        />
      ) : null}

      <Modal
        open={corrOpen} title={t("Temporal correlation")} icon={<GitMerge size={15} />} onClose={() => setCorrOpen(false)} dismissable={!corrBusy}
        footer={<><button className="btn" onClick={() => setCorrOpen(false)} disabled={corrBusy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void runCorrelate()} disabled={corrBusy || events.length < 2}><GitMerge size={13} />{corrBusy ? t("Correlating…") : t("Run correlation")}</button></>}
      >
        {corrError ? <Banner tone="bad">{corrError}</Banner> : null}
        {events.length < 2 ? <Banner tone="warn">{t("At least two events are required for correlation.")}</Banner> : null}
        <Banner tone="info">{t("Events are grouped when they share a correlation key (evidence, entity or keyword) and fall within the window, and optionally come from different source types. Results are leads for examination, not evidence of causation.")}</Banner>
        <div className="form-grid">
          <Field label={t("Time window (minutes)")} hint={t("1 to 10,080 minutes (7 days)")}>
            <input className="input" type="number" min={1} max={10080} value={corrWindow} onChange={(e) => setCorrWindow(Math.max(1, Math.min(10080, Math.round(Number(e.target.value) || 1))))} />
          </Field>
          <Field label={t("Source requirement")}>
            <label className="row small" style={{ gap: 6, cursor: "pointer", height: 32 }}>
              <input type="checkbox" checked={corrDiffSources} onChange={(e) => setCorrDiffSources(e.target.checked)} style={{ margin: 0 }} />
              {t("Only correlate events from different source types")}
            </label>
          </Field>
        </div>
      </Modal>

      <ConfirmDialog
        open={!!confirmDelete} title={t("Delete timeline event")}
        message={<>{t("Delete")} <b>{confirmDelete?.title}</b>? {t("Only manual events can be deleted. Evidence-, OSINT- and forensics-derived events are retained for traceability.")}</>}
        confirmLabel={t("Delete")} danger busy={deleting} onConfirm={() => void doDelete()} onCancel={() => setConfirmDelete(null)}
      />
    </div>
  );
}

/* ====================================================================== inspector */

function EventInspector({ event, entityName, evidenceName, onEdit, onDelete, onSelect }: {
  event: any; entityName: (id: string) => string; evidenceName: (id: string) => string;
  onEdit: () => void; onDelete: () => void; onSelect: (id: string) => void;
}) {
  const { t } = useI18n();
  const { navigate } = useStore();
  const isManual = (event.origin || "manual") === "manual";
  const source = event.source_type || "manual";
  return (
    <div className="col gap-10" style={{ gap: 10 }}>
      <div>
        <div className="row wrap" style={{ gap: 6 }}>
          <Badge tone={CERTAINTY_TONE[event.certainty] || "neutral"} large>{t(CERTAINTY_LABELS[event.certainty] || event.certainty)}</Badge>
          <Badge tone="neutral"><span style={{ width: 6, height: 6, borderRadius: 6, background: SOURCE_COLOR[source] || "#8b929c" }} />{t(SOURCE_TYPE_LABELS[source] || source)}</Badge>
          {!isManual ? <Badge tone="info">{t("derived")}</Badge> : null}
          <span className="mono muted tiny" style={{ marginInlineStart: "auto" }}>{event.id}</span>
        </div>
        <div className="strong break mt-8" style={{ fontSize: 14 }}>{event.title}</div>
        {event.description ? <div className="small dim pre-wrap mt-8">{event.description}</div> : null}
      </div>

      <dl className="kv tight">
        <dt>{t("Event time")}</dt><dd>{fmtDateTime(event.event_time)}</dd>
        {event.event_time_end ? <><dt>{t("Event end")}</dt><dd>{fmtDateTime(event.event_time_end)}</dd></> : null}
        <dt>{t("Collection time")}</dt><dd>{event.collection_at ? <>{fmtDateTime(event.collection_at)} <span className="muted tiny">({t("when recorded")})</span></> : <span className="muted">{t("same as entry for manual events")}</span>}</dd>
        <dt>{t("Source")}</dt><dd>{event.source_label || "—"}</dd>
        <dt>{t("Certainty")}</dt><dd>{t(CERTAINTY_LABELS[event.certainty] || event.certainty)}</dd>
        <dt>{t("Origin")}</dt><dd>{t(humanize(event.origin || "manual"))}{event.origin_ref ? <span className="mono muted tiny"> · {event.origin_ref}</span> : null}</dd>
        {event.edited_by ? <><dt>{t("Edited by")}</dt><dd>{event.edited_by} · {fmtDateTime(event.updated_at)}</dd></> : null}
      </dl>

      {(event.evidence_ids || []).length ? (
        <div>
          <div className="label">{t("Linked evidence")} ({event.evidence_ids.length})</div>
          <div className="row wrap mt-4" style={{ gap: 5 }}>
            {event.evidence_ids.map((id: string) => (
              <button key={id} type="button" className="btn ghost xs" onClick={() => navigate("/evidence")} title={evidenceName(id)}><span className="mono">{id}</span> <span className="muted">{evidenceName(id)}</span></button>
            ))}
          </div>
        </div>
      ) : null}

      {(event.entity_ids || []).length ? (
        <div>
          <div className="label">{t("Linked entities")} ({event.entity_ids.length})</div>
          <div className="row wrap mt-4" style={{ gap: 5 }}>
            {event.entity_ids.map((id: string) => (
              <button key={id} type="button" className="btn ghost xs" onClick={() => navigate(`/graph?entity=${encodeURIComponent(id)}`)}>{entityName(id)}</button>
            ))}
          </div>
        </div>
      ) : null}

      {(event.correlation_keys || []).length ? (
        <div>
          <div className="label">{t("Correlation keys")}</div>
          <div className="row wrap mt-4" style={{ gap: 4 }}>{event.correlation_keys.map((k: string) => <Badge key={k} tone="neutral">{k}</Badge>)}</div>
        </div>
      ) : null}

      {event.notes ? <div><div className="label">{t("Analyst notes")}</div><div className="small dim pre-wrap mt-4">{event.notes}</div></div> : null}

      <div className="row wrap">
        <button className="btn sm" onClick={onEdit}><Pencil size={12} />{t("Edit")}</button>
        {isManual ? <button className="btn sm danger" onClick={onDelete}><Trash2 size={12} />{t("Delete")}</button> : <span className="muted tiny" style={{ alignSelf: "center" }}>{t("Derived events cannot be deleted")}</span>}
      </div>
      {event.dedupe_key ? <div className="muted tiny break">{t("Dedupe key")}: {event.dedupe_key}</div> : null}
    </div>
  );
}

/* ====================================================================== event modal */

function EventModal({ open, cid, event, caseData, onClose, onDone }: {
  open: boolean; cid: string; event: any | null; caseData: CaseRecord;
  onClose: () => void; onDone: (c: CaseRecord, ev: any, created: boolean) => void;
}) {
  const { t } = useI18n();
  const evidence = caseData.evidence || [];
  const entities = caseData.entities || [];
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [certainty, setCertainty] = useState("exact");
  const [sourceType, setSourceType] = useState("manual");
  const [sourceLabel, setSourceLabel] = useState("");
  const [evIds, setEvIds] = useState<string[]>([]);
  const [entIds, setEntIds] = useState<string[]>([]);
  const [keys, setKeys] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setError(null);
    if (event) {
      setTitle(event.title || ""); setDescription(event.description || ""); setStart(toLocalInput(event.event_time)); setEnd(event.event_time_end ? toLocalInput(event.event_time_end) : "");
      setCertainty(event.certainty || "exact"); setSourceType(event.source_type || "manual"); setSourceLabel(event.source_label || "");
      setEvIds([...(event.evidence_ids || [])]); setEntIds([...(event.entity_ids || [])]); setKeys((event.correlation_keys || []).join(", ")); setNotes(event.notes || "");
    } else {
      setTitle(""); setDescription(""); setStart(toLocalInput(new Date().toISOString())); setEnd(""); setCertainty("exact");
      setSourceType("manual"); setSourceLabel("Analyst entry"); setEvIds([]); setEntIds([]); setKeys(""); setNotes("");
    }
  }, [open, event]);

  const submit = async () => {
    if (!title.trim()) { setError(t("Title is required.")); return; }
    if (!start) { setError(t("Event time is required.")); return; }
    const startIso = fromLocalInput(start);
    const endIso = end ? fromLocalInput(end) : null;
    if (!startIso) { setError(t("Event time is invalid.")); return; }
    if (end && endIso && Date.parse(endIso) < Date.parse(startIso)) { setError(t("End time cannot be earlier than the start time.")); return; }
    const payload: any = {
      title: title.trim(), description, event_time: startIso, event_time_end: endIso, certainty, source_type: sourceType,
      source_label: sourceLabel.trim() || t("Analyst entry"), evidence_ids: evIds, entity_ids: entIds, correlation_keys: asList(keys), notes,
    };
    setBusy(true); setError(null);
    try {
      if (event) {
        const c = await api.patch<CaseRecord>(`/cases/${cid}/timeline/${event.id}`, payload);
        onDone(c, c.timeline.find((e: any) => e.id === event.id) || event, false);
      } else {
        const res = await api.post<{ case: CaseRecord; event: any }>(`/cases/${cid}/timeline`, payload);
        onDone(res.case, res.event, true);
      }
    } catch (e: any) { setError(e?.message || "Failed to save event"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={event ? `${t("Edit timeline event")} · ${event.id}` : t("Add timeline event")} icon={<CalendarClock size={15} />}
      onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy}>{busy ? t("Saving…") : event ? t("Save changes") : t("Add event")}</button></>}
    >
      {error ? <Banner tone="bad"><XCircle size={13} /> {error}</Banner> : null}
      {event && event.origin !== "manual" ? <Banner tone="warn" icon={<AlertTriangle size={14} />}>{t("This event was generated from a forensic or intelligence source. You can annotate or correct it, but the original derived event remains traceable and cannot be deleted.")}</Banner> : null}
      <div className="form-grid">
        <Field label={t("Title")} required span><input className="input" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={240} placeholder={t("What happened, in one line")} autoFocus /></Field>
        <Field label={t("Description")} span><textarea className="textarea" rows={3} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={8000} /></Field>
        <Field label={t("Event time (local)")} required hint={t("When the event occurred, not when it was collected. Stored as UTC with your timezone offset.")}><input className="input" type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} /></Field>
        <Field label={t("Event end (optional)")} hint={t("For events with a duration")}><input className="input" type="datetime-local" value={end} onChange={(e) => setEnd(e.target.value)} /></Field>
        <Field label={t("Certainty")} hint={t("Be conservative: use approximate or uncertain when the source does not state an exact time.")}>
          <select className="select" value={certainty} onChange={(e) => setCertainty(e.target.value)}>
            {CERTAINTIES.map((c) => <option key={c} value={c}>{t(CERTAINTY_LABELS[c] || c)}</option>)}
          </select>
        </Field>
        <Field label={t("Source type")}>
          <select className="select" value={sourceType} onChange={(e) => setSourceType(e.target.value)}>
            {SOURCE_TYPES.map((s) => <option key={s} value={s}>{t(SOURCE_TYPE_LABELS[s] || s)}</option>)}
          </select>
        </Field>
        <Field label={t("Source label")} span hint={t("The specific source, e.g. 'CCTV camera 3', 'Witness statement 12 Mar', 'Email headers message 44'")}>
          <input className="input" value={sourceLabel} onChange={(e) => setSourceLabel(e.target.value)} maxLength={200} />
        </Field>
        {evidence.length > 0 ? (
          <Field label={t("Linked evidence")} span>
            <div className="row wrap" style={{ gap: 5, maxHeight: 96, overflowY: "auto" }}>
              {evidence.map((ev) => { const on = evIds.includes(ev.id); return (
                <label key={ev.id} className="chip" style={{ cursor: "pointer", borderColor: on ? "var(--red-line)" : undefined, background: on ? "var(--red-dim)" : undefined }} title={ev.original_filename}>
                  <input type="checkbox" checked={on} onChange={() => setEvIds(on ? evIds.filter((x) => x !== ev.id) : [...evIds, ev.id])} style={{ margin: 0 }} /><span className="mono tiny">{ev.id}</span> {ev.original_filename}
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
                  <input type="checkbox" checked={on} onChange={() => setEntIds(on ? entIds.filter((x) => x !== en.id) : [...entIds, en.id])} style={{ margin: 0 }} />{en.name}
                </label>
              ); })}
            </div>
          </Field>
        ) : null}
        <Field label={t("Correlation keys")} span hint={t("Comma-separated keywords, identifiers or place names shared with other events (e.g. phone number, account, location). Used by temporal correlation.")}>
          <input className="input" value={keys} onChange={(e) => setKeys(e.target.value)} placeholder={t("e.g. +15551234567, Acme Holdings, Beirut airport")} />
        </Field>
        <Field label={t("Analyst notes")} span><textarea className="textarea" rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} maxLength={4000} /></Field>
      </div>
    </Modal>
  );
}

void List; void Table2; void X;
