import { useState } from "react";
import {
  AlertTriangle, Binary, CheckCircle2, Clock, Download, FileSearch, FileText, Film, Globe, Hash as HashIcon,
  Image as ImageIcon, ListTree, Network, ShieldCheck, Table2, Waypoints, XCircle,
} from "lucide-react";
import { useI18n } from "../lib/i18n";
import { useStore } from "../lib/store";
import { fmtBytes, fmtDateTime, fmtDuration, humanize, truncate } from "../lib/format";
import { Badge, Banner, Hash, JsonBlock, Panel, SpinnerButton, StatusBadge, Tabs } from "../components/ui";
import { derivedApiUrl, derivedRel } from "./Evidence";

export function RunView({ run, cid, evidence, onImportTimeline, importing }: {
  run: any; cid: string; evidence: any | null;
  onImportTimeline?: (runId: string, limit: number) => Promise<void>; importing?: boolean;
}) {
  const { t } = useI18n();
  const r = run.result || {};
  const warnings: string[] = Array.isArray(r.warnings) ? r.warnings : [];

  return (
    <div className="col gap-12" style={{ gap: 12 }}>
      <Panel
        title={<span className="row wrap" style={{ gap: 6 }}><Badge tone="accent">{t(humanize(run.kind))}</Badge><span className="mono muted" style={{ fontWeight: 400 }}>{run.id}</span><StatusBadge status={run.status} /></span>}
        icon={<FileSearch size={14} />}
        actions={
          <>
            {(run.kind === "system" || run.kind === "network") && run.status !== "failed" && onImportTimeline ? (
              <SpinnerButton busy={importing} kind="default" onClick={() => void onImportTimeline(run.id, 100)}>
                <Waypoints size={13} />{t("Import to timeline")}
              </SpinnerButton>
            ) : null}
          </>
        }
      >
        <div className="dim">{run.summary || "—"}</div>
        <div className="muted small mt-8">
          {t("Evidence")}: <span className="mono">{run.evidence_id}</span>{evidence ? ` · ${evidence.original_filename}` : ""} · {t("Analysed artifact")}: {t("read-only working copy; original preserved")} · {fmtDateTime(run.created_at)} · {run.created_by || "Local Analyst"}
        </div>
        {run.error?.message ? <div className="mt-12"><Banner tone="bad" icon={<XCircle size={14} />}><b>{t("Analysis failed")}:</b> {run.error.message} {run.error.code ? <span className="mono muted">({run.error.code})</span> : null}</Banner></div> : null}
        {warnings.length > 0 ? (
          <div className="col gap-4 mt-12">
            {warnings.map((w, i) => <Banner key={i} tone="warn" icon={<AlertTriangle size={14} />}>{w}</Banner>)}
          </div>
        ) : null}
      </Panel>

      {run.status !== "failed" ? (
        <>
          {run.kind === "file" ? <FileResult r={r} /> : null}
          {run.kind === "image" ? <ImageResult r={r} /> : null}
          {run.kind === "image_compare" ? <ImageCompareResult r={r} /> : null}
          {run.kind === "video" ? <VideoResult r={r} cid={cid} evidenceId={run.evidence_id} /> : null}
          {run.kind === "system" ? <SystemResult r={r} /> : null}
          {run.kind === "network" ? <NetworkResult r={r} /> : null}
        </>
      ) : null}

      <Panel title={t("Run record")} icon={<FileText size={14} />}>
        <JsonBlock data={run} maxHeight={360} />
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ shared bits */

function HashTable({ hashes, match }: { hashes: any; match?: boolean }) {
  const { t } = useI18n();
  if (!hashes) return null;
  return (
    <Panel title={t("Working copy hashes")} icon={<HashIcon size={14} />}>
      {match === false ? <div className="mb-8"><Banner tone="bad">{t("The working copy hash does not match the registered original hash. Do not rely on this analysis.")}</Banner></div> : null}
      <dl className="kv">
        <dt>SHA-256</dt><dd><Hash value={hashes.sha256} head={24} tail={12} /></dd>
        <dt>SHA-1</dt><dd><Hash value={hashes.sha1} head={20} tail={10} /></dd>
        <dt>MD5</dt><dd><Hash value={hashes.md5} head={16} tail={10} /></dd>
        <dt>{t("Size")}</dt><dd>{fmtBytes(hashes.size)} <span className="muted">({hashes.size} bytes)</span></dd>
        {match !== undefined ? <><dt>{t("Matches registered original")}</dt><dd>{match ? <Badge tone="ok"><CheckCircle2 size={11} />{t("Yes")}</Badge> : <Badge tone="bad"><XCircle size={11} />{t("No")}</Badge>}</dd></> : null}
      </dl>
    </Panel>
  );
}

function Timestamps({ ts }: { ts: any }) {
  const { t } = useI18n();
  if (!ts) return null;
  const keys = Object.keys(ts).filter((k) => !["captured_from", "working_copy_preserved_mtime"].includes(k) && ts[k]);
  return (
    <Panel title={t("Timestamps")} icon={<Clock size={14} />} actions={<span className="muted tiny">{t("Filesystem timestamps are not reliable event times")}</span>}>
      <dl className="kv tight">
        {keys.map((k) => (
          <div key={k} style={{ display: "contents" }}>
            <dt>{t(humanize(k))}</dt>
            <dd className="mono">{String(ts[k]) === "unknown" ? t("Unknown") : fmtDateTime(ts[k])}</dd>
          </div>
        ))}
        <dt>{t("Working copy mtime preserved")}</dt><dd>{ts.working_copy_preserved_mtime ? <Badge tone="ok">{t("Yes")}</Badge> : <Badge tone="warn">{t("No")}</Badge>}</dd>
      </dl>
      {ts.captured_from ? <div className="muted tiny mt-8">{ts.captured_from}</div> : null}
    </Panel>
  );
}

function ImageMeta({ info }: { info: any }) {
  const { t } = useI18n();
  if (!info) return null;
  const p = info.properties || {};
  const exif = info.exif || {};
  const exifKeys = Object.keys(exif);
  const ph = info.perceptual_hashes || {};
  return (
    <div className="col gap-12" style={{ gap: 12 }}>
      <Panel title={t("Image properties")} icon={<ImageIcon size={14} />}>
        <dl className="kv">
          <dt>{t("Format")}</dt><dd>{p.format || "—"} <span className="muted">({p.mode})</span></dd>
          <dt>{t("Dimensions")}</dt><dd>{p.width} × {p.height} px <span className="muted">({p.megapixels} MP)</span></dd>
          <dt>{t("Frames")}</dt><dd>{p.frames ?? 1} {p.is_animated ? `· ${t("animated")}` : ""}</dd>
          <dt>{t("Decoder integrity check")}</dt><dd>{info.integrity?.status === "ok" ? <Badge tone="ok"><CheckCircle2 size={11} />{t("Passed")}</Badge> : <Badge tone="warn">{t("Warning")}</Badge>} <span className="muted small">{info.integrity?.details}</span></dd>
          <dt>{t("EXIF present")}</dt><dd>{info.exif_present ? <Badge tone="info">{t("Yes")}</Badge> : <Badge tone="neutral">{t("No")}</Badge>}</dd>
        </dl>
      </Panel>
      <Panel title={t("Perceptual hashes (similarity indicators only)")} icon={<Binary size={14} />}>
        <dl className="kv">
          <dt>aHash</dt><dd className="mono">{ph.ahash || "—"}</dd>
          <dt>dHash</dt><dd className="mono">{ph.dhash || "—"}</dd>
        </dl>
        {ph.method ? <div className="muted tiny mt-8">{ph.method}</div> : null}
      </Panel>
      {exifKeys.length > 0 ? (
        <Panel title={`${t("EXIF metadata")} (${exifKeys.length})`} icon={<Table2 size={14} />} flush>
          <div className="table-wrap" style={{ maxHeight: 300, overflowY: "auto" }}>
            <table className="tbl compact">
              <thead><tr><th>{t("Field")}</th><th>{t("Value")}</th></tr></thead>
              <tbody>
                {exifKeys.map((k) => (
                  <tr key={k}><td className="mono muted">{k}</td><td className="break">{typeof exif[k] === "object" ? JSON.stringify(exif[k]) : String(exif[k])}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      ) : null}
      {info.gps ? (
        <Panel title={t("GPS metadata")} icon={<Globe size={14} />}>
          <div className="code">{JSON.stringify(info.gps, null, 2)}</div>
          <div className="muted tiny mt-8">{t("GPS coordinates embedded in a file describe where the capturing device recorded them; they can be edited and do not by themselves place a person at a location.")}</div>
        </Panel>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ file */

function FileResult({ r }: { r: any }) {
  const { t } = useI18n();
  const id = r.identification || {};
  return (
    <div className="grid c2">
      <Panel title={t("File identification")} icon={<FileSearch size={14} />}>
        <dl className="kv">
          <dt>{t("Detected format")}</dt><dd><Badge tone="info">{id.description || id.format || "—"}</Badge></dd>
          <dt>{t("Signature MIME")}</dt><dd className="mono">{id.signature_mime || "—"}</dd>
          <dt>{t("Effective MIME")}</dt><dd className="mono">{id.effective_mime || "—"}</dd>
          <dt>{t("Extension")}</dt><dd className="mono">.{id.extension || "?"}</dd>
          <dt>{t("Extension matches signature")}</dt>
          <dd>{id.extension_match === true ? <Badge tone="ok"><CheckCircle2 size={11} />{t("Yes")}</Badge> : id.extension_match === false ? <Badge tone="bad"><XCircle size={11} />{t("Mismatch")}</Badge> : <Badge tone="neutral">{t("Unknown")}</Badge>}</dd>
          {id.note ? <><dt>{t("Note")}</dt><dd style={{ color: id.extension_match === false ? "var(--red-2)" : undefined }}>{id.note}</dd></> : null}
          <dt>{t("Signature offset")}</dt><dd className="mono">{id.signature_offset ?? "—"}</dd>
          <dt>{t("Signature hex")}</dt><dd className="mono break">{id.signature_hex || "—"}</dd>
          <dt>{t("Header ASCII")}</dt><dd className="mono break small">{id.header_ascii || "—"}</dd>
          <dt>{t("Entropy (sample)")}</dt><dd>{r.entropy_bits_per_byte_sample ?? "—"} bits/byte <span className="muted small">· {fmtBytes(r.entropy_sample_bytes)}</span></dd>
          <dt>{t("Duplicate content")}</dt><dd>{(r.duplicate_of || []).length ? <Badge tone="warn">{r.duplicate_of.join(", ")}</Badge> : <span className="muted">—</span>}</dd>
        </dl>
      </Panel>
      <div className="col gap-12" style={{ gap: 12 }}>
        <HashTable hashes={r.hashes} match={r.hash_matches_registered_original} />
        <Timestamps ts={r.timestamps} />
      </div>
      {r.media_metadata ? <div style={{ gridColumn: "1 / -1" }}><ImageMeta info={r.media_metadata} /></div> : null}
    </div>
  );
}

/* ------------------------------------------------------------------ image */

function ImageResult({ r }: { r: any }) {
  const { t } = useI18n();
  return (
    <div className="col gap-12" style={{ gap: 12 }}>
      <div className="grid c2">
        <HashTable hashes={r.hashes} match={r.hash_matches_registered_original} />
        <Timestamps ts={r.timestamps} />
      </div>
      <ImageMeta info={r.info} />
      {(r.comparisons || []).length > 0 ? (
        <Panel title={t("Comparison with previously analysed images")} icon={<Table2 size={14} />} flush>
          <div className="table-wrap">
            <table className="tbl compact">
              <thead><tr><th>{t("Evidence")}</th><th>{t("Filename")}</th><th>{t("Same bytes")}</th><th className="num">{t("Similarity")}</th><th>{t("Assessment")}</th><th className="num">{t("aHash / dHash distance")}</th></tr></thead>
              <tbody>
                {(r.comparisons as any[]).map((c) => (
                  <tr key={c.evidence_id}>
                    <td className="mono">{c.evidence_id}</td>
                    <td>{c.filename}</td>
                    <td>{c.sha256_match ? <Badge tone="ok">{t("Yes")}</Badge> : <Badge tone="neutral">{t("No")}</Badge>}</td>
                    <td className="num">{c.perceptual?.similarity_percent ?? "—"}%</td>
                    <td><Badge tone={c.perceptual?.assessment === "different_perceptual" ? "neutral" : "warn"}>{t(humanize(c.perceptual?.assessment || "unavailable"))}</Badge></td>
                    <td className="num mono">{c.perceptual?.available ? `${c.perceptual.ahash_distance} / ${c.perceptual.dhash_distance}` : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="card-foot">{t("Perceptual similarity is an investigative lead, not evidence of common origin.")}</div>
        </Panel>
      ) : null}
    </div>
  );
}

function ImageCompareResult({ r }: { r: any }) {
  const { t } = useI18n();
  const a = r.evidence_a || {}, b = r.evidence_b || {};
  const p = r.perceptual || {};
  const tone = r.assessment === "identical_bytes" ? "ok" : r.assessment === "different_perceptual" ? "neutral" : "warn";
  return (
    <div className="col gap-12" style={{ gap: 12 }}>
      <Panel title={t("Comparison result")} icon={<ImageIcon size={14} />}>
        <div className="row wrap" style={{ gap: 10 }}>
          <Badge tone={tone} large>{t(humanize(r.assessment || "unknown"))}</Badge>
          {r.sha256_match ? <Badge tone="ok" large>{t("Byte-identical (SHA-256 match)")}</Badge> : <Badge tone="neutral" large>{t("Different bytes")}</Badge>}
          {p.available ? <Badge tone={p.mean_hamming_distance <= 12 ? "warn" : "neutral"} large>{t("Perceptual similarity")}: {p.similarity_percent}%</Badge> : null}
        </div>
        {p.available ? <div className="muted small mt-8">aHash {t("distance")} {p.ahash_distance} · dHash {t("distance")} {p.dhash_distance} · {t("mean")} {p.mean_hamming_distance}/64</div> : null}
        {r.caveat ? <div className="mt-8"><Banner tone="info">{r.caveat}</Banner></div> : null}
      </Panel>
      <div className="grid c2">
        {[a, b].map((side, i) => (
          <Panel key={i} title={`${t("Evidence")} ${i === 0 ? "A" : "B"} · ${side.id || ""}`} icon={<ImageIcon size={14} />}>
            <div className="strong break">{side.filename}</div>
            <dl className="kv tight mt-8">
              <dt>SHA-256</dt><dd><Hash value={side.sha256} head={18} tail={10} /></dd>
              <dt>{t("Format")}</dt><dd>{side.properties?.format} · {side.properties?.width}×{side.properties?.height} · {side.properties?.mode}</dd>
              <dt>aHash / dHash</dt><dd className="mono">{side.perceptual_hashes?.ahash || "—"} / {side.perceptual_hashes?.dhash || "—"}</dd>
            </dl>
          </Panel>
        ))}
      </div>
      {(r.property_differences || []).length > 0 || (r.metadata_differences || []).length > 0 ? (
        <Panel title={t("Differences")} icon={<Table2 size={14} />} flush>
          <div className="table-wrap">
            <table className="tbl compact">
              <thead><tr><th>{t("Category")}</th><th>{t("Field")}</th><th>A</th><th>B</th></tr></thead>
              <tbody>
                {(r.property_differences || []).map((d: any) => (
                  <tr key={`p-${d.field}`}><td><Badge tone="neutral">{t("Property")}</Badge></td><td className="mono">{d.field}</td><td>{String(d.a ?? "—")}</td><td>{String(d.b ?? "—")}</td></tr>
                ))}
                {(r.metadata_differences || []).map((d: any) => (
                  <tr key={`m-${d.field}`}><td><Badge tone="info">EXIF</Badge></td><td className="mono">{d.field}</td><td className="break">{String(d.a ?? "—")}</td><td className="break">{String(d.b ?? "—")}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      ) : (
        <Banner tone="ok">{t("No differences were found in the compared structural properties or selected EXIF fields.")}</Banner>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ video */

function VideoResult({ r, cid, evidenceId }: { r: any; cid: string; evidenceId: string }) {
  const { t } = useI18n();
  const f = r.format || {};
  const vs: any[] = r.video_streams || [];
  const aus: any[] = r.audio_streams || [];
  const others: any[] = r.other_streams || [];
  const frames: any[] = [...(r.keyframes || []), ...(r.frames || [])];
  const tags = f.tags || {};
  return (
    <div className="col gap-12" style={{ gap: 12 }}>
      <div className="grid c2">
        <Panel title={t("Container")} icon={<Film size={14} />}>
          <dl className="kv">
            <dt>{t("Format")}</dt><dd>{f.format_long_name || f.format_name || "—"}</dd>
            <dt>{t("Duration")}</dt><dd>{f.duration_hms || fmtDuration(f.duration_seconds)}</dd>
            <dt>{t("Size")}</dt><dd>{fmtBytes(f.size_bytes)}</dd>
            <dt>{t("Bit rate")}</dt><dd>{f.bit_rate ? `${Math.round(Number(f.bit_rate) / 1000)} kbps` : "—"}</dd>
            <dt>{t("Major brand")}</dt><dd className="mono">{f.major_brand || "—"}</dd>
            <dt>{t("Encoder")}</dt><dd className="mono small">{f.encoder || "—"}</dd>
            <dt>{t("Creation time (embedded)")}</dt><dd>{r.creation_time || <span className="muted">— {t("not present")}</span>}</dd>
            <dt>{t("Streams")}</dt><dd>{r.stream_count} <span className="muted">({vs.length} video, {aus.length} audio, {others.length} other)</span></dd>
          </dl>
          {Object.keys(tags).length ? (
            <div className="mt-8"><JsonBlock data={tags} label={t("Container tags")} maxHeight={160} /></div>
          ) : null}
        </Panel>
        <Panel title={t("Tools")} icon={<CheckCircle2 size={14} />}>
          <dl className="kv tight">
            <dt>ffprobe</dt><dd className="mono small break">{r.tools?.ffprobe || t("unavailable")}</dd>
            <dt>ffmpeg</dt><dd className="mono small break">{r.tools?.ffmpeg || t("unavailable")}</dd>
            <dt>{t("Frame extraction available")}</dt><dd>{r.tools?.ffmpeg_available ? <Badge tone="ok">{t("Yes")}</Badge> : <Badge tone="warn">{t("No")}</Badge>}</dd>
          </dl>
          {r.analysed_artifact ? <div className="muted tiny mt-8">{r.analysed_artifact}</div> : null}
        </Panel>
      </div>

      {vs.length > 0 ? (
        <Panel title={t("Video streams")} icon={<Film size={14} />} flush>
          <div className="table-wrap">
            <table className="tbl compact">
              <thead><tr><th>#</th><th>{t("Codec")}</th><th>{t("Dimensions")}</th><th>{t("Frame rate")}</th><th>{t("Frames")}</th><th>{t("Duration")}</th><th>{t("Bit rate")}</th><th>{t("Pixel format")}</th><th>{t("Aspect")}</th><th>{t("Rotation")}</th></tr></thead>
              <tbody>
                {vs.map((s) => (
                  <tr key={s.index}>
                    <td className="mono">{s.index}</td><td>{s.codec_name} <span className="muted">({s.profile || "—"})</span></td>
                    <td>{s.width}×{s.height}</td><td>{s.fps_avg ?? s.r_frame_rate}</td><td>{s.nb_frames ?? "—"}</td>
                    <td>{fmtDuration(s.duration)}</td><td>{s.bit_rate ? `${Math.round(Number(s.bit_rate) / 1000)} kbps` : "—"}</td>
                    <td className="mono">{s.pix_fmt || "—"}</td><td>{s.display_aspect_ratio || "—"}</td><td>{s.rotation ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      ) : null}
      {aus.length > 0 ? (
        <Panel title={t("Audio streams")} icon={<Film size={14} />} flush>
          <div className="table-wrap">
            <table className="tbl compact">
              <thead><tr><th>#</th><th>{t("Codec")}</th><th>{t("Channels")}</th><th>{t("Sample rate")}</th><th>{t("Bit rate")}</th><th>{t("Duration")}</th><th>{t("Language")}</th></tr></thead>
              <tbody>
                {aus.map((s) => (
                  <tr key={s.index}><td className="mono">{s.index}</td><td>{s.codec_name}</td><td>{s.channels ?? "—"}</td><td>{s.sample_rate ?? "—"} Hz</td><td>{s.bit_rate ? `${Math.round(Number(s.bit_rate) / 1000)} kbps` : "—"}</td><td>{fmtDuration(s.duration)}</td><td>{s.tags?.language || "—"}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      ) : null}

      <Panel title={`${t("Extracted frames")} (${frames.length})`} icon={<ImageIcon size={14} />}>
        {frames.length === 0 ? (
          <div className="muted">{t("No frames were extracted. Enable frame extraction or check that FFmpeg is installed.")}</div>
        ) : (
          <div className="grid c4">
            {frames.map((fr, i) => (
              <div key={`${fr.path}-${i}`} className="card" style={{ overflow: "hidden" }}>
                <img src={derivedApiUrl(cid, evidenceId, fr.path)} alt={fr.label} loading="lazy" style={{ width: "100%", height: 118, objectFit: "cover", background: "var(--bg-0)", display: "block" }} />
                <div style={{ padding: 7 }}>
                  <div className="row wrap gap-4"><Badge tone={fr.kind === "video_keyframe" ? "info" : "neutral"}>{fr.kind === "video_keyframe" ? t("Keyframe") : t("Frame")}</Badge><span className="mono tiny muted">{Number(fr.timestamp_seconds ?? 0).toFixed(2)}s</span></div>
                  <div className="muted tiny mt-4">{fr.label}</div>
                  <div className="row between mt-4">
                    <span className="muted tiny">{fmtBytes(fr.size)}</span>
                    <a className="btn ghost xs" href={derivedApiUrl(cid, evidenceId, fr.path)} download={fr.filename}><Download size={11} />{t("Download")}</a>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
        {(r.frame_errors || []).length ? (
          <div className="col gap-4 mt-12">
            {(r.frame_errors as string[]).map((e, i) => <Banner key={i} tone="warn">{e}</Banner>)}
          </div>
        ) : null}
        <div className="muted tiny mt-8">{t("Frame timestamps are relative to the start of the video stream and are not absolute event times.")}</div>
      </Panel>
    </div>
  );
}

/* ------------------------------------------------------------------ system */

function SystemResult({ r }: { r: any }) {
  const { t } = useI18n();
  const s = r.summary || {};
  const events: any[] = r.events || [];
  const [tab, setTab] = useState(events.length ? "events" : r.processes ? "processes" : r.registry ? "registry" : "events");
  const [limit, setLimit] = useState(100);
  const shown = events.slice(0, limit);

  return (
    <div className="col gap-12" style={{ gap: 12 }}>
      <Panel title={t("Parsed source")} icon={<ListTree size={14} />}>
        <div className="row wrap" style={{ gap: 8 }}>
          <Badge tone="info" large>{r.log_format || t("System log")}</Badge>
          {s.parsed_events !== undefined ? <Badge tone="neutral" large>{s.parsed_events} {t("event(s)")}</Badge> : null}
          {s.process_count !== undefined ? <Badge tone="neutral" large>{s.process_count} {t("process(es)")}</Badge> : null}
          {s.key_count !== undefined ? <Badge tone="neutral" large>{s.key_count} {t("key(s)")} · {s.value_count} {t("value(s)")}</Badge> : null}
          {r.timeline_candidates !== undefined ? <Badge tone="neutral" large>{r.timeline_candidates} {t("timeline candidate(s)")}</Badge> : null}
          {r.parser?.name ? <span className="muted small">{t("Parser")}: {r.parser.name}</span> : null}
        </div>
        <dl className="kv tight mt-12">
          {s.total_records !== undefined ? <><dt>{t("Total records")}</dt><dd>{s.total_records}</dd></> : null}
          {s.parsed_events !== undefined ? <><dt>{t("Parsed events")}</dt><dd>{s.parsed_events}</dd></> : null}
          {s.events_with_timestamps !== undefined ? <><dt>{t("Events with timestamps")}</dt><dd>{s.events_with_timestamps} <span className="muted">({s.events_without_timestamps} {t("without")})</span></dd></> : null}
          {s.time_range ? <><dt>{t("Time range")}</dt><dd className="mono">{fmtDateTime(s.time_range.start)} → {fmtDateTime(s.time_range.end)}</dd></> : null}
          {s.truncated ? <><dt>{t("Truncated")}</dt><dd><Badge tone="warn">{t("Yes — limit {n} reached").replace("{n}", String(r.parser?.max_events || ""))}</Badge></dd></> : null}
          {r.collected_at ? <><dt>{t("Collected at")}</dt><dd>{fmtDateTime(r.collected_at)}</dd></> : null}
        </dl>
        <div className="row wrap mt-12" style={{ gap: 16 }}>
          {Object.keys(s.levels || {}).length ? <div><span className="label">{t("Levels")}: </span>{Object.entries(s.levels as Record<string, number>).map(([k, v]) => <Badge key={k} tone="neutral" style={{ marginInlineEnd: 4 }}>{k}: {v}</Badge>)}</div> : null}
          {(s.top_providers || []).length ? <div><span className="label">{t("Top providers")}: </span>{(s.top_providers as any[]).map((p) => <Badge key={p.provider} tone="neutral" style={{ marginInlineEnd: 4 }}>{p.provider || "unknown"} · {p.count}</Badge>)}</div> : null}
          {(s.top_event_ids || []).length ? <div><span className="label">{t("Top event IDs")}: </span>{(s.top_event_ids as any[]).map((p) => <Badge key={p.event_id} tone="neutral" style={{ marginInlineEnd: 4 }}>#{p.event_id || "n/a"} · {p.count}</Badge>)}</div> : null}
        </div>
      </Panel>

      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          ...(events.length ? [{ id: "events", label: "Events", icon: <Table2 size={13} />, count: events.length }] : []),
          ...((r.processes || []).length ? [{ id: "processes", label: "Processes", icon: <Binary size={13} />, count: (r.processes || []).length }] : []),
          ...(r.registry ? [{ id: "registry", label: "Registry", icon: <Table2 size={13} />, count: r.registry.interesting_keys?.length || 0 }] : []),
        ]}
      />

      {tab === "events" ? (
        <Panel flush>
          {events.length === 0 ? <div className="empty"><b>{t("No events parsed")}</b></div> : (
            <>
              <div className="table-wrap" style={{ maxHeight: 520, overflowY: "auto" }}>
                <table className="tbl compact">
                  <thead>
                    <tr><th>{t("Timestamp")}</th><th>{t("Certainty")}</th><th>{t("Event ID")}</th><th>{t("Provider")}</th><th>{t("Level")}</th><th>{t("Computer")}</th><th>{t("Message")}</th></tr>
                  </thead>
                  <tbody>
                    {shown.map((e: any, i: number) => (
                      <tr key={i}>
                        <td className="nowrap mono">{e.timestamp ? fmtDateTime(e.timestamp) : <span className="muted">{t("none")}</span>}{e.timestamp_raw && e.timestamp_certainty !== "exact" ? <div className="muted tiny">{t("raw")}: {e.timestamp_raw}</div> : null}</td>
                        <td><Badge tone={e.timestamp_certainty === "exact" ? "ok" : e.timestamp_certainty === "approximate" ? "warn" : "neutral"}>{t(humanize(e.timestamp_certainty || "unknown"))}</Badge></td>
                        <td className="mono">{e.event_id || "—"}</td>
                        <td>{e.provider || "—"}</td>
                        <td>{e.level || "—"}</td>
                        <td className="mono small">{e.computer || "—"}</td>
                        <td className="small dim" style={{ maxWidth: 460 }}>{truncate(e.message || "", 260)}{e.data && typeof e.data === "object" ? <div className="muted tiny mono break">{truncate(JSON.stringify(e.data), 240)}</div> : null}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="card-foot row between">
                <span>{t("Showing")} {shown.length} / {events.length}</span>
                {limit < events.length ? <button className="btn sm" onClick={() => setLimit((l) => l + 200)}>{t("Show more")}</button> : null}
              </div>
            </>
          )}
        </Panel>
      ) : null}

      {tab === "processes" ? (
        <Panel flush>
          <div className="table-wrap" style={{ maxHeight: 520, overflowY: "auto" }}>
            <table className="tbl compact">
              <thead><tr><th>PID</th><th>PPID</th><th>{t("Name")}</th><th>{t("User")}</th><th>{t("Executable")}</th><th>{t("Command line")}</th><th className="num">{t("RSS (MB)")}</th><th>{t("Status")}</th></tr></thead>
              <tbody>
                {(r.processes as any[]).map((p: any, i: number) => (
                  <tr key={i}>
                    <td className="mono">{p.pid}</td><td className="mono">{p.ppid ?? "—"}</td><td className="strong">{p.name}</td><td className="small">{p.username || "—"}</td>
                    <td className="mono tiny break" style={{ maxWidth: 220 }}>{p.exe || "—"}</td>
                    <td className="mono tiny break" style={{ maxWidth: 320 }}>{p.cmdline || "—"}</td>
                    <td className="num mono">{p.memory_rss_mb ?? "—"}</td><td>{p.status || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>
      ) : null}

      {tab === "registry" && r.registry ? (
        <Panel title={t("Registry keys of investigative interest")} icon={<Table2 size={14} />}>
          {(r.registry.interesting_keys || []).length === 0 ? <div className="muted">{t("No notable registry keys matched the heuristic list (persistence locations, Run keys, services).")}</div> : (
            <div className="col gap-4">
              {(r.registry.interesting_keys as any[]).map((k: any, i: number) => (
                <div key={i} className="card" style={{ padding: "8px 10px" }}>
                  <div className="row wrap gap-4">
                    <Badge tone="warn">{t(humanize(k.category || k.reason || "notable"))}</Badge>
                    <span className="mono small break">{k.key}</span>
                  </div>
                  {k.values ? <div className="muted tiny mono mt-4 break">{truncate(JSON.stringify(k.values), 300)}</div> : null}
                </div>
              ))}
            </div>
          )}
          <JsonBlock data={r.registry} label={t("Registry summary")} maxHeight={240} />
        </Panel>
      ) : null}
    </div>
  );
}

/* ------------------------------------------------------------------ network */

function NetworkResult({ r }: { r: any }) {
  const { t } = useI18n();
  const s = r.summary || {};
  const [tab, setTab] = useState("flows");
  const protoEntries = Object.entries(s.protocols || {}) as [string, number][];
  const appEntries = Object.entries(s.app_protocols || {}) as [string, number][];
  const maxProto = Math.max(1, ...protoEntries.map(([, v]) => Number(v) || 0));

  return (
    <div className="col gap-12" style={{ gap: 12 }} dir="ltr">
      <div className="grid c6" dir="ltr">
        <div className="metric info"><div className="metric-label">{t("Packets")}</div><div className="metric-value">{s.total_packets ?? 0}</div><div className="metric-sub">{fmtBytes(s.total_bytes)}</div></div>
        <div className="metric"><div className="metric-label">{t("Unique IPs")}</div><div className="metric-value">{s.unique_ip_count ?? 0}</div><div className="metric-sub">{t("flows")}: {s.flow_count ?? 0}</div></div>
        <div className="metric"><div className="metric-label">{t("Duration")}</div><div className="metric-value" style={{ fontSize: 17 }}>{fmtDuration(s.duration_seconds)}</div><div className="metric-sub">{s.time_range?.start ? fmtDateTime(s.time_range.start) : "—"}</div></div>
        <div className="metric"><div className="metric-label">DNS</div><div className="metric-value">{s.dns_record_count ?? 0}</div><div className="metric-sub">{t("queries & responses")}</div></div>
        <div className="metric"><div className="metric-label">HTTP</div><div className="metric-value">{s.http_request_count ?? 0}</div><div className="metric-sub">{t("requests observed")}</div></div>
        <div className="metric warn"><div className="metric-label">{t("Malformed / truncated")}</div><div className="metric-value">{s.malformed_packets ?? 0}<small>/ {s.truncated ? t("truncated") : "ok"}</small></div><div className="metric-sub">{r.parser?.name}</div></div>
      </div>

      <div className="grid c2" dir="ltr">
        <Panel title={t("Transport protocols")} icon={<Network size={14} />}>
          {protoEntries.length === 0 ? <span className="muted">—</span> : protoEntries.map(([k, v]) => (
            <div key={k} className="bar-row" style={{ marginBottom: 6 }}>
              <span className="mono">{k}</span>
              <div className="track"><i style={{ width: `${Math.round((Number(v) / maxProto) * 100)}%` }} /></div>
              <span className="mono right">{v}</span>
            </div>
          ))}
        </Panel>
        <Panel title={t("Application protocols")} icon={<Globe size={14} />}>
          {appEntries.length === 0 ? <span className="muted">—</span> : appEntries.map(([k, v]) => (
            <div key={k} className="bar-row" style={{ marginBottom: 6 }}>
              <span className="mono">{k}</span>
              <div className="track"><i style={{ width: `${Math.round((Number(v) / maxProto) * 100)}%`, background: "var(--info)" }} /></div>
              <span className="mono right">{v}</span>
            </div>
          ))}
          <div className="muted tiny mt-8">{t("Protocol classification is based on ports and payload heuristics.")}</div>
        </Panel>
      </div>

      <div dir="ltr">
      <Tabs
        value={tab}
        onChange={setTab}
        tabs={[
          { id: "flows", label: "Conversations", count: (r.conversations || []).length },
          { id: "dns", label: "DNS", count: (r.dns_records || []).length },
          { id: "http", label: "HTTP", count: (r.http_requests || []).length },
          { id: "ip", label: "IP relationships", count: (r.ip_relationships || []).length },
          { id: "ips", label: "Unique IPs", count: (s.unique_ips || []).length },
        ]}
      />
      </div>

      {tab === "flows" ? (
        <Panel flush>
          {(r.conversations || []).length === 0 ? <div className="empty"><b>{t("No conversations parsed")}</b></div> : (
            <div className="table-wrap" style={{ maxHeight: 460, overflowY: "auto" }}>
              <table className="tbl compact">
                <thead><tr><th>{t("Source")}</th><th>{t("Destination")}</th><th>{t("Protocol")}</th><th>{t("Application")}</th><th className="num">{t("Packets")}</th><th className="num">{t("Bytes")}</th><th>{t("First seen")}</th><th>{t("Last seen")}</th><th>TCP flags</th></tr></thead>
                <tbody>
                  {(r.conversations as any[]).map((c, i) => (
                    <tr key={i}>
                      <td className="mono">{c.src}:{c.src_port ?? "—"}</td>
                      <td className="mono">{c.dst}:{c.dst_port ?? "—"}</td>
                      <td><Badge tone="neutral">{c.protocol}</Badge></td>
                      <td>{c.app_protocol ? <Badge tone="info">{c.app_protocol}</Badge> : <span className="muted">—</span>}</td>
                      <td className="num mono">{c.packets}</td>
                      <td className="num mono">{fmtBytes(c.bytes)}</td>
                      <td className="nowrap mono small">{fmtDateTime(c.first_seen)}</td>
                      <td className="nowrap mono small">{fmtDateTime(c.last_seen)}</td>
                      <td className="mono small">{(c.tcp_flags_seen || []).join(" ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          <div className="card-foot">{t("Showing up to 1,000 largest directional flows. Import to the timeline creates events from flow start times; these are packet capture times, not user activity times.")}</div>
        </Panel>
      ) : null}

      {tab === "dns" ? (
        <Panel flush>
          {(r.dns_records || []).length === 0 ? <div className="empty"><b>{t("No DNS records observed")}</b></div> : (
            <div className="table-wrap" style={{ maxHeight: 460, overflowY: "auto" }}>
              <table className="tbl compact">
                <thead><tr><th>{t("Time")}</th><th>{t("Client")}</th><th>{t("Server")}</th><th>{t("Query")}</th><th>{t("Type")}</th><th>{t("Response")}</th><th>{t("Answers")}</th></tr></thead>
                <tbody>
                  {(r.dns_records as any[]).map((d, i) => (
                    <tr key={i}>
                      <td className="nowrap mono small">{fmtDateTime(d.time)}</td>
                      <td className="mono">{d.client}</td><td className="mono">{d.server}</td>
                      <td className="mono break">{d.query}</td><td>{d.qtype}</td>
                      <td>{d.is_response ? <Badge tone="info">response {d.rcode !== null && d.rcode !== undefined ? `(${d.rcode})` : ""}</Badge> : <Badge tone="neutral">query</Badge>}</td>
                      <td className="mono small break">{(d.answers || []).map((a: any) => `${a.type} ${a.data}`).join(", ") || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      ) : null}

      {tab === "http" ? (
        <Panel flush>
          {(r.http_requests || []).length === 0 ? <div className="empty"><b>{t("No HTTP requests observed")}</b></div> : (
            <div className="table-wrap" style={{ maxHeight: 460, overflowY: "auto" }}>
              <table className="tbl compact">
                <thead><tr><th>{t("Time")}</th><th>{t("Source")}</th><th>{t("Destination")}</th><th>{t("Method")}</th><th>{t("Host")}</th><th>{t("Target")}</th><th>User-Agent</th></tr></thead>
                <tbody>
                  {(r.http_requests as any[]).map((h, i) => (
                    <tr key={i}>
                      <td className="nowrap mono small">{fmtDateTime(h.time)}</td>
                      <td className="mono">{h.src}:{h.src_port}</td><td className="mono">{h.dst}:{h.dst_port}</td>
                      <td><Badge tone="neutral">{h.method}</Badge></td><td className="mono">{h.host || "—"}</td>
                      <td className="mono break" style={{ maxWidth: 260 }}>{h.target || "—"}</td>
                      <td className="small dim break" style={{ maxWidth: 240 }}>{h.user_agent || "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      ) : null}

      {tab === "ip" ? (
        <Panel flush>
          {(r.ip_relationships || []).length === 0 ? <div className="empty"><b>{t("No IP relationships")}</b></div> : (
            <div className="table-wrap" style={{ maxHeight: 460, overflowY: "auto" }}>
              <table className="tbl compact">
                <thead><tr><th>IP A</th><th>IP B</th><th className="num">{t("Packets")}</th><th className="num">{t("Bytes")}</th><th>{t("Protocols")}</th><th>{t("Applications")}</th><th>{t("Ports")}</th><th>{t("First seen")}</th></tr></thead>
                <tbody>
                  {(r.ip_relationships as any[]).map((p, i) => (
                    <tr key={i}>
                      <td className="mono">{p.ip_a}</td><td className="mono">{p.ip_b}</td><td className="num mono">{p.packets}</td><td className="num mono">{fmtBytes(p.bytes)}</td>
                      <td>{(p.protocols || []).map((x: string) => <Badge key={x} tone="neutral" style={{ marginInlineEnd: 3 }}>{x}</Badge>)}</td>
                      <td>{(p.app_protocols || []).map((x: string) => <Badge key={x} tone="info" style={{ marginInlineEnd: 3 }}>{x}</Badge>)}</td>
                      <td className="mono small">{(p.ports || []).join(", ")}</td>
                      <td className="nowrap mono small">{fmtDateTime(p.first_seen)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Panel>
      ) : null}

      {tab === "ips" ? (
        <Panel>
          <div className="row wrap" style={{ gap: 6 }}>
            {(s.unique_ips || []).map((ip: string) => <Badge key={ip} tone="neutral">{ip}</Badge>)}
          </div>
          <div className="muted tiny mt-8">{t("An IP address identifies an interface at a point in time, not a person. Do not infer a person's location or identity from an IP address alone.")}</div>
        </Panel>
      ) : null}
    </div>
  );
}
