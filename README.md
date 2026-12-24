# DaLvEn SENTINEL

**Local-first intelligence investigation & digital forensics workstation** — واجهة عمل محلية للتحقيق الاستخباري والطب الشرعي الرقمي.

> Runs entirely on your machine. Python (FastAPI) backend + React/TypeScript frontend, JSON-only workspace storage, no SQL database, no Docker, no cloud services, no external map tiles or web fonts. Arabic (RTL) and English UI.

---

## Quick start — كيف التشغيل

### الطريقة الأسهل (Windows)

1. انقر مزدوجاً على **`start.bat`** (أو شغّل `setup.bat` مرة واحدة فقط إذا نقلت المجلد إلى جهاز آخر / حُذف `.venv` أو `frontend\dist`).
2. سيفتح المتصفح تلقائياً على: **http://127.0.0.1:8000**
3. لإيقاف الخادم: اضغط `Ctrl+C` في نافذة الأوامر.

### From a terminal (PowerShell / CMD)

```powershell
cd C:\Users\snokr\OneDrive\Desktop\DaLvEn-Sentinel
.\.venv\Scripts\python.exe backend\run.py
```

Then open <http://127.0.0.1:8000>. Useful options:

```powershell
.\.venv\Scripts\python.exe backend\run.py --host 127.0.0.1 --port 8000 --no-browser
```

- **No credentials / no login.** SENTINEL is a single-analyst local workstation; the actor recorded in custody and audit logs is `Local Analyst`. Keep the machine and the `data` folder protected.
- **First time only** (new machine): run `setup.bat`, or manually:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
cd frontend
npm.cmd install
npm.cmd run build
```

Requirements: Python 3.11+, Node.js 18+ (only needed to build the UI or run dev mode). FFmpeg/FFprobe on PATH are optional (video metadata & keyframe extraction). Windows Event Log capture uses `Get-WinEvent` on Windows only.

### Development mode

`start-dev.bat` runs the API with auto-reload on port 8000 and Vite on <http://localhost:5173> (proxying `/api` to 8000). The production mode (`start.bat`) serves the built bundle from FastAPI — use that for real evidence work.

---

## The 14 modules

| # | Module | Route | What it does |
|---|--------|-------|--------------|
| 1 | **Operations Center** | `#/operations` | Live workspace posture: open cases, evidence integrity, OSINT review state, hypotheses, open gaps, recent activity, system errors — every figure computed from stored records. |
| 2 | **Case Management** | `#/cases` | Create / edit / close / reopen cases with objectives, investigation questions (with resolutions), analyst notes and closure summary. All other modules are scoped to the active case. |
| 3 | **Evidence Vault** | `#/evidence` | Acquire files as read-only preserved originals (SHA-256), automatic working copy + derived folder, metadata, tags, chain of custody, access log, single & bulk integrity verification, original download, preview, case manifest export. |
| 4 | **Forensics Lab** | `#/forensics` | File identification (magic/signature vs extension, entropy, strings, hashes), image/EXIF analysis and perceptual-hash comparison, video metadata + FFmpeg keyframe extraction, system log parsing (JSON/CSV/XML/EVTX/.reg), Windows registry heuristics, process snapshot, PCAP network analysis (protocols, conversations, DNS, HTTP, flows) and live Windows event-log capture (snapshot auto-preserved as evidence). |
| 5 | **OSINT Center** | `#/osint` | Controlled external lookups: domain (DNS, WHOIS, RDAP, crt.sh), IP (RDAP, geo/ASN, reverse DNS), email (MX, Gravatar), username (GitHub, GitLab, Keybase), URL (SSRF-protected fetch), certificates. Each provider call records source, time, status, confidence, reliability and raw response; failures are shown as failures. Analyst review (verified / disputed / unverified) with mandatory note; indicators can be promoted to explicitly analyst-created entities. |
| 6 | **Link Analysis** | `#/graph` | Force-directed link chart (offline d3) with layers, typed relationships (strength, basis, evidence), entity/relationship editing, candidate-match review from shared identifiers or similar names. **Candidate matches are never merged automatically.** |
| 7 | **Timeline** | `#/timeline` | Events kept distinct by *event time* vs *collection time*, certainty and source. Manual, evidence-derived (read-only) and forensics-derived events; list and source-lane views; temporal correlation by shared keys within a window; JSON/CSV export. |
| 8 | **Intel Fusion** | `#/fusion` | Deterministic, offline rule engine over the case file: confirmed / potential / conflicting / missing findings, suggested links that enter the graph **only when promoted by the analyst**, analyst findings (fact / observation / conclusion with confidence). |
| 9 | **Hypotheses** | `#/hypotheses` | Testable hypotheses with confidence + mandatory justification, supporting and contradicting evidence balance, explicit gaps, alternative explanation; links to evidence, timeline events, OSINT records or manual findings. |
| 10 | **GEOINT** | `#/geoint` | Offline world map (bundled Natural Earth topology) with located features, GeoJSON import/export, spatial analysis (great-circle proximity pairs, shared evidence / entities / events). IP geolocation is marked as approximate infrastructure only — never a person's location. |
| 11 | **Reporting** | `#/reports` | Report draft (executive summary, scope, methodology, limitations, conclusions, prepared by), live preview, PDF (Latin + shaped Arabic, embedded fonts) and JSON export, export history with SHA-256. Facts, observations, hypotheses and conclusions are kept distinct; a reading legend is always included. |
| 12 | **Audit & Integrity** | `#/audit` | Append-only audit log of every action (filter by case / category / status / text, paged), error log with tracebacks, export of the audit log, bulk integrity verification, system capabilities and workspace storage facts. |

Plus: bilingual **English / العربية** with full RTL layout (language toggle in the sidebar), premium dark graphite design with muted silver text and restrained red accents.

---

## Where your data lives

```
data/
  meta.json                     workspace metadata
  audit.json                    append-only operation log + error log
  cases/CASE-YYYY-NNNN.json     one JSON document per case (all case records)
  evidence/<CASE>/<EVIDENCE>/
    original                    preserved read-only original (never analysed)
    working/                    read-only working copy (analyses read this)
    derived/                    analysis artifacts (e.g. extracted keyframes)
```

- Writes are atomic (temp file + replace) and guarded by a per-workspace lock.
- Originals and the working copy are set read-only; verification re-hashes the original on demand and records the result in the custody log and audit log.
- **Backup = copy the whole `data` folder while the server is stopped.** For evidential use, keep independent copies and consider hashing/archiving the workspace itself.
- Reset to an empty workspace: stop the server and rename or delete `data/` (it is recreated on next start). Do not delete `data/` if it holds real case material.

### Environment variables

| Variable | Default | Meaning |
|----------|---------|---------|
| `SENTINEL_DATA_DIR` | `<project>/data` | Workspace location |
| `SENTINEL_HOST` / `--host` | `127.0.0.1` | Bind address (keep localhost for evidential work) |
| `SENTINEL_PORT` / `--port` | `8000` | Port |
| `SENTINEL_OSINT_ENABLED` | `1` | Set `0` to disable all external OSINT calls |
| `SENTINEL_OSINT_TIMEOUT` | `12` | Per-provider timeout (seconds) |
| `SENTINEL_MAX_UPLOAD_MB` | `1024` | Max upload size |
| `SENTINEL_MAX_PCAP_PACKETS` | `250000` | PCAP packet analysis cap |
| `SENTINEL_MAX_EVENTS_PER_ANALYSIS` | `5000` | System-log event cap |
| `SENTINEL_FFMPEG` / `SENTINEL_FFPROBE` | from PATH | Explicit ffmpeg/ffprobe paths |

---

## Tests

```powershell
cd C:\Users\snokr\OneDrive\Desktop\DaLvEn-Sentinel
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

- Default suite is offline; real-network OSINT tests are marked `network` and deselected by default (`-m network` to opt in).
- Frontend type-check + production build: `cd frontend && npm.cmd run build`.

---

## Design principles (enforced in code)

- **Local processing first.** No cloud, no telemetry, no SQL; JSON files only. OSINT lookups are the only outbound network calls and only when you explicitly run them.
- **No fabricated data.** Every number in the UI is computed from stored records. Failed OSINT lookups are displayed as failures. No simulated or illustrative figures.
- **Originals preserved.** Analyses operate only on hash-matched working copies; derived artifacts are stored separately; every access and operation is logged.
- **No automatic entity merging.** Similar names or shared identifiers only produce candidate matches for analyst decision; even a "verified" decision does not merge records.
- **Epistemic labelling.** Facts, observations, hypotheses (with confidence justification and alternative explanations) and conclusions are kept distinct across UI and reports; event time is separated from collection time; IP geolocation is never treated as a person's location; timeline co-occurrence and fusion links are leads, not proof of causation.
- **Full traceability.** SHA-256 hashes, chain of custody, audit log, export hashes.

---

## Limitations (honest list)

- **Single-user, local workstation.** No authentication, roles or multi-user concurrency; anyone with access to the machine and the `data` folder can read or edit files directly. The audit log records application actions, not OS-level tampering.
- **OSINT providers are third-party public services** and may rate-limit, block or change their responses; results are observational and may be outdated or incomplete. WHOIS is fetched from port 43 over a raw socket and may be blocked by some networks. Email Gravatar/MX and username checks only confirm what those services expose.
- **Mail/username enumeration is limited** to the providers listed above; no breach-database or social-network scraping is performed.
- **Forensics depth is triage-level**, not a replacement for certified tools (EnCase/FTK/Autopsy): magic-byte sniffing, hashing, EXIF, JPEG/PIL properties, perceptual hashes (aHash/dHash), FFmpeg metadata/keyframes, event-log and .reg parsing, PCAP protocol statistics/conversations, heuristic registry keys. No disk imaging, memory forensics, file-carving, deleted-file recovery, decryption or sandbox detonation.
- **PCAP parsing** is bounded by the packet cap; very large captures are truncated with a warning. TLS payloads are not decrypted.
- **Windows-specific live capture** (Event Log, registry) is unavailable on other OSes; live capture reads only what the current user is permitted to read.
- **GEOINT proximity** is straight great-circle distance from analyst/source-supplied coordinates; it does not account for terrain, borders or route networks. The map is offline Natural Earth 1:110m — no street-level imagery or online tiles.
- **Fusion is a deterministic rule engine** (not an AI model); its findings are advisory and limited to the rules implemented. Timeline correlation asserts co-occurrence, never causation.
- **Reports** are generated from stored records into a clean, structured PDF/JSON; the PDF layout is functional rather than typeset for print publishing. Arabic PDF output relies on Windows Arial (fallback DejaVu Sans) and arabic-reshaper/bidi; if no suitable font is found, Arabic export may render poorly (see Audit → System capabilities → `arabic_pdf_font`).
- **No encryption at rest.** Protect the workspace with OS-level access controls / disk encryption and offline backups.
- **Use only on targets you are legally authorised to investigate.**

---

## Project layout

```
DaLvEn-Sentinel/
  start.bat / start-dev.bat / setup.bat     launchers (Windows)
  backend/
    run.py                                  uvicorn launcher (opens browser)
    requirements.txt
    app/
      main.py, config.py, storage.py, schemas.py, audit.py, errors.py, utils.py
      routers/   cases, evidence, forensics, graph, timeline, osint, analysis, geoint, reports, system
      services/  cases, graph, evidence, timeline, forensics_*, osint, analysis, geoint, reports, dashboard
    tests/                                  pytest suite (offline)
  frontend/
    src/
      App.tsx, main.tsx, styles.css
      pages/      Operations, Cases, Evidence, Forensics, ForensicsRun, Osint, Graph, GraphCanvas, GraphForms,
                  Timeline, Fusion, Hypotheses, Geoint, Reports, ReportPreview, Audit
      components/ ui.tsx (shared primitives)
      lib/        api.ts, store.tsx, i18n.tsx, i18n-ar.ts, types.ts, format.ts, labels.ts
    dist/                                   production bundle served by the backend
  data/                                     local JSON workspace + evidence store
```
