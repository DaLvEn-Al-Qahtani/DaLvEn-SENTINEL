import { useEffect, useMemo, useState, type ComponentType, type ReactNode } from "react";
import {
  Archive, ChevronLeft, ChevronRight, FileText, FlaskConical, FolderKanban, GitBranch, Globe2, Languages,
  LayoutDashboard, Lightbulb, Map as MapIcon, Menu, Network, Radar, ScrollText, Shield, Waypoints,
} from "lucide-react";
import { useI18n } from "./lib/i18n";
import { useStore } from "./lib/store";
import { Loading, NoCase } from "./components/ui";
import { OperationsPage } from "./pages/Operations";
import { CasesPage } from "./pages/Cases";
import { EvidencePage } from "./pages/Evidence";
import { ForensicsPage } from "./pages/Forensics";
import { OsintPage } from "./pages/Osint";
import { GraphPage } from "./pages/Graph";
import { TimelinePage } from "./pages/Timeline";
import { FusionPage } from "./pages/Fusion";
import { HypothesesPage } from "./pages/Hypotheses";
import { GeointPage } from "./pages/Geoint";
import { ReportsPage } from "./pages/Reports";
import { AuditPage } from "./pages/Audit";

interface NavDef {
  route: string;
  label: string;
  icon: ReactNode;
  group: string;
  caseScoped: boolean;
  badge?: (ctx: BadgeCtx) => { text: string | number; alert?: boolean } | null;
}
interface BadgeCtx {
  activeCase: any;
}

const NAV: NavDef[] = [
  { route: "/operations", label: "Operations Center", icon: <LayoutDashboard size={15} />, group: "Investigate", caseScoped: false },
  { route: "/cases", label: "Case Management", icon: <FolderKanban size={15} />, group: "Investigate", caseScoped: false },
  {
    route: "/evidence", label: "Evidence Vault", icon: <Archive size={15} />, group: "Investigate", caseScoped: true,
    badge: ({ activeCase }) => {
      const ev = activeCase?.evidence || [];
      const bad = ev.filter((e: any) => e.integrity_status !== "verified").length;
      return ev.length ? { text: bad ? `${ev.length} !${bad}` : ev.length, alert: bad > 0 } : null;
    },
  },
  { route: "/forensics", label: "Forensics Lab", icon: <FlaskConical size={15} />, group: "Investigate", caseScoped: true },
  {
    route: "/osint", label: "OSINT Center", icon: <Radar size={15} />, group: "Investigate", caseScoped: true,
    badge: ({ activeCase }) => {
      const rec = activeCase?.intelligence || [];
      const pending = rec.filter((r: any) => (r.analyst_review?.verification_status || "unverified") === "unverified" && r.status !== "failed").length;
      return pending ? { text: pending, alert: false } : null;
    },
  },
  { route: "/graph", label: "Link Analysis", icon: <Network size={15} />, group: "Analyze", caseScoped: true },
  { route: "/timeline", label: "Timeline", icon: <Waypoints size={15} />, group: "Analyze", caseScoped: true },
  { route: "/fusion", label: "Intel Fusion", icon: <GitBranch size={15} />, group: "Analyze", caseScoped: true },
  { route: "/hypotheses", label: "Hypotheses", icon: <Lightbulb size={15} />, group: "Analyze", caseScoped: true },
  { route: "/geoint", label: "GEOINT", icon: <MapIcon size={15} />, group: "Analyze", caseScoped: true },
  { route: "/reports", label: "Reporting", icon: <FileText size={15} />, group: "Deliver", caseScoped: true },
  { route: "/audit", label: "Audit & Integrity", icon: <ScrollText size={15} />, group: "Deliver", caseScoped: false },
];

const PAGES: Record<string, ComponentType> = {
  "/operations": OperationsPage,
  "/cases": CasesPage,
  "/evidence": EvidencePage,
  "/forensics": ForensicsPage,
  "/osint": OsintPage,
  "/graph": GraphPage,
  "/timeline": TimelinePage,
  "/fusion": FusionPage,
  "/hypotheses": HypothesesPage,
  "/geoint": GeointPage,
  "/reports": ReportsPage,
  "/audit": AuditPage,
};

const GROUPS = ["Investigate", "Analyze", "Deliver"];

export default function App() {
  const { t, lang, toggleLang } = useI18n();
  const { route, navigate, cases, activeCaseId, activeCase, caseLoading, selectCase, health, caseLoading: loadingCase } = useStore();
  const [collapsed, setCollapsed] = useState<boolean>(() => {
    try { return localStorage.getItem("sentinel.collapsed") === "1"; } catch { return false; }
  });

  useEffect(() => {
    try { localStorage.setItem("sentinel.collapsed", collapsed ? "1" : "0"); } catch { /* ignore */ }
  }, [collapsed]);

  const path = route.split("?")[0] || "/operations";
  const current = NAV.find((n) => n.route === path) || NAV[0];
  const Page = PAGES[current.route] || OperationsPage;

  const switchCase = (id: string) => {
    selectCase(id || null);
  };

  const pageBody = useMemo(() => {
    if (current.caseScoped) {
      if (!activeCaseId) return <NoCase />;
      if (loadingCase && !activeCase) return <Loading />;
      if (!activeCase || activeCase.id !== activeCaseId) return loadingCase ? <Loading /> : <NoCase />;
    }
    return <Page key={`${current.route}:${activeCaseId || "global"}`} />;
  }, [current.route, current.caseScoped, activeCase, activeCaseId, loadingCase, Page]);

  return (
    <div className={`app${collapsed ? " collapsed" : ""}`}>
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark"><Shield size={17} /></div>
          <div className="brand-text">
            <div className="brand-name">DaLvEn <span>SENTINEL</span></div>
            <div className="brand-sub">{t("Intelligence Investigation & Digital Forensics")}</div>
          </div>
        </div>
        <nav className="nav" aria-label="Main">
          {GROUPS.map((g) => (
            <div key={g}>
              <div className="nav-group-title">{t(g)}</div>
              {NAV.filter((n) => n.group === g).map((n) => {
                const badge = n.caseScoped && activeCase ? n.badge?.({ activeCase }) : null;
                return (
                  <a
                    key={n.route}
                    href={`#${n.route}`}
                    className={`nav-item${current.route === n.route ? " active" : ""}`}
                    title={t(n.label)}
                    onClick={(e) => { e.preventDefault(); navigate(n.route); }}
                  >
                    {n.icon}
                    <span className="nav-label">{t(n.label)}</span>
                    {badge ? <span className={`nav-badge${badge.alert ? " alert" : ""}`}>{badge.text}</span> : null}
                  </a>
                );
              })}
            </div>
          ))}
        </nav>
        <div className="sidebar-foot">
          <div className="sidebar-foot-text">
            <b>v1.0.0 · {lang === "ar" ? "نسخة محلية" : "Local build"}</b>
            {t("Local-first · JSON workspace")}
          </div>
          <button className="btn ghost icon sm" onClick={() => setCollapsed((c) => !c)} title={t(collapsed ? "Expand menu" : "Collapse menu")} aria-label={t(collapsed ? "Expand menu" : "Collapse menu")}>
            {collapsed ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <button className="btn ghost icon sm" onClick={() => setCollapsed((c) => !c)} title={t(collapsed ? "Expand menu" : "Collapse menu")} aria-label={t(collapsed ? "Expand menu" : "Collapse menu")}>
            {collapsed ? <Menu size={15} /> : <Menu size={15} />}
          </button>
          <div className="topbar-title">{t(current.label)}</div>
          <div className="topbar-spacer" />
          <div className="row" style={{ gap: 6 }}>
            <span className="topbar-crumb nowrap" title={t("Active case")}>{t("Active case")}</span>
            <select
              className="select sm"
              style={{ width: "auto", maxWidth: 270, minWidth: 150 }}
              value={activeCaseId && cases.some((c) => c.id === activeCaseId) ? activeCaseId : ""}
              onChange={(e) => switchCase(e.target.value)}
              aria-label={t("Active case")}
            >
              <option value="">{t("No active case")}</option>
              {cases.map((c) => (
                <option key={c.id} value={c.id}>{c.id} — {c.title}</option>
              ))}
            </select>
          </div>
          <button className="btn sm outline" onClick={toggleLang} title={t("Language")}>
            <Languages size={13} />{lang === "en" ? "العربية" : "English"}
          </button>
          <span className="row nowrap" style={{ gap: 6, fontSize: 11.5, color: "var(--txt-3)" }} title={t(health === "online" ? "API online" : health === "offline" ? "API offline" : "Connecting…")}>
            <span className={`dot ${health === "online" ? "ok" : health === "offline" ? "bad" : "warn"}`} />
            <Globe2 size={12} />
            <span className="nowrap">{t(health === "online" ? "API online" : health === "offline" ? "API offline" : "Connecting…")}</span>
          </span>
        </header>
        <main className="content" id="content">
          {pageBody}
        </main>
      </div>
    </div>
  );
}
