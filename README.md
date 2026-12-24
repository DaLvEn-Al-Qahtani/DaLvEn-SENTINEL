
<div align="center">

# DaLvEn SENTINEL

### Intelligence Investigation & Digital Forensics Workstation

A local-first investigation environment for digital forensics, OSINT, evidence management, and intelligence analysis.

[![Platform](https://img.shields.io/badge/Platform-Windows-555555?style=flat-square)](https://github.com/DaLvEn-Al-Qahtani/DaLvEn-SENTINEL)
[![Backend](https://img.shields.io/badge/Backend-Python%20%7C%20FastAPI-555555?style=flat-square)](https://fastapi.tiangolo.com/)
[![Frontend](https://img.shields.io/badge/Frontend-React%20%7C%20TypeScript-555555?style=flat-square)](https://react.dev/)
[![Storage](https://img.shields.io/badge/Storage-JSON%20Only-555555?style=flat-square)](#workspace-architecture)
[![Mode](https://img.shields.io/badge/Deployment-Local--First-555555?style=flat-square)](#project-overview)

**Developed by DaLvEn**

</div>

---

## 01. Project Overview

**DaLvEn SENTINEL** is a local-first intelligence investigation and digital forensics workstation designed to organize, examine, correlate, and document investigation data within a single environment.

The application combines digital evidence management, forensic analysis, OSINT collection, link analysis, timeline correlation, and structured reporting.

It runs entirely on the local machine and uses a lightweight architecture.

### Core Architecture

| Component | Technology |
|---|---|
| Backend | Python + FastAPI |
| Frontend | React + TypeScript |
| Workspace Storage | JSON files |
| Evidence Integrity | SHA-256 |
| Link Analysis | D3.js |
| Geographic Data | Bundled Natural Earth topology |
| PDF Reporting | ReportLab |
| Video Analysis | FFmpeg / FFprobe |

### Architecture Principles

- Local-first processing.
- JSON-only workspace storage.
- No SQL database.
- No Docker dependency.
- No cloud services.
- No telemetry.
- No external map tiles or web fonts.
- External network access is limited to explicitly requested OSINT lookups.
- English and Arabic interfaces with full RTL support.

---

## 02. Quick Start

### Windows — Recommended

The easiest way to launch SENTINEL is through the included startup script.

1. Open the project directory.
2. Double-click `start.bat`.
3. Wait for the application to start.
4. Your browser should open automatically.

Application URL:

```text
http://127.0.0.1:8000
```

To stop the server, press:

```text
Ctrl + C
```

### First-Time Setup

Run `setup.bat` once when using a new machine, or when the virtual environment or frontend build is missing.

### Manual Launch

From PowerShell or CMD:

```powershell
cd DaLvEn-SENTINEL

.\.venv\Scripts\python.exe backend\run.py
```

Open:

```text
http://127.0.0.1:8000
```

### Advanced Launch Options

Run without automatically opening the browser:

```powershell
.\.venv\Scripts\python.exe backend\run.py --host 127.0.0.1 --port 8000 --no-browser
```

---

## 03. System Requirements

| Requirement | Version / Details |
|---|---|
| Operating System | Windows |
| Python | 3.11+ |
| Node.js | 18+ |
| npm | Required for frontend installation/build |
| FFmpeg | Optional |
| FFprobe | Optional |

**Notes:**

- Node.js is only required for frontend installation, building, or development mode.
- FFmpeg and FFprobe enable video metadata extraction and keyframe extraction.
- Windows Event Log capture uses `Get-WinEvent` and is available on Windows only.

---

## 04. Application Modules

SENTINEL contains 12 integrated modules designed to support different stages of an investigation.

| # | Module | Route | Description |
|---|---|---|---|
| 01 | Operations Center | `#/operations` | Workspace overview, case status, evidence integrity, OSINT review, hypotheses, activity, and system errors. |
| 02 | Case Management | `#/cases` | Create, edit, close, and reopen cases. Manage objectives, investigation questions, analyst notes, and closure summaries. |
| 03 | Evidence Vault | `#/evidence` | Preserve original files, calculate SHA-256 hashes, manage working copies, maintain chain of custody, and verify evidence integrity. |
| 04 | Forensics Lab | `#/forensics` | File identification, hashes, entropy, strings, EXIF, video metadata, system logs, registry analysis, process snapshots, and PCAP analysis. |
| 05 | OSINT Center | `#/osint` | Controlled lookups for domains, IP addresses, emails, usernames, URLs, and certificates. |
| 06 | Link Analysis | `#/graph` | Interactive relationship graph, typed connections, evidence-based relationships, and candidate-match review. |
| 07 | Timeline | `#/timeline` | Investigation events, collection timestamps, temporal correlation, source-lane views, and JSON/CSV export. |
| 08 | Intel Fusion | `#/fusion` | Deterministic offline analysis of confirmed, potential, conflicting, and missing findings. |
| 09 | Hypotheses | `#/hypotheses` | Testable hypotheses with confidence, justification, supporting evidence, contradicting evidence, and alternative explanations. |
| 10 | GEOINT | `#/geoint` | Offline geographic visualization, GeoJSON import/export, proximity analysis, and spatial correlation. |
| 11 | Reporting | `#/reports` | Structured investigation reports, live preview, PDF/JSON export, and SHA-256 export history. |
| 12 | Audit & Integrity | `#/audit` | Append-only audit records, error logs, integrity verification, system capabilities, and workspace information. |

### Additional Interface Features

- English / Arabic language support.
- Full right-to-left layout.
- Language switching through the sidebar.
- Dark graphite interface.
- Muted silver typography.
- Restrained red accent colors.

---

## 05. Module Details

### 5.1 Operations Center

Provides a consolidated view of the investigation workspace.

Includes:

- Open cases.
- Evidence integrity status.
- OSINT review state.
- Hypothesis status.
- Outstanding investigation gaps.
- Recent activity.
- System errors.

All displayed figures are computed from stored records.

### 5.2 Case Management

Provides the primary organizational structure for investigations.

Includes:

- Case creation and editing.
- Case closure and reopening.
- Investigation objectives.
- Investigation questions and resolutions.
- Analyst notes.
- Closure summaries.

Other modules operate within the active case context.

### 5.3 Evidence Vault

Manages digital evidence while preserving original files.

Includes:

- Read-only original acquisition.
- SHA-256 hashing.
- Automatic working-copy creation.
- Derived artifact storage.
- Evidence metadata and tags.
- Chain-of-custody records.
- Access logging.
- Single and bulk integrity verification.
- Original file download.
- Evidence preview.
- Case manifest export.

### 5.4 Forensics Lab

Provides practical forensic triage capabilities.

Supported analysis includes:

**File Analysis**
- File identification through magic bytes and signatures.
- Extension comparison.
- Entropy analysis.
- String extraction.
- Hash calculation.

**Image Analysis**
- Image metadata.
- EXIF extraction.
- Perceptual hash comparison.

**Video Analysis**
- Video metadata.
- FFmpeg keyframe extraction.

**System Analysis**
- JSON, CSV, XML, EVTX, and `.reg` parsing.
- Windows registry heuristics.
- Process snapshots.
- Windows Event Log capture.

**Network Analysis**
- PCAP parsing.
- Protocol statistics.
- Network conversations.
- DNS analysis.
- HTTP analysis.
- Network flows.

Live Windows event-log snapshots are automatically preserved as evidence.

### 5.5 OSINT Center

Provides controlled external lookups.

| Target | Supported Lookups |
|---|---|
| Domain | DNS, WHOIS, RDAP, crt.sh |
| IP Address | RDAP, Geolocation, ASN, Reverse DNS |
| Email | MX, Gravatar |
| Username | GitHub, GitLab, Keybase |
| URL | SSRF-protected fetch |
| Certificates | Certificate-related lookups |

Each provider request records:

- Source.
- Timestamp.
- Status.
- Confidence.
- Reliability.
- Raw response.

Failed requests are recorded and displayed as failures.

Analysts can review results using:

- Verified.
- Disputed.
- Unverified.

A mandatory analyst note is required during review.

Indicators can be promoted into explicitly analyst-created entities.

### 5.6 Link Analysis

Provides an interactive relationship visualization.

Includes:

- Force-directed graph.
- Offline D3 rendering.
- Graph layers.
- Typed relationships.
- Relationship strength.
- Relationship basis.
- Evidence references.
- Entity and relationship editing.
- Candidate-match review.

Candidate matches are never merged automatically.

### 5.7 Timeline

Organizes investigation events while maintaining the distinction between event time and collection time.

Includes:

- Manual events.
- Evidence-derived events.
- Forensics-derived events.
- Event certainty.
- Event sources.
- List and source-lane views.
- Temporal correlation.
- Shared-key correlation within a defined time window.
- JSON and CSV export.

Evidence-derived events remain read-only.

### 5.8 Intel Fusion

A deterministic offline rule engine operating on case records.

Identifies:

- Confirmed findings.
- Potential findings.
- Conflicting findings.
- Missing information.
- Suggested relationships.
- Analyst findings.

Suggested relationships enter the graph only after analyst promotion.

Analyst findings support:

- Fact.
- Observation.
- Conclusion.
- Confidence.

### 5.9 Hypotheses

Provides a structured environment for evaluating investigative hypotheses.

Includes:

- Testable hypotheses.
- Confidence assessment.
- Mandatory justification.
- Supporting evidence.
- Contradicting evidence.
- Explicit investigation gaps.
- Alternative explanations.

Hypotheses can reference evidence, timeline events, OSINT records, and manual findings.

### 5.10 GEOINT

Provides offline geographic visualization and spatial analysis.

Includes:

- Offline world map.
- Bundled Natural Earth topology.
- Located investigation features.
- GeoJSON import/export.
- Great-circle proximity analysis.
- Shared evidence correlation.
- Entity and event correlation.

IP geolocation is treated as approximate infrastructure information, never as a person's location.

### 5.11 Reporting

Generates structured investigation reports.

Includes:

- Executive summary.
- Investigation scope.
- Methodology.
- Limitations.
- Conclusions.
- Prepared-by information.
- Live report preview.
- PDF export.
- JSON export.
- Export history.
- SHA-256 export hashes.

Facts, observations, hypotheses, and conclusions remain distinct in reports.

A reading legend is included in generated reports.

### 5.12 Audit & Integrity

Provides operational traceability and integrity monitoring.

Includes:

- Append-only audit log.
- Case filtering.
- Category filtering.
- Status filtering.
- Text filtering.
- Paginated records.
- Error log with tracebacks.
- Audit log export.
- Bulk integrity verification.
- System capabilities.
- Workspace storage information.

---

## 06. Workspace Architecture

SENTINEL uses a JSON-based local workspace.

No SQL database or external database server is required.

### Directory Structure

```text
data/
│
├── meta.json
│   └── Workspace metadata
│
├── audit.json
│   └── Append-only operation log and error log
│
├── cases/
│   └── CASE-YYYY-NNNN.json
│       └── Case records
│
└── evidence/
    └── <CASE>/
        └── <EVIDENCE>/
            │
            ├── original
            │   └── Preserved original file
            │
            ├── working/
            │   └── Working copy used for analysis
            │
            └── derived/
                └── Analysis artifacts
```

### Storage Integrity

The workspace implements:

- Atomic writes using temporary files and replacement.
- Per-workspace locking.
- Read-only original evidence.
- Read-only working copies.
- SHA-256 verification.
- Custody log recording.
- Audit log recording.

### Backup

To create a workspace backup:

1. Stop the server.
2. Copy the entire `data/` directory.
3. Store the backup independently.

For evidential use, maintain independent copies and consider hashing or archiving the workspace itself.

### Workspace Reset

To reset the workspace:

1. Stop the server.
2. Rename or delete the `data/` directory.
3. Restart the application.

The directory will be recreated on the next startup.

**Warning:** Do not delete `data/` if it contains real investigation material.

---

## 07. Configuration

SENTINEL supports the following environment variables.

| Variable | Default | Description |
|---|---|---|
| `SENTINEL_DATA_DIR` | `<project>/data` | Workspace location |
| `SENTINEL_HOST` / `--host` | `127.0.0.1` | Server bind address |
| `SENTINEL_PORT` / `--port` | `8000` | Server port |
| `SENTINEL_OSINT_ENABLED` | `1` | Set to `0` to disable external OSINT calls |
| `SENTINEL_OSINT_TIMEOUT` | `12` | Per-provider timeout in seconds |
| `SENTINEL_MAX_UPLOAD_MB` | `1024` | Maximum upload size |
| `SENTINEL_MAX_PCAP_PACKETS` | `250000` | PCAP analysis packet limit |
| `SENTINEL_MAX_EVENTS_PER_ANALYSIS` | `5000` | System-log event limit |
| `SENTINEL_FFMPEG` | From PATH | Explicit FFmpeg path |
| `SENTINEL_FFPROBE` | From PATH | Explicit FFprobe path |

For evidential work, keep the server bound to `127.0.0.1` unless there is a specific operational requirement to change it.

---

## 08. Development Mode

SENTINEL supports a separate development environment.

Run:

```text
start-dev.bat
```

Development services:

| Service | Address |
|---|---|
| FastAPI Backend | `http://127.0.0.1:8000` |
| Vite Frontend | `http://localhost:5173` |

The Vite development server proxies `/api` requests to the backend.

### Production Mode

Run:

```text
start.bat
```

Production mode serves the built frontend bundle directly through FastAPI.

Use production mode for actual evidence work.

---

## 09. Testing & Verification

### Backend Tests

Run the offline test suite:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q
```

The default test suite runs offline.

Real-network OSINT tests are marked with `network` and are deselected by default.

To explicitly run network tests:

```powershell
.\.venv\Scripts\python.exe -m pytest backend\tests -q -m network
```

### Frontend Type Check & Build

```powershell
cd frontend

npm.cmd run build
```

### Testing Principles

- Offline tests by default.
- Network tests require explicit opt-in.
- Evidence integrity is verifiable.
- Failures are recorded rather than hidden.
- No simulated investigation figures.

---

## 10. Analytical & Integrity Principles

SENTINEL is designed around traceability, evidence preservation, and analytical discipline.

### Local Processing First

Investigation records remain on the local machine.

There is no cloud processing, telemetry, or SQL database.

External OSINT requests occur only when explicitly initiated.

### No Fabricated Data

Every displayed number is calculated from stored records.

Failed lookups are shown as failures.

No simulated or illustrative figures are presented as real findings.

### Evidence Preservation

Original files are preserved.

Analysis operates on hash-matched working copies.

Derived artifacts are stored separately.

Evidence access and operations are logged.

### No Automatic Entity Merging

Similar names and shared identifiers generate candidate matches only.

The analyst decides whether a relationship should be recorded.

Even a verified candidate decision does not merge records automatically.

### Epistemic Labelling

The application maintains a distinction between:

- Facts.
- Observations.
- Hypotheses.
- Conclusions.

Hypotheses require confidence justification and alternative explanations.

Event time is kept separate from collection time.

IP geolocation is never treated as a person's location.

Timeline co-occurrence and intelligence-fusion links are investigative leads, not proof of causation.

### Full Traceability

The application uses:

- SHA-256 hashes.
- Chain-of-custody records.
- Audit logs.
- Export hashes.
- Integrity verification.

---

## 11. Limitations & Operational Boundaries

SENTINEL is a local investigation workstation, not a replacement for specialized forensic platforms or certified laboratory procedures.

### Application Architecture

- Single-user local workstation.
- No authentication system.
- No role-based access control.
- No multi-user concurrency.
- Anyone with access to the machine and workspace directory can directly read or modify files.
- The application audit log records application actions, not operating-system-level tampering.

### OSINT Limitations

OSINT providers are third-party public services.

They may:

- Rate-limit requests.
- Block requests.
- Change response formats.
- Return incomplete or outdated information.

WHOIS uses port 43 over a raw socket and may be blocked by some networks.

Email and username checks only confirm information exposed by the supported services.

Mail and username enumeration is limited to the listed providers.

No breach-database or social-network scraping is performed.

### Digital Forensics Limitations

Forensic capabilities are intended for triage-level analysis.

They are not a replacement for specialized tools such as EnCase, FTK, or Autopsy.

Supported capabilities include:

- Magic-byte identification.
- Hashing.
- EXIF extraction.
- JPEG/PIL properties.
- Perceptual hashes.
- FFmpeg metadata and keyframes.
- Event-log parsing.
- Registry parsing.
- PCAP protocol statistics and conversations.
- Heuristic registry analysis.

The application does not provide:

- Disk imaging.
- Memory forensics.
- File carving.
- Deleted-file recovery.
- Decryption.
- Sandbox detonation.

### Network Analysis Limitations

- PCAP parsing is bounded by the configured packet limit.
- Large captures may be truncated with a warning.
- TLS payloads are not decrypted.

### Windows-Specific Limitations

Live Event Log and registry capture are Windows-specific.

Live capture reads only information accessible to the current user.

### GEOINT Limitations

Proximity analysis uses straight great-circle distance from analyst- or source-supplied coordinates.

It does not account for:

- Terrain.
- Borders.
- Road networks.
- Travel routes.

The map uses offline Natural Earth 1:110m topology.

No street-level imagery or online map tiles are provided.

### Intelligence Fusion Limitations

Intel Fusion is a deterministic rule engine, not an AI model.

Its findings are advisory and limited to implemented rules.

Timeline correlation indicates co-occurrence, not causation.

### Reporting Limitations

Reports are generated from stored records into structured PDF and JSON formats.

PDF layout is functional rather than optimized for print publishing.

Arabic PDF rendering relies on Windows Arial, with DejaVu Sans as a fallback, alongside `arabic-reshaper` and `bidi`.

If no suitable font is available, Arabic PDF output may render poorly.

The detected font capability is available under:

```text
Audit → System capabilities → arabic_pdf_font
```

### Data Protection

There is no encryption at rest.

Protect the workspace using operating-system access controls, disk encryption, and independent offline backups.

---

## 12. Project Structure

```text
DaLvEn-SENTINEL/
│
├── start.bat
├── start-dev.bat
├── setup.bat
│
├── backend/
│   │
│   ├── run.py
│   ├── requirements.txt
│   │
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── storage.py
│   │   ├── schemas.py
│   │   ├── audit.py
│   │   ├── errors.py
│   │   ├── utils.py
│   │   │
│   │   ├── routers/
│   │   │   ├── cases
│   │   │   ├── evidence
│   │   │   ├── forensics
│   │   │   ├── graph
│   │   │   ├── timeline
│   │   │   ├── osint
│   │   │   ├── analysis
│   │   │   ├── geoint
│   │   │   ├── reports
│   │   │   └── system
│   │   │
│   │   └── services/
│   │       ├── cases
│   │       ├── graph
│   │       ├── evidence
│   │       ├── timeline
│   │       ├── forensics_*
│   │       ├── osint
│   │       ├── analysis
│   │       ├── geoint
│   │       ├── reports
│   │       └── dashboard
│   │
│   └── tests/
│       └── pytest test suite
│
├── frontend/
│   │
│   ├── src/
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── styles.css
│   │   │
│   │   ├── pages/
│   │   │   ├── Operations
│   │   │   ├── Cases
│   │   │   ├── Evidence
│   │   │   ├── Forensics
│   │   │   ├── ForensicsRun
│   │   │   ├── Osint
│   │   │   ├── Graph
│   │   │   ├── GraphCanvas
│   │   │   ├── GraphForms
│   │   │   ├── Timeline
│   │   │   ├── Fusion
│   │   │   ├── Hypotheses
│   │   │   ├── Geoint
│   │   │   ├── Reports
│   │   │   ├── ReportPreview
│   │   │   └── Audit
│   │   │
│   │   ├── components/
│   │   │   └── ui.tsx
│   │   │
│   │   └── lib/
│   │       ├── api.ts
│   │       ├── store.tsx
│   │       ├── i18n.tsx
│   │       ├── i18n-ar.ts
│   │       ├── types.ts
│   │       ├── format.ts
│   │       └── labels.ts
│   │
│   └── dist/
│       └── Production frontend bundle
│
└── data/
    └── Local JSON workspace and evidence store
```

---

## 13. Security & Legal Notice

DaLvEn SENTINEL is intended for lawful digital investigations, authorized security research, forensic examination, and OSINT activities.

Use the application only on systems, accounts, networks, and data that you own or are explicitly authorized to investigate.

The analyst is responsible for ensuring that all investigation activities comply with applicable laws, regulations, and authorization requirements.

---

<div align="center">

### DaLvEn SENTINEL

**Intelligence. Evidence. Analysis. Integrity.**

Developed by **DaLvEn**

[GitHub Repository](https://github.com/DaLvEn-Al-Qahtani/DaLvEn-SENTINEL)

</div>
