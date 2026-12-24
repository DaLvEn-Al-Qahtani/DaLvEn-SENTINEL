import type { ReactNode } from "react";
import { Badge } from "../components/ui";
import { fmtBytes, fmtDateTime, shortHash } from "../lib/format";

/**
 * Renders an exported-style SENTINEL report returned by GET /reports/preview.
 * Section headings follow the report language (EN/AR), not the UI language, so the
 * on-screen preview matches the PDF/JSON that will be exported in that language.
 */
export function ReportPreview({ report }: { report: any }) {
  const isAr = report.language === "ar";
  const L = (en: string, ar: string) => (isAr ? ar : en);
  const rr = (en: string | undefined | null, ar: string | undefined | null) => (isAr ? ar || en || "" : en || ar || "");
  const c = report.case || {};
  const findings = report.findings || {};
  const gaps = report.gaps || {};
  const conf = report.confidence_assessment || {};
  const sources = report.sources || {};
  const none = (text?: string) => <p className="muted">{text || L("None recorded.", "لا توجد سجلات.")}</p>;

  return (
    <div className="report-paper" dir={isAr ? "rtl" : "ltr"} lang={isAr ? "ar" : "en"}>
      {/* ---------------- cover ---------------- */}
      <div className="row between wrap" style={{ gap: 8 }}>
        <div className="mono tiny muted">{L("DA LVEN SENTINEL · INVESTIGATION REPORT", "دالڤن سنتينل · تقرير تحقيق")}</div>
        <Badge tone="bad">{report.classification}</Badge>
      </div>
      <h2 style={{ marginTop: 8 }}>{c.title || report.case_id}</h2>
      {c.description ? <div className="muted small pre-wrap">{c.description}</div> : null}
      <dl className="kv tight mt-12" style={{ maxWidth: 720 }}>
        <dt>{L("Case ID", "معرّف القضية")}</dt><dd className="mono">{c.id}</dd>
        <dt>{L("Report ID", "معرّف التقرير")}</dt><dd className="mono">{report.report_id}</dd>
        <dt>{L("Generated", "تاريخ الإنشاء")}</dt><dd>{fmtDateTime(report.generated_at)}</dd>
        <dt>{L("Prepared by", "أعدّه")}</dt><dd>{report.prepared_by}</dd>
        <dt>{L("Case status / priority", "حالة القضية / الأولوية")}</dt><dd>{String(c.status || "—").replace("_", " ")} · {String(c.priority || "—")}</dd>
        {c.closed_at ? <><dt>{L("Closed", "أُغلقت")}</dt><dd>{fmtDateTime(c.closed_at)}</dd></> : null}
        <dt>{L("Language", "اللغة")}</dt><dd>{isAr ? "العربية" : "English"}</dd>
      </dl>
      {c.closure_summary ? <p style={{ marginTop: 8 }}><b>{L("Closure summary", "ملخص الإغلاق")}:</b> {c.closure_summary}</p> : null}

      {/* ---------------- narrative ---------------- */}
      <Section title={L("1. Executive Summary", "1. الملخص التنفيذي")} note={rr(report.executive_summary?.classification, report.executive_summary?.classification_ar)}>
        <p className="pre-wrap">{report.executive_summary?.text || "—"}</p>
      </Section>

      <Section title={L("2. Scope", "2. النطاق")} note={rr(report.scope?.classification, report.scope?.classification_ar)}>
        <p className="pre-wrap">{report.scope?.text || "—"}</p>
      </Section>

      <Section title={L("3. Methodology", "3. المنهجية")}>
        <ul className="report-list">
          {(report.methodology || []).map((m: string, i: number) => <li key={i}><span className="pre-wrap">{m}</span></li>)}
        </ul>
      </Section>

      <Section title={L("4. Limitations", "4. القيود")}>
        <ul className="report-list">
          {(report.limitations || []).map((m: string, i: number) => <li key={i}><span className="pre-wrap">{m}</span></li>)}
        </ul>
      </Section>

      {/* ---------------- evidence inventory ---------------- */}
      <Section title={`${L("5. Evidence Inventory", "5. جرد الأدلة")} (${(report.evidence_inventory || []).length})`}>
        {(report.evidence_inventory || []).length === 0 ? none(L("No evidence has been registered in this case.", "لم يُسجَّل أي دليل في هذه القضية.")) : (
          <div className="table-wrap">
            <table className="tbl compact">
              <thead>
                <tr>
                  <th>{L("ID / File", "المعرّف / الملف")}</th>
                  <th>{L("Class", "التصنيف")}</th>
                  <th>{L("Size", "الحجم")}</th>
                  <th>SHA-256</th>
                  <th>{L("Integrity", "السلامة")}</th>
                  <th>{L("Acquisition", "الحيازة")}</th>
                  <th>{L("Analyses", "التحليلات")}</th>
                  <th className="num">{L("Custody", "العهدة")}</th>
                </tr>
              </thead>
              <tbody>
                {(report.evidence_inventory || []).map((ev: any) => (
                  <tr key={ev.id}>
                    <td><div className="mono tiny">{ev.id}</div><div className="break">{ev.filename}</div>{ev.tags?.length ? <div className="muted tiny">{ev.tags.join(", ")}</div> : null}</td>
                    <td>{ev.classification}</td>
                    <td className="nowrap">{ev.size_human || fmtBytes(ev.size)}</td>
                    <td><span className="mono tiny break" title={ev.sha256}>{shortHash(ev.sha256, 10, 6)}</span></td>
                    <td>{ev.integrity_status}{ev.verified_at ? <div className="muted tiny">{fmtDateTime(ev.verified_at)}</div> : null}</td>
                    <td>{ev.acquired_at ? fmtDateTime(ev.acquired_at) : "—"}<div className="muted tiny">{ev.acquired_by || ""}{ev.source ? ` · ${ev.source}` : ""}</div></td>
                    <td>{(ev.analyses || []).length ? (ev.analyses || []).join(", ") : "—"}</td>
                    <td className="num">{ev.custody_events}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      {/* ---------------- sources ---------------- */}
      <Section title={L("6. Sources & Intelligence", "6. المصادر والمعلومات")}>
        <h4 className="report-sub">{L("Evidence sources", "مصادر الأدلة")} ({(sources.evidence_sources || []).length})</h4>
        {(sources.evidence_sources || []).length === 0 ? none() : (
          <div className="table-wrap">
            <table className="tbl compact">
              <thead><tr><th>{L("Evidence", "الدليل")}</th><th>{L("Source", "المصدر")}</th><th>{L("Acquired from", "حُصل عليه من")}</th><th>{L("Acquired by / at", "حُصل عليه بواسطة / بتاريخ")}</th><th>SHA-256</th></tr></thead>
              <tbody>
                {(sources.evidence_sources || []).map((s: any) => (
                  <tr key={s.evidence_id}>
                    <td><span className="mono tiny">{s.evidence_id}</span><div className="break">{s.filename}</div></td>
                    <td>{s.source || "—"}</td><td>{s.acquired_from || "—"}</td>
                    <td>{s.acquired_by || "—"}<div className="muted tiny">{s.acquired_at ? fmtDateTime(s.acquired_at) : ""}</div></td>
                    <td><span className="mono tiny" title={s.sha256}>{shortHash(s.sha256, 8, 6)}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <h4 className="report-sub">{L("OSINT / open-source collection results", "نتائج الجمع من المصادر المفتوحة")} ({(sources.intelligence_sources || []).length})</h4>
        {(sources.intelligence_sources || []).length === 0 ? none(L("No OSINT records were collected for this case.", "لم تُجمع سجلات استخبارات مفتوحة لهذه القضية.")) : (
          <div className="table-wrap">
            <table className="tbl compact">
              <thead>
                <tr>
                  <th>{L("Record / Target", "السجل / الهدف")}</th><th>{L("Module", "الوحدة")}</th><th>{L("Provider", "المزوّد")}</th>
                  <th>{L("Status", "الحالة")}</th><th>{L("Reliability", "الموثوقية")}</th><th>{L("Confidence", "الثقة")}</th>
                  <th>{L("Analyst review", "مراجعة المحلل")}</th><th>{L("Summary / Source", "الملخص / المصدر")}</th>
                </tr>
              </thead>
              <tbody>
                {(sources.intelligence_sources || []).map((s: any, i: number) => (
                  <tr key={`${s.record_id}-${i}`}>
                    <td><span className="mono tiny">{s.record_id}</span><div className="break">{s.target}</div><div className="muted tiny">{s.collected_at ? fmtDateTime(s.collected_at) : ""}</div></td>
                    <td>{s.module}</td><td className="break">{s.provider}</td>
                    <td>{s.status}{s.error ? <div className="muted tiny break">{s.error}</div> : null}</td>
                    <td>{s.reliability}{s.confidence != null ? <div className="muted tiny">{s.confidence}%</div> : null}</td>
                    <td>{s.verification_status}{s.review_note ? <div className="muted tiny break">{s.review_note}</div> : null}</td>
                    <td className="break">{s.summary}{s.source_url ? <div className="mono tiny muted break" dir="ltr">{s.source_url}</div> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="muted tiny" style={{ marginTop: 6 }}>{L("Analyst notes in case file", "ملاحظات المحلل في ملف القضية")}: {sources.notes_count ?? 0} · {L("Manual findings", "نتائج المحلل")}: {sources.manual_findings_count ?? 0}</p>
      </Section>

      {/* ---------------- entities & relationships ---------------- */}
      <Section title={`${L("7. Entities & Relationships", "7. الكيانات والعلاقات")} (${(report.entities || []).length} / ${(report.relationships || []).length})`}>
        <h4 className="report-sub">{L("Entities", "الكيانات")}</h4>
        {(report.entities || []).length === 0 ? none() : (
          <div className="table-wrap">
            <table className="tbl compact">
              <thead><tr><th>{L("Entity", "الكيان")}</th><th>{L("Type", "النوع")}</th><th>{L("Identifiers", "المعرّفات")}</th><th>{L("Layers", "الطبقات")}</th><th className="num">{L("Links", "الروابط")}</th><th className="num">{L("Degree", "الدرجة")}</th></tr></thead>
              <tbody>
                {(report.entities || []).map((e: any) => (
                  <tr key={e.id}>
                    <td><div className="strong break">{e.name}</div><span className="mono tiny muted">{e.id}</span>{e.aliases?.length ? <div className="muted tiny">{L("Aliases", "الأسماء المستعارة")}: {e.aliases.join(", ")}</div> : null}</td>
                    <td>{e.type}</td>
                    <td>{(e.identifiers || []).length ? (e.identifiers as string[]).map((x, i) => <div key={i} className="tiny break mono" dir="ltr">{x}</div>) : "—"}</td>
                    <td>{(e.layers || []).join(", ") || "—"}</td>
                    <td className="num">{(e.evidence_ids || []).length}</td>
                    <td className="num">{e.degree}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <h4 className="report-sub">{L("Relationships", "العلاقات")}</h4>
        {(report.relationships || []).length === 0 ? none() : (
          <div className="table-wrap">
            <table className="tbl compact">
              <thead><tr><th>{L("Source → Target", "المصدر ← الهدف")}</th><th>{L("Relationship", "العلاقة")}</th><th>{L("Type / Strength", "النوع / القوة")}</th><th>{L("Basis", "الأساس")}</th><th>{L("Evidence", "الأدلة")}</th></tr></thead>
              <tbody>
                {(report.relationships || []).map((r: any) => (
                  <tr key={r.id}>
                    <td><div className="strong break">{r.source_name}</div><div className="muted tiny">→</div><div className="strong break">{r.target_name}</div></td>
                    <td>{r.label}<div className="muted tiny">{r.layer}</div></td>
                    <td>{r.relation_type}<div className="muted tiny">{L("strength", "القوة")} {r.strength}/5</div></td>
                    <td className="break">{r.source_description}{r.source_intel_id ? <div className="mono tiny muted">{r.source_intel_id}</div> : null}</td>
                    <td>{(r.evidence_names || []).length ? (r.evidence_names as string[]).map((n, i) => <div key={i} className="tiny break">{n}</div>) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      {/* ---------------- timeline ---------------- */}
      <Section title={`${L("8. Timeline", "8. الخط الزمني")} (${(report.timeline || []).length})`}>
        {(report.timeline || []).length === 0 ? none(L("No timeline events recorded.", "لم تُسجَّل أحداث في الخط الزمني.")) : (
          <div className="table-wrap">
            <table className="tbl compact">
              <thead><tr><th>{L("Event time", "وقت الحدث")}</th><th>{L("Event", "الحدث")}</th><th>{L("Certainty", "الدقة")}</th><th>{L("Source", "المصدر")}</th><th>{L("Collected", "وقت الجمع")}</th><th>{L("Related", "مرتبط بـ")}</th></tr></thead>
              <tbody>
                {(report.timeline || []).map((e: any) => (
                  <tr key={e.id}>
                    <td className="nowrap">{fmtDateTime(e.event_time)}{e.event_time_end ? <div className="muted tiny">→ {fmtDateTime(e.event_time_end)}</div> : null}</td>
                    <td><div className="strong break">{e.title}</div><span className="mono tiny muted">{e.id}</span>{e.description ? <div className="tiny dim break">{e.description}</div> : null}</td>
                    <td>{e.certainty}</td>
                    <td>{e.source_type}<div className="muted tiny">{e.source_label}</div></td>
                    <td className="nowrap">{e.collection_at ? fmtDateTime(e.collection_at) : "—"}</td>
                    <td>{(e.entity_names || []).length ? <div className="tiny">{e.entity_names.join(", ")}</div> : null}{(e.evidence_ids || []).length ? <div className="mono tiny muted">{(e.evidence_ids || []).join(", ")}</div> : null}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Section>

      {/* ---------------- findings ---------------- */}
      <Section title={`${L("9. Findings", "9. النتائج")} (${(findings.analyst_findings || []).length} ${L("analyst", "للمحلل")} · ${(findings.fusion_findings || []).length} ${L("fusion", "لدمج المعلومات")})`}>
        <h4 className="report-sub">{L("Analyst findings (facts, observations, conclusions)", "نتائج المحلل (وقائع، ملاحظات، استنتاجات)")}</h4>
        {(findings.analyst_findings || []).length === 0 ? none() : (findings.analyst_findings as any[]).map((f) => (
          <div key={f.id} className="report-item">
            <div className="row wrap" style={{ gap: 6 }}>
              <Badge tone={f.finding_type === "fact" ? "ok" : f.finding_type === "conclusion" ? "info" : "warn"}>{f.finding_type}</Badge>
              <Badge tone="neutral">{L("confidence", "الثقة")} {f.confidence}%</Badge>
              <span className="mono tiny muted">{f.id}</span>
            </div>
            <div className="strong" style={{ marginTop: 3 }}>{f.title}</div>
            <div className="small dim pre-wrap">{f.description}</div>
            {(f.evidence_ids || []).length ? <div className="mono tiny muted">{L("Evidence", "الأدلة")}: {(f.evidence_ids || []).join(", ")}</div> : null}
          </div>
        ))}

        <h4 className="report-sub">{L("Fusion findings", "نتائج دمج المعلومات")}{findings.fusion_run ? ` · ${findings.fusion_run.run_id} · ${fmtDateTime(findings.fusion_run.generated_at)}` : ""}</h4>
        {(findings.fusion_findings || []).length === 0 ? none(L("Fusion has not been run on this case.", "لم يُشغَّل دمج المعلومات على هذه القضية.")) : (findings.fusion_findings as any[]).map((f) => (
          <div key={f.id} className="report-item">
            <div className="row wrap" style={{ gap: 6 }}>
              <Badge tone={f.category === "confirmed" ? "ok" : f.category === "conflicting" ? "bad" : f.category === "missing" ? "warn" : "info"}>{f.category}</Badge>
              <Badge tone="neutral">{L("rule confidence", "ثقة القاعدة")} {f.confidence}%</Badge>
              {f.promoted ? <Badge tone="ok">{L("promoted", "مُرقّى")} · {f.promoted_relationship_id}</Badge> : null}
              <span className="mono tiny muted">{f.id}</span>
            </div>
            <div className="strong" style={{ marginTop: 3 }}>{f.title}</div>
            <div className="small dim pre-wrap">{f.detail}</div>
            {f.caveat ? <div className="tiny" style={{ color: "var(--warn)" }}>{f.caveat}</div> : null}
            <div className="tiny muted">{L("References", "المراجع")}: {L("evidence", "أدلة")} {(f.evidence_ids || []).length} · {L("entities", "كيانات")} {(f.entity_ids || []).length} · OSINT {(f.intel_ids || []).length} · {L("events", "أحداث")} {(f.timeline_event_ids || []).length}</div>
          </div>
        ))}
      </Section>

      {/* ---------------- hypotheses ---------------- */}
      <Section title={`${L("10. Hypotheses & Competing Explanations", "10. الفرضيات والتفسيرات المنافسة")} (${(report.hypotheses || []).length})`}>
        {(report.hypotheses || []).length === 0 ? none(L("No hypotheses recorded.", "لم تُسجَّل فرضيات.")) : (report.hypotheses as any[]).map((h) => (
          <div key={h.id} className="report-item">
            <div className="row wrap" style={{ gap: 6 }}>
              <Badge tone={h.status === "supported" ? "ok" : h.status === "contested" ? "warn" : h.status === "refuted" ? "bad" : "neutral"}>{h.status}</Badge>
              <Badge tone="neutral">{L("confidence", "الثقة")} {h.confidence}%</Badge>
              <span className="mono tiny muted">{h.id}</span>
            </div>
            <div className="strong" style={{ marginTop: 3 }}>{h.title}</div>
            {h.description ? <div className="small dim pre-wrap">{h.description}</div> : null}
            {h.confidence_justification ? <div className="small"><b>{L("Justification", "المبرر")}:</b> {h.confidence_justification}</div> : null}
            {h.alternative_explanation ? <div className="small"><b>{L("Alternative explanation", "التفسير البديل")}:</b> {h.alternative_explanation}</div> : null}
            <div className="row wrap" style={{ gap: 5, marginTop: 4 }}>
              {(h.supporting || []).map((e: any) => <Badge key={e.id} tone="ok">+ {e.ref_label || e.ref_id} ({e.weight})</Badge>)}
              {(h.contradicting || []).map((e: any) => <Badge key={e.id} tone="bad">− {e.ref_label || e.ref_id} ({e.weight})</Badge>)}
            </div>
            {(h.gaps || []).length ? <div className="tiny muted">{L("Gaps", "الفجوات")}: {(h.gaps || []).join(" · ")}</div> : null}
          </div>
        ))}
      </Section>

      {/* ---------------- gaps ---------------- */}
      <Section title={L("11. Gaps & Open Questions", "11. الفجوات والأسئلة المفتوحة")}>
        <div className="report-cols">
          <div>
            <h4 className="report-sub">{L("Open questions", "أسئلة مفتوحة")} ({(gaps.open_questions || []).length})</h4>
            {(gaps.open_questions || []).length === 0 ? none() : <ul className="report-list">{(gaps.open_questions as any[]).map((q) => <li key={q.id}>{q.text}</li>)}</ul>}
            <h4 className="report-sub">{L("Resolved questions", "أسئلة محسومة")} ({(gaps.resolved_questions || []).length})</h4>
            {(gaps.resolved_questions || []).length === 0 ? none() : <ul className="report-list">{(gaps.resolved_questions as any[]).map((q) => <li key={q.id}><b>{q.text}</b> — {q.resolution || "—"}</li>)}</ul>}
          </div>
          <div>
            <h4 className="report-sub">{L("Hypothesis gaps", "فجوات الفرضيات")} ({(gaps.hypothesis_gaps || []).length})</h4>
            {(gaps.hypothesis_gaps || []).length === 0 ? none() : <ul className="report-list">{(gaps.hypothesis_gaps as any[]).map((g, i) => <li key={i}>{g.gap} <span className="muted tiny">({g.hypothesis})</span></li>)}</ul>}
            <h4 className="report-sub">{L("Fusion — missing items", "دمج المعلومات — عناصر مفقودة")} ({(gaps.fusion_missing || []).length})</h4>
            {(gaps.fusion_missing || []).length === 0 ? none() : <ul className="report-list">{(gaps.fusion_missing as any[]).map((g) => <li key={g.id}>{g.title}</li>)}</ul>}
          </div>
        </div>
      </Section>

      {/* ---------------- confidence ---------------- */}
      <Section title={L("12. Confidence Assessment", "12. تقييم الثقة")}>
        <p className="small pre-wrap">{conf.note}</p>
        <p className="small pre-wrap" style={{ marginTop: 6 }}>{conf.osint_note}</p>
        <dl className="kv tight" style={{ marginTop: 8, maxWidth: 560 }}>
          <dt>{L("OSINT records", "سجلات المصادر المفتوحة")}</dt><dd>{conf.osint_review?.total_records ?? 0}</dd>
          <dt>{L("Analyst verified", "موثّق من المحلل")}</dt><dd>{conf.osint_review?.analyst_verified ?? 0}</dd>
          <dt>{L("Disputed", "متنازع عليه")}</dt><dd>{conf.osint_review?.disputed ?? 0}</dd>
          <dt>{L("Unverified", "غير موثّق")}</dt><dd>{conf.osint_review?.unverified ?? 0}</dd>
        </dl>
        {(conf.hypotheses || []).length ? (
          <div className="table-wrap" style={{ marginTop: 8 }}>
            <table className="tbl compact">
              <thead><tr><th>{L("Hypothesis", "الفرضية")}</th><th>{L("Status", "الحالة")}</th><th className="num">{L("Confidence", "الثقة")}</th><th className="num">+</th><th className="num">−</th></tr></thead>
              <tbody>
                {(conf.hypotheses as any[]).map((h) => (
                  <tr key={h.id}><td>{h.title}</td><td>{h.status}</td><td className="num">{h.confidence}%</td><td className="num">{h.supporting_count}</td><td className="num">{h.contradicting_count}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Section>

      {/* ---------------- conclusions ---------------- */}
      <Section title={L("13. Conclusions", "13. الاستنتاجات")} note={rr(report.conclusions?.classification, report.conclusions?.classification_ar)}>
        {report.conclusions?.recorded === false ? (
          <p className="small" style={{ color: "var(--warn)" }}>{L("No analyst conclusion has been recorded yet. Record conclusions in the report draft; they are your reasoned interpretation, not facts established by the system.", "لم يُسجَّل استنتاج للمحلل بعد. سجّل الاستنتاجات في مسودة التقرير؛ فهي تفسيرك المبني على الأدلة وليست وقائع أثبتها النظام.")}</p>
        ) : null}
        <p className="pre-wrap">{report.conclusions?.text || "—"}</p>
      </Section>

      {/* ---------------- legend ---------------- */}
      <Section title={L("14. Reading this report", "14. كيف تقرأ هذا التقرير")}>
        <div className="report-cols">
          {(report.legend || []).map((x: any, i: number) => (
            <div key={i} className="report-legend-item">
              <div className="strong small" style={{ color: "var(--red-2)" }}>{rr(x.label, x.label_ar)}</div>
              <div className="small dim">{rr(x.text, x.text_ar)}</div>
            </div>
          ))}
        </div>
      </Section>

      <div className="divider" style={{ margin: "18px 0 10px" }} />
      <div className="row between wrap muted tiny">
        <span>DaLvEn SENTINEL — {L("generated locally; every figure is computed from records stored in this case.", "أُنشئ محلياً؛ كل رقم محسوب من السجلات المخزنة في هذه القضية.")}</span>
        <span className="mono">{report.report_id} · {report.generated_at}</span>
      </div>
    </div>
  );
}

function Section({ title, note, children }: { title: string; note?: string; children: ReactNode }) {
  return (
    <section>
      <h3>{title}{note ? <span className="muted" style={{ fontWeight: 400, textTransform: "none", letterSpacing: 0 }}> — {note}</span> : null}</h3>
      {children}
    </section>
  );
}
