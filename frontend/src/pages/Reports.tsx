import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle, CheckCircle2, Download, Eye, FileJson, FileText, History, PencilLine, RefreshCw, Save, ShieldCheck,
  XCircle,
} from "lucide-react";
import { api, apiUrl, downloadFrom } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtBytes, fmtDateTime, shortHash } from "../lib/format";
import { Badge, Banner, Empty, Field, PageHead, Panel, Segmented, Spinner, Tabs } from "../components/ui";
import type { CaseRecord } from "../lib/types";
import { ReportPreview } from "./ReportPreview";

type Lang = "en" | "ar";
interface Draft {
  executive_summary: string;
  scope: string;
  methodology: string;
  limitations: string;
  conclusions: string;
  prepared_by: string;
}
const EMPTY_DRAFT: Draft = { executive_summary: "", scope: "", methodology: "", limitations: "", conclusions: "", prepared_by: "" };
const DRAFT_FIELDS: { key: keyof Draft; label: string; hint: string; placeholder: string; rows: number; max: number }[] = [
  {
    key: "executive_summary", label: "Executive summary", rows: 6, max: 12000,
    hint: "Written for a decision-maker who will read only this page. If left empty, SENTINEL generates a factual summary from the case records.",
    placeholder: "What is this case about, what is established, what is still open, and what do you recommend?",
  },
  {
    key: "scope", label: "Scope", rows: 3, max: 8000,
    hint: "What was examined and what was deliberately excluded (time period, subjects, systems, allegations not investigated). If left empty, scope is generated from the case description and objectives.",
    placeholder: "e.g. This review covers the 14 preserved devices and the domain records collected between 1 Jan and 31 Mar. It does not cover the financial accounts.",
  },
  {
    key: "methodology", label: "Methodology notes (added to the standard methodology)", rows: 3, max: 8000,
    hint: "Anything specific to this case that a reviewer should know about how the examination was performed. The standard SENTINEL methodology is always included.",
    placeholder: "e.g. Mobile images were acquired with a write-blocked ADB backup; all analysis ran on working copies.",
  },
  {
    key: "limitations", label: "Additional limitations (one per line)", rows: 3, max: 8000,
    hint: "Case-specific limits: missing records, unverified sources, time gaps, tool constraints. Standard SENTINEL limitations and fusion limitations are always appended.",
    placeholder: "e.g. The registrar did not respond to the lawful request.\nCCTV footage for 12 March was overwritten before seizure.",
  },
  {
    key: "conclusions", label: "Conclusions", rows: 6, max: 12000,
    hint: "Your reasoned interpretation of the evidence. Conclusions are labelled as analyst-authored and are kept distinct from facts and observations. Leave empty if you are not yet ready to conclude.",
    placeholder: "State only what the evidence supports, note the confidence and the main alternative explanation that remains open.",
  },
];

export function ReportsPage() {
  const { t, lang } = useI18n();
  const { activeCase, activeCaseId, applyCase, refreshCase, route, toast, handleError } = useStore();
  const cid = activeCaseId!;
  const caseData = activeCase as CaseRecord;

  const [tab, setTab] = useState("preview");
  const [previewLang, setPreviewLang] = useState<Lang>(lang === "ar" ? "ar" : "en");
  const [exportLang, setExportLang] = useState<Lang>(lang === "ar" ? "ar" : "en");
  const [report, setReport] = useState<any | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [reloadKey, setReloadKey] = useState(0);
  const [draft, setDraft] = useState<Draft>(EMPTY_DRAFT);
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);
  const [exporting, setExporting] = useState<string | null>(null);

  // load draft when the case changes
  useEffect(() => {
    const d = (caseData?.report_draft || {}) as Partial<Draft>;
    setDraft({
      executive_summary: d.executive_summary || "", scope: d.scope || "", methodology: d.methodology || "",
      limitations: d.limitations || "", conclusions: d.conclusions || "", prepared_by: d.prepared_by || "",
    });
    setDirty(false); setSaveError(null); setReport(null); setLoadError(null);
    setPreviewLang(lang === "ar" ? "ar" : "en"); setExportLang(lang === "ar" ? "ar" : "en");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cid]);

  const loadPreview = useCallback(async () => {
    setLoading(true); setLoadError(null);
    try {
      const res = await api.get<any>(`/cases/${cid}/reports/preview?lang=${previewLang}`);
      setReport(res);
    } catch (e: any) { setLoadError(e?.message || "Failed to build report preview"); }
    finally { setLoading(false); }
  }, [cid, previewLang]);

  useEffect(() => { void loadPreview(); }, [loadPreview, reloadKey]);

  // deep link: #/reports?tab=draft
  useEffect(() => {
    const m = /[?&]tab=([a-z]+)/.exec(route);
    if (m) {
      const v = m[1];
      if (["preview", "draft", "history"].includes(v)) setTab(v);
    }
  }, [route]);

  const setField = (key: keyof Draft, value: string) => { setDraft((d) => ({ ...d, [key]: value })); setDirty(true); };

  const saveDraft = async () => {
    setSaving(true); setSaveError(null);
    try {
      const res = await api.put<{ draft: any; case: CaseRecord }>(`/cases/${cid}/reports/draft`, {
        executive_summary: draft.executive_summary, scope: draft.scope, methodology: draft.methodology,
        limitations: draft.limitations, conclusions: draft.conclusions, prepared_by: draft.prepared_by.trim() || "Local Analyst",
      });
      applyCase(res.case);
      setDirty(false);
      setReloadKey((k) => k + 1);
      toast("ok", t("Report draft saved — preview regenerated with your narrative"));
    } catch (e: any) { setSaveError(e?.message || "Failed to save draft"); } finally { setSaving(false); }
  };

  const exportReport = async (format: "pdf" | "json") => {
    setExporting(format);
    try {
      await downloadFrom(`/cases/${cid}/reports/export?format=${format}&lang=${exportLang}`, `${cid}_report_${exportLang}.${format}`);
      toast("ok", `${t("Report exported")} · ${format.toUpperCase()} · ${exportLang === "ar" ? t("Arabic") : t("English")}`);
      await refreshCase();
      setTab("history");
    } catch (e) { handleError(e); } finally { setExporting(null); }
  };

  const openInline = async () => {
    setExporting("open");
    try {
      const w = window.open(apiUrl(`/cases/${cid}/reports/export?format=pdf&lang=${exportLang}&inline=true`), "_blank", "noopener,noreferrer");
      if (!w) { toast("warn", t("The browser blocked the new tab. Allow pop-ups for this page or use Export PDF instead.")); }
      else {
        toast("ok", t("Opening PDF in a new tab (also recorded in export history)"));
        window.setTimeout(() => { void refreshCase(); }, 1200);
      }
    } catch (e) { handleError(e); } finally { setExporting(null); }
  };

  const reports: any[] = useMemo(() => [...(caseData?.reports || [])].reverse(), [caseData?.reports]);

  const readiness = useMemo(() => {
    const evidence = caseData?.evidence || [];
    const verified = evidence.filter((e: any) => e.integrity_status === "verified").length;
    const intel = caseData?.intelligence || [];
    const reviewed = intel.filter((r: any) => (r.analyst_review?.verification_status || "unverified") === "analyst_verified").length;
    const disputed = intel.filter((r: any) => (r.analyst_review?.verification_status || "unverified") === "disputed").length;
    const hyps = caseData?.hypotheses || [];
    return {
      evidence: evidence.length, verified, intel: intel.length, reviewed, disputed,
      entities: (caseData?.entities || []).length, relationships: (caseData?.relationships || []).length,
      events: (caseData?.timeline || []).length, fusion: !!caseData?.fusion, hyps: hyps.length,
      notes: (caseData?.notes || []).length, findings: (caseData?.manual_findings || []).length,
      openQuestions: (caseData?.questions || []).filter((q: any) => (q.status || "open") !== "resolved").length,
    };
  }, [caseData]);

  const hasDraftText = !!(draft.executive_summary.trim() || draft.scope.trim() || draft.methodology.trim() || draft.limitations.trim() || draft.conclusions.trim());

  return (
    <div className="page" style={{ maxWidth: "none" }}>
      <PageHead
        title="Reporting Center"
        sub={t("Assemble an investigation report from the case file. Every figure is computed from stored records; auto-generated sections are labelled as such, and your narrative is labelled analyst-authored. Facts, observations, hypotheses and conclusions are kept distinct and a reading legend is always included.")}
        actions={
          <>
            <button className="btn" onClick={() => { void refreshCase(); setReloadKey((k) => k + 1); }}><RefreshCw size={13} />{t("Refresh")}</button>
            <button className="btn" onClick={() => void exportReport("json")} disabled={exporting !== null}><FileJson size={13} />{exporting === "json" ? t("Exporting…") : t("Export JSON")}</button>
            <button className="btn primary" onClick={() => void exportReport("pdf")} disabled={exporting !== null}><FileText size={13} />{exporting === "pdf" ? t("Exporting…") : t("Export PDF")}</button>
          </>
        }
      />

      <div className="grid c6">
        <div className="metric info"><div className="metric-label"><FileText size={12} />{t("Evidence items")}</div><div className="metric-value">{readiness.evidence}</div><div className="metric-sub">{readiness.verified} {t("integrity verified")}</div></div>
        <div className={`metric ${readiness.evidence && readiness.verified < readiness.evidence ? "warn" : ""}`}><div className="metric-label"><ShieldCheck size={12} />{t("OSINT reviewed")}</div><div className="metric-value">{readiness.reviewed}<small>/ {readiness.intel}</small></div><div className="metric-sub">{readiness.disputed} {t("disputed")}</div></div>
        <div className="metric"><div className="metric-label">{t("Entities / links")}</div><div className="metric-value">{readiness.entities}<small>/ {readiness.relationships}</small></div><div className="metric-sub">{readiness.fusion ? t("fusion run available") : t("fusion not run")}</div></div>
        <div className="metric"><div className="metric-label">{t("Timeline events")}</div><div className="metric-value">{readiness.events}</div><div className="metric-sub">{readiness.notes} {t("notes")} · {readiness.findings} {t("findings")}</div></div>
        <div className="metric"><div className="metric-label">{t("Hypotheses")}</div><div className="metric-value">{readiness.hyps}</div><div className="metric-sub">{readiness.openQuestions} {t("open question(s)")}</div></div>
        <div className="metric ok"><div className="metric-label"><History size={12} />{t("Exports recorded")}</div><div className="metric-value">{reports.length}</div><div className="metric-sub">{t("each export is hashed & audited")}</div></div>
      </div>

      <div className="grid side-wide">
        <section className="card" style={{ minWidth: 0 }}>
          <div className="no-print" style={{ padding: "6px 10px 0", borderBottom: "1px solid var(--line)", display: "flex", flexWrap: "wrap", gap: 8, alignItems: "center" }}>
            <Tabs
              value={tab} onChange={(id) => { setTab(id); if (id === "preview" && !dirty) setReloadKey((k) => k + 1); }}
              tabs={[
                { id: "preview", label: "Preview", icon: <Eye size={13} /> },
                { id: "draft", label: "Narrative draft", icon: <PencilLine size={13} /> },
                { id: "history", label: "Export history", icon: <History size={13} />, count: reports.length },
              ]}
            />
          </div>

          {tab === "preview" ? (
            <div>
              <div className="row wrap no-print" style={{ padding: "9px 12px", gap: 8, alignItems: "center", borderBottom: "1px solid var(--line)" }}>
                <span className="label">{t("Preview language")}</span>
                <Segmented<Lang> value={previewLang} onChange={setPreviewLang} options={[{ value: "en", label: "English" }, { value: "ar", label: "العربية" }]} />
                {report ? (
                  <span className="muted tiny row wrap" style={{ gap: 8 }}>
                    <span className="mono">{report.report_id}</span>
                    <span>· {fmtDateTime(report.generated_at)}</span>
                    <span>· {report.language === "ar" ? t("Arabic layout (RTL)") : t("English layout (LTR)")}</span>
                  </span>
                ) : null}
                <button className="btn sm" style={{ marginInlineStart: "auto" }} onClick={() => setReloadKey((k) => k + 1)} disabled={loading}><RefreshCw size={12} />{t("Rebuild preview")}</button>
              </div>
              {dirty ? <div className="no-print" style={{ padding: "8px 12px 0" }}><Banner tone="warn" icon={<AlertTriangle size={14} />}>{t("You have unsaved narrative changes. Save the draft to include them in the preview and in exports.")}</Banner></div> : null}
              {loading && !report ? <div className="loading"><Spinner /> {t("Building report from case records…")}</div> : null}
              {loadError ? <div style={{ padding: 12 }}><Banner tone="bad"><XCircle size={13} /> {loadError}</Banner></div> : null}
              {report ? (
                <div className="report-scroll" style={{ padding: 14, maxHeight: "calc(100vh - 300px)", overflowY: "auto", opacity: loading ? 0.55 : 1, transition: "opacity 0.15s" }}>
                  <ReportPreview report={report} />
                </div>
              ) : null}
              {!loading && !report && !loadError ? <Empty icon={<FileText size={28} />} title={t("Preview unavailable")} /> : null}
            </div>
          ) : null}

          {tab === "draft" ? (
            <div style={{ padding: 14, display: "flex", flexDirection: "column", gap: 12, maxHeight: "calc(100vh - 250px)", overflowY: "auto" }}>
              <Banner tone="info" icon={<PencilLine size={14} />}>
                {t("Sections left empty are filled automatically from the case records and clearly labelled as auto-generated. Text you write here is labelled as analyst-authored. Premature conclusions are the most common reporting error — describe what the evidence supports and what remains uncertain.")}
              </Banner>
              {!hasDraftText ? (
                <Banner tone="neutral" icon={<AlertTriangle size={14} />}>{t("The case has no saved narrative draft; the preview currently uses the auto-generated narrative for every section.")}</Banner>
              ) : null}
              {saveError ? <Banner tone="bad"><XCircle size={13} /> {saveError}</Banner> : null}
              {DRAFT_FIELDS.map((f) => (
                <Field key={f.key} label={<>{t(f.label)} <span className="muted mono" style={{ fontWeight: 400 }}>{draft[f.key].length.toLocaleString()}/{f.max.toLocaleString()}</span></>} hint={t(f.hint)}>
                  <textarea className="textarea" rows={f.rows} maxLength={f.max} value={draft[f.key]} placeholder={t(f.placeholder)} onChange={(e) => setField(f.key, e.target.value)} />
                </Field>
              ))}
              <Field label={t("Prepared by")} hint={t("Shown on the report cover. Defaults to the case analyst or 'Local Analyst'.")}>
                <input className="input" style={{ maxWidth: 320 }} value={draft.prepared_by} maxLength={160} onChange={(e) => setField("prepared_by", e.target.value)} placeholder={caseData?.analyst || "Local Analyst"} />
              </Field>
              <div className="row wrap" style={{ borderTop: "1px solid var(--line)", paddingTop: 12 }}>
                <button className="btn primary" onClick={() => void saveDraft()} disabled={saving || !dirty}><Save size={13} />{saving ? t("Saving draft…") : t("Save draft")}</button>
                <button
                  className="btn" onClick={() => {
                    const d = (caseData?.report_draft || {}) as Partial<Draft>;
                    setDraft({ executive_summary: d.executive_summary || "", scope: d.scope || "", methodology: d.methodology || "", limitations: d.limitations || "", conclusions: d.conclusions || "", prepared_by: d.prepared_by || "" });
                    setDirty(false); setSaveError(null);
                  }} disabled={saving || !dirty}
                >
                  {t("Discard changes")}
                </button>
                {dirty ? <Badge tone="warn">{t("Unsaved changes")}</Badge> : (caseData?.report_draft?.updated_at ? <span className="muted tiny">{t("Saved")} {fmtDateTime(caseData.report_draft.updated_at)}</span> : null)}
                {draft.conclusions.trim() && draft.conclusions.trim().length < 40 ? <span className="muted tiny">{t("Tip: a conclusion shorter than 40 characters is usually too terse for a reviewer.")}</span> : null}
              </div>
            </div>
          ) : null}

          {tab === "history" ? (
            <div style={{ padding: 12, maxHeight: "calc(100vh - 250px)", overflowY: "auto" }}>
              {reports.length === 0 ? (
                <Empty icon={<History size={26} />} title={t("No reports exported yet")}>
                  {t("Every PDF or JSON export is recorded here with its language, size, SHA-256 hash and generation time, and the export is written to the audit log. Use the Export buttons or preview the PDF in a new tab.")}
                </Empty>
              ) : (
                <div className="table-wrap">
                  <table className="tbl compact">
                    <thead>
                      <tr>
                        <th>{t("Report")}</th><th>{t("Format")}</th><th>{t("Language")}</th><th>{t("Generated")}</th><th className="num">{t("Size")}</th><th>SHA-256</th><th>{t("Prepared by")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {reports.map((r) => (
                        <tr key={`${r.id}-${r.generated_at}`}>
                          <td><span className="mono tiny">{r.id}</span><div className="muted tiny break">{r.filename}</div></td>
                          <td><Badge tone={r.format === "pdf" ? "accent" : "info"}>{String(r.format || "").toUpperCase()}</Badge></td>
                          <td>{r.language === "ar" ? t("Arabic") : t("English")}</td>
                          <td className="nowrap">{fmtDateTime(r.generated_at)}</td>
                          <td className="num nowrap">{fmtBytes(r.size)}</td>
                          <td><span className="mono tiny" title={r.sha256}>{shortHash(r.sha256, 10, 6)}</span></td>
                          <td>{r.prepared_by || "—"}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <div className="muted tiny mt-8">{t("Export records are metadata only; the report content is regenerated from the case file at export time. Export again to obtain a new copy — the SHA-256 of the new export may differ if the case records changed.")}</div>
                </div>
              )}
            </div>
          ) : null}
        </section>

        <aside className="col gap-12 no-print" style={{ gap: 12 }}>
          <Panel title={t("Export")} icon={<Download size={14} />}>
            <div className="col gap-10" style={{ gap: 10 }}>
              <Field label={t("Export language")} hint={t("English exports are left-to-right; Arabic exports are right-to-left and use an Arabic-capable embedded font in the PDF.")}>
                <Segmented<Lang> value={exportLang} onChange={setExportLang} options={[{ value: "en", label: "English" }, { value: "ar", label: "العربية" }]} />
              </Field>
              <div className="row wrap">
                <button className="btn primary" onClick={() => void exportReport("pdf")} disabled={exporting !== null}><FileText size={13} />{exporting === "pdf" ? t("Exporting…") : t("Export PDF")}</button>
                <button className="btn" onClick={() => void exportReport("json")} disabled={exporting !== null}><FileJson size={13} />{exporting === "json" ? t("Exporting…") : t("Export JSON")}</button>
              </div>
              <button className="btn" onClick={() => void openInline()} disabled={exporting !== null}><Eye size={13} />{exporting === "open" ? t("Opening…") : t("Preview PDF in new tab")}</button>
              <div className="muted tiny">
                {t("The exported PDF and JSON are produced from the saved draft and current case records. The response carries the report ID and its SHA-256 in headers, and the export is appended to the case export history and the audit log.")}
              </div>
              {dirty ? <Banner tone="warn" icon={<AlertTriangle size={14} />}>{t("Your narrative edits are not saved. Export uses the last saved draft. Go to Narrative draft and press Save draft first.")}</Banner> : null}
            </div>
          </Panel>

          <Panel title={t("What goes into the report")} icon={<ShieldCheck size={14} />} flush>
            <div style={{ padding: "4px 12px 10px" }}>
              <div className="stat-row"><span className="k">{t("Case summary & objectives")}</span><span className="v"><CheckCircle2 size={12} color="var(--ok)" /></span></div>
              <div className="stat-row"><span className="k">{t("Evidence inventory & hashes")}</span><span className="v">{readiness.evidence}</span></div>
              <div className="stat-row"><span className="k">{t("Sources & OSINT provenance")}</span><span className="v">{readiness.intel}</span></div>
              <div className="stat-row"><span className="k">{t("Entities & relationships")}</span><span className="v">{readiness.entities} / {readiness.relationships}</span></div>
              <div className="stat-row"><span className="k">{t("Timeline events")}</span><span className="v">{readiness.events}</span></div>
              <div className="stat-row"><span className="k">{t("Analyst findings")}</span><span className="v">{readiness.findings}</span></div>
              <div className="stat-row"><span className="k">{t("Fusion findings")}</span><span className="v">{readiness.fusion ? (caseData?.fusion?.findings || []).length : "—"}</span></div>
              <div className="stat-row"><span className="k">{t("Hypotheses & gaps")}</span><span className="v">{readiness.hyps}</span></div>
              <div className="stat-row"><span className="k">{t("Confidence assessment")}</span><span className="v"><CheckCircle2 size={12} color="var(--ok)" /></span></div>
              <div className="stat-row"><span className="k">{t("Reading legend (facts / obs / hyp / concl)")}</span><span className="v"><CheckCircle2 size={12} color="var(--ok)" /></span></div>
            </div>
            <div className="card-foot">
              {t("The report contains only records stored in this case file. Nothing is fetched from the internet during report generation.")}
            </div>
          </Panel>

          <Panel title={t("Review before export")} icon={<AlertTriangle size={14} />}>
            <div className="col gap-4" style={{ gap: 5 }}>
              {readiness.evidence > readiness.verified ? (
                <div className="small" style={{ color: "var(--warn)" }}>{t("Some evidence has not passed an integrity verification. Run Verify all in the Evidence Vault before issuing the report.")}</div>
              ) : null}
              {readiness.intel > readiness.reviewed ? (
                <div className="small" style={{ color: "var(--warn)" }}>{t("Some OSINT records are not marked analyst-verified. They appear in the report labelled as unverified or disputed.")}</div>
              ) : null}
              {!readiness.fusion && readiness.evidence + readiness.intel > 0 ? (
                <div className="small" style={{ color: "var(--warn)" }}>{t("Intelligence fusion has not been run on this case, so the report has no fusion findings.")}</div>
              ) : null}
              {readiness.openQuestions > 0 ? (
                <div className="small" style={{ color: "var(--warn)" }}>{t("Open questions remain; they are listed in the gaps section.")}</div>
              ) : null}
              {!draft.conclusions.trim() && !caseData?.report_draft?.conclusions ? (
                <div className="small" style={{ color: "var(--warn)" }}>{t("No analyst conclusion is recorded; the report will state that explicitly.")}</div>
              ) : null}
              {readiness.evidence <= readiness.verified && readiness.intel <= readiness.reviewed && readiness.fusion && !readiness.openQuestions && (draft.conclusions.trim() || caseData?.report_draft?.conclusions) ? (
                <div className="small row" style={{ gap: 6, color: "var(--ok)" }}><CheckCircle2 size={13} />{t("No outstanding checklist warnings.")}</div>
              ) : null}
              <div className="muted tiny mt-4">{t("Warnings are advisory. The report records the true state of the case file either way.")}</div>
            </div>
          </Panel>
        </aside>
      </div>
    </div>
  );
}
