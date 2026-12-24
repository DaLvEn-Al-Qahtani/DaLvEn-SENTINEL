import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle, Archive, CheckCircle2, Download, Eye, FileArchive, FileAudio, FileImage, FileText, FileVideo,
  FlaskConical, HardDrive, History, Lock, Pencil, Plus, RefreshCw, ShieldAlert, ShieldCheck, Trash2, Upload, X,
} from "lucide-react";
import { api, apiUrl, downloadFrom } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { asList, fmtBytes, fmtDateTime, fmtRelative, humanize, truncate } from "../lib/format";
import {
  Badge, Banner, ConfirmDialog, Empty, Field, Hash, IconButton, JsonBlock, Loading, Modal, PageHead, Panel,
  SearchInput, SpinnerButton, StatusBadge, Tabs, statusTone,
} from "../components/ui";
import { EVIDENCE_CLASSES, EVIDENCE_CLASS_LABELS, ENTITY_TYPE_AR, ENTITY_TYPE_LABELS, ENTITY_COLORS } from "../lib/labels";
import type { CaseRecord } from "../lib/types";

function classIcon(cls: string, size = 15) {
  switch (cls) {
    case "image": return <FileImage size={size} />;
    case "video": return <FileVideo size={size} />;
    case "audio": return <FileAudio size={size} />;
    case "archive": return <FileArchive size={size} />;
    case "network_capture": return <HardDrive size={size} />;
    case "system_log": return <FileText size={size} />;
    default: return <FileText size={size} />;
  }
}

export function derivedRel(path: string): string {
  return String(path || "").replace(/\\/g, "/").replace(/^\/+/, "").replace(/^derived\//, "");
}

export function derivedApiUrl(cid: string, eid: string, path: string): string {
  return apiUrl(`/cases/${cid}/evidence/${eid}/derived/${derivedRel(path)}`);
}

export function EvidencePage() {
  const { t, lang } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, navigate, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const evidence: any[] = activeCase?.evidence || [];
  const entities: any[] = activeCase?.entities || [];

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [cls, setCls] = useState("all");
  const [integrity, setIntegrity] = useState("all");
  const [showUpload, setShowUpload] = useState(false);
  const [busy, setBusy] = useState<string | null>(null);

  // keep a valid selection
  useEffect(() => {
    if (selectedId && evidence.some((e) => e.id === selectedId)) return;
    setSelectedId(evidence.length ? evidence[evidence.length - 1].id : null);
  }, [evidence, selectedId]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return [...evidence].reverse().filter((e) => {
      if (cls !== "all" && e.classification !== cls) return false;
      if (integrity !== "all" && (e.integrity_status || "unverified") !== integrity) return false;
      if (!q) return true;
      return `${e.id} ${e.original_filename} ${e.description} ${(e.tags || []).join(" ")} ${e.sha256}`.toLowerCase().includes(q);
    });
  }, [evidence, query, cls, integrity]);

  const selected = evidence.find((e) => e.id === selectedId) || null;
  const verified = evidence.filter((e) => e.integrity_status === "verified").length;
  const mismatch = evidence.filter((e) => e.integrity_status === "mismatch").length;
  const totalBytes = evidence.reduce((sum, e) => sum + (e.size || 0), 0);
  const duplicates = evidence.filter((e) => (e.duplicate_of || []).length > 0).length;

  const verifyAll = async () => {
    setBusy("verify-all");
    try {
      const res = await api.post<{ results: any[]; case: CaseRecord }>(`/cases/${cid}/evidence/verify-all`);
      applyCase(res.case);
      const ok = res.results.filter((r) => r.match).length;
      const bad = res.results.length - ok;
      if (bad) toast("bad", `${bad} ${t("item(s) failed integrity verification")} · ${ok} ${t("verified")}`);
      else toast("ok", `${ok} ${t("item(s) verified — all originals match their registered SHA-256")}`);
    } catch (e) {
      handleError(e);
    } finally {
      setBusy(null);
    }
  };

  const downloadManifest = async () => {
    try {
      await downloadFrom(`/cases/${cid}/manifest?download=1`, `${cid}_evidence_manifest.json`);
    } catch (e) {
      handleError(e);
    }
  };

  return (
    <div className="page">
      <PageHead
        title="Evidence Vault"
        sub={t("Originals are preserved read-only in the vault and hashed with SHA-256 at acquisition. Every analysis reads a hash-matched working copy; every access is recorded in the custody log.")}
        actions={
          <>
            <button className="btn" onClick={() => void verifyAll()} disabled={busy !== null || evidence.length === 0}>
              <ShieldCheck size={13} />{busy === "verify-all" ? t("Verifying…") : t("Verify all")}
            </button>
            <button className="btn" onClick={() => void downloadManifest()} disabled={evidence.length === 0}>
              <Download size={13} />{t("Manifest")}
            </button>
            <button className="btn primary" onClick={() => setShowUpload(true)}>
              <Upload size={13} />{t("Acquire evidence")}
            </button>
          </>
        }
      />

      <div className="grid c5">
        <div className="metric"><div className="metric-label"><Archive size={12} />{t("Evidence items")}</div><div className="metric-value">{evidence.length}</div><div className="metric-sub">{fmtBytes(totalBytes)} {t("preserved")}</div></div>
        <div className={`metric ${mismatch ? "bad" : "ok"}`}><div className="metric-label"><ShieldCheck size={12} />{t("Integrity verified")}</div><div className="metric-value">{verified}<small>/ {evidence.length}</small></div><div className="metric-sub">{t("SHA-256 of preserved originals")}</div></div>
        <div className={`metric ${mismatch ? "bad" : ""}`}><div className="metric-label"><ShieldAlert size={12} />{t("Integrity mismatches")}</div><div className="metric-value">{mismatch}</div><div className="metric-sub">{mismatch ? t("Investigate before relying on the item") : t("No mismatches detected")}</div></div>
        <div className="metric"><div className="metric-label"><FileText size={12} />{t("Duplicate content")}</div><div className="metric-value">{duplicates}</div><div className="metric-sub">{t("Hash-identical to another item")}</div></div>
        <div className="metric info"><div className="metric-label"><FlaskConical size={12} />{t("Analysed")}</div><div className="metric-value">{evidence.filter((e) => (e.analyses || []).length > 0).length}<small>/ {evidence.length}</small></div><div className="metric-sub">{t("Read-only working copy processed")}</div></div>
      </div>

      {mismatch > 0 ? (
        <Banner tone="bad" icon={<ShieldAlert size={15} />}>
          <b>{mismatch} {t("item(s) failed integrity verification.")}</b> {t("The preserved original no longer matches the SHA-256 recorded at acquisition. Preserve the item, inspect the custody record and treat any analysis based on it as unreliable.")}
        </Banner>
      ) : null}

      <div className="grid side-l">
        <Panel title={<>{t("Vault")} <span className="muted mono" style={{ fontWeight: 400 }}>{filtered.length}/{evidence.length}</span></>} icon={<Archive size={14} />} flush>
          <div style={{ padding: 10, display: "flex", flexDirection: "column", gap: 8, borderBottom: "1px solid var(--line)" }}>
            <SearchInput value={query} onChange={setQuery} placeholder={t("Search filename, tag, hash…")} />
            <div className="row" style={{ gap: 6 }}>
              <select className="select sm" value={cls} onChange={(e) => setCls(e.target.value)} aria-label={t("Classification")}>
                <option value="all">{t("All classifications")}</option>
                {EVIDENCE_CLASSES.map((c) => <option key={c} value={c}>{t(EVIDENCE_CLASS_LABELS[c])}</option>)}
              </select>
              <select className="select sm" value={integrity} onChange={(e) => setIntegrity(e.target.value)} aria-label={t("Integrity")}>
                <option value="all">{t("All integrity")}</option>
                <option value="verified">{t("Verified")}</option>
                <option value="mismatch">{t("Mismatch")}</option>
              </select>
            </div>
          </div>
          {evidence.length === 0 ? (
            <Empty icon={<Archive size={26} />} title={t("The vault is empty")}>
              {t("Acquire a file to preserve it as read-only evidence with a SHA-256 hash, chain of custody and a working copy for analysis.")}
            </Empty>
          ) : filtered.length === 0 ? (
            <Empty icon={<Archive size={24} />} title={t("No results")} />
          ) : (
            <div style={{ maxHeight: "calc(100vh - 320px)", overflowY: "auto" }}>
              {filtered.map((e) => (
                <div key={e.id} className={`list-item clickable${e.id === selectedId ? " selected" : ""}`} onClick={() => setSelectedId(e.id)}>
                  <span style={{ color: "var(--txt-3)", marginTop: 2 }}>{classIcon(e.classification)}</span>
                  <div className="grow">
                    <div className="strong truncate" title={e.original_filename} style={{ fontSize: 12.5 }}>{e.original_filename}</div>
                    <div className="row wrap gap-4 mt-4">
                      <span className="mono muted tiny">{e.id}</span>
                      <Badge tone="neutral">{t(EVIDENCE_CLASS_LABELS[e.classification] || e.classification)}</Badge>
                      <Badge tone={statusTone(e.integrity_status)}>{t(e.integrity_status === "verified" ? "Verified" : e.integrity_status === "mismatch" ? "Mismatch" : "Unverified")}</Badge>
                      {(e.duplicate_of || []).length ? <Badge tone="warn">{t("Duplicate")}</Badge> : null}
                    </div>
                    <div className="muted tiny mt-4">{fmtBytes(e.size)} · {t("acquired")} {fmtRelative(e.acquired_at)} · {(e.analyses || []).length} {t("analysis run(s)")}</div>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Panel>

        <div className="col gap-12" style={{ gap: 12 }}>
          {!selected ? (
            <Panel>
              <Empty icon={<Archive size={30} />} title={t("Select an evidence item")}>
                {t("Inspect hashes, acquisition metadata, integrity status, analysis runs, derived artifacts and the full chain of custody.")}
              </Empty>
            </Panel>
          ) : (
            <EvidenceDetail
              key={selected.id}
              ev={selected}
              cid={cid}
              caseData={activeCase as CaseRecord}
              entities={entities}
              applyCase={applyCase}
              refreshCase={refreshCase}
              onDeletedSelection={() => setSelectedId(null)}
            />
          )}
        </div>
      </div>

      <UploadModal
        open={showUpload}
        cid={cid}
        entities={entities}
        onClose={() => setShowUpload(false)}
        onUploaded={async (ev) => {
          setShowUpload(false);
          await refreshCase();
          setSelectedId(ev.id);
          if ((ev.duplicate_of || []).length) toast("warn", `${ev.original_filename} ${t("matches the SHA-256 of existing item(s)")}: ${ev.duplicate_of.join(", ")}`);
          else toast("ok", `${ev.id} · ${t("acquired and preserved")} · SHA-256 ${ev.sha256.slice(0, 16)}…`);
        }}
      />
    </div>
  );
}

/* ====================================================================== upload */

function UploadModal({ open, cid, entities, onClose, onUploaded }: { open: boolean; cid: string; entities: any[]; onClose: () => void; onUploaded: (ev: any) => Promise<void> | void }) {
  const { t } = useI18n();
  const fileRef = useRef<HTMLInputElement>(null);
  const [file, setFile] = useState<File | null>(null);
  const [over, setOver] = useState(false);
  const [form, setForm] = useState({ description: "", source: "", acquired_from: "", acquired_by: "Local Analyst", acquired_at: "", classification: "auto", tags: "", notes: "" });
  const [linked, setLinked] = useState<Set<string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setFile(null);
      setError(null);
      setLinked(new Set());
      const now = new Date();
      const pad = (n: number) => String(n).padStart(2, "0");
      const local = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}T${pad(now.getHours())}:${pad(now.getMinutes())}`;
      setForm({ description: "", source: "", acquired_from: "", acquired_by: "Local Analyst", acquired_at: local, classification: "auto", tags: "", notes: "" });
    }
  }, [open]);

  const toggleLink = (id: string) => {
    setLinked((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  };

  const submit = async () => {
    if (!file) { setError(t("Choose a file to acquire.")); return; }
    setBusy(true);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file, file.name);
      fd.append("description", form.description);
      fd.append("source", form.source);
      fd.append("acquired_from", form.acquired_from);
      fd.append("acquired_by", form.acquired_by || "Local Analyst");
      fd.append("acquired_at", form.acquired_at);
      fd.append("classification", form.classification);
      fd.append("tags", form.tags);
      fd.append("notes", form.notes);
      fd.append("linked_entity_ids", JSON.stringify([...linked]));
      const ev = await api.upload<any>(`/cases/${cid}/evidence`, fd);
      await onUploaded(ev);
    } catch (e: any) {
      setError(e?.message || "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open} title={t("Acquire evidence")} icon={<Upload size={15} />} onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy || !file}>{busy ? t("Uploading…") : t("Acquire into vault")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <div
        className={`dropzone${over ? " over" : ""}`}
        onClick={() => fileRef.current?.click()}
        onDragOver={(e) => { e.preventDefault(); setOver(true); }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) setFile(f); }}
      >
        <input ref={fileRef} type="file" className="hidden" onChange={(e) => { const f = e.target.files?.[0]; if (f) setFile(f); e.target.value = ""; }} />
        {file ? (
          <div className="row" style={{ justifyContent: "center" }}>
            <FileText size={16} />
            <span className="strong">{file.name}</span>
            <span className="muted">{fmtBytes(file.size)}</span>
            <button className="btn ghost xs icon" onClick={(e) => { e.stopPropagation(); setFile(null); }} title={t("Clear")}><X size={12} /></button>
          </div>
        ) : (
          <div className="col" style={{ alignItems: "center", gap: 4 }}>
            <Upload size={20} />
            <span>{t("Drop a file here or click to browse")}</span>
            <span className="tiny muted">{t("The file is copied into the vault, hashed with SHA-256 and set read-only. The original on your disk is not modified or deleted.")}</span>
          </div>
        )}
      </div>

      <Banner tone="neutral" icon={<Lock size={14} />}>
        {t("Acquisition creates two preserved read-only copies: original (never analysed) and working (read by forensic tools). Derived artifacts are written separately and listed with the evidence.")}
      </Banner>

      <div className="form-grid">
        <Field label={t("Description")} span><textarea className="textarea" rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} maxLength={4000} placeholder={t("What is this item and why is it relevant?")} /></Field>
        <Field label={t("Classification")}>
          <select className="select" value={form.classification} onChange={(e) => setForm({ ...form, classification: e.target.value })}>
            <option value="auto">{t("Auto-detect from extension")}</option>
            {EVIDENCE_CLASSES.map((c) => <option key={c} value={c}>{t(EVIDENCE_CLASS_LABELS[c])}</option>)}
          </select>
        </Field>
        <Field label={t("Source")} hint={t("Device, system or collection type")}>
          <input className="input" value={form.source} onChange={(e) => setForm({ ...form, source: e.target.value })} placeholder={t("e.g. USB drive, email attachment, workstation disk")} maxLength={300} />
        </Field>
        <Field label={t("Acquired from")} hint={t("Where the item was obtained")}>
          <input className="input" value={form.acquired_from} onChange={(e) => setForm({ ...form, acquired_from: e.target.value })} placeholder={t("e.g. Finance workstation, received from counsel")} maxLength={500} />
        </Field>
        <Field label={t("Acquired by")}>
          <input className="input" value={form.acquired_by} onChange={(e) => setForm({ ...form, acquired_by: e.target.value })} maxLength={120} />
        </Field>
        <Field label={t("Acquired at")} hint={t("Local time; stored as UTC with timezone")}>
          <input className="input" type="datetime-local" value={form.acquired_at} onChange={(e) => setForm({ ...form, acquired_at: e.target.value })} />
        </Field>
        <Field label={t("Tags")} hint={t("Comma-separated")}>
          <input className="input" value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} placeholder={t("e.g. email, finance, copy")} maxLength={400} />
        </Field>
        <Field label={t("Notes")} span><textarea className="textarea" rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} maxLength={4000} /></Field>
        {entities.length > 0 ? (
          <Field label={t("Link to entities")} hint={t("Optional. Links are bidirectional and can be changed later.")} span>
            <div className="row wrap" style={{ gap: 6 }}>
              {entities.map((en) => (
                <label key={en.id} className={`chip${linked.has(en.id) ? " selected" : ""}`} style={{ cursor: "pointer", borderColor: linked.has(en.id) ? "var(--red-line)" : undefined, background: linked.has(en.id) ? "var(--red-dim)" : undefined }}>
                  <input type="checkbox" checked={linked.has(en.id)} onChange={() => toggleLink(en.id)} style={{ margin: 0 }} />
                  <span style={{ width: 6, height: 6, borderRadius: 6, background: ENTITY_COLORS[en.type] || "#8b929c" }} />
                  {en.name}
                </label>
              ))}
            </div>
          </Field>
        ) : null}
      </div>
    </Modal>
  );
}

/* ====================================================================== detail */

function EvidenceDetail({ ev, cid, caseData, entities, applyCase, refreshCase, onDeletedSelection }: {
  ev: any; cid: string; caseData: CaseRecord; entities: any[];
  applyCase: (c: CaseRecord) => void; refreshCase: () => Promise<CaseRecord | null>; onDeletedSelection: () => void;
}) {
  const { t, lang } = useI18n();
  const { navigate, toast, handleError } = useStore();
  const [tab, setTab] = useState("overview");
  const [busy, setBusy] = useState<string | null>(null);
  const [editing, setEditing] = useState(false);
  const [previewBroken, setPreviewBroken] = useState(false);
  const [previewRev, setPreviewRev] = useState(0);
  const runs: any[] = caseData.forensics_runs || [];

  const entityName = (id: string) => entities.find((e) => e.id === id)?.name || id;
  const linkedIds: string[] = ev.linked_entity_ids || [];

  const verify = async () => {
    setBusy("verify");
    try {
      const res = await api.post<{ result: any; case: CaseRecord }>(`/cases/${cid}/evidence/${ev.id}/verify`);
      applyCase(res.case);
      if (res.result.match) toast("ok", t("Integrity verified — preserved original matches registered SHA-256"));
      else { toast("bad", t("INTEGRITY MISMATCH — the preserved original no longer matches the registered SHA-256")); setTab("custody"); }
    } catch (e) { handleError(e); } finally { setBusy(null); }
  };

  const download = async () => {
    try {
      await downloadFrom(`/cases/${cid}/evidence/${ev.id}/download`, ev.original_filename || `${ev.id}.bin`);
      window.setTimeout(() => { void refreshCase(); }, 600);
    } catch (e) { handleError(e); }
  };

  const openTab = (id: string) => {
    setTab(id);
    if (id === "custody" || id === "overview") void refreshCase();
  };

  const isImage = ev.classification === "image" || /\.(png|jpe?g|gif|webp|bmp|tiff?)$/i.test(ev.original_filename || "");
  const isVideo = ev.classification === "video";
  const isAudio = ev.classification === "audio";
  const isPdf = /\.pdf$/i.test(ev.original_filename || "");
  const previewUrl = apiUrl(`/cases/${cid}/evidence/${ev.id}/download?inline=1`);

  return (
    <>
      <Panel
        title={<span className="row" style={{ gap: 8 }}>{classIcon(ev.classification, 15)}<span className="break">{ev.original_filename}</span></span>}
        actions={
          <>
            <button className="btn sm" onClick={() => void verify()} disabled={busy !== null}><ShieldCheck size={12} />{busy === "verify" ? t("Verifying…") : t("Verify integrity")}</button>
            <button className="btn sm" onClick={() => void download()}><Download size={12} />{t("Download original")}</button>
          </>
        }
      >
        <div className="row wrap" style={{ gap: 6 }}>
          <span className="mono muted">{ev.id}</span>
          <Badge tone="neutral">{t(EVIDENCE_CLASS_LABELS[ev.classification] || ev.classification)}</Badge>
          <StatusBadge status={ev.integrity_status} large />
          {(ev.duplicate_of || []).length ? <Badge tone="warn">{t("Duplicate of")}: {ev.duplicate_of.join(", ")}</Badge> : null}
          {(ev.analyses || []).length ? <Badge tone="info">{ev.analyses.length} {t("analysis run(s)")}</Badge> : <Badge tone="warn">{t("Not analysed")}</Badge>}
          {(ev.tags || []).map((tag: string) => <Badge key={tag} tone="neutral">{tag}</Badge>)}
        </div>
        {ev.description ? <div className="dim pre-wrap mt-8" style={{ marginTop: 10 }}>{ev.description}</div> : null}
      </Panel>

      <Tabs
        value={tab}
        onChange={openTab}
        tabs={[
          { id: "overview", label: "Overview & metadata", icon: <FileText size={13} /> },
          { id: "analyses", label: "Analyses", icon: <FlaskConical size={13} />, count: (ev.analyses || []).length },
          { id: "derived", label: "Derived artifacts", icon: <FileImage size={13} />, count: (ev.derived_files || []).length },
          { id: "custody", label: "Custody & access", icon: <History size={13} />, count: (ev.custody || []).length },
        ]}
      />

      {tab === "overview" ? (
        <div className="col gap-12" style={{ gap: 12 }}>
          {ev.integrity_status !== "verified" ? (
            <Banner tone="bad" icon={<ShieldAlert size={15} />}>
              <b>{ev.integrity_status === "mismatch" ? t("Integrity mismatch detected.") : t("This item has not been verified yet.")}</b>{" "}
              {ev.integrity_status === "mismatch" ? t("The SHA-256 of the preserved original differs from the value recorded at acquisition. Do not rely on analyses of this item until the discrepancy is resolved and documented.") : t("Run integrity verification to recalculate the SHA-256 of the preserved original.")}
            </Banner>
          ) : null}

          {isImage && !previewBroken ? (
            <div className="card" style={{ background: "var(--bg-0)", overflow: "hidden" }}>
              <div className="card-head" style={{ borderBottom: "1px solid var(--line)" }}>
                <h3><Eye size={14} />{t("Preview of preserved original")}</h3>
                <div className="actions"><span className="muted tiny">{t("Inline preview is logged in the access history")}</span></div>
              </div>
              <div style={{ display: "flex", justifyContent: "center", padding: 12, background: "repeating-conic-gradient(#0d1014 0% 25%, #0a0c0f 0% 50%) 50% / 18px 18px" }}>
                <img key={previewRev} src={previewUrl} alt={ev.original_filename} onError={() => setPreviewBroken(true)} style={{ maxWidth: "100%", maxHeight: 300, objectFit: "contain", borderRadius: 4 }} />
              </div>
            </div>
          ) : null}
          {isVideo ? (
            <div className="card" style={{ background: "var(--bg-0)" }}>
              <div className="card-head"><h3><FileVideo size={14} />{t("Video preview")}</h3></div>
              <div style={{ padding: 12, display: "flex", justifyContent: "center" }}>
                <video key={previewRev} src={previewUrl} controls preload="metadata" style={{ maxWidth: "100%", maxHeight: 300, borderRadius: 4 }} onError={() => setPreviewBroken(true)} />
              </div>
            </div>
          ) : null}
          {isAudio ? (
            <div className="card" style={{ background: "var(--bg-0)" }}>
              <div className="card-head"><h3><FileAudio size={14} />{t("Audio preview")}</h3></div>
              <div style={{ padding: 12 }}><audio key={previewRev} src={previewUrl} controls preload="metadata" style={{ width: "100%" }} onError={() => setPreviewBroken(true)} /></div>
            </div>
          ) : null}
          {isPdf && !previewBroken ? (
            <div className="card" style={{ background: "var(--bg-0)" }}>
              <div className="card-head"><h3><FileText size={14} />{t("Document preview")}</h3></div>
              <iframe key={previewRev} src={previewUrl} title={ev.original_filename} style={{ width: "100%", height: 360, border: "none", borderRadius: "0 0 6px 6px" }} onError={() => setPreviewBroken(true)} />
            </div>
          ) : null}
          {previewBroken ? <Banner tone="warn">{t("This file could not be previewed in the browser. Download the original or run file forensics to inspect it.")}</Banner> : null}

          <Panel
            title={t("Acquisition & identification")}
            icon={<FileText size={14} />}
            actions={<button className="btn sm" onClick={() => setEditing((v) => !v)}><Pencil size={12} />{editing ? t("Cancel") : t("Edit metadata")}</button>}
          >
            {editing ? (
              <MetadataEditor ev={ev} cid={cid} entities={entities} onDone={(c) => { applyCase(c); setEditing(false); toast("ok", t("Evidence metadata updated")); }} onCancel={() => setEditing(false)} />
            ) : (
              <div className="grid c2" style={{ gap: 18 }}>
                <dl className="kv">
                  <dt>{t("Evidence ID")}</dt><dd className="mono">{ev.id}</dd>
                  <dt>{t("Original filename")}</dt><dd className="break">{ev.original_filename}</dd>
                  <dt>{t("Stored filename")}</dt><dd className="mono break">{ev.filename}</dd>
                  <dt>{t("Size")}</dt><dd>{fmtBytes(ev.size)} <span className="muted">({ev.size} bytes)</span></dd>
                  <dt>{t("Classification")}</dt><dd>{t(EVIDENCE_CLASS_LABELS[ev.classification] || ev.classification)}</dd>
                  <dt>{t("Integrity")}</dt><dd><StatusBadge status={ev.integrity_status} /> <span className="muted small">{t("last checked")} {fmtDateTime(ev.verified_at)}</span></dd>
                  <dt>{t("SHA-256")}</dt><dd><Hash value={ev.sha256} head={20} tail={12} /></dd>
                  <dt>SHA-1</dt><dd><Hash value={ev.sha1} head={16} tail={8} /></dd>
                  <dt>MD5</dt><dd><Hash value={ev.md5} head={12} tail={8} /></dd>
                </dl>
                <dl className="kv">
                  <dt>{t("Acquired from")}</dt><dd>{ev.acquired_from || "—"}</dd>
                  <dt>{t("Source")}</dt><dd>{ev.source || "—"}</dd>
                  <dt>{t("Acquired by")}</dt><dd>{ev.acquired_by || "—"}</dd>
                  <dt>{t("Acquired at (event time)")}</dt><dd>{fmtDateTime(ev.acquired_at)}</dd>
                  <dt>{t("Collected / registered at")}</dt><dd>{fmtDateTime(ev.registered_at || ev.collected_at)}</dd>
                  <dt>{t("Filesystem timestamps at acquisition")}</dt><dd className="small muted">{ev.filesystem_timestamps ? `mtime ${fmtDateTime(ev.filesystem_timestamps.modified || ev.filesystem_timestamps.mtime)}` : "—"}</dd>
                  <dt>{t("Analyses")}</dt><dd>{(ev.analyses || []).length} · {t("last")} {ev.last_analyzed_at ? fmtDateTime(ev.last_analyzed_at) : "—"}</dd>
                  <dt>{t("Linked entities")}</dt>
                  <dd>
                    {linkedIds.length === 0 ? <span className="muted">—</span> : (
                      <div className="row wrap gap-4">
                        {linkedIds.map((id) => <Badge key={id} tone="info">{entityName(id)}</Badge>)}
                      </div>
                    )}
                  </dd>
                  <dt>{t("Notes")}</dt><dd className="pre-wrap">{ev.notes || "—"}</dd>
                </dl>
              </div>
            )}
          </Panel>
        </div>
      ) : null}

      {tab === "analyses" ? (
        <Panel title={t("Analysis runs")} icon={<FlaskConical size={14} />} flush>
          {(ev.analyses || []).length === 0 ? (
            <Empty icon={<FlaskConical size={26} />} title={t("No analysis has been run on this evidence")} action={<button className="btn primary" onClick={() => navigate("/forensics")}><FlaskConical size={13} />{t("Open Forensics Lab")}</button>}>
              {t("Supported locally: file identification and hashing, image and EXIF analysis, video metadata and keyframe extraction, system log / registry / process snapshot parsing, PCAP network analysis.")}
            </Empty>
          ) : (
            <div>
              {[...(ev.analyses || [])].reverse().map((a: any) => {
                const run = runs.find((r) => r.id === a.run_id);
                return (
                  <div key={a.run_id} className="list-item">
                    <div className="grow">
                      <div className="row wrap" style={{ gap: 6 }}>
                        <Badge tone="neutral">{t(humanize(a.kind))}</Badge>
                        <StatusBadge status={a.status} />
                        <span className="mono muted small">{a.run_id}</span>
                        <span className="muted tiny">{fmtDateTime(a.created_at)}</span>
                      </div>
                      <div className="dim small mt-4">{a.summary || run?.summary || "—"}</div>
                      {run?.error?.message ? <div className="small" style={{ color: "var(--red-2)", marginTop: 4 }}>{run.error.message}</div> : null}
                    </div>
                    <button className="btn sm" onClick={() => navigate(`/forensics?run=${a.run_id}`)}>{t("Open report")}</button>
                  </div>
                );
              })}
            </div>
          )}
        </Panel>
      ) : null}

      {tab === "derived" ? (
        <Panel title={t("Derived artifacts")} icon={<FileImage size={14} />} flush>
          {(ev.derived_files || []).length === 0 ? (
            <Empty icon={<FileImage size={26} />} title={t("No derived artifacts")}>
              {t("Derived artifacts (for example video keyframes) are created from the working copy and stored separately from the original. Each is registered here with a description.")}
            </Empty>
          ) : (
            <div className="card-body">
              <div className="grid c3">
                {(ev.derived_files || []).map((d: any, i: number) => {
                  const rel = derivedRel(d.path);
                  const isImg = /\.(jpe?g|png|webp|gif|bmp)$/i.test(rel);
                  const url = derivedApiUrl(cid, ev.id, d.path);
                  return (
                    <div key={`${rel}-${i}`} className="card" style={{ overflow: "hidden" }}>
                      {isImg ? (
                        <img src={url} alt={d.description || rel} style={{ width: "100%", height: 130, objectFit: "cover", background: "var(--bg-0)", display: "block" }} />
                      ) : (
                        <div style={{ height: 130, display: "grid", placeItems: "center", background: "var(--bg-0)", color: "var(--txt-4)" }}><FileText size={26} /></div>
                      )}
                      <div style={{ padding: 9 }}>
                        <div className="row wrap gap-4"><Badge tone="neutral">{t(humanize(d.kind))}</Badge><span className="mono tiny muted break">{rel}</span></div>
                        <div className="muted small mt-4">{d.description}</div>
                        <div className="row between mt-8">
                          <span className="muted tiny">{fmtDateTime(d.created_at)}</span>
                          <button className="btn xs" onClick={async () => { try { await downloadFrom(`/cases/${cid}/evidence/${ev.id}/derived/${rel}`, rel.split("/").pop() || "derived.bin"); window.setTimeout(() => void refreshCase(), 600); } catch (e) { handleError(e); } }}><Download size={11} />{t("Download")}</button>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </Panel>
      ) : null}

      {tab === "custody" ? (
        <div className="col gap-12" style={{ gap: 12 }}>
          <Panel title={t("Chain of custody")} icon={<History size={14} />} actions={<button className="btn ghost xs" onClick={() => void refreshCase()}><RefreshCw size={11} />{t("Refresh")}</button>}>
            <div className="timeline-mini">
              {[...(ev.custody || [])].reverse().map((c: any) => (
                <div key={c.id} className={`ti ${c.action.includes("mismatch") ? "bad" : c.action.includes("verified") || c.action.includes("acquired") ? "ok" : ""}`}>
                  <div className="row wrap" style={{ gap: 6 }}>
                    <span className="strong small">{t(humanize(c.action))}</span>
                    <span className="mono muted tiny">{c.id}</span>
                    <span className="muted tiny">{fmtDateTime(c.timestamp)} · {c.actor}</span>
                  </div>
                  <div className="dim small pre-wrap">{c.details}</div>
                  {c.sha256 ? <div className="mt-4"><span className="muted tiny">SHA-256 </span><span className="hash">{c.sha256}</span></div> : null}
                </div>
              ))}
            </div>
          </Panel>
          <Panel title={t("Access log")} icon={<Eye size={14} />} flush>
            <div className="table-wrap">
              <table className="tbl compact">
                <thead><tr><th>{t("Time")}</th><th>{t("Action")}</th><th>{t("Actor")}</th><th>{t("Details")}</th></tr></thead>
                <tbody>
                  {[...(ev.access_log || [])].reverse().map((a: any, i: number) => (
                    <tr key={i}>
                      <td className="nowrap muted">{fmtDateTime(a.timestamp)}</td>
                      <td><Badge tone="neutral">{t(humanize(a.action))}</Badge></td>
                      <td className="nowrap">{a.actor}</td>
                      <td className="small dim">{a.details}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        </div>
      ) : null}

      <details className="card" style={{ padding: "8px 12px" }}>
        <summary style={{ cursor: "pointer", color: "var(--txt-3)", fontSize: 12 }}>{t("Raw evidence record (JSON)")}</summary>
        <div className="mt-8"><JsonBlock data={ev} maxHeight={280} /></div>
      </details>
    </>
  );
}

function MetadataEditor({ ev, cid, entities, onDone, onCancel }: { ev: any; cid: string; entities: any[]; onDone: (c: CaseRecord) => void; onCancel: () => void }) {
  const { t } = useI18n();
  const [form, setForm] = useState({ description: ev.description || "", notes: ev.notes || "", tags: (ev.tags || []).join(", "), classification: ev.classification });
  const [linked, setLinked] = useState<Set<string>>(new Set(ev.linked_entity_ids || []));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const save = async () => {
    setBusy(true); setError(null);
    try {
      const c = await api.patch<CaseRecord>(`/cases/${cid}/evidence/${ev.id}`, {
        description: form.description, notes: form.notes, tags: asList(form.tags), classification: form.classification, linked_entity_ids: [...linked],
      });
      onDone(c);
    } catch (e: any) { setError(e?.message || "Failed to save"); } finally { setBusy(false); }
  };

  return (
    <div className="col gap-12" style={{ gap: 10 }}>
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <div className="form-grid">
        <Field label={t("Description")} span><textarea className="textarea" rows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} /></Field>
        <Field label={t("Tags")} hint={t("Comma-separated")}><input className="input" value={form.tags} onChange={(e) => setForm({ ...form, tags: e.target.value })} /></Field>
        <Field label={t("Classification")}>
          <select className="select" value={form.classification} onChange={(e) => setForm({ ...form, classification: e.target.value })}>
            {EVIDENCE_CLASSES.map((c) => <option key={c} value={c}>{t(EVIDENCE_CLASS_LABELS[c])}</option>)}
          </select>
        </Field>
        <Field label={t("Notes")} span><textarea className="textarea" rows={2} value={form.notes} onChange={(e) => setForm({ ...form, notes: e.target.value })} /></Field>
        {entities.length > 0 ? (
          <Field label={t("Linked entities")} span>
            <div className="row wrap" style={{ gap: 6 }}>
              {entities.map((en) => {
                const on = linked.has(en.id);
                return (
                  <label key={en.id} className="chip" style={{ cursor: "pointer", borderColor: on ? "var(--red-line)" : undefined, background: on ? "var(--red-dim)" : undefined }}>
                    <input type="checkbox" checked={on} onChange={() => setLinked((prev) => { const n = new Set(prev); if (n.has(en.id)) n.delete(en.id); else n.add(en.id); return n; })} style={{ margin: 0 }} />
                    {en.name}
                  </label>
                );
              })}
            </div>
          </Field>
        ) : null}
      </div>
      <div className="row" style={{ justifyContent: "flex-end" }}>
        <button className="btn" onClick={onCancel} disabled={busy}>{t("Cancel")}</button>
        <button className="btn primary" onClick={() => void save()} disabled={busy}>{busy ? t("Saving…") : t("Save")}</button>
      </div>
    </div>
  );
}
