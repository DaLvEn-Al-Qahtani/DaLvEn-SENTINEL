<div align="center">DaLvEn SENTINEL
Local-First Intelligence Investigation & Digital Forensics Workstation

واجهة عمل محلية للتحقيق الاستخباري والطب الشرعي الرقمي.
<p>
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/FastAPI-Backend-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/React-TypeScript-3178C6?logo=react&logoColor=white" alt="React and TypeScript">
  <img src="https://img.shields.io/badge/Storage-Local%20JSON-6B7280" alt="Local JSON storage">
  <img src="https://img.shields.io/badge/Interface-English%20%7C%20Arabic-8B5CF6" alt="English and Arabic">
</p></div>Overview
DaLvEn SENTINEL is a local-first workstation designed to support intelligence investigations, OSINT collection, digital forensics triage, evidence management, link analysis, and investigative reporting.

The application runs on the analyst's machine and combines a Python / FastAPI backend with a React / TypeScript frontend. Investigation data is stored in a local JSON-based workspace.
Project principles
- Local-first architecture: Runs locally without cloud services.
- JSON-only storage: No SQL database is required.
- No Docker dependency: Designed to run directly on the host machine.
- Analyst-controlled OSINT: External lookups run only when explicitly initiated.
- Evidence integrity: Preserved originals, working copies, SHA-256 verification, and chain-of-custody records.
- Bilingual interface: English and Arabic, including RTL layout.
- Offline capabilities: Several investigation and correlation features operate without external services.
Contents
- Quick Start
- Requirements
- Application Modules
- Workspace and Evidence Storage
- Configuration
- Testing
- Development Mode
- Project Structure
- Design and Integrity Principles
- Limitations
- Security and Legal Notice
Quick Start
Windows — Recommended
1. Clone or download the repository.
2. Run setup.bat once to prepare the environment.
3. Run start.bat to launch SENTINEL.
4. The application opens in your default browser.
git clone https://github.com/DaLvEn-Al-Qahtani/DaLvEn-SENTINEL.git
cd DaLvEn-SENTINEL

.\setup.bat
.\start.bat
Open the application manually if the browser does not open:
http://127.0.0.1:8000
To stop the server, press Ctrl+C in the terminal window.
When is setup required? Run setup.bat for the initial installation, after moving the project to another machine, or if the virtual environment (.venv) or frontend build (frontend/dist) is missing.

Run from PowerShell or CMD
If the environment has already been configured:
.\.venv\Scripts\python.exe backend\run.py
Optional arguments:
.\.venv\Scripts\python.exe backend\run.py --host 127.0.0.1 --port 8000 --no-browser
Manual installation
Create the virtual environment and install the backend dependencies:
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Install and build the frontend:
cd frontend
npm.cmd install
npm.cmd run build
cd ..
If PowerShell blocks npm.ps1 because of its execution policy, use npm.cmd as shown above.

Requirements
Component	Requirement	Notes
Operating system	Windows	Required for Windows-specific Event Log and registry capture
Python	3.11+	Backend runtime
Node.js	18+	Required for frontend installation, builds, and development mode
FFmpeg	Optional	Video metadata and keyframe extraction
FFprobe	Optional	Video metadata inspection
Authentication: SENTINEL does not include a login or credential system. It is designed as a single-analyst local workstation. The actor recorded in custody and audit logs is Local Analyst. Protect the host machine and workspace using operating-system access controls.
Application Modules
SENTINEL currently documents 12 core modules.
#	Module	Route	Capabilities
01	Operations Center	#/operations	Workspace status, open cases, evidence integrity, OSINT review state, hypotheses, open gaps, recent activity, and system errors. Metrics are computed from stored records.
02	Case Management	#/cases	Create, edit, close, and reopen cases. Manage objectives, investigation questions and resolutions, analyst notes, and closure summaries. Other modules are scoped to the active case.
03	Evidence Vault	#/evidence	Preserve original files, calculate SHA-256 hashes, create working and derived copies, manage metadata and tags, track chain of custody and access logs, verify integrity, preview and download originals, and export case manifests.
04	Forensics Lab	#/forensics	File signature and extension checks, entropy, strings, hashes, image and EXIF analysis, perceptual-hash comparison, video metadata and FFmpeg keyframes, log parsing, registry heuristics, process snapshots, PCAP analysis, and live Windows Event Log capture.
05	OSINT Center	#/osint	Controlled domain, IP, email, username, URL, and certificate lookups. Supported sources include DNS, WHOIS, RDAP, crt.sh, reverse DNS, MX, Gravatar, GitHub, GitLab, and Keybase. Results retain source metadata, timestamps, status, confidence, reliability, and raw responses for analyst review.
06	Link Analysis	#/graph	Offline force-directed relationship graph with layers, typed relationships, strength and evidence references, entity editing, and candidate-match review. Candidate matches are never merged automatically.
07	Timeline	#/timeline	Track event time separately from collection time, certainty, and source. Supports manual, evidence-derived, and forensics-derived events, source-lane views, temporal correlation, and JSON/CSV export.
08	Intel Fusion	#/fusion	Deterministic offline rule engine that identifies confirmed, potential, conflicting, and missing findings. Suggested links require analyst promotion. Findings are classified as fact, observation, or conclusion with confidence.
09	Hypotheses	#/hypotheses	Create testable hypotheses with confidence and mandatory justification. Track supporting and contradicting evidence, gaps, alternative explanations, and links to evidence, events, OSINT records, or findings.
10	GEOINT	#/geoint	Offline world map using bundled Natural Earth topology, GeoJSON import/export, great-circle proximity analysis, and spatial correlation. IP geolocation is identified as approximate infrastructure data, not a person's location.
11	Reporting	#/reports	Draft structured reports covering executive summary, scope, methodology, limitations, conclusions, and analyst details. Includes live preview, PDF/JSON export, and SHA-256 export history.
12	Audit & Integrity	#/audit	Append-only application audit log with filtering and pagination, error log with tracebacks, audit export, bulk integrity verification, system capabilities, and workspace storage information.
Interface
- English and Arabic language support.
- Full right-to-left (RTL) layout for Arabic.
- Language toggle in the sidebar.
- Dark graphite visual design with muted silver text and restrained red accents.
Workspace and Evidence Storage
All workspace records are stored locally in the data/ directory.
data/
├── meta.json
├── audit.json
├── cases/
│   └── CASE-YYYY-NNNN.json
└── evidence/
    └── <CASE>/
        └── <EVIDENCE>/
            ├── original
            ├── working/
            └── derived/
Path	Purpose
meta.json	Workspace metadata
audit.json	Append-only operation log and application error log
cases/	One JSON document per case
evidence/<CASE>/<EVIDENCE>/original	Preserved, read-only original file
evidence/<CASE>/<EVIDENCE>/working/	Working copy used for analysis
evidence/<CASE>/<EVIDENCE>/derived/	Generated analysis artifacts, such as extracted keyframes
Evidence handling
- Atomic writes: Updates use a temporary file followed by replacement, guarded by a per-workspace lock.
- Preserved originals: Original files are kept separate from analysis copies.
- Read-only handling: Originals and working copies are marked read-only.
- Integrity checks: SHA-256 verification re-hashes the original and records the result in custody and audit logs.
- Derived artifacts: Analysis outputs are stored separately from preserved source evidence.
Backup and reset
Backup: Stop the server, then copy the entire data/ directory. For evidential workflows, maintain independent copies and consider hashing and archiving the workspace.

Reset: Stop the server, then rename or delete data/. A new workspace is created on the next launch.
Warning: Do not reset or delete data/ if it contains active or important investigation records.

Configuration
The following environment variables are supported:
Variable	Default	Description
SENTINEL_DATA_DIR	<project>/data	Workspace location
SENTINEL_HOST / --host	127.0.0.1	Server bind address
SENTINEL_PORT / --port	8000	Server port
SENTINEL_OSINT_ENABLED	1	Set to 0 to disable external OSINT lookups
SENTINEL_OSINT_TIMEOUT	12	Per-provider timeout in seconds
SENTINEL_MAX_UPLOAD_MB	1024	Maximum upload size in MB
SENTINEL_MAX_PCAP_PACKETS	250000	PCAP packet analysis limit
SENTINEL_MAX_EVENTS_PER_ANALYSIS	5000	System-log event processing limit
SENTINEL_FFMPEG	PATH	Optional explicit FFmpeg executable path
SENTINEL_FFPROBE	PATH	Optional explicit FFprobe executable path
For evidential workflows, keep the server bound to 127.0.0.1 unless network exposure is explicitly required and secured.
Testing
Backend — Offline test suite
Run from the repository root:
.\.venv\Scripts\python.exe -m pytest backend\tests -q
The default test suite is offline. Tests requiring live OSINT network access are marked network and are excluded by default.
Backend — Network tests
To opt in to live network tests:
.\.venv\Scripts\python.exe -m pytest backend\tests -m network
Frontend — Type check and production build
cd frontend
npm.cmd run build
Network-dependent tests may be affected by provider availability, rate limits, DNS, and network restrictions.
Development Mode
Run:
.\start-dev.bat
Development mode starts:
Service	Address	Behavior
FastAPI	http://127.0.0.1:8000	Backend API with automatic reload
Vite	http://localhost:5173	Frontend development server
Vite proxies /api requests to the FastAPI backend.

For normal evidence workflows, use the production launcher (start.bat), which serves the built frontend through FastAPI.
Project Structure
DaLvEn-SENTINEL/
├── start.bat
├── start-dev.bat
├── setup.bat
│
├── backend/
│   ├── run.py
│   ├── requirements.txt
│   ├── app/
│   │   ├── main.py
│   │   ├── config.py
│   │   ├── storage.py
│   │   ├── schemas.py
│   │   ├── audit.py
│   │   ├── errors.py
│   │   ├── utils.py
│   │   ├── routers/
│   │   └── services/
│   └── tests/
│
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── styles.css
│   │   ├── pages/
│   │   ├── components/
│   │   └── lib/
│   └── dist/
│
└── data/
Backend components
- routers/ — API routes for cases, evidence, forensics, graph, timeline, OSINT, analysis, GEOINT, reports, and system operations.
- services/ — Investigation logic and supporting services.
- tests/ — Offline pytest suite and separately marked network tests.
Frontend components
- pages/ — Application modules and views.
- components/ — Shared UI components.
- lib/ — API client, state management, localization, types, formatting, and labels.
Design and Integrity Principles
1. Local processing first: No cloud dependency, telemetry, or SQL database. External OSINT calls are initiated explicitly by the analyst.
2. No fabricated data: Dashboard figures are derived from stored records. Failed OSINT lookups are displayed as failures, not successful findings.
3. Originals preserved: Analysis operates on working copies. Derived artifacts remain separate, and application operations are logged.
4. No automatic entity merging: Similar names and shared identifiers create candidate matches for analyst review; they do not trigger automatic merges.
5. Epistemic separation: Facts, observations, hypotheses, and conclusions remain distinct throughout the interface and reports.
6. Temporal separation: Event time is distinct from collection time.
7. Careful correlation: Timeline co-occurrence and fusion links are investigative leads, not proof of causation.
8. Traceability: SHA-256 hashes, chain-of-custody records, audit logs, and export hashes support review.
Limitations
SENTINEL is a local investigative workstation and triage tool. Its capabilities and boundaries should be understood before using it in an evidential workflow.
Application and access control
- Single-user workstation; no authentication, roles, or multi-user concurrency.
- Anyone with direct access to the machine and workspace files may be able to read or modify them.
- The application audit log records application actions; it does not guarantee detection of operating-system-level tampering.
OSINT
- Providers are third-party public services and may rate-limit, block, or change their responses.
- Results may be outdated or incomplete and require analyst validation.
- WHOIS uses a raw TCP connection to port 43, which some networks block.
- Email and username checks are limited to the supported providers and the information those providers expose.
- No breach-database lookup or social-network scraping is performed.
Digital forensics
The Forensics Lab provides triage-level capabilities. It is not a replacement for dedicated forensic suites such as EnCase, FTK, or Autopsy.

Supported analysis includes file signatures, hashing, entropy, strings, EXIF, image properties, perceptual hashes, FFmpeg metadata and keyframes, event-log and .reg parsing, PCAP protocol statistics, and heuristic registry checks.

The project does not provide:
- Full disk imaging.
- Memory forensics.
- File carving.
- Deleted-file recovery.
- Decryption.
- Sandbox detonation.
Network analysis
- PCAP parsing is bounded by the configured packet limit.
- Large captures may be truncated with a warning.
- TLS payloads are not decrypted.
Platform-specific features
- Live Windows Event Log and registry capture are Windows-specific.
- Live capture is limited by the permissions of the current user.
GEOINT and Intel Fusion
- GEOINT proximity uses great-circle distance based on analyst- or source-supplied coordinates.
- Proximity does not account for terrain, borders, or road networks.
- The bundled Natural Earth map is offline and does not provide street-level imagery or online map tiles.
- Intel Fusion is a deterministic rule engine, not an AI model.
- Fusion findings are advisory and limited to implemented rules.
- Timeline correlation indicates co-occurrence, not causation.
Reporting and data protection
- PDF output is designed for clear structured reporting, not professional print publishing.
- Arabic PDF rendering depends on available fonts and the arabic-reshaper / bidi dependencies. Check Audit → System capabilities → arabic_pdf_font if Arabic output renders incorrectly.
- Workspace files are not encrypted at rest by the application.
Security and Legal Notice
SENTINEL is intended for lawful investigations, defensive security work, and analysis of systems or data that you are authorized to examine.
- Obtain appropriate authorization before collecting or analyzing data.
- Follow applicable laws, regulations, and third-party service terms.
- Protect the workstation and data/ directory with operating-system access controls.
- Use full-disk encryption and independent offline backups where appropriate.
- Do not expose the local server to untrusted networks.
The user is responsible for ensuring that all use of this software is lawful and authorized.
<div align="center">DaLvEn SENTINEL

Local-first. Evidence-driven. Analyst-controlled.
</div>
