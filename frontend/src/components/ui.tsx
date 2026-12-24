import { useEffect, useState, type CSSProperties, type ReactNode } from "react";
import {
  AlertTriangle, Check, CheckCircle2, Copy, Info, Search, X, XCircle, FolderKanban, Loader2,
} from "lucide-react";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { humanize } from "../lib/format";
import { STATUS_LABELS } from "../lib/labels";
import type { Tone } from "../lib/types";

export type { Tone };

/* ------------------------------------------------------------------ page head */

export function PageHead({ title, sub, actions }: { title: string; sub?: ReactNode; actions?: ReactNode }) {
  const { t } = useI18n();
  return (
    <div className="page-head">
      <div>
        <h1>{t(title)}</h1>
        {sub ? <div className="sub">{sub}</div> : null}
      </div>
      {actions ? <div className="actions">{actions}</div> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ loaders */

export function Spinner({ large }: { large?: boolean }) {
  return <span className={`spinner${large ? " lg" : ""}`} aria-hidden />;
}

export function Loading({ label }: { label?: string }) {
  const { t } = useI18n();
  return (
    <div className="loading">
      <Spinner />
      <span>{label || t("Loading…")}</span>
    </div>
  );
}

export function Empty({ icon, title, children, action }: { icon?: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty">
      {icon}
      <b>{title}</b>
      {children ? <p>{children}</p> : null}
      {action}
    </div>
  );
}

/* ------------------------------------------------------------------ badges */

export function statusTone(status?: string | null): Tone {
  const s = String(status || "").toLowerCase();
  if (["verified", "completed", "ok", "online", "success", "confirmed", "analyst_verified", "closed", "achieved", "resolved", "supported", "exact"].includes(s)) return "ok";
  if (["mismatch", "failed", "error", "offline", "disputed", "refuted", "critical", "contradicting", "rejected", "contested"].includes(s)) return "bad";
  if (["partial", "warning", "unverified", "on_hold", "approximate", "uncertain", "missing", "open", "in_progress", "high", "suspected", "pending"].includes(s)) return "warn";
  if (["potential", "analyst_verified"].includes(s)) return "info";
  return "neutral";
}

export function StatusBadge({ status, large, label }: { status?: string | null; large?: boolean; label?: string }) {
  const { t } = useI18n();
  const s = String(status ?? "");
  const tone = statusTone(s);
  const text = label || STATUS_LABELS[s] || humanize(s || "unknown");
  return (
    <span className={`badge ${tone}${large ? " lg" : ""}`}>
      <span className={`dot ${tone === "neutral" ? "" : tone}`} style={{ width: 5, height: 5 }} />
      {t(text)}
    </span>
  );
}

export function Badge({ tone = "neutral", children, icon, title, large, style }: { tone?: Tone; children: ReactNode; icon?: ReactNode; title?: string; large?: boolean; style?: CSSProperties }) {
  return (
    <span className={`badge ${tone}${large ? " lg" : ""}`} title={title} style={style}>
      {icon}
      {children}
    </span>
  );
}

/* ------------------------------------------------------------------ panel */

export function Panel({
  title, icon, actions, children, flush, foot, className, style, id,
}: {
  title?: ReactNode; icon?: ReactNode; actions?: ReactNode; children: ReactNode; flush?: boolean; foot?: ReactNode; className?: string; style?: CSSProperties; id?: string;
}) {
  return (
    <section className={`card ${className || ""}`} style={style} id={id}>
      {title !== undefined ? (
        <div className="card-head">
          <h3>{icon}{title}</h3>
          {actions ? <div className="actions">{actions}</div> : null}
        </div>
      ) : null}
      <div className={`card-body${flush ? " flush" : ""}`}>{children}</div>
      {foot ? <div className="card-foot">{foot}</div> : null}
    </section>
  );
}

export function SectionTitle({ children, extra }: { children: ReactNode; extra?: ReactNode }) {
  return (
    <div className="row" style={{ gap: 10 }}>
      <div className="section-title" style={{ flex: 1 }}>{children}<span className="line" /></div>
      {extra}
    </div>
  );
}

/* ------------------------------------------------------------------ modal & drawer */

export function Modal({
  open, title, icon, onClose, children, footer, size, dismissable = true,
}: {
  open: boolean; title: ReactNode; icon?: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; size?: "wide" | "xl"; dismissable?: boolean;
}) {
  const { t } = useI18n();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && dismissable) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose, dismissable]);
  if (!open) return null;
  return (
    <div className="overlay" onMouseDown={(e) => { if (e.target === e.currentTarget && dismissable) onClose(); }}>
      <div className={`modal${size ? ` ${size}` : ""}`} role="dialog" aria-modal="true">
        <div className="modal-head">
          <h2>{icon}{title}</h2>
          <button className="btn ghost icon sm x" onClick={onClose} aria-label={t("Close")} disabled={!dismissable}><X size={15} /></button>
        </div>
        <div className="modal-body">{children}</div>
        {footer ? <div className="modal-foot">{footer}</div> : null}
      </div>
    </div>
  );
}

export function Drawer({ open, title, icon, onClose, children, footer, width }: { open: boolean; title: ReactNode; icon?: ReactNode; onClose: () => void; children: ReactNode; footer?: ReactNode; width?: number }) {
  const { t } = useI18n();
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="drawer-overlay" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <aside className="drawer" style={width ? { width: `min(${width}px, 96vw)` } : undefined}>
        <div className="drawer-head">
          <h3 className="row" style={{ gap: 8, fontSize: 13.5 }}>{icon}{title}</h3>
          <button className="btn ghost icon sm" style={{ marginInlineStart: "auto" }} onClick={onClose} aria-label={t("Close")}><X size={15} /></button>
        </div>
        <div className="drawer-body">{children}</div>
        {footer ? <div className="drawer-foot">{footer}</div> : null}
      </aside>
    </div>
  );
}

export function ConfirmDialog({
  open, title, message, confirmLabel, onConfirm, onCancel, busy, danger,
}: {
  open: boolean; title: string; message: ReactNode; confirmLabel?: string; onConfirm: () => void; onCancel: () => void; busy?: boolean; danger?: boolean;
}) {
  const { t } = useI18n();
  return (
    <Modal
      open={open}
      title={title}
      icon={<AlertTriangle size={16} color="var(--warn)" />}
      onClose={onCancel}
      dismissable={!busy}
      footer={
        <>
          <button className="btn" onClick={onCancel} disabled={busy}>{t("Cancel")}</button>
          <button className={`btn ${danger ? "danger" : "primary"}`} onClick={onConfirm} disabled={busy}>
            {busy ? <Spinner /> : null}{confirmLabel || t("Confirm")}
          </button>
        </>
      }
    >
      <div className="dim pre-wrap">{message}</div>
    </Modal>
  );
}

/* ------------------------------------------------------------------ forms */

export function Field({ label, required, hint, children, span }: { label?: ReactNode; required?: boolean; hint?: ReactNode; children: ReactNode; span?: boolean }) {
  return (
    <div className={`field${span ? " span-full" : ""}`}>
      {label ? <label>{label}{required ? <span className="req">*</span> : null}</label> : null}
      {children}
      {hint ? <span className="hint">{hint}</span> : null}
    </div>
  );
}

export function SearchInput({ value, onChange, placeholder, style }: { value: string; onChange: (v: string) => void; placeholder?: string; style?: CSSProperties }) {
  const { t } = useI18n();
  return (
    <div className="search-box" style={style}>
      <Search size={13} />
      <input className="input" value={value} onChange={(e) => onChange(e.target.value)} placeholder={placeholder || t("Search")} />
    </div>
  );
}

export function Tabs({ tabs, value, onChange }: { tabs: { id: string; label: string; icon?: ReactNode; count?: number }[]; value: string; onChange: (id: string) => void }) {
  const { t } = useI18n();
  return (
    <div className="tabs" role="tablist">
      {tabs.map((tab) => (
        <button key={tab.id} role="tab" aria-selected={value === tab.id} className={`tab${value === tab.id ? " active" : ""}`} onClick={() => onChange(tab.id)}>
          {tab.icon}{t(tab.label)}
          {tab.count !== undefined ? <span className="count">{tab.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function Segmented<T extends string>({ options, value, onChange }: { options: { value: T; label: string }[]; value: T; onChange: (v: T) => void }) {
  const { t } = useI18n();
  return (
    <div className="segmented">
      {options.map((o) => (
        <button key={o.value} className={value === o.value ? "active" : ""} onClick={() => onChange(o.value)} type="button">{t(o.label)}</button>
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------ misc */

export function CopyButton({ text, label, small }: { text: string; label?: string; small?: boolean }) {
  const { t } = useI18n();
  const { toast } = useStore();
  const [done, setDone] = useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const ta = document.createElement("textarea");
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); } catch { /* ignore */ }
      ta.remove();
    }
    setDone(true);
    toast("ok", t("Copied"));
    window.setTimeout(() => setDone(false), 1400);
  };
  return (
    <button className={`btn ghost ${small ? "xs" : "sm"}`} onClick={copy} title={t("Copy to clipboard")} type="button">
      {done ? <Check size={12} /> : <Copy size={12} />}{label ? <span>{done ? t("Copied") : t(label)}</span> : null}
    </button>
  );
}

export function Hash({ value, head = 12, tail = 8 }: { value?: string | null; head?: number; tail?: number }) {
  if (!value) return <span className="muted">—</span>;
  const short = value.length > head + tail + 2 ? `${value.slice(0, head)}…${value.slice(-tail)}` : value;
  return (
    <span className="row" style={{ gap: 2, display: "inline-flex" }}>
      <span className="hash" title={value}>{short}</span>
      <CopyButton text={value} small />
    </span>
  );
}

export function Progress({ value, tone = "info", height }: { value: number; tone?: Tone | "info"; height?: number }) {
  const clamped = Math.max(0, Math.min(100, Math.round(Number(value) || 0)));
  return (
    <div className={`progress ${tone === "neutral" ? "" : tone}`} style={height ? { height } : undefined}>
      <i style={{ width: `${clamped}%` }} />
    </div>
  );
}

export function JsonBlock({ data, maxHeight, label }: { data: unknown; maxHeight?: number; label?: string }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const text = typeof data === "string" ? data : JSON.stringify(data, null, 2);
  return (
    <div className="col gap-4">
      <div className="row">
        <button className="btn ghost xs" onClick={() => setOpen((v) => !v)} type="button">
          {open ? t("Show less") : t("Show more")} · {label || t("Raw JSON")}
        </button>
        <CopyButton text={text} small />
      </div>
      {open ? <pre className="code" style={maxHeight ? { maxHeight } : undefined}>{text}</pre> : null}
    </div>
  );
}

export function Banner({ tone = "info", icon, children }: { tone?: "info" | "warn" | "bad" | "ok" | "neutral"; icon?: ReactNode; children: ReactNode }) {
  const fallback = tone === "warn" || tone === "bad" ? <AlertTriangle size={14} /> : tone === "ok" ? <CheckCircle2 size={14} /> : tone === "neutral" ? null : <Info size={14} />;
  return (
    <div className={`banner ${tone === "neutral" ? "" : tone}`}>
      {icon ?? fallback}
      <div className="grow">{children}</div>
    </div>
  );
}

export function ErrorNote({ message }: { message?: string | null }) {
  if (!message) return null;
  return (
    <Banner tone="bad" icon={<XCircle size={14} />}>
      {message}
    </Banner>
  );
}

export function IconButton({ title, onClick, children, danger, disabled, className }: { title: string; onClick: () => void; children: ReactNode; danger?: boolean; disabled?: boolean; className?: string }) {
  return (
    <button type="button" className={`btn icon sm ${danger ? "danger" : "ghost"} ${className || ""}`} title={title} aria-label={title} onClick={onClick} disabled={disabled}>
      {children}
    </button>
  );
}

export function NoCase() {
  const { t } = useI18n();
  const { navigate } = useStore();
  return (
    <div className="page">
      <Panel>
        <Empty
          icon={<FolderKanban size={30} />}
          title={t("No case selected. Create or select a case to use this module.")}
          action={<button className="btn primary" onClick={() => navigate("/cases")}>{t("Go to Case Management")}</button>}
        />
      </Panel>
    </div>
  );
}

export function SpinnerButton({ busy, children, onClick, kind = "primary", disabled, title }: { busy?: boolean; children: ReactNode; onClick?: () => void; kind?: "primary" | "default" | "danger" | "ghost" | "outline"; disabled?: boolean; title?: string }) {
  const cls = kind === "default" ? "" : kind === "ghost" ? "ghost" : kind;
  return (
    <button type="button" className={`btn ${cls}`} onClick={onClick} disabled={busy || disabled} title={title}>
      {busy ? <Loader2 size={13} className="spin" style={{ animation: "spin 0.8s linear infinite" }} /> : null}
      {children}
    </button>
  );
}
