import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity, AlertTriangle, Cpu, FileSearch, Film, FlaskConical, Image as ImageIcon, ListTree, MonitorCog, Network, Play, RefreshCw, ScanSearch, XCircle,
} from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtDateTime, fmtRelative, humanize } from "../lib/format";
import { Badge, Banner, Empty, Field, Modal, PageHead, Panel, SearchInput, StatusBadge, Tabs, statusTone } from "../components/ui";
import { EVIDENCE_CLASS_LABELS } from "../lib/labels";
import type { CaseRecord } from "../lib/types";
import { RunView } from "./ForensicsRun";

const KINDS: { kind: string; label: string; desc: string; icon: React.ReactNode; match: string[] }[] = [
  { kind: "file", label: "File identification", desc: "Magic-byte format identification, extension mismatch check, SHA-256/SHA-1/MD5 of the working copy, entropy, filesystem timestamps and embedded media metadata.", icon: <FileSearch size={17} />, match: [] },
  { kind: "image", label: "Image & EXIF analysis", desc: "Dimensions, decoder integrity check, EXIF/GPS metadata, perceptual hashes (aHash/dHash) and comparison with previously analysed images.", icon: <ImageIcon size={17} />, match: ["image"] },
  { kind: "video", label: "Video analysis", desc: "FFprobe container and stream metadata plus optional FFmpeg extraction of frames and keyframes into derived artifacts (original untouched).", icon: <Film size={17} />, match: ["video"] },
  { kind: "system", label: "System log / registry / process snapshot", desc: "Parses JSON, CSV, XML, Windows EVTX (read-only via Get-WinEvent), .reg exports and process snapshots. Preserves timestamp certainty; naive timestamps are marked uncertain.", icon: <ListTree size={17} />, match: ["system_log", "document", "other"] },
  { kind: "network", label: "Network capture analysis", desc: "Streams PCAP/PCAPNG with Scapy (packet cap applied): protocols, conversations, IP relationships, DNS records and cleartext HTTP requests.", icon: <Network size={17} />, match: ["network_capture"] },
];

export function ForensicsPage() {
  const { t } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, route, navigate, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const evidence: any[] = activeCase?.evidence || [];
  const runs: any[] = useMemo(() => [...(activeCase?.forensics_runs || [])].sort((a, b) => ((a.created_at || "") < (b.created_at || "") ? 1 : -1)), [activeCase]);

  const [leftTab, setLeftTab] = useState<"evidence" | "runs">("evidence");
  const [evidenceId, setEvidenceId] = useState<string | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [running, setRunning] = useState<string | null>(null);
  const [importing, setImporting] = useState(false);
  const [extractFrames, setExtractFrames] = useState(true);
  const [maxKeyframes, setMaxKeyframes] = useState(6);
  const [showLive, setShowLive] = useState(false);
  const [showCompare, setShowCompare] = useState(false);

  // deep link: #/forensics?run=RUN-...
  useEffect(() => {
    const m = /[?&]run=([^&]+)/.exec(route);
    if (m) {
      const id = decodeURIComponent(m[1]);
      const run = (activeCase?.forensics_runs || []).find((r: any) => r.id === id);
      if (run) {
        setRunId(run.id);
        setEvidenceId(run.evidence_id);
        setLeftTab("runs");
      }
      navigate("/forensics", { replace: true });
    }
  }, [route, activeCase, navigate]);

  // default selection
  useEffect(() => {
    if (runId && !runs.some((r) => r.id === runId)) setRunId(null);
    if (!runId && !evidenceId && evidence.length) setEvidenceId(evidence[evidence.length - 1].id);
    if (evidenceId && !evidence.some((e) => e.id === evidenceId)) setEvidenceId(evidence.length ? evidence[evidence.length - 1].id : null);
  }, [runs, runId, evidence, evidenceId]);

  const selectedRun = runs.find((r) => r.id === runId) || null;
  const selectedEvidence = evidence.find((e) => e.id === evidenceId) || (selectedRun ? evidence.find((e) => e.id === selectedRun.evidence_id) : null) || null;
  const selectedEvidenceRuns = selectedRun
    ? runs.filter((r) => r.evidence_id === selectedRun.evidence_id)
    : runs.filter((r) => r.evidence_id === evidenceId);

  const filteredEvidence = useMemo(() => {
    const q = query.trim().toLowerCase();
    return [...evidence].reverse().filter((e) => !q || `${e.id} ${e.original_filename} ${e.classification}`.toLowerCase().includes(q));
  }, [evidence, query]);
  const filteredRuns = useMemo(() => {
    const q = query.trim().toLowerCase();
    return runs.filter((r) => !q || `${r.id} ${r.kind} ${r.evidence_id} ${r.summary}`.toLowerCase().includes(q));
  }, [runs, query]);

  const runAnalysis = async (kind: string) => {
    if (!selectedEvidence) return;
    setRunning(kind);
    try {
      const body: any = { kind };
      if (kind === "video") { body.extract_frames = extractFrames; body.max_keyframes = maxKeyframes; }
      const run = await api.post<any>(`/cases/${cid}/evidence/${selectedEvidence.id}/analyze`, body);
      await refreshCase();
      setRunId(run.id);
      const msg = `${t(humanize(kind))}: ${run.summary || run.status}`;
      if (run.status === "completed") toast("ok", msg);
      else if (run.status === "partial") toast("warn", msg);
      else toast("bad", msg);
    } catch (e) {
      handleError(e);
    } finally {
      setRunning(null);
    }
  };

  const importTimeline = async (rid: string, limit: number) => {
    setImporting(true);
    try {
      const res = await api.post<any>(`/cases/${cid}/forensics/runs/${rid}/timeline`, { limit });
      applyCase(res.case as CaseRecord);
      toast(res.added ? "ok" : "warn", `${res.added} ${t("event(s) added to the timeline")}${res.skipped ? ` · ${res.skipped} ${t("skipped")}` : ""}${res.added ? ` · ${res.skipped ? "" : t("duplicates are skipped on re-import")}` : ""}`);
    } catch (e) {
      handleError(e);
    } finally {
      setImporting(false);
    }
  };

  return (
    <div className="page">
      <PageHead
        title="Forensics Lab"
        sub={t("Every analysis reads the read-only working copy of registered evidence, never the preserved original. Runs, derived artifacts and access records are written to the case file.")}
        actions={
          <>
            <button className="btn" onClick={() => void refreshCase()}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn" onClick={() => { setShowCompare(true); }} disabled={evidence.length < 2}><ScanSearch size={13} />{t("Compare images")}</button>
            <button className="btn primary" onClick={() => setShowLive(true)}><MonitorCog size={13} />{t("Live system capture")}</button>
          </>
        }
      />

      <div className="grid side-l">
        <Panel
          title={<>{t("Queue")} <span className="muted mono" style={{ fontWeight: 400 }}>{evidence.length} / {runs.length}</span></>}
          icon={<FlaskConical size={14} />}
          flush
        >
          <div style={{ padding: "6px 10px 0" }}>
            <Tabs value={leftTab} onChange={(v) => setLeftTab(v as any)} tabs={[{ id: "evidence", label: "Evidence", count: evidence.length }, { id: "runs", label: "Runs", count: runs.length }]} />
          </div>
          <div style={{ padding: 10, borderBottom: "1px solid var(--line)" }}>
            <SearchInput value={query} onChange={setQuery} placeholder={leftTab === "evidence" ? t("Search evidence…") : t("Search runs…")} />
          </div>
          {leftTab === "evidence" ? (
            evidence.length === 0 ? (
              <Empty icon={<FlaskConical size={26} />} title={t("No evidence to analyse")}>{t("Acquire evidence in the Evidence Vault first.")}</Empty>
            ) : (
              <div style={{ maxHeight: "calc(100vh - 330px)", overflowY: "auto" }}>
                {filteredEvidence.map((e) => {
                  const evRuns = runs.filter((r) => r.evidence_id === e.id);
                  const active = !runId && e.id === evidenceId;
                  return (
                    <div key={e.id} className={`list-item clickable${active ? " selected" : ""}`} onClick={() => { setEvidenceId(e.id); setRunId(null); }}>
                      <div className="grow">
                        <div className="strong truncate" style={{ fontSize: 12.5 }} title={e.original_filename}>{e.original_filename}</div>
                        <div className="row wrap gap-4 mt-4">
                          <span className="mono muted tiny">{e.id}</span>
                          <Badge tone="neutral">{t(EVIDENCE_CLASS_LABELS[e.classification] || e.classification)}</Badge>
                          {evRuns.length ? <Badge tone="info">{evRuns.length} {t("run(s)")}</Badge> : <Badge tone="neutral">{t("not analysed")}</Badge>}
                          <StatusBadge status={e.integrity_status} />
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )
          ) : runs.length === 0 ? (
            <Empty icon={<Activity size={26} />} title={t("No forensic runs yet")}>{t("Select an evidence item and run an analysis.")}</Empty>
          ) : (
            <div style={{ maxHeight: "calc(100vh - 330px)", overflowY: "auto" }}>
              {filteredRuns.map((r) => (
                <div key={r.id} className={`list-item clickable${r.id === runId ? " selected" : ""}`} onClick={() => { setRunId(r.id); setEvidenceId(r.evidence_id); }}>
                  <span className={`dot ${statusTone(r.status) === "neutral" ? "" : statusTone(r.status)}`} style={{ marginTop: 6 }} />
                  <div className="grow">
                    <div className="row wrap gap-4">
                      <Badge tone="accent">{t(humanize(r.kind))}</Badge>
                      <StatusBadge status={r.status} />
                      <span className="mono muted tiny">{r.id}</span>
                    </div>
                    <div className="muted small mt-4">{r.summary || "—"}</div>
                    <div className="muted tiny mt-4">{fmtRelative(r.created_at)} · {r.evidence_id}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>

        <div className="col gap-12" style={{ gap: 12 }}>
          {!selectedRun && !selectedEvidence ? (
            <Panel>
              <Empty icon={<FlaskConical size={32} />} title={t("Select an evidence item to begin")}>
                {t("Forensic tools run locally: file identification, image/EXIF analysis, video metadata and keyframes, system log parsing and PCAP network analysis. You can also capture the live system's recent event log or process list.")}
              </Empty>
            </Panel>
          ) : null}

          {selectedRun ? (
            <>
              <div className="row wrap between" style={{ gap: 8 }}>
                <button className="btn sm" onClick={() => setRunId(null)}>← {t("Back to launcher")}</button>
                <span className="muted small">{t("Evidence")}: <span className="mono">{selectedRun.evidence_id}</span> {selectedEvidence ? `· ${selectedEvidence.original_filename}` : ""}</span>
              </div>
              <RunView run={selectedRun} cid={cid} evidence={selectedEvidence} onImportTimeline={importTimeline} importing={importing} />
              {selectedEvidenceRuns.length > 1 ? (
                <Panel title={`${t("Other runs on this evidence")} (${selectedEvidenceRuns.length - 1})`} icon={<Activity size={14} />} flush>
                  {selectedEvidenceRuns.filter((r) => r.id !== selectedRun.id).map((r) => (
                    <div key={r.id} className="list-item clickable" onClick={() => setRunId(r.id)}>
                      <Badge tone="accent">{t(humanize(r.kind))}</Badge>
                      <div className="grow small dim">{r.summary}</div>
                      <StatusBadge status={r.status} />
                      <span className="muted tiny nowrap">{fmtDateTime(r.created_at)}</span>
                    </div>
                  ))}
                </Panel>
              ) : null}
            </>
          ) : selectedEvidence ? (
            <>
              <Panel title={<span className="row" style={{ gap: 8 }}><span className="break">{selectedEvidence.original_filename}</span></span>} icon={<FlaskConical size={14} />} actions={<><Badge tone="neutral">{t(EVIDENCE_CLASS_LABELS[selectedEvidence.classification] || selectedEvidence.classification)}</Badge><StatusBadge status={selectedEvidence.integrity_status} /></>}>
                <div className="muted small">
                  <span className="mono">{selectedEvidence.id}</span> · {selectedEvidence.size} bytes · SHA-256 <span className="hash">{selectedEvidence.sha256?.slice(0, 20)}…</span> · {t("acquired")} {fmtDateTime(selectedEvidence.acquired_at)}
                </div>
                {selectedEvidence.integrity_status !== "verified" ? (
                  <div className="mt-8"><Banner tone="bad">{t("This item's integrity is not verified. Results from analysing it may be unreliable; verify it in the Evidence Vault first.")}</Banner></div>
                ) : null}
                {selectedEvidence.classification === "video" ? (
                  <div className="row wrap mt-12" style={{ gap: 14 }}>
                    <label className="row small" style={{ gap: 5, cursor: "pointer" }}>
                      <input type="checkbox" checked={extractFrames} onChange={(e) => setExtractFrames(e.target.checked)} style={{ margin: 0 }} />
                      {t("Extract frames / keyframes to derived artifacts")}
                    </label>
                    <label className="row small" style={{ gap: 6 }}>
                      {t("Max keyframes")}
                      <select className="select sm" style={{ width: 64 }} value={maxKeyframes} onChange={(e) => setMaxKeyframes(Number(e.target.value))} disabled={!extractFrames}>
                        {[0, 1, 2, 4, 6, 8, 10, 12].map((n) => <option key={n} value={n}>{n}</option>)}
                      </select>
                    </label>
                  </div>
                ) : null}
              </Panel>

              <div className="grid c2">
                {KINDS.map((k) => {
                  const recommended = k.match.includes(selectedEvidence.classification) || (k.kind === "image" && /\.(png|jpe?g|gif|webp|bmp|tiff?)$/i.test(selectedEvidence.original_filename || ""));
                  const busy = running === k.kind;
                  return (
                    <div key={k.kind} className="card" style={{ padding: 13, display: "flex", flexDirection: "column", gap: 8, borderColor: recommended ? "var(--line-3)" : undefined }}>
                      <div className="row" style={{ gap: 8 }}>
                        <span style={{ color: recommended ? "var(--red-2)" : "var(--txt-3)" }}>{k.icon}</span>
                        <span className="strong" style={{ fontSize: 13 }}>{t(k.label)}</span>
                        <span style={{ marginInlineStart: "auto" }}>{recommended ? <Badge tone="accent">{t("Recommended")}</Badge> : null}</span>
                      </div>
                      <div className="muted small grow">{t(k.desc)}</div>
                      <div className="row">
                        <button className={`btn ${recommended ? "primary" : ""}`} disabled={running !== null} onClick={() => void runAnalysis(k.kind)}>
                          {busy ? <RefreshCw size={13} style={{ animation: "spin 0.8s linear infinite" }} /> : <Play size={13} />}
                          {busy ? t("Processing…") : t("Run analysis")}
                        </button>
                        {k.kind === "system" && selectedEvidence.classification !== "system_log" ? <span className="muted tiny">{t("Works with JSON / CSV / XML / EVTX / .reg logs")}</span> : null}
                      </div>
                    </div>
                  );
                })}
              </div>

              <Panel title={`${t("Run history for this evidence")} (${selectedEvidenceRuns.length})`} icon={<Activity size={14} />} flush>
                {selectedEvidenceRuns.length === 0 ? (
                  <div className="muted small" style={{ padding: 14 }}>{t("No analyses have been run on this item yet.")}</div>
                ) : (
                  selectedEvidenceRuns.map((r) => (
                    <div key={r.id} className="list-item clickable" onClick={() => setRunId(r.id)}>
                      <Badge tone="accent">{t(humanize(r.kind))}</Badge>
                      <div className="grow small dim">{r.summary || "—"}</div>
                      <StatusBadge status={r.status} />
                      <span className="muted tiny nowrap">{fmtDateTime(r.created_at)}</span>
                    </div>
                  ))
                )}
              </Panel>
            </>
          ) : null}
        </div>
      </div>

      <LiveCaptureModal
        open={showLive}
        cid={cid}
        onClose={() => setShowLive(false)}
        onDone={async (res) => {
          setShowLive(false);
          await refreshCase();
          setRunId(res.run.id);
          setEvidenceId(res.evidence_id);
          setLeftTab("runs");
          toast(res.run.status === "failed" ? "bad" : "ok", `${t("Live capture")} (${res.mode}): ${res.run.summary}`);
        }}
      />
      <CompareModal
        open={showCompare}
        cid={cid}
        evidence={evidence.filter((e) => e.classification === "image" || /\.(png|jpe?g|gif|webp|bmp|tiff?)$/i.test(e.original_filename || ""))}
        onClose={() => setShowCompare(false)}
        onDone={async (run) => {
          setShowCompare(false);
          await refreshCase();
          setRunId(run.id);
          setLeftTab("runs");
          toast("ok", run.summary);
        }}
      />
    </div>
  );
}

/* ------------------------------------------------------------------ live capture */

function LiveCaptureModal({ open, cid, onClose, onDone }: { open: boolean; cid: string; onClose: () => void; onDone: (res: any) => Promise<void> }) {
  const { t } = useI18n();
  const [mode, setMode] = useState<"events" | "processes">("events");
  const [logName, setLogName] = useState<"System" | "Application" | "Security">("System");
  const [maxEvents, setMaxEvents] = useState(40);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const run = async () => {
    setBusy(true); setError(null);
    try {
      const res = await api.post<any>(`/cases/${cid}/forensics/live-system`, { mode, log_name: logName, max_events: maxEvents });
      await onDone(res);
    } catch (e: any) { setError(e?.message || "Live capture failed"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={t("Live system capture")} icon={<MonitorCog size={15} />} onClose={onClose} dismissable={!busy}
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void run()} disabled={busy}>{busy ? t("Collecting…") : t("Capture now")}</button></>}
    >
      {error ? <Banner tone="bad"><XCircle size={13} /> {error}</Banner> : null}
      <Banner tone="info" icon={<AlertTriangle size={14} />}>
        {t("Live capture reads this workstation's own logs or process list without modifying them. A JSON snapshot is first acquired as evidence (hashed, read-only), then parsed as a normal forensic run.")}
      </Banner>
      <div className="form-grid">
        <Field label={t("Capture mode")}>
          <select className="select" value={mode} onChange={(e) => setMode(e.target.value as any)}>
            <option value="events">{t("Recent system events (Windows event log)")}</option>
            <option value="processes">{t("Process snapshot")}</option>
          </select>
        </Field>
        <Field label={t("Max events")} hint={t("1–200, newest first")}>
          <input className="input" type="number" min={1} max={200} value={maxEvents} onChange={(e) => setMaxEvents(Math.max(1, Math.min(200, Number(e.target.value) || 1)))} disabled={mode !== "events"} />
        </Field>
        {mode === "events" ? (
          <Field label={t("Windows event log")} span>
            <select className="select" value={logName} onChange={(e) => setLogName(e.target.value as any)}>
              <option value="System">System</option><option value="Application">Application</option><option value="Security">Security</option>
            </select>
          </Field>
        ) : null}
      </div>
      <div className="muted small">{t("Event log capture is available on Windows. On other systems use the process snapshot, or acquire an exported log file as evidence.")}</div>
    </Modal>
  );
}

/* ------------------------------------------------------------------ image compare */

function CompareModal({ open, cid, evidence, onClose, onDone }: { open: boolean; cid: string; evidence: any[]; onClose: () => void; onDone: (run: any) => Promise<void> }) {
  const { t } = useI18n();
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => { if (open) { setA(evidence[0]?.id || ""); setB(evidence[1]?.id || ""); setError(null); } }, [open, evidence]);

  const run = async () => {
    if (!a || !b || a === b) { setError(t("Select two different image evidence items.")); return; }
    setBusy(true); setError(null);
    try {
      const res = await api.post<any>(`/cases/${cid}/forensics/image-compare`, { a, b });
      await onDone(res);
    } catch (e: any) { setError(e?.message || "Comparison failed"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={t("Compare images")} icon={<ScanSearch size={15} />} onClose={onClose} dismissable={!busy}
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void run()} disabled={busy || evidence.length < 2}>{busy ? t("Processing…") : t("Compare")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      {evidence.length < 2 ? <Banner tone="warn">{t("At least two image evidence items are required.")}</Banner> : null}
      <Banner tone="neutral">{t("Compares byte hashes, perceptual hashes (aHash / dHash) and selected EXIF / structural properties. Similarity is an investigative lead, not proof of common origin.")}</Banner>
      <div className="form-grid">
        <Field label={t("Evidence A")}>
          <select className="select" value={a} onChange={(e) => setA(e.target.value)}>
            {evidence.map((e) => <option key={e.id} value={e.id}>{e.id} — {e.original_filename}</option>)}
          </select>
        </Field>
        <Field label={t("Evidence B")}>
          <select className="select" value={b} onChange={(e) => setB(e.target.value)}>
            {evidence.map((e) => <option key={e.id} value={e.id}>{e.id} — {e.original_filename}</option>)}
          </select>
        </Field>
      </div>
    </Modal>
  );
}
