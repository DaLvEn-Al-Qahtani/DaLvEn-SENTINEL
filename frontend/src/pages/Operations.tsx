import { useCallback, useEffect, useMemo, useState } from "react";
import {
  Activity, AlertTriangle, Archive, Clock, FolderKanban, GitBranch, Lightbulb, Network, Plus, Radar,
  RefreshCw, ScrollText, ShieldAlert, ShieldCheck, Target, Waypoints,
} from "lucide-react";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtDateTime, fmtRelative, humanize, pct, truncate } from "../lib/format";
import { Badge, Banner, Empty, Loading, PageHead, Panel, Progress, Segmented, StatusBadge, statusTone } from "../components/ui";
import { ENTITY_TYPE_AR, ENTITY_TYPE_LABELS, ENTITY_COLORS } from "../lib/labels";

export function OperationsPage() {
  const { t, lang, isRtl } = useI18n();
  const { activeCaseId, activeCase, navigate, selectCase, refreshCases } = useStore();
  const [scope, setScope] = useState<"case" | "all">(activeCaseId ? "case" : "all");
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [refreshedAt, setRefreshedAt] = useState<number>(Date.now());

  // If the active case changes while scoped to it, reload. If it disappears, fall back to all cases.
  useEffect(() => {
    if (scope === "case" && !activeCaseId) setScope("all");
  }, [scope, activeCaseId]);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const q = scope === "case" && activeCaseId ? `?case_id=${encodeURIComponent(activeCaseId)}` : "";
      const res = await api.get(`/dashboard${q}`);
      setData(res);
      setRefreshedAt(Date.now());
    } catch (e: any) {
      setError(e?.message || "Failed to load dashboard");
    } finally {
      setLoading(false);
    }
  }, [scope, activeCaseId]);

  useEffect(() => {
    void load();
    void refreshCases();
  }, [load, refreshCases]);

  const totals = data?.totals || {};
  const progress = data?.progress || {};
  const cases: any[] = data?.cases || [];
  const scopeTitle = scope === "case" && activeCase ? `${activeCase.id} · ${activeCase.title}` : t("Global workspace");

  const entityName = useMemo(() => {
    const names = new Map<string, string>();
    for (const e of data?.top_entities || []) names.set(`${e.case_id}:${e.id}`, e.name);
    return names;
  }, [data]);

  if (loading && !data) return <Loading />;

  const empty = cases.length === 0;

  return (
    <div className="page">
      <PageHead
        title="Operations Center"
        sub={t("Live workspace posture computed only from records stored in this workspace. No simulated or illustrative figures.")}
        actions={
          <>
            <Segmented
              options={[{ value: "all", label: "All cases" }, { value: "case", label: "Active case" }]}
              value={scope}
              onChange={(v) => setScope(v as "all" | "case")}
            />
            <button className="btn" onClick={() => void load()} disabled={loading}>
              <RefreshCw size={13} className={loading ? "spin" : ""} style={loading ? { animation: "spin 0.8s linear infinite" } : undefined} />{t("Refresh")}
            </button>
            <button className="btn primary" onClick={() => navigate("/cases?new=1")}>
              <Plus size={14} />{t("New case")}
            </button>
          </>
        }
      />

      {error ? <Banner tone="bad" icon={<AlertTriangle size={14} />}>{error}</Banner> : null}

      {empty ? (
        <Panel>
          <Empty
            icon={<FolderKanban size={34} />}
            title={t("No cases in this workspace yet")}
            action={<button className="btn primary" onClick={() => navigate("/cases?new=1")}><Plus size={14} />{t("Create first case")}</button>}
          >
            {t("Start by opening a case, then register evidence, run forensic analysis, collect OSINT and build the intelligence picture. Everything is stored locally as JSON documents and preserved evidence files.")}
          </Empty>
        </Panel>
      ) : (
        <>
          <div className="row wrap between" style={{ gap: 8 }}>
            <div className="row" style={{ gap: 8 }}>
              <span className="badge solid lg"><FolderKanban size={12} />{scopeTitle}</span>
              {data?.scope_case_title && scope === "case" ? <span className="muted small">{t("Scope")}: {data.scope_case_title}</span> : null}
            </div>
            <span className="muted small">{t("Computed")}: {fmtDateTime(new Date(refreshedAt).toISOString())}</span>
          </div>

          <div className="grid c6">
            <Metric label={t("Open cases")} value={totals.cases_open ?? 0} sub={`${totals.cases ?? 0} ${t("in scope").toLowerCase()}`} icon={<FolderKanban size={12} />} tone="info" />
            <Metric label={t("Evidence items")} value={totals.evidence ?? 0} sub={`${totals.evidence_verified ?? 0} ${t("verified").toLowerCase()} · ${totals.evidence_analysed ?? 0} ${t("analysed").toLowerCase()}`} icon={<Archive size={12} />} tone={totals.evidence_mismatch ? "bad" : "ok"} />
            <Metric label={t("Entities / links")} value={`${totals.entities ?? 0} / ${totals.relationships ?? 0}`} sub={`${totals.relationships_confirmed ?? 0} ${t("confirmed").toLowerCase()} · ${totals.relationships_potential ?? 0} ${t("potential").toLowerCase()} · ${totals.relationships_suspected ?? 0} ${t("suspected").toLowerCase()}`} icon={<Network size={12} />} tone="neutral" />
            <Metric label={t("Intel records")} value={totals.intel_records ?? 0} sub={`${totals.intel_completed ?? 0} ${t("completed").toLowerCase()} · ${totals.intel_partial ?? 0} ${t("partial").toLowerCase()} · ${totals.intel_failed ?? 0} ${t("failed").toLowerCase()} · ${totals.intel_reviewed ?? 0} ${t("reviewed").toLowerCase()}`} icon={<Radar size={12} />} tone={totals.intel_failed ? "warn" : "neutral"} />
            <Metric label={t("Timeline events")} value={totals.timeline_events ?? 0} sub={`${totals.objectives_achieved ?? 0}/${totals.objectives_total ?? 0} ${t("objectives achieved").toLowerCase()}`} icon={<Waypoints size={12} />} tone="neutral" />
            <Metric label={t("Hypotheses")} value={totals.hypotheses ?? 0} sub={`${totals.questions_open ?? 0} ${t("open questions").toLowerCase()} · ${totals.questions_resolved ?? 0} ${t("resolved").toLowerCase()}`} icon={<Lightbulb size={12} />} tone="neutral" />
          </div>

          {totals.evidence_mismatch > 0 ? (
            <Banner tone="bad" icon={<ShieldAlert size={15} />}>
              <b>{totals.evidence_mismatch} {t("evidence item(s) currently fail integrity verification.")}</b>{" "}
              {t("Open the Evidence Vault, inspect the custody record and treat analyses relying on those items as unreliable until resolved.")}
            </Banner>
          ) : null}

          <div className="grid side">
            <div className="col gap-12" style={{ gap: 12 }}>
              <div className="grid c2">
                <Panel title={t("Investigation progress")} icon={<Target size={14} />}>
                  <div className="col gap-12" style={{ gap: 11 }}>
                    <ProgressRow label={t("Objectives achieved")} value={progress.objectives_percent} tone="ok" hint={`${totals.objectives_achieved ?? 0}/${totals.objectives_total ?? 0}`} />
                    <ProgressRow label={t("Evidence integrity verified")} value={progress.evidence_integrity_percent} tone={totals.evidence_mismatch ? "bad" : "ok"} hint={`${totals.evidence_verified ?? 0}/${totals.evidence ?? 0}`} />
                    <ProgressRow label={t("Evidence analysed")} value={progress.evidence_analysis_percent} tone="info" hint={`${totals.evidence_analysed ?? 0}/${totals.evidence ?? 0}`} />
                    <ProgressRow label={t("OSINT records reviewed")} value={progress.osint_review_percent} tone="warn" hint={`${totals.intel_reviewed ?? 0}/${totals.intel_records ?? 0}`} />
                    <ProgressRow label={t("Hypotheses with justified confidence")} value={progress.hypotheses_assessed_percent} tone="warn" hint={`${totals.hypotheses ?? 0}`} />
                  </div>
                </Panel>

                <Panel title={t("Evidence by classification")} icon={<Archive size={14} />}>
                  {(Object.keys(data?.evidence_by_classification || {}).length === 0) ? (
                    <Empty icon={<Archive size={22} />} title={t("No evidence registered in this scope")} />
                  ) : (
                    <div className="col gap-12" style={{ gap: 9 }}>
                      {Object.entries(data.evidence_by_classification as Record<string, number>).map(([k, v]) => {
                        const max = Math.max(...Object.values(data.evidence_by_classification as Record<string, number>));
                        return (
                          <div key={k} className="bar-row">
                            <span className="truncate muted" title={k}>{t(humanize(k))}</span>
                            <div className="track"><i style={{ width: `${Math.round((v / max) * 100)}%` }} /></div>
                            <span className="mono right">{v}</span>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </Panel>
              </div>

              <Panel
                title={t("Threat & infrastructure indicators")}
                icon={<Radar size={14} />}
                actions={<span className="muted small">{t("Collected indicators from stored OSINT records")}</span>}
                flush
              >
                {(data?.threat_indicators || []).length === 0 ? (
                  <Empty icon={<Radar size={22} />} title={t("No indicators yet")}>{t("Run an OSINT lookup in the OSINT Center to collect DNS, WHOIS, RDAP, certificate or profile indicators.")}</Empty>
                ) : (
                  <div className="table-wrap">
                    <table className="tbl compact">
                      <thead>
                        <tr>
                          <th>{t("Type")}</th><th>{t("Indicator")}</th><th>{t("Label")}</th><th>{t("Providers")}</th>
                          <th>{t("Module")}</th><th>{t("Verification")}</th><th>{t("Collected")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {(data.threat_indicators as any[]).map((ind, idx) => (
                          <tr key={`${ind.record_id}-${idx}`}>
                            <td><Badge tone="neutral">{t(humanize(ind.type))}</Badge></td>
                            <td className="mono break" style={{ maxWidth: 260 }}>{ind.value}</td>
                            <td className="muted">{ind.label || "—"}</td>
                            <td>
                              <div className="row wrap gap-4">
                                {(ind.providers || []).slice(0, 4).map((p: string) => <Badge key={p} tone="neutral">{t(humanize(p))}</Badge>)}
                              </div>
                            </td>
                            <td>{t(humanize(ind.module))}</td>
                            <td><StatusBadge status={ind.verification_status} /></td>
                            <td className="nowrap muted" title={fmtDateTime(ind.collected_at)}>{fmtRelative(ind.collected_at)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </Panel>

              <div className="grid c2">
                <Panel title={t("Relationship discoveries")} icon={<GitBranch size={14} />} flush>
                  {(data?.relationship_discoveries || []).length === 0 ? (
                    <Empty icon={<GitBranch size={22} />} title={t("No relationships recorded")} />
                  ) : (
                    <div>
                      {(data.relationship_discoveries as any[]).map((d) => (
                        <div key={`${d.case_id}-${d.id}`} className="list-item">
                          <div className="grow">
                            <div className="row wrap" style={{ gap: 6 }}>
                              <span className="strong" style={{ fontSize: 12.5 }}>{d.source_name}</span>
                              <span className="muted small">— {truncate(d.label, 44)} →</span>
                              <span className="strong" style={{ fontSize: 12.5 }}>{d.target_name}</span>
                              <StatusBadge status={d.relation_type} />
                              {d.promoted_from_fusion ? <Badge tone="violet">{t("Fusion promotion")}</Badge> : null}
                            </div>
                            <div className="muted small mt-4">{truncate(d.source_description, 150)}</div>
                            <div className="muted tiny mt-4">{d.case_id} · {d.layer} · {t("strength")} {d.strength}/5 · {fmtDateTime(d.created_at)}</div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </Panel>

                <Panel title={t("Top connected entities")} icon={<Network size={14} />} flush>
                  {(data?.top_entities || []).length === 0 ? (
                    <Empty icon={<Network size={22} />} title={t("No entities registered")} />
                  ) : (
                    <div>
                      {(data.top_entities as any[]).map((e) => (
                        <div key={`${e.case_id}-${e.id}`} className="list-item">
                          <span style={{ width: 8, height: 8, borderRadius: 8, background: ENTITY_COLORS[e.type] || "#8b929c", marginTop: 5, flex: "none" }} />
                          <div className="grow">
                            <div className="row wrap" style={{ gap: 6 }}>
                              <span className="strong">{e.name}</span>
                              <Badge tone="neutral">{lang === "ar" ? ENTITY_TYPE_AR[e.type] || e.type : ENTITY_TYPE_LABELS[e.type] || e.type}</Badge>
                            </div>
                            <div className="muted small mt-4">{e.case_id} · {e.degree} {t("link(s)")} · {e.evidence_count} {t("evidence ref(s)")}</div>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </Panel>
              </div>

              {scope === "all" ? (
                <Panel title={t("Cases in workspace")} icon={<FolderKanban size={14} />} flush>
                  <div className="table-wrap">
                    <table className="tbl compact">
                      <thead>
                        <tr>
                          <th>{t("Case")}</th><th>{t("Status")}</th><th>{t("Priority")}</th><th className="num">{t("Evidence")}</th>
                          <th className="num">{t("Entities")}</th><th className="num">{t("Intel")}</th><th className="num">{t("Events")}</th><th>{t("Updated")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {cases.map((c) => (
                          <tr key={c.id} className="clickable" onClick={() => { selectCase(c.id); navigate("/evidence"); }}>
                            <td><span className="mono muted">{c.id}</span> <span className="strong">{c.title}</span></td>
                            <td><StatusBadge status={c.status} /></td>
                            <td><StatusBadge status={c.priority} /></td>
                            <td className="num">{c.counts?.evidence ?? 0}</td>
                            <td className="num">{c.counts?.entities ?? 0}</td>
                            <td className="num">{c.counts?.intelligence ?? 0}</td>
                            <td className="num">{c.counts?.timeline_events ?? 0}</td>
                            <td className="nowrap muted" title={fmtDateTime(c.updated_at)}>{fmtRelative(c.updated_at)}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </Panel>
              ) : null}
            </div>

            <div className="col gap-12" style={{ gap: 12 }}>
              <Panel title={t("Recent findings")} icon={<Activity size={14} />} flush>
                {(data?.recent_findings || []).length === 0 ? (
                  <Empty icon={<Activity size={22} />} title={t("No findings yet")}>{t("Run Intel Fusion or record an analyst observation to populate findings.")}</Empty>
                ) : (
                  <div>
                    {(data.recent_findings as any[]).map((f) => (
                      <div key={`${f.case_id}-${f.id}`} className="list-item">
                        <div className="grow">
                          <div className="row wrap" style={{ gap: 5 }}>
                            <Badge tone={f.origin === "analyst" ? "info" : statusTone(f.category)}>{f.origin === "analyst" ? t(humanize(f.finding_type)) : t(humanize(f.category))}</Badge>
                            {f.promoted ? <Badge tone="violet">{t("Promoted")}</Badge> : null}
                            <span className="strong" style={{ fontSize: 12.5 }}>{f.title}</span>
                          </div>
                          <div className="muted small mt-4">{truncate(f.detail, 190)}</div>
                          <div className="muted tiny mt-4">{f.case_id} · {t("confidence")} {f.confidence ?? "—"}% · {fmtDateTime(f.created_at)}</div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </Panel>

              <Panel title={t("Recent activity")} icon={<ScrollText size={14} />} actions={<button className="btn ghost xs" onClick={() => navigate("/audit")}>{t("Full audit log")}</button>}>
                {(data?.recent_activity || []).length === 0 ? (
                  <Empty icon={<ScrollText size={22} />} title={t("No recorded activity")} />
                ) : (
                  <div className="timeline-mini">
                    {(data.recent_activity as any[]).map((op: any) => (
                      <div key={op.id} className={`ti ${statusTone(op.status)}`}>
                        <div className="row wrap" style={{ gap: 6 }}>
                          <span className="strong small">{humanize(op.action)}</span>
                          <Badge tone="neutral">{t(humanize(op.category))}</Badge>
                          {op.status && op.status !== "success" ? <StatusBadge status={op.status} /> : null}
                        </div>
                        <div className="muted small">{truncate(op.details, 150)}</div>
                        <div className="muted tiny" title={fmtDateTime(op.timestamp)}>{fmtRelative(op.timestamp)}{op.case_id ? ` · ${op.case_id}` : ""}</div>
                      </div>
                    ))}
                  </div>
                )}
              </Panel>

              {(data?.errors_recent || []).length > 0 ? (
                <Panel title={t("Recent server errors")} icon={<AlertTriangle size={14} />}>
                  <div className="col gap-4">
                    {(data.errors_recent as any[]).map((e) => (
                      <div key={e.id} className="small">
                        <span className="mono muted">{fmtDateTime(e.timestamp)}</span>{" "}
                        <Badge tone="bad">{e.error_type || t("error")}</Badge>{" "}
                        <span className="dim break">{truncate(e.message, 160)}</span>
                      </div>
                    ))}
                  </div>
                </Panel>
              ) : null}

              <Panel title={t("Workspace safeguards")} icon={<ShieldCheck size={14} />}>
                <div className="col gap-4 small dim">
                  <div className="row top"><Clock size={13} style={{ marginTop: 3 }} /><span>{t("Every figure on this page is aggregated from stored case records; pages refresh on demand.")}</span></div>
                  <div className="row top"><Archive size={13} style={{ marginTop: 3 }} /><span>{t("Evidence originals are preserved read-only; analyses operate on hash-matched working copies.")}</span></div>
                  <div className="row top"><Network size={13} style={{ marginTop: 3 }} /><span>{t("Entity matches are suggestions only and are never merged automatically.")}</span></div>
                </div>
              </Panel>
            </div>
          </div>
        </>
      )}
    </div>
  );
}

function Metric({ label, value, sub, icon, tone }: { label: string; value: React.ReactNode; sub?: string; icon?: React.ReactNode; tone?: "ok" | "warn" | "bad" | "info" | "neutral" }) {
  return (
    <div className={`metric ${tone && tone !== "neutral" ? tone : ""}`}>
      <div className="metric-label">{icon}{label}</div>
      <div className="metric-value">{value}</div>
      {sub ? <div className="metric-sub">{sub}</div> : null}
    </div>
  );
}

function ProgressRow({ label, value, tone, hint }: { label: string; value: number | undefined; tone: "ok" | "warn" | "bad" | "info"; hint?: string }) {
  return (
    <div>
      <div className="row between" style={{ marginBottom: 4 }}>
        <span className="small dim">{label}</span>
        <span className="mono small">{pct(value)}{hint ? <span className="muted"> · {hint}</span> : null}</span>
      </div>
      <Progress value={value || 0} tone={tone} />
    </div>
  );
}
