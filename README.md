DaLvEn SENTINEL
Local-first intelligence investigation and digital forensics workstation.

DaLvEn SENTINEL is a single-analyst workstation for organizing investigations, preserving digital evidence, conducting controlled OSINT lookups, correlating entities and events, and producing traceable reports.

It runs locally using a Python / FastAPI backend and a React / TypeScript frontend. Workspace records are stored as JSON files. The project does not require SQL databases, Docker, cloud services, external map tiles, or web fonts.
<p align="center">
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white">
  <img alt="FastAPI" src="https://img.shields.io/badge/Backend-FastAPI-009688?logo=fastapi">
  <img alt="React and TypeScript" src="https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-3178C6?logo=typescript&logoColor=white">
  <img alt="JSON local storage" src="https://img.shields.io/badge/Storage-Local%20JSON-6B7280">
  <img alt="English and Arabic" src="https://img.shields.io/badge/Language-English%20%7C%20Arabic-8B5CF6">
</p>Contents
- Overview
- Core Modules
- Requirements
- Installation
- Running the Application
- Development Mode
- Project Structure
- Workspace and Data Storage
- Configuration
- Testing
- Design Principles
- Limitations and Security
- Legal Notice
Overview
SENTINEL provides a unified local workspace for digital investigations. It separates source evidence from derived analysis, records investigative actions, and distinguishes verified facts from observations, hypotheses, and conclusions.
Key characteristics
- Local-first: investigation data remains on the local machine by default.
- JSON-based storage: no SQL database or database server is required.
- Evidence integrity: SHA-256 hashing, preserved originals, working copies, and integrity verification.
- Traceability: chain-of-custody records, audit history, and export hashes.
- Analyst-controlled OSINT: external lookups are initiated by the analyst.
- Bilingual interface: English and Arabic with RTL support.
- Offline analysis capabilities: several analysis and correlation functions work without external services.
Core Modules
SENTINEL includes 12 investigation modules:
#	Module	Route	Description
1	Operations Center	#/operations	Workspace overview: cases, evidence integrity, OSINT review state, hypotheses, open gaps, recent activity, and system errors.
2	Case Management	#/cases	Create, edit, close, and reopen cases. Manage objectives, investigation questions, analyst notes, and closure summaries.
3	Evidence Vault	#/evidence	Preserve original files, create working copies, calculate SHA-256 hashes, manage custody records, preview evidence, and export manifests.
4	Forensics Lab	#/forensics	File identification, entropy and strings inspection, hashes, EXIF, image comparison, video metadata and keyframes, log parsing, registry heuristics, process snapshots, PCAP analysis, and Windows Event Log capture.
5	OSINT Center	#/osint	Controlled domain, IP, email, username, URL, and certificate lookups. Stores provider metadata, confidence, reliability, and raw responses for analyst review.
6	Link Analysis	#/graph	Offline entity relationship graph with typed relationships, evidence references, and manual candidate-match review.
7	Timeline	#/timeline	Correlate events while keeping event time, collection time, source, and certainty distinct. Supports JSON and CSV export.
8	Intel Fusion	#/fusion	Deterministic rule-based correlation that surfaces confirmed, potential, conflicting, and missing findings.
9	Hypotheses	#/hypotheses	Create testable hypotheses with confidence, justification, supporting and contradicting evidence, and identified gaps.
10	GEOINT	#/geoint	Offline world map, GeoJSON import/export, geographic proximity analysis, and spatial correlation.
11	Reporting	#/reports	Prepare investigation reports with a live preview, PDF and JSON export, and SHA-256 export history.
12	Audit & Integrity	#/audit	Review audit events, application errors, integrity checks, system capabilities, and storage information.
Requirements
Requirement	Version / Notes
Operating system	Windows is supported for the Windows-specific capture features
Python	3.11 or newer
Node.js	18 or newer; required for frontend installation/build and development
FFmpeg / FFprobe	Optional; required for supported video metadata and keyframe operations
Some features depend on platform permissions or optional system tools. The application reports unavailable capabilities rather than treating them as successful.
Installation
Option 1: Windows setup script
1. Download or clone this repository.
2. Open the project folder.
3. Run setup.bat once.
4. Wait for the backend dependencies and frontend build to finish.
git clone https://github.com/DaLvEn-Al-Qahtani/DaLvEn-SENTINEL.git
cd DaLvEn-SENTINEL
.\setup.bat
Option 2: Manual setup
Create the Python virtual environment and install backend dependencies:
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
Install and build the frontend:
cd frontend
npm install
npm run build
cd ..
If PowerShell blocks npm.ps1 because of the execution policy, use npm.cmd instead of npm.

Running the Application
Windows
Double-click start.bat, or run:
.\.venv\Scripts\python.exe backend\run.py
The application is configured to open in your browser at:
http://127.0.0.1:8000
To stop the application, press Ctrl+C in the terminal window.
Optional command-line arguments
.\.venv\Scripts\python.exe backend\run.py --host 127.0.0.1 --port 8000 --no-browser
Keep the host bound to 127.0.0.1 for local investigative work. Binding to 0.0.0.0 or another network interface may expose the workstation to other devices.
Development Mode
start-dev.bat starts:
- FastAPI with automatic reload on port 8000.
- Vite on http://localhost:5173.
- A development proxy that forwards /api requests to the backend.
Use the production launcher for normal evidence-handling workflows.
Project Structure
DaLvEn-SENTINEL/
├── start.bat
├── start-dev.bat
├── setup.bat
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
├── frontend/
│   ├── src/
│   │   ├── App.tsx
│   │   ├── main.tsx
│   │   ├── styles.css
│   │   ├── pages/
│   │   ├── components/
│   │   └── lib/
│   └── dist/
└── data/
    ├── meta.json
    ├── audit.json
    ├── cases/
    └── evidence/
The exact files may evolve as the project develops. The data/ directory is created and populated by the application.
Workspace and Data Storage
The default workspace is stored in the project's data/ directory.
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
- Atomic writes: data updates use temporary files and replacement, guarded by a workspace lock.
- Evidence preservation: originals are preserved separately from analysis copies.
- Integrity verification: SHA-256 hashes are recalculated when verification is requested.
- Derived artifacts: generated files, such as extracted video keyframes, are kept separately.
- Backups: stop the application before copying the complete data/ directory. Keep independent offline backups for important investigations.
Do not delete, rename, or reset the data/ directory while active case data is present.
Configuration
The following environment variables are supported:
Variable	Default	Description
SENTINEL_DATA_DIR	<project>/data	Workspace storage directory
SENTINEL_HOST	127.0.0.1	Server bind address
SENTINEL_PORT	8000	Server port
SENTINEL_OSINT_ENABLED	1	Set to 0 to disable external OSINT lookups
SENTINEL_OSINT_TIMEOUT	12	Per-provider lookup timeout in seconds
SENTINEL_MAX_UPLOAD_MB	1024	Maximum evidence upload size in MB
SENTINEL_MAX_PCAP_PACKETS	250000	Maximum number of packets processed per PCAP analysis
SENTINEL_MAX_EVENTS_PER_ANALYSIS	5000	Maximum system-log events parsed per analysis
SENTINEL_FFMPEG	PATH	Optional explicit FFmpeg executable path
SENTINEL_FFPROBE	PATH	Optional explicit FFprobe executable path
Keep OSINT disabled when external lookups are not required.
Testing
Run the offline backend test suite:
.\.venv\Scripts\python.exe -m pytest backend\tests -q
Run tests marked for live OSINT network access:
.\.venv\Scripts\python.exe -m pytest backend\tests -m network
Build and type-check the frontend:
cd frontend
npm run build
Network tests may depend on third-party availability, rate limits, DNS, and network policy.
Design Principles
1. Local-first operation: no cloud dependency or telemetry by design; external OSINT requests occur only when initiated by the analyst.
2. No fabricated results: failed or unavailable lookups are represented as failures, not successful findings.
3. Evidence preservation: analysis is performed against working copies, with originals kept separate.
4. Explicit analyst decisions: candidate entity matches and suggested links are not automatically merged or promoted.
5. Epistemic separation: facts, observations, hypotheses, and conclusions remain distinct.
6. Temporal accuracy: event time is not conflated with collection time.
7. Traceability: evidence hashes, custody records, audit events, and export hashes support review.
Limitations and Security
- Single-user application: the application does not provide user accounts, authentication, role-based access control, or multi-user concurrency.
- Host security: protect the workstation and data/ directory using operating-system access controls and full-disk encryption where appropriate.
- Audit scope: application audit logs do not prevent or reliably detect all forms of operating-system-level tampering.
- External OSINT: third-party providers may rate-limit, block, or return stale or incomplete information. Raw-socket WHOIS over TCP/43 may be blocked by some networks.
- Provider coverage: email and username checks are limited to supported providers. The project does not claim comprehensive breach-database coverage or unrestricted social-media scraping.
- Forensics scope: this is a triage-oriented workstation, not a replacement for certified forensic suites. It does not provide full disk imaging, memory forensics, file carving, deleted-file recovery, decryption, or sandbox detonation.
- PCAP scope: packet processing is limited by the configured cap. TLS payloads are not decrypted.
- Windows-specific features: live Event Log and registry capture depend on Windows and the current user's permissions.
- GEOINT scope: geographic proximity uses great-circle distance and bundled offline map data. It does not provide road routing, terrain analysis, or street-map tiles. IP geolocation describes approximate network infrastructure, not a person's precise location.
- Fusion scope: Intel Fusion is deterministic and rule-based; it is not an AI or machine-learning attribution engine.
- Encryption at rest: workspace files are not encrypted by the application. Use operating-system protections and encrypted storage.
Legal Notice
DaLvEn SENTINEL is intended for lawful investigations, defensive security work, and analysis of systems or data you are authorized to examine.

You are responsible for obtaining the required permission and complying with applicable laws, regulations, and provider terms. Do not use the tool to access, collect, or process data without authorization.
<p align="center">
  <strong>DaLvEn SENTINEL</strong><br>
  Local-first. Evidence-driven. Analyst-controlled.
</p>
