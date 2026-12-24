import { useEffect, useMemo, useState } from "react";
import {
  AlertTriangle, BadgeCheck, BookOpen, CheckCircle2, ChevronDown, ChevronRight, ExternalLink, Globe2, Play, Radar,
  RefreshCw, Search, ShieldAlert, ShieldQuestion, XCircle, GitBranchPlus,
} from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtDateTime, fmtDuration, humanize } from "../lib/format";
import { Badge, Banner, Empty, Field, JsonBlock, Loading, Modal, PageHead, Panel, SearchInput, StatusBadge, Tabs } from "../components/ui";
import { ENTITY_TYPES, ENTITY_TYPE_LABELS, OSINT_MODULES, OSINT_MODULE_DESC, OSINT_MODULE_LABELS } from "../lib/labels";
import type { CaseRecord } from "../lib/types";

const REVIEW_LABELS: Record<string, string> = { unverified: "Unverified", analyst_verified: "Analyst verified", disputed: "Disputed" };
const MODULE_PLACEHOLDER: Record<string, string> = {
  domain: "example.com", ip: "8.8.8.8 or 2001:4860:4860::8888", email: "analyst@example.com",
  username: "handle", url: "https://example.com/page", certificates: "example.com",
};

function toneForStatus(s: string): "ok" | "warn" | "bad" | "neutral" | "info" {
  if (s === "completed" || s === "success") return "ok";
  if (s === "partial") return "warn";
  if (s === "failed" || s === "error") return "bad";
  if (s === "skipped") return "neutral";
  return "info";
}
function toneForReview(s: string): "ok" | "bad" | "warn" {
  if (s === "analyst_verified") return "ok";
  if (s === "disputed") return "bad";
  return "warn";
}
function reliabilityTone(r: string): "ok" | "info" | "warn" | "neutral" {
  if (r === "high") return "ok";
  if (r === "medium") return "info";
  if (r === "low") return "warn";
  return "neutral";
}

export function OsintPage() {
  const { t } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, route, navigate, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const records: any[] = useMemo(() => (activeCase?.intelligence || []).slice().sort((a, b) => ((a.collected_at || "") < (b.collected_at || "") ? 1 : -1)), [activeCase]);

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [moduleFilter, setModuleFilter] = useState("all");
  const [reviewFilter, setReviewFilter] = useState("all");
  const [showLookup, setShowLookup] = useState(false);
  const [prefill, setPrefill] = useState<{ module: string; target: string } | null>(null);

  useEffect(() => {
    const m = /[?&]intel=([^&]+)/.exec(route);
    if (m) {
      const id = decodeURIComponent(m[1]);
      if (records.some((r) => r.id === id)) setSelectedId(id);
      navigate("/osint", { replace: true });
    }
  }, [route, records, navigate]);

  useEffect(() => {
    if (selectedId && records.some((r) => r.id === selectedId)) return;
    setSelectedId(records.length ? records[0].id : null);
  }, [records, selectedId]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    return records.filter((r) => {
      if (moduleFilter !== "all" && r.module !== moduleFilter) return false;
      const rv = r.analyst_review?.verification_status || "unverified";
      if (reviewFilter !== "all" && rv !== reviewFilter) return false;
      if (!q) return true;
      return `${r.id} ${r.module} ${r.target} ${r.summary} ${(r.indicators || []).map((i: any) => i.value).join(" ")}`.toLowerCase().includes(q);
    });
  }, [records, query, moduleFilter, reviewFilter]);

  const selected = records.find((r) => r.id === selectedId) || null;
  const reviewOf = (r: any) => r.analyst_review?.verification_status || "unverified";
  const countReview = (s: string) => records.filter((r) => reviewOf(r) === s).length;

  const openLookup = (module?: string, target?: string) => {
    setPrefill(module && target ? { module, target } : null);
    setShowLookup(true);
  };

  return (
    <div className="page">
      <PageHead
        title="OSINT Center"
        sub={t("Controlled external collection for a target you are authorised to investigate. Every provider call records its source, collection time, verification status, confidence and reliability. Failed lookups are shown as failures, never as findings.")}
        actions={
          <>
            <button className="btn" onClick={() => void refreshCase()}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn primary" onClick={() => openLookup()}><Radar size={13} />{t("New lookup")}</button>
          </>
        }
      />

      <div className="grid c5">
        <div className="metric"><div className="metric-label"><Radar size={12} />{t("Intelligence records")}</div><div className="metric-value">{records.length}</div><div className="metric-sub">{t("collected in this case")}</div></div>
        <div className="metric ok"><div className="metric-label"><CheckCircle2 size={12} />{t("Completed")}</div><div className="metric-value">{records.filter((r) => r.status === "completed").length}</div><div className="metric-sub">{t("all providers answered")}</div></div>
        <div className="metric warn"><div className="metric-label"><AlertTriangle size={12} />{t("Partial")}</div><div className="metric-value">{records.filter((r) => r.status === "partial").length}</div><div className="metric-sub">{t("some providers failed")}</div></div>
        <div className="metric bad"><div className="metric-label"><XCircle size={12} />{t("Failed")}</div><div className="metric-value">{records.filter((r) => r.status === "failed").length}</div><div className="metric-sub">{t("no provider returned data")}</div></div>
        <div className="metric info"><div className="metric-label"><BadgeCheck size={12} />{t("Analyst verified")}</div><div className="metric-value">{countReview("analyst_verified")}<small>/ {records.length}</small></div><div className="metric-sub">{countReview("disputed")} {t("disputed")} · {countReview("unverified")} {t("unreviewed")}</div></div>
      </div>

      <Banner tone="neutral" icon={<ShieldAlert size={15} />}>
        {t("OSINT lookups contact third-party services over the internet using the target you enter. Only query targets you are legally authorised to investigate, and treat every result as unverified until an analyst reviews it.")}
      </Banner>

      <div className="grid side-l">
        <Panel title={<>{t("Records")} <span className="muted mono" style={{ fontWeight: 400 }}>{filtered.length}/{records.length}</span></>} icon={<Radar size={14} />} flush>
          <div style={{ padding: 10, display: "flex", flexDirection: "column", gap: 8, borderBottom: "1px solid var(--line)" }}>
            <SearchInput value={query} onChange={setQuery} placeholder={t("Search target, indicator, summary…")} />
            <div className="row" style={{ gap: 6 }}>
              <select className="select sm" value={moduleFilter} onChange={(e) => setModuleFilter(e.target.value)} aria-label={t("Module")}>
                <option value="all">{t("All modules")}</option>
                {OSINT_MODULES.map((m) => <option key={m} value={m}>{t(OSINT_MODULE_LABELS[m])}</option>)}
              </select>
              <select className="select sm" value={reviewFilter} onChange={(e) => setReviewFilter(e.target.value)} aria-label={t("Review status")}>
                <option value="all">{t("All review states")}</option>
                <option value="unverified">{t("Unverified")}</option>
                <option value="analyst_verified">{t("Analyst verified")}</option>
                <option value="disputed">{t("Disputed")}</option>
              </select>
            </div>
          </div>
          {records.length === 0 ? (
            <Empty icon={<Radar size={26} />} title={t("No intelligence collected yet")} action={<button className="btn primary" onClick={() => openLookup()}><Play size={13} />{t("Run a lookup")}</button>}>
              {t("Choose a module (domain, IP, email, username, URL or certificates), enter a target and SENTINEL will query the configured public sources and record exactly what each one returned.")}
            </Empty>
          ) : filtered.length === 0 ? (
            <Empty icon={<Search size={24} />} title={t("No records match the filters")} />
          ) : (
            <div style={{ maxHeight: "calc(100vh - 380px)", overflowY: "auto" }}>
              {filtered.map((r) => {
                const rv = reviewOf(r);
                return (
                  <div key={r.id} className={`list-item clickable${r.id === selectedId ? " selected" : ""}`} onClick={() => setSelectedId(r.id)}>
                    <div className="grow">
                      <div className="row wrap gap-4">
                        <Badge tone="accent">{t(OSINT_MODULE_LABELS[r.module] || r.module)}</Badge>
                        <Badge tone={r.status === "completed" ? "ok" : r.status === "partial" ? "warn" : "bad"}>{t(humanize(r.status))}</Badge>
                        <Badge tone={toneForReview(rv)}>{t(REVIEW_LABELS[rv] || rv)}</Badge>
                      </div>
                      <div className="strong break mt-4" style={{ fontSize: 12.5 }}>{r.target}</div>
                      <div className="muted tiny mt-4">{r.id} · {fmtDateTime(r.collected_at)} · {r.success_count}/{r.source_count} {t("sources returned data")}</div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </Panel>

        <div className="col gap-12" style={{ gap: 12 }}>
          {!selected ? (
            <Panel>
              <div className="col gap-12">
                <Empty icon={<Globe2 size={30} />} title={t("Select a record or run a lookup")}>
                  {t("Each lookup is stored with every provider's raw response, status, reliability and caveats. Nothing is promoted to an entity or relationship without an analyst decision.")}
                </Empty>
                <div className="grid c3">
                  {OSINT_MODULES.map((m) => (
                    <button key={m} className="card" style={{ textAlign: "start", cursor: "pointer", padding: 12, background: "var(--bg-2)" }} onClick={() => openLookup(m, "")}>
                      <div className="row" style={{ gap: 6 }}><BookOpen size={13} color="var(--red-2)" /><span className="strong" style={{ fontSize: 12.5 }}>{t(OSINT_MODULE_LABELS[m])}</span></div>
                      <div className="muted tiny mt-4">{t(OSINT_MODULE_DESC[m])}</div>
                    </button>
                  ))}
                </div>
              </div>
            </Panel>
          ) : (
            <IntelDetail
              key={selected.id}
              record={selected}
              cid={cid}
              caseData={activeCase as CaseRecord}
              applyCase={applyCase}
              onReviewSaved={(rec) => toast("ok", `${rec.id} · ${t("review saved")}: ${t(REVIEW_LABELS[rec.analyst_review?.verification_status] || "")}`)}
              onRerun={(mod, target) => openLookup(mod, target)}
            />
          )}
        </div>
      </div>

      <LookupModal
        open={showLookup}
        cid={cid}
        prefill={prefill}
        onClose={() => setShowLookup(false)}
        onDone={async (rec) => {
          setShowLookup(false);
          await refreshCase();
          setSelectedId(rec.id);
          const kind = rec.status === "completed" ? "ok" : rec.status === "partial" ? "warn" : "bad";
          toast(kind, `${rec.id} · ${rec.summary}`);
        }}
      />
    </div>
  );
}

/* ====================================================================== lookup modal */

function LookupModal({ open, cid, prefill, onClose, onDone }: { open: boolean; cid: string; prefill: { module: string; target: string } | null; onClose: () => void; onDone: (rec: any) => Promise<void> }) {
  const { t } = useI18n();
  const [module, setModule] = useState("domain");
  const [target, setTarget] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setModule(prefill?.module || "domain");
    setTarget(prefill?.target || "");
    setError(null);
    setBusy(false);
  }, [open, prefill]);

  const run = async () => {
    const value = target.trim();
    if (!value) { setError(t("Enter a target to look up.")); return; }
    setBusy(true); setError(null);
    try {
      const rec = await api.post<any>(`/cases/${cid}/osint/lookup`, { module, target: value });
      await onDone(rec);
    } catch (e: any) {
      setError(e?.message || "Lookup failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      open={open} title={t("New OSINT lookup")} icon={<Radar size={15} />} onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void run()} disabled={busy}>{busy ? <><RefreshCw size={13} style={{ animation: "spin 0.8s linear infinite" }} />{t("Querying sources…")}</> : <><Play size={13} />{t("Run lookup")}</>}</button></>}
    >
      {error ? <Banner tone="bad"><XCircle size={13} /> {error}</Banner> : null}
      <div className="grid c3">
        {OSINT_MODULES.map((m) => (
          <button
            key={m} type="button" disabled={busy} onClick={() => { setModule(m); setTarget(""); }}
            className="card" style={{ textAlign: "start", cursor: busy ? "not-allowed" : "pointer", padding: 10, background: module === m ? "var(--red-dim)" : "var(--bg-2)", borderColor: module === m ? "var(--red-line)" : undefined }}
          >
            <div className="strong" style={{ fontSize: 12.5 }}>{t(OSINT_MODULE_LABELS[m])}</div>
            <div className="muted tiny mt-4">{t(OSINT_MODULE_DESC[m])}</div>
          </button>
        ))}
      </div>
      <Field label={`${t("Target")} — ${t(OSINT_MODULE_LABELS[module])}`} hint={t("The value is normalised and validated before any provider is contacted.")}>
        <input className="input mono" value={target} onChange={(e) => setTarget(e.target.value)} placeholder={t(MODULE_PLACEHOLDER[module] || "")} disabled={busy} maxLength={500} autoFocus onKeyDown={(e) => { if (e.key === "Enter" && !busy) void run(); }} />
      </Field>
      <Banner tone="warn" icon={<AlertTriangle size={14} />}>
        {t("Providers are third-party public services. SENTINEL does not fabricate results: if a provider fails or refuses, the lookup says so. Results are observational, may be outdated or incomplete, and a single source is rarely sufficient.")}
      </Banner>
      {module === "ip" ? <div className="muted tiny">{t("IP geolocation describes the approximate location of an IP allocation or observation, never the location of a person.")}</div> : null}
    </Modal>
  );
}

/* ====================================================================== detail */

function IntelDetail({ record, cid, caseData, applyCase, onReviewSaved, onRerun }: {
  record: any; cid: string; caseData: CaseRecord; applyCase: (c: CaseRecord) => void;
  onReviewSaved: (rec: any) => void; onRerun: (module: string, target: string) => void;
}) {
  const { t, lang } = useI18n();
  const { toast, handleError } = useStore();
  const [tab, setTab] = useState("providers");
  const [reviewStatus, setReviewStatus] = useState<string>(record.analyst_review?.verification_status || "unverified");
  const [note, setNote] = useState<string>(record.analyst_review?.note || "");
  const [savingReview, setSavingReview] = useState(false);
  const [reviewError, setReviewError] = useState<string | null>(null);
  const [promote, setPromote] = useState<any | null>(null);
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  const providers: any[] = record.providers || [];
  const indicators: any[] = record.indicators || [];
  const rev = record.analyst_review || { verification_status: "unverified" };
  const reviewClean = reviewStatus === rev.verification_status && note.trim() === (rev.note || "").trim();

  const saveReview = async () => {
    if (reviewStatus !== "unverified" && note.trim().length < 3) { setReviewError(t("A review note of at least 3 characters is required when verifying or disputing a record.")); return; }
    setSavingReview(true); setReviewError(null);
    try {
      const res = await api.post<{ case: CaseRecord; record: any }>(`/cases/${cid}/osint/${record.id}/review`, { verification_status: reviewStatus, note: note.trim() });
      applyCase(res.case);
      onReviewSaved(res.record);
    } catch (e: any) { setReviewError(e?.message || "Failed to save review"); } finally { setSavingReview(false); }
  };

  const toggleProvider = (key: string) => {
    setExpanded((prev) => { const n = new Set(prev); if (n.has(key)) n.delete(key); else n.add(key); return n; });
  };

  const promoted: string[] = record.promoted_entity_ids || [];
  const timelineIds: string[] = record.timeline_event_ids || [];

  return (
    <>
      <Panel
        title={<span className="row wrap" style={{ gap: 8 }}><Badge tone="accent">{t(OSINT_MODULE_LABELS[record.module] || record.module)}</Badge><span className="mono break">{record.target}</span></span>}
        icon={<Radar size={14} />}
        actions={
          <>
            <Badge tone={record.status === "completed" ? "ok" : record.status === "partial" ? "warn" : "bad"} large>{t(humanize(record.status))}</Badge>
            <Badge tone={toneForReview(rev.verification_status)} large>{t(REVIEW_LABELS[rev.verification_status] || rev.verification_status)}</Badge>
            <button className="btn sm" onClick={() => onRerun(record.module, record.target)}><RefreshCw size={12} />{t("Collect again")}</button>
          </>
        }
      >
        <div className="dim">{record.summary}</div>
        <dl className="kv tight mt-8">
          <dt>{t("Record ID")}</dt><dd className="mono">{record.id}</dd>
          <dt>{t("Target")}</dt><dd className="mono break">{record.target}{record.raw_target && record.raw_target !== record.target ? <span className="muted"> ({t("entered as")} {record.raw_target})</span> : null}</dd>
          <dt>{t("Collected at")}</dt><dd>{fmtDateTime(record.collected_at)} <span className="muted small">({t("collection time")})</span></dd>
          <dt>{t("Providers")}</dt><dd>{record.source_count} {t("queried")} · {record.success_count} {t("returned data")} · {record.error_count} {t("failed")}</dd>
          <dt>{t("Review")}</dt><dd>{t(REVIEW_LABELS[rev.verification_status] || rev.verification_status)}{rev.reviewed_at ? <span className="muted small"> · {fmtDateTime(rev.reviewed_at)} · {rev.reviewed_by}</span> : null}</dd>
        </dl>
      </Panel>

      {(record.caveats || []).length > 0 ? (
        <Banner tone="warn" icon={<AlertTriangle size={15} />}>
          <b>{t("Caveats and limitations")}:</b>
          <ul style={{ margin: "4px 0 0", paddingInlineStart: 18 }}>
            {(record.caveats as string[]).map((c, i) => <li key={i}>{c}</li>)}
          </ul>
        </Banner>
      ) : null}

      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "providers", label: "Provider results", icon: <Globe2 size={13} />, count: providers.length },
          { id: "indicators", label: "Indicators", icon: <GitBranchPlus size={13} />, count: indicators.length },
          { id: "review", label: "Analyst review", icon: <BadgeCheck size={13} /> },
          { id: "raw", label: "Raw record", icon: <BookOpen size={13} /> },
        ]}
      />

      {tab === "providers" ? (
        <div className="col gap-8" style={{ gap: 8 }}>
          {providers.length === 0 ? <Panel><Empty icon={<Globe2 size={24} />} title={t("No provider results were recorded")} /></Panel> : providers.map((p, i) => {
            const key = `${p.provider}-${i}`;
            const open = expanded.has(key);
            return (
              <Panel
                key={key}
                title={<span className="row wrap" style={{ gap: 6 }}><span className="strong">{p.provider}</span><Badge tone={toneForStatus(p.status)}>{t(humanize(p.status))}</Badge><Badge tone={reliabilityTone(p.reliability)}>{t("Reliability")}: {t(humanize(p.reliability || "unknown"))}</Badge>{p.confidence !== null && p.confidence !== undefined ? <Badge tone="neutral">{t("Confidence")}: {p.confidence}%</Badge> : null}</span>}
                icon={p.status === "success" ? <CheckCircle2 size={14} color="var(--ok)" /> : p.status === "error" ? <XCircle size={14} color="var(--red-2)" /> : p.status === "not_found" ? <ShieldQuestion size={14} color="var(--txt-3)" /> : <AlertTriangle size={14} color="var(--warn)" />}
                actions={
                  <>
                    {p.source_url ? <a className="btn ghost xs" href={p.source_url} target="_blank" rel="noreferrer noopener"><ExternalLink size={11} />{t("Source")}</a> : null}
                    <button className="btn ghost xs" onClick={() => toggleProvider(key)}>{open ? <ChevronDown size={12} /> : <ChevronRight size={12} />}{open ? t("Hide data") : t("Show data")}</button>
                  </>
                }
              >
                <div className="dim small">{p.summary || (p.status === "not_found" ? t("The provider answered but returned no record for this target.") : "—")}</div>
                <div className="row wrap gap-4 mt-8">
                  <Badge tone={p.verification_status === "unverified" ? "warn" : p.verification_status === "not_verified" ? "neutral" : "info"}>{t("Verification")}: {t(humanize(p.verification_status || "unverified"))}</Badge>
                  <span className="muted tiny">{t("collected")} {fmtDateTime(p.collected_at)}</span>
                  {p.duration_ms !== undefined ? <span className="muted tiny">· {fmtDuration(p.duration_ms / 1000)}</span> : null}
                  {p.source_url ? <span className="mono tiny muted break">· {p.source_url}</span> : null}
                </div>
                {p.error ? <div className="mt-8"><Banner tone="bad" icon={<XCircle size={13} />}><b>{t("Provider error")}:</b> {p.error}</Banner></div> : null}
                {p.caveat ? <div className="muted tiny mt-8"><AlertTriangle size={11} /> {p.caveat}</div> : null}
                {p.reliability_note ? <div className="muted tiny mt-4">{t("Reliability")}: {p.reliability_note}</div> : null}
                {open && p.data !== null && p.data !== undefined ? <div className="mt-8"><JsonBlock data={p.data} maxHeight={300} /></div> : null}
              </Panel>
            );
          })}
        </div>
      ) : null}

      {tab === "indicators" ? (
        <Panel
          title={t("Extracted indicators")}
          icon={<GitBranchPlus size={14} />}
          actions={<span className="muted tiny">{t("Promotion to the link chart requires an analyst decision and never happens automatically")}</span>}
          flush
        >
          {indicators.length === 0 ? (
            <Empty icon={<GitBranchPlus size={24} />} title={t("No structured indicators were extracted")}>{t("This can happen when providers returned only narrative data or when every provider failed.")}</Empty>
          ) : (
            <div className="table-wrap">
              <table className="tbl compact">
                <thead><tr><th>{t("Type")}</th><th>{t("Value")}</th><th>{t("Label")}</th><th>{t("Provider")}</th><th>{t("Action")}</th></tr></thead>
                <tbody>
                  {indicators.map((ind, i) => (
                    <tr key={`${ind.type}-${ind.value}-${i}`}>
                      <td><Badge tone="neutral">{t(humanize(ind.type))}</Badge></td>
                      <td className="mono break" style={{ maxWidth: 360 }}>{ind.value}</td>
                      <td className="small dim">{ind.label || "—"}</td>
                      <td className="small">{ind.provider || "—"}</td>
                      <td><button className="btn xs" onClick={() => setPromote(ind)}><GitBranchPlus size={11} />{t("Promote to entity")}</button></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="card-foot">{t("Indicators are extracted from provider responses. Similar names or identifiers are never merged automatically; promotion creates a new entity linked to this intelligence record for analyst verification.")}</div>
        </Panel>
      ) : null}

      {tab === "review" ? (
        <Panel title={t("Analyst review")} icon={<BadgeCheck size={14} />}>
          <Banner tone="info">{t("A record starts as unverified. Only an analyst can mark it verified or disputed, and a note is required. Review status applies to the record as a whole; individual provider claims keep their own verification status.")}</Banner>
          {reviewError ? <Banner tone="bad">{reviewError}</Banner> : null}
          <div className="form-grid">
            <Field label={t("Verification status")}>
              <select className="select" value={reviewStatus} onChange={(e) => setReviewStatus(e.target.value)}>
                <option value="unverified">{t("Unverified")}</option>
                <option value="analyst_verified">{t("Analyst verified")}</option>
                <option value="disputed">{t("Disputed")}</option>
              </select>
            </Field>
            <Field label={t("Last reviewed")}>
              <div className="input" style={{ display: "flex", alignItems: "center", color: "var(--txt-3)" }}>{rev.reviewed_at ? `${fmtDateTime(rev.reviewed_at)} · ${rev.reviewed_by || ""}` : t("Not reviewed yet")}</div>
            </Field>
            <Field label={t("Review note")} span hint={t("Required when marking the record analyst verified or disputed. Explain what corroborates or contradicts it.")}>
              <textarea className="textarea" rows={4} value={note} onChange={(e) => setNote(e.target.value)} maxLength={2000} placeholder={t("e.g. Cross-checked against WHOIS record and internal asset inventory; registrar matches the suspect's known provider.")} />
            </Field>
          </div>
          <div className="row between">
            <span className="muted tiny">{t("Saved to the case file and recorded in the audit log.")}</span>
            <button className="btn primary" onClick={() => void saveReview()} disabled={savingReview || reviewClean || (reviewStatus !== "unverified" && note.trim().length < 3)}>
              <BadgeCheck size={13} />{savingReview ? t("Saving…") : t("Save review")}
            </button>
          </div>

          <div className="divider" />
          <div className="grid c2">
            <div>
              <div className="label">{t("Promoted entities")} ({promoted.length})</div>
              {promoted.length === 0 ? <div className="muted small mt-4">{t("None. Indicators stay in this record until explicitly promoted.")}</div> : (
                <div className="row wrap gap-4 mt-4">{promoted.map((id) => <Badge key={id} tone="info">{id}</Badge>)}</div>
              )}
            </div>
            <div>
              <div className="label">{t("Timeline events")} ({timelineIds.length})</div>
              {timelineIds.length === 0 ? <div className="muted small mt-4">{t("None.")}</div> : (
                <div className="row wrap gap-4 mt-4">{timelineIds.map((id) => <Badge key={id} tone="neutral">{id}</Badge>)}</div>
              )}
            </div>
          </div>
        </Panel>
      ) : null}

      {tab === "raw" ? (
        <Panel title={t("Raw intelligence record")} icon={<BookOpen size={14} />}>
          <JsonBlock data={record} maxHeight={560} />
        </Panel>
      ) : null}

      {promote ? (
        <PromoteModal
          open={!!promote} record={record} indicator={promote} cid={cid}
          existingEntityIds={promoted}
          onClose={() => setPromote(null)}
          onDone={async (entity) => {
            setPromote(null);
            toast("ok", `${entity.name} · ${t("promoted to entity")} (${entity.id})`);
            try { const c = await api.get<CaseRecord>(`/cases/${cid}`); applyCase(c); } catch (e) { handleError(e); }
          }}
        />
      ) : null}
    </>
  );
}

/* ====================================================================== promote */

const TYPE_MAP: Record<string, string> = { ip_address: "ip_address", domain: "domain", email: "email", url: "url", organization: "organization", username: "username", person: "person", phone: "phone" };

function PromoteModal({ open, record, indicator, cid, existingEntityIds, onClose, onDone }: {
  open: boolean; record: any; indicator: any; cid: string; existingEntityIds: string[];
  onClose: () => void; onDone: (entity: any) => Promise<void>;
}) {
  const { t } = useI18n();
  const [type, setType] = useState(TYPE_MAP[indicator.type] || "other");
  const [name, setName] = useState(String(indicator.value || ""));
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dupes, setDupes] = useState<any[] | null>(null);

  useEffect(() => {
    setType(TYPE_MAP[indicator.type] || "other");
    setName(String(indicator.value || ""));
    setDescription("");
    setError(null); setDupes(null);
  }, [indicator]);

  const submit = async () => {
    if (name.trim().length < 1) { setError(t("Entity name is required.")); return; }
    setBusy(true); setError(null);
    try {
      const res = await api.post<{ entity: any; case: CaseRecord }>(`/cases/${cid}/entities`, {
        type, name: name.trim(), description: description.trim() || `${t("Promoted from OSINT record")} ${record.id} (${indicator.label || indicator.type})`,
        identifiers: [{ label: indicator.label || indicator.type || "Indicator", value: String(indicator.value).slice(0, 500) }],
        attributes: { source_module: record.module, source_status: record.status, source_reliability: "unverified_osint" },
        source_intel_id: record.id,
        notes: "",
      });
      // Surface any potential-match candidates so the analyst knows duplicates may exist
      try {
        const m = await api.get<{ candidates: any[] }>(`/cases/${cid}/matches`);
        const mine = (m.candidates || []).filter((c: any) => (c.entity_a?.id === res.entity.id || c.entity_b?.id === res.entity.id || c.a_id === res.entity.id || c.b_id === res.entity.id));
        setDupes(mine);
      } catch { /* non-fatal */ }
      await onDone(res.entity);
    } catch (e: any) { setError(e?.message || "Promotion failed"); } finally { setBusy(false); }
  };

  return (
    <Modal
      open={open} title={t("Promote indicator to entity")} icon={<GitBranchPlus size={15} />} onClose={onClose} dismissable={!busy} size="wide"
      footer={<><button className="btn" onClick={onClose} disabled={busy}>{t("Cancel")}</button><button className="btn primary" onClick={() => void submit()} disabled={busy}>{busy ? t("Creating…") : t("Create entity from indicator")}</button></>}
    >
      {error ? <Banner tone="bad">{error}</Banner> : null}
      <Banner tone="info">
        {t("This creates a new entity linked to intelligence record")} <span className="mono">{record.id}</span>. {t("It will not be merged with any existing entity, even if the name or identifier looks similar. The entity starts as an unverified claim derived from OSINT.")}
      </Banner>
      <div className="form-grid">
        <Field label={t("Indicator")}>
          <div className="input mono break" style={{ color: "var(--txt-3)" }}>{indicator.type}: {indicator.value}</div>
        </Field>
        <Field label={t("Entity type")}>
          <select className="select" value={type} onChange={(e) => setType(e.target.value)}>
            {type === "other" ? <option value="other">{t("Other (choose below)")}</option> : null}
            {ENTITY_TYPES.map((et) => <option key={et} value={et}>{t(ENTITY_TYPE_LABELS[et] || et)}</option>)}
          </select>
        </Field>
        <Field label={t("Entity name")} span hint={t("Review the proposed name; it should be the identifier itself, not an inference about a person.")}>
          <input className="input" value={name} onChange={(e) => setName(e.target.value)} maxLength={200} />
        </Field>
        <Field label={t("Description")} span hint={t("Optional. Explain what the indicator represents and its caveats.")}>
          <textarea className="textarea" rows={2} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={8000} placeholder={`${t("Promoted from OSINT record")} ${record.id} · ${indicator.label || indicator.type}`} />
        </Field>
      </div>
      {record.module === "ip" || type === "ip_address" ? (
        <div className="muted tiny">{t("An IP address is technical infrastructure. Do not record a person's location from IP geolocation data.")}</div>
      ) : null}
    </Modal>
  );
}
