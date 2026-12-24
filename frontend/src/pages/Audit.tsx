import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import {
  AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, Database, Download, FileWarning, History,
  Info, RefreshCw, ScrollText, ShieldAlert, ShieldCheck, XCircle,
} from "lucide-react";
import { api, downloadFrom } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtBytes, fmtDateTime, shortHash } from "../lib/format";
import { Badge, Banner, Empty, JsonBlock, Modal, PageHead, Panel, SearchInput, Tabs } from "../components/ui";
import type { CaseRecord } from "../lib/types";

const PAGE_SIZE = 100;
const KNOWN_CATEGORIES = ["case", "evidence", "forensics", "graph", "timeline", "osint", "fusion", "hypothesis", "geoint", "report", "system", "audit"];
const STATUS_OPTIONS: { value: string; label: string }[] = [
  { value: "success", label: "Success" }, { value: "warning", label: "Warning" }, { value: "error", label: "Error" }, { value: "not_found", label: "Not found" },
];
const CAP_LABELS: Record<string, string> = {
  ffmpeg: "FFmpeg (video frame extraction)", ffprobe: "FFprobe (video metadata)", scapy: "Scapy (PCAP parsing)",
  pillow: "Pillow (image analysis)", dnspython: "dnspython (DNS lookups)", pdf_font: "Embedded PDF font",
  arabic_pdf_font: "Arabic PDF shaping", osint_enabled: "OSINT lookups enabled", live_windows_events: "Live Windows event capture",
};
const CAT_LABELS: Record<string, string> = {
  case: "Case", evidence: "Evidence", forensics: "Forensics", graph: "Graph", timeline: "Timeline", osint: "OSINT",
  fusion: "Fusion", hypothesis: "Hypothesis", geoint: "GEOINT", report: "Report", system: "System", audit: "Audit",
};

function statusTone(status: string): "ok" | "warn" | "bad" | "neutral" | "info" {
  if (status === "success") return "ok";
  if (status === "warning") return "warn";
  if (status === "error") return "bad";
  if (status === "not_found") return "info";
  return "neutral";
}

export function AuditPage() {
  const { t } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const caseData = activeCase as CaseRecord;
  const evidence: any[] = caseData?.evidence || [];

  const [scope, setScope] = useState<"case" | "all">("case");
  const [tab, setTab] = useState("operations");
  const [category, setCategory] = useState("all");
  const [status, setStatus] = useState("all");
  const [qInput, setQInput] = useState("");
  const [q, setQ] = useState("");
  const [offset, setOffset] = useState(0);
  const [data, setData] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [systemInfo, setSystemInfo] = useState<any | null>(null);
  const [detail, setDetail] = useState<any | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);

  // debounce search text
  useEffect(() => {
    const tm = window.setTimeout(() => { setQ(qInput.trim()); }, 320);
    return () => window.clearTimeout(tm);
  }, [qInput]);

  useEffect(() => { setOffset(0); }, [scope, category, status, q]);

  useEffect(() => {
    let alive = true;
    (async () => {
      setLoading(true); setLoadError(null);
      try {
        const params = new URLSearchParams();
        params.set("limit", String(PAGE_SIZE)); params.set("offset", String(offset));
        if (scope === "case") params.set("case_id", cid);
        if (category !== "all") params.set("category", category);
        if (status !== "all") params.set("status", status);
        if (q) params.set("q", q);
        const res = await api.get<any>(`/audit?${params.toString()}`);
        if (alive) setData(res);
      } catch (e: any) { if (alive) setLoadError(e?.message || "Failed to load audit log"); }
      finally { if (alive) setLoading(false); }
    })();
    return () => { alive = false; };
  }, [cid, scope, category, status, q, offset, reloadKey]);

  const refreshSystem = useCallback(async () => {
    try { setSystemInfo(await api.get<any>("/system/info")); } catch { /* non-fatal */ }
  }, []);
  useEffect(() => { void refreshSystem(); }, [refreshSystem, reloadKey]);

  const refreshAll = () => { setReloadKey((k) => k + 1); void refreshCase(); };

  const operations: any[] = data?.operations || [];
  const total: number = data?.total || 0;
  const allErrors: any[] = data?.errors || [];
  const errors = useMemo(() => (scope === "case" ? allErrors.filter((e) => e.case_id === cid) : allErrors), [allErrors, scope, cid]);

  const catOptions = useMemo(() => {
    const set = new Set<string>(KNOWN_CATEGORIES);
    for (const o of operations) if (o.category) set.add(o.category);
    return [...set];
  }, [operations]);

  const integrity = useMemo(() => {
    const verified = evidence.filter((e) => e.integrity_status === "verified").length;
    const mismatch = evidence.filter((e) => e.integrity_status === "mismatch").length;
    const unverified = evidence.length - verified - mismatch;
    const custody = evidence.reduce((a, e) => a + (e.custody || []).length, 0);
    const access = evidence.reduce((a, e) => a + (e.access_log || []).length, 0);
    return { verified, mismatch, unverified, custody, access };
  }, [evidence]);

  const verifyAll = async () => {
    if (!evidence.length) { toast("warn", t("There is no evidence to verify in this case.")); return; }
    setBusy("verify");
    try {
      const res = await api.post<{ results: any[]; case: CaseRecord }>(`/cases/${cid}/evidence/verify-all`);
      applyCase(res.case);
      const ok = (res.results || []).filter((r) => r.match === true).length;
      const bad = (res.results || []).filter((r) => r.match !== true).length;
      toast(bad ? "bad" : "ok", bad
        ? `${t("Integrity verification finished with problems")}: ${ok} ${t("intact")}, ${bad} ${t("mismatch / error")}`
        : `${t("All evidence verified")}: ${ok}/${(res.results || []).length} ${t("hash match")}`);
      setReloadKey((k) => k + 1);
    } catch (e) { handleError(e); } finally { setBusy(null); }
  };

  const exportAudit = async () => {
    setBusy("export");
    try {
      await downloadFrom(`/audit/export${scope === "case" ? `?case_id=${encodeURIComponent(cid)}` : ""}`, `${scope === "case" ? cid : "workspace"}_audit.json`);
      toast("ok", t("Audit log exported as JSON"));
      setReloadKey((k) => k + 1);
    } catch (e) { handleError(e); } finally { setBusy(null); }
  };

  const pageStart = total === 0 ? 0 : offset + 1;
  const pageEnd = Math.min(offset + PAGE_SIZE, total);
  const pageNo = Math.floor(offset / PAGE_SIZE) + 1;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const ws = systemInfo?.workspace || {};
  const caps = systemInfo?.capabilities || {};
  const capsList = Object.keys(caps).filter((k) => k in CAP_LABELS);

  const statRow = (label: string, value: ReactNode) => <div className="stat-row" key={label}><span className="k">{label}</span><span className="v">{value}</span></div>;

  return (
    <div className="page" style={{ maxWidth: "none" }}>
      <PageHead
        title="Audit & Integrity"
        sub={t("Every action in SENTINEL is written to an append-only audit log: case edits, evidence registration, integrity checks, custody events, forensic runs and derived files, OSINT lookups and analyst reviews, graph and hypothesis changes, report exports. Evidence originals are re-hashed on demand against the SHA-256 recorded at registration.")}
        actions={
          <>
            <button className="btn" onClick={refreshAll}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn" onClick={() => void exportAudit()} disabled={busy !== null}><Download size={13} />{busy === "export" ? t("Exporting…") : t("Export audit log")}</button>
            <button className="btn primary" onClick={() => void verifyAll()} disabled={busy !== null || evidence.length === 0}><ShieldCheck size={13} />{busy === "verify" ? t("Verifying originals…") : t("Verify all evidence")}</button>
          </>
        }
      />

      <div className="grid c6">
        <div className="metric info"><div className="metric-label"><ScrollText size={12} />{t("Audit entries")}</div><div className="metric-value">{total}</div><div className="metric-sub">{scope === "case" ? t("active case only") : t("whole workspace")}{data ? ` · ${data.total} ${t("match filters")}` : ""}</div></div>
        <div className={`metric ${errors.length ? "bad" : "ok"}`}><div className="metric-label"><FileWarning size={12} />{t("Errors logged")}</div><div className="metric-value">{errors.length}</div><div className="metric-sub">{allErrors.length} {t("in error log")}</div></div>
        <div className={`metric ${integrity.mismatch ? "bad" : integrity.unverified ? "warn" : "ok"}`}><div className="metric-label"><ShieldCheck size={12} />{t("Evidence verified")}</div><div className="metric-value">{integrity.verified}<small>/ {evidence.length}</small></div><div className="metric-sub">{integrity.mismatch} {t("mismatch")} · {integrity.unverified} {t("not yet verified")}</div></div>
        <div className="metric"><div className="metric-label"><History size={12} />{t("Custody events")}</div><div className="metric-value">{integrity.custody}</div><div className="metric-sub">{integrity.access} {t("access log entries")}</div></div>
        <div className="metric"><div className="metric-label"><Database size={12} />{t("Workspace storage")}</div><div className="metric-value" style={{ fontSize: 17 }}>{ws.storage_bytes != null ? fmtBytes(ws.storage_bytes) : "—"}</div><div className="metric-sub">{ws.cases ?? 0} {t("case(s)")} · {ws.evidence_items ?? 0} {t("evidence files")}</div></div>
        <div className="metric"><div className="metric-label">{t("Disk free")}</div><div className="metric-value" style={{ fontSize: 17 }}>{ws.disk_free_bytes != null ? fmtBytes(ws.disk_free_bytes) : "—"}</div><div className="metric-sub">{ws.disk_total_bytes != null ? `${t("of")} ${fmtBytes(ws.disk_total_bytes)}` : t("local disk")}</div></div>
      </div>

      {integrity.mismatch > 0 ? (
        <Banner tone="bad" icon={<ShieldAlert size={15} />}>
          {t("Integrity mismatch detected on")} <b>{integrity.mismatch}</b> {t("evidence item(s) in this case. The recalculated SHA-256 of the preserved original does not match the value recorded at registration. Do not rely on those items until the cause is investigated; see the custody log of each item in the Evidence Vault.")}
        </Banner>
      ) : null}
      {integrity.unverified > 0 ? (
        <Banner tone="warn" icon={<AlertTriangle size={15} />}>
          {integrity.unverified} {t("evidence item(s) have not been verified yet. Run Verify all evidence, or verify individual items from the Evidence Vault.")}
        </Banner>
      ) : null}

      <div className="grid side">
        <Panel
          flush
          title={<span className="row wrap" style={{ gap: 8 }}><ScrollText size={14} />{t("Activity log")}<span className="muted mono" style={{ fontWeight: 400 }}>{data ? `${pageStart}–${pageEnd} / ${total}` : ""}</span></span>}
          actions={<span className="muted tiny">{t("newest first")}</span>}
        >
          <div style={{ paddingTop: 4, paddingInline: 8, borderBottom: "1px solid var(--line)" }}>
            <Tabs
              value={tab} onChange={setTab}
              tabs={[
                { id: "operations", label: "Operations", icon: <ScrollText size={13} />, count: total },
                { id: "errors", label: "Error log", icon: <FileWarning size={13} />, count: errors.length },
              ]}
            />
          </div>

          {tab === "operations" ? (
            <>
              <div style={{ padding: 10, display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center", borderBottom: "1px solid var(--line)" }}>
                <select className="select sm" style={{ width: 170 }} value={scope} onChange={(e) => setScope(e.target.value as "case" | "all")} aria-label={t("Scope")}>
                  <option value="case">{t("Active case")} ({cid})</option>
                  <option value="all">{t("Whole workspace")}</option>
                </select>
                <select className="select sm" style={{ width: 150 }} value={category} onChange={(e) => setCategory(e.target.value)} aria-label={t("Category")}>
                  <option value="all">{t("All categories")}</option>
                  {catOptions.map((c) => <option key={c} value={c}>{t(CAT_LABELS[c] || c)}</option>)}
                </select>
                <select className="select sm" style={{ width: 140 }} value={status} onChange={(e) => setStatus(e.target.value)} aria-label={t("Status")}>
                  <option value="all">{t("All statuses")}</option>
                  {STATUS_OPTIONS.map((s) => <option key={s.value} value={s.value}>{t(s.label)}</option>)}
                </select>
                <SearchInput value={qInput} onChange={setQInput} placeholder={t("Search action, details, target ID…")} style={{ flex: "1 1 200px" }} />
                {(category !== "all" || status !== "all" || q) ? (
                  <button className="btn xs" onClick={() => { setCategory("all"); setStatus("all"); setQInput(""); setQ(""); }}>{t("Clear filters")}</button>
                ) : null}
              </div>

              {loadError ? <div style={{ padding: 12 }}><Banner tone="bad"><XCircle size={13} /> {loadError}</Banner></div> : null}
              {loading && !data ? <div className="loading"><span className="spinner" /> {t("Loading audit log…")}</div> : null}

              {data ? (
                operations.length === 0 ? (
                  <Empty icon={<ScrollText size={28} />} title={t("No audit entries match these filters")}>
                    {t("Operations are recorded automatically as you work: create a case, upload evidence, run an analysis or edit the graph, and the entries will appear here.")}
                  </Empty>
                ) : (
                  <>
                    <div className="table-wrap" style={{ maxHeight: "calc(100vh - 430px)", overflowY: "auto", opacity: loading ? 0.6 : 1 }}>
                      <table className="tbl compact">
                        <thead>
                          <tr>
                            <th>{t("Time")}</th><th>{t("Category")}</th><th>{t("Action")}</th><th>{t("Target")}</th><th>{t("Status")}</th>{scope === "all" ? <th>{t("Case")}</th> : null}<th>{t("Details")}</th>
                          </tr>
                        </thead>
                        <tbody>
                          {operations.map((o) => (
                            <tr key={o.id} className="clickable" onClick={() => setDetail(o)} title={t("Click to inspect this entry")}>
                              <td className="nowrap"><span className="mono tiny">{fmtDateTime(o.timestamp)}</span><div className="muted tiny mono">{o.id}</div></td>
                              <td><Badge tone="neutral">{t(CAT_LABELS[o.category] || o.category || "—")}</Badge></td>
                              <td><span className="mono tiny">{o.action}</span></td>
                              <td>{o.target_id ? <span className="mono tiny">{o.target_id}</span> : <span className="muted">—</span>}{o.target_type ? <div className="muted tiny">{o.target_type}</div> : null}</td>
                              <td><Badge tone={statusTone(o.status)}>{t(o.status === "success" ? "Success" : o.status === "warning" ? "Warning" : o.status === "error" ? "Error" : o.status === "not_found" ? "Not found" : String(o.status || "—"))}</Badge></td>
                              {scope === "all" ? <td className="mono tiny nowrap">{o.case_id || <span className="muted">—</span>}</td> : null}
                              <td style={{ maxWidth: 420 }}><span className="small dim" style={{ display: "-webkit-box", WebkitLineClamp: 2, WebkitBoxOrient: "vertical", overflow: "hidden" }}>{o.details || "—"}</span></td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                    <div className="row between wrap" style={{ padding: "8px 12px", borderTop: "1px solid var(--line)" }}>
                      <span className="muted small">{t("Showing")} {pageStart}–{pageEnd} {t("of")} {total} · {t("page")} {pageNo}/{pageCount}</span>
                      <div className="row" style={{ gap: 6 }}>
                        <button className="btn sm" disabled={offset === 0 || loading} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}><ChevronLeft size={13} />{t("Newer")}</button>
                        <button className="btn sm" disabled={offset + PAGE_SIZE >= total || loading} onClick={() => setOffset(offset + PAGE_SIZE)}>{t("Older")}<ChevronRight size={13} /></button>
                      </div>
                    </div>
                  </>
                )
              ) : null}
            </>
          ) : (
            <div style={{ padding: 12, maxHeight: "calc(100vh - 300px)", overflowY: "auto" }}>
              <Banner tone="neutral" icon={<Info size={14} />}>
                {t("Unhandled errors are captured with their message and are shown here. Expected validation problems with user input are returned to the screen where they occurred and are not logged as system errors. The error log keeps the most recent 200 entries.")}
              </Banner>
              {errors.length === 0 ? (
                <Empty icon={<CheckCircle2 size={28} />} title={t("No errors logged")}>{t("No unexpected system errors were recorded for this scope. That does not mean everything succeeded — check operation statuses for warnings and failures.")}</Empty>
              ) : (
                <div className="col gap-8" style={{ gap: 8, marginTop: 10 }}>
                  {errors.map((e) => (
                    <div key={e.id} className="card" style={{ padding: 10, background: "var(--bg-2)", borderInlineStart: "3px solid var(--red)" }}>
                      <div className="row wrap" style={{ gap: 6 }}>
                        <Badge tone="bad">{t("Error")}</Badge>
                        <span className="mono tiny muted">{e.id}</span>
                        <span className="muted tiny" style={{ marginInlineStart: "auto" }}>{fmtDateTime(e.timestamp)}</span>
                      </div>
                      <div className="strong break mt-4" style={{ fontSize: 12.5 }}>{e.operation || t("Unknown operation")}</div>
                      {e.path ? <div className="mono tiny muted break mt-4" dir="ltr">{e.path}</div> : null}
                      <div className="small dim pre-wrap mt-4">{e.message}</div>
                      <div className="row wrap mt-4" style={{ gap: 6 }}>
                        {e.case_id ? <Badge tone="neutral">{t("Case")}: <span className="mono">{e.case_id}</span></Badge> : <Badge tone="neutral">{t("No case context")}</Badge>}
                        {e.traceback ? <button className="btn ghost xs" onClick={() => setDetail({ ...e, _error: true })}>{t("View traceback")}</button> : null}
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </Panel>

        <aside className="col gap-12" style={{ gap: 12 }}>
          <Panel title={t("Evidence integrity — active case")} icon={<ShieldCheck size={14} />} flush>
            <div style={{ padding: "4px 12px 8px" }}>
              {statRow(t("Evidence items"), evidence.length)}
              {statRow(t("SHA-256 verified"), <span style={{ color: integrity.verified ? "var(--ok)" : undefined }}>{integrity.verified}</span>)}
              {statRow(t("Mismatch"), <span style={{ color: integrity.mismatch ? "var(--red-2)" : undefined }}>{integrity.mismatch}</span>)}
              {statRow(t("Not yet verified"), integrity.unverified)}
              {statRow(t("Custody events"), integrity.custody)}
              {statRow(t("Access log entries"), integrity.access)}
            </div>
            <div style={{ padding: "0 12px 12px" }}>
              <div className="muted tiny mb-8">
                {t("Verification recalculates the SHA-256 of each preserved original on disk and compares it with the value registered at upload. A verification event is appended to each item's custody log and to the audit log; original files are never modified by verification.")}
              </div>
              <button className="btn sm primary" onClick={() => void verifyAll()} disabled={busy !== null || evidence.length === 0}><ShieldCheck size={12} />{busy === "verify" ? t("Verifying…") : t("Verify all evidence")}</button>
            </div>
          </Panel>

          <Panel title={t("System & capabilities")} icon={<Database size={14} />} flush>
            {systemInfo ? (
              <>
                <div style={{ padding: "4px 12px 8px" }}>
                  {statRow(t("Version"), <span className="mono">{systemInfo.version}</span>)}
                  {statRow(t("Platform"), `${systemInfo.platform?.system || ""} ${systemInfo.platform?.release || ""} · Python ${systemInfo.platform?.python || ""}`)}
                  {statRow(t("Storage engine"), t("Local JSON files (no SQL)"))}
                </div>
                <div style={{ padding: "0 12px 10px" }}>
                  <div className="label mb-8">{t("Capabilities")}</div>
                  <div className="col gap-4" style={{ gap: 5 }}>
                    {capsList.map((k) => {
                      const v = caps[k];
                      const ok = typeof v === "string" ? true : !!v;
                      return (
                        <div key={k} className="row between" style={{ gap: 8 }}>
                          <span className="small">{t(CAP_LABELS[k] || k)}</span>
                          {typeof v === "string"
                            ? <Badge tone="ok"><CheckCircle2 size={10} />{v}</Badge>
                            : <Badge tone={ok ? "ok" : "warn"}>{ok ? t("Available") : t("Not available")}</Badge>}
                        </div>
                      );
                    })}
                  </div>
                </div>
                <div className="card-foot">
                  <div className="break"><span className="muted">{t("Data directory")}:</span> <span className="mono tiny" dir="ltr">{ws.data_dir}</span></div>
                  <div className="mt-4">{t("Processing")}: {systemInfo.processing}</div>
                  {systemInfo.limits ? (
                    <div className="mt-4">
                      {t("Limits")}: {t("upload")} {systemInfo.limits.max_upload_mb} MB · {t("OSINT timeout")} {systemInfo.limits.osint_timeout_s}s · {t("PCAP packets")} {systemInfo.limits.max_pcap_packets.toLocaleString()} · {t("events per analysis")} {systemInfo.limits.max_events_per_analysis.toLocaleString()}
                    </div>
                  ) : null}
                </div>
              </>
            ) : (
              <div className="loading"><span className="spinner" /> {t("Reading system information…")}</div>
            )}
          </Panel>

          <Panel title={t("About the audit log")} icon={<Info size={14} />}>
            <ul className="small dim" style={{ margin: 0, paddingInlineStart: 18, display: "flex", flexDirection: "column", gap: 5 }}>
              <li>{t("Entries are appended to data/audit.json inside the SENTINEL workspace; there is no delete or edit action for audit entries in the application.")}</li>
              <li>{t("Each entry records time, category, action, target, case, status, details and optional metadata. Timestamps are stored in UTC with offset.")}</li>
              <li>{t("Deleting a record (for example an entity or a manual finding) does not remove the audit entries that describe its creation or deletion.")}</li>
              <li>{t("The audit log records what the application did; it does not prove that the workstation itself was uncompromised. Protect the data directory and keep independent backups of evidence originals.")}</li>
              <li>{t("Export the filtered log for this case or the whole workspace as JSON for archival or review.")}</li>
            </ul>
          </Panel>
        </aside>
      </div>

      {detail ? (
        <Modal
          open title={detail._error ? `${t("Error entry")} · ${detail.id}` : `${t("Audit entry")} · ${detail.id}`}
          icon={detail._error ? <FileWarning size={15} color="var(--red-2)" /> : <ScrollText size={15} />} onClose={() => setDetail(null)} size="wide"
          footer={<button className="btn" onClick={() => setDetail(null)}>{t("Close")}</button>}
        >
          {detail._error ? (
            <>
              <dl className="kv tight">
                <dt>{t("Time")}</dt><dd>{fmtDateTime(detail.timestamp)}</dd>
                <dt>{t("Operation")}</dt><dd>{detail.operation || "—"}</dd>
                <dt>{t("Case")}</dt><dd className="mono">{detail.case_id || "—"}</dd>
                <dt>{t("Path")}</dt><dd className="mono break" dir="ltr">{detail.path || "—"}</dd>
                <dt>{t("Message")}</dt><dd className="break">{detail.message}</dd>
              </dl>
              {detail.traceback ? <JsonBlock data={detail.traceback} label={t("Traceback")} maxHeight={340} /> : null}
            </>
          ) : (
            <>
              <dl className="kv tight">
                <dt>{t("Time")}</dt><dd>{fmtDateTime(detail.timestamp)} <span className="muted tiny mono">({detail.timestamp})</span></dd>
                <dt>{t("Category")}</dt><dd>{t(CAT_LABELS[detail.category] || detail.category || "—")} <span className="mono muted tiny">{detail.category}</span></dd>
                <dt>{t("Action")}</dt><dd className="mono">{detail.action}</dd>
                <dt>{t("Status")}</dt><dd><Badge tone={statusTone(detail.status)}>{t(detail.status === "success" ? "Success" : detail.status === "warning" ? "Warning" : detail.status === "error" ? "Error" : detail.status === "not_found" ? "Not found" : String(detail.status || "—"))}</Badge></dd>
                <dt>{t("Case")}</dt><dd className="mono">{detail.case_id || <span className="muted">{t("workspace-level (no case)")}</span>}</dd>
                <dt>{t("Target")}</dt><dd>{detail.target_type || "—"} {detail.target_id ? <span className="mono">· {detail.target_id}</span> : null}</dd>
                {detail.case_id && detail.target_type === "evidence" ? <><dt>SHA-256</dt><dd><span className="mono tiny" title={String(detail.metadata?.sha256 || "")}>{detail.metadata?.sha256 ? shortHash(String(detail.metadata.sha256), 16, 10) : "—"}</span></dd></> : null}
              </dl>
              <div>
                <div className="label">{t("Details")}</div>
                <div className="small dim pre-wrap mt-4" style={{ padding: 9, background: "var(--bg-0)", border: "1px solid var(--line)", borderRadius: 4 }}>{detail.details || "—"}</div>
              </div>
              {detail.metadata && Object.keys(detail.metadata).length ? <JsonBlock data={detail.metadata} label={t("Metadata")} maxHeight={220} /> : null}
            </>
          )}
        </Modal>
      ) : null}
    </div>
  );
}
