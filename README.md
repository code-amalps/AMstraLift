<p align="center">
  <img src="amstralift/assets/logo.png" alt="AMstraLift Logo" width="620" />
</p>

# AMstraLift

> **Deterministic framework modernization and vulnerability remediation engine that verifies every change in an isolated workspace before touching your code.**

[![License: AGPL v3](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](LICENSE)
[![Built with Python](https://img.shields.io/badge/Built_with-Python_3.11+-3776AB.svg?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/CLI_Platform-Windows_%7C_Linux_%7C_macOS-lightgrey.svg)]()
[![Binary](https://img.shields.io/badge/Standalone_EXE-Windows_x64-blue.svg)](https://github.com/code-amalps/AMstraLift/releases)
[![Tests](https://github.com/code-amalps/AMstraLift/actions/workflows/tests.yml/badge.svg?branch=Dev)](https://github.com/code-amalps/AMstraLift/actions/workflows/tests.yml)
[![Release](https://img.shields.io/badge/Release-v0.4.0-informational.svg)](https://github.com/code-amalps/AMstraLift/releases)
[![Author](https://img.shields.io/badge/Author-Amal%20P%20S-black.svg)](https://github.com/code-amalps)

---

## 30-Second Summary

- **What is it?** A developer CLI and desktop GUI that automates major framework upgrades (e.g., Angular 15 $\to$ 18) and fixes security vulnerabilities (CVEs).
- **How is it different?** Most tools just bump version strings and leave you with broken builds. AMstraLift performs **deterministic AST code migrations** (standalone components, modern `@if`/`@for` control flow, Signal `input()`/`output()` and query APIs (`viewChild()`), modern `inject()` constructor DI, self-closing tags, configuration updates), executes **6 verification gates** in an isolated workspace, and only proposes changes if the build and test suite pass.
- **Is there AI involved?** **No.** Zero LLMs in execution. All transformations are deterministic AST codemods, official framework schematics, and linters. No probabilistic guesses.
- **Can I test it safely?** **Yes.** Running with `--dry-run` or `--mode preview` never modifies your working tree. Stage A executes inside an isolated temporary workspace directory with scrubbed credentials.

---

## The Problem: Why Version Bumping Breaks

Automated tools like Dependabot and Renovate treat software upgrades as simple string replacements:

```diff
- "@angular/core": "^14.2.0"
+ "@angular/core": "^18.2.0"
```

In real-world projects, major framework jumps are **architectural code migrations**:
1. Peer dependencies conflict and abort `npm install`.
2. Tooling schemas change (`browserTarget` was deprecated in favor of `buildTarget` in `angular.json`).
3. Compiler settings become obsolete (`baseUrl` and `ignoreDeprecations` break TypeScript 5).
4. Template directives change (`*ngIf` and `*ngFor` are replaced by `@if` and `@for`).
5. Modules are phased out in favor of standalone components.

When tools blindly submit PRs without migrating the code or verifying compilation, engineers spend days cleaning up broken builds.

---

## What AMstraLift Actually Does

AMstraLift automates the entire upgrade and verification lifecycle:

```text
Target Repository (Untouched)
       │
       ▼ [1. Discover & Scan]
       ├─ Discovers dependencies, monorepo subprojects, and Google OSV.dev CVEs
       │
       ▼ [2. Prepare Isolated Workspace (Stage A)]
       ├─ Copies project to an isolated temporary workspace directory
       ├─ Aligns companion packages, TypeScript, and lockfiles
       │
       ▼ [3. Deterministic Code Migration]
       ├─ AST codemods: template control flow (@if/@for), standalone components
       ├─ Config migrations: angular.json builders, tsconfig flags, scripts
       │
       ▼ [4. 6 Verification Gates]
       ├─ Gate 1: Clean Install  ──> Does the lockfile resolve without errors?
       ├─ Gate 2: Project Build  ──> Does the application and library compile?
       ├─ Gate 3: Unit Tests     ──> Does the test suite pass (headless Karma, Jest, pytest)?
       ├─ Gate 4: Security Rescan──> Were CVEs eliminated without introducing new ones?
       ├─ Gate 5: Strict Diff    ──> Were only authorized files modified?
       ├─ Gate 6: Semantic Diff  ──> Were public HTTP routes and symbols preserved?
       │
       ▼ [5. HMAC Attestation & Stage B Publishing]
       ├─ Signs the verified patch bundle with HMAC-SHA256
       └─ Proposes a verified PR branch or generates a clean patch
```

---

## Generation 2: Modernization Orchestration Platform (v0.2.0)

AMstraLift Generation 2 evolves the core upgrade engine into a declarative **modernization orchestration platform**:

```text
Repository Inspection ──► Dependency DAG (P16) ──► Modernization Plan (P17)
                                                        │
┌───────────────────────────────────────────────────────┴────────────────────────┐
│ Pre-Execution Conflict Detection (P18)  ──> Zero file races & symbol collisions │
│ Enterprise Policy-as-Code (P20)         ──> ALLOW / REVIEW / BLOCK governance  │
│ Resumable Checkpoint Engine (P19)       ──> Instant crash/interruption recovery│
└───────────────────────────────────────────────────────┬────────────────────────┘
                                                        ▼
                                           Attested Verified Execution
```

1. **Transformation Dependency Graph (`amstralift graph`)**:
   - Directed Acyclic Graph (DAG) modeling prerequisites, conflicts, invalidation, and topological waves.
   - Computes concurrent parallel batches with disjoint file patterns and exact transactional rollback blast radius.
2. **Modernization Planning Engine (`amstralift plan`)**:
   - Generates declarative execution plans (`ModernizationPlan`) partitioned into 6 canonical lifecycle phases (Dependencies $\to$ Framework Migration $\to$ Template & AST $\to$ Tooling & Config $\to$ Hygiene Cleanup $\to$ Sandbox Verification).
   - Classifies transformations into **Safe** (low risk, idempotent), **Dependent** (chained), **Risky** (architectural shifts), and **Refused** (invalidated or out-of-scope).
   - Lossless YAML/JSON export for corporate review before touching files.
3. **Pre-Execution Conflict Detection (`amstralift conflicts`)**:
   - Detects explicit DAG conflicts, file collisions (`**/*.ts`, `**/*.html`), public symbol changes (`@NgModule`), and compiler/config key mismatches (`angular.json`) **before touching workspace files**.
   - Automatically prunes superseded legacy rules and injects sequence orderings to eliminate execution races.
4. **Resumable / Checkpointed Modernization (`amstralift resume` / `amstralift checkpoints`)**:
   - Automatically persists phase checkpoints to `.amstralift/checkpoints/` with SHA-256 evidence integrity hashes.
   - Resumes interrupted or failed modernizations from the exact point of pause, dynamically skipping already-completed AST transforms.
5. **Enterprise Policy-as-Code (`amstralift policy init` / `amstralift policy check`)**:
   - Declarative `policy.yaml` configuration enforcing corporate governance (major version jump limits, EOL horizons), risk tolerances, vulnerability thresholds (CVE blocking), and public API symbol preservation.
   - Evaluates plans with deterministic `ALLOW`, `REVIEW`, and `BLOCK` verdicts, safely halting runs upon policy violations.

---

## Generation 3 & 4: Enterprise Scale, Verification & Autonomous Intelligence (v0.3.0 – v0.4.0)

AMstraLift **v0.4.0** unifies Generation 3 enterprise governance (**P21–P26** + hardened Stage A container isolation) with Generation 4 self-learning & safety-bounded autonomous execution (**P27–P30**):

```text
Fleet Discovery (P21) ──► Cross-Repo DAG Waves ──► Campaign Engine (P22)
                                                         │
┌────────────────────────────────────────────────────────┴─────────────────────────────┐
│ Universal Semantic Model (P29) ──> 6-Ecosystem Contract Extraction & Diff           │
│ Pattern Mining & Learning (P27/P28) ──> Human-Signed Candidate -> Trusted Rule Promotion │
│ Autonomous Agent (P30) ──> Deterministic Policy (P20) + Risk (P25) + Runtime (P26)   │
│ Human Approval (P23) & Provenance (P24) ──> SLSA v1.0 / in-toto + Signed SBOMs       │
└────────────────────────────────────────────────────────┬─────────────────────────────┘
                                                         ▼
                                            Attested Enterprise Fleet
```

### Shipped in v0.3.0 (P21–P23)

1. **Multi-Repository Modernization & Fleet Orchestration (`amstralift fleet scan` / `amstralift fleet graph` / `amstralift fleet plan`) (P21)**:
   - Discovers multi-repository enterprise fleets, extracting cross-repo consumer-provider dependencies across Angular, React, Node.js/TS/Vue, Python, .NET, Java, Go, Rust, Ruby, and PHP.
   - Resolves directed inter-repo dependency graphs, validates DAG acyclicity, detects circular repo dependencies (`InterRepoCycleError`), and partitions modernization campaigns into parallelizable execution waves (shared libraries/providers first in Wave 1, followed by downstream consumer services).
   - Generates deterministic campaign plans with cross-repo dependency matrices and JSON/YAML export.
2. **Modernization Campaign Engine (`amstralift campaign init` / `amstralift campaign run` / `amstralift campaign status` / `amstralift campaign report`) (P22)**:
   - Turns individual repository modernizations into organization-wide campaigns across hundreds of repositories.
   - Calculates comprehensive executive KPIs: upgrade success rate, policy refusal rate, CVE reduction percentage, EOL elimination percentage, engineering person-hours saved, and mean verification time.
   - Exports executive Markdown and JSON reports for engineering leadership, CTO dashboards, and compliance governance.
3. **Human Approval Workflow (`amstralift approve list` / `amstralift approve check` / `amstralift approve accept` / `amstralift approve reject`) (P23)**:
   - Maps modernization plans into three risk-tiered governance categories: `SAFE` (automatic PR merge), `REVIEW` (human approval required), and `BLOCK` (critical boundary halt).
   - Evaluates triggers including API breaking contract changes (Gate 6 route/symbol removal), database migration mutations, multi-major version jumps, and enterprise policy flags.
   - Maintains a persistent review queue in `.amstralift/approvals/` and cryptographically seals human review sign-offs with HMAC-SHA256 decision attestation signatures.

### Shipped in v0.4.0 (P24–P30 & Containerized Stage A)

4. **Supply-Chain Attestation & Provenance Graph (`amstralift provenance`) (P24)**:
   - Algorithm-agnostic in-toto Statement v1 + SLSA v1.0 provenance envelopes supporting both `HMAC-SHA256` (`AMSTRALIFT_HMAC_SECRET`) and asymmetric `Ed25519` (`amstralift[ed25519]` optional `cryptography` extra) with deterministic canonical JSON serialization.
   - Captures source git commit, tool version, Policy-as-Code SHA-256 hash, resolved dependency state, 6-gate verification receipts, fine-grained per-file transformation lineage (`input_sha256` $\to$ authorizing rule IDs $\to$ `output_sha256`), and P23 approval decision signatures.
   - Forensic `amstralift provenance query <path>` audit command, `verify` working-tree hash validation, and cryptographically signed CycloneDX v1.5 & SPDX v2.3 SBOM export (`amstralift provenance export`).
5. **Semantic Risk Engine (`amstralift risk assess`) (P25)**:
   - Evolves Gate 6 from binary pass/fail into quantified risk classification (`LOW`, `MEDIUM`, `HIGH`, `CRITICAL`) across helper/method additions, internal config shifts, API response shape changes, removed API routes, and DB schema migrations.
   - Automatically feeds quantified risk assessments into P23 approvals (`CRITICAL` $\to$ `BLOCK`, `HIGH`/`MEDIUM` $\to$ `REVIEW`, `LOW` $\to$ `AUTO`).
6. **Runtime Verification (`amstralift runtime`) & Containerized Stage A (`amstralift.execution.ContainerSandboxRunner`) (P26)**:
   - Executes synthetic traffic against live HTTP URLs, isolated localhost subprocesses, or ASGI apps (`TestClient`) verifying status codes, JSON payload schemas, canonical bodies, and latency drift (`EQUIVALENT`, `EQUIVALENT_WITH_DRIFT`, `DIVERGENT`).
   - Hardened opt-in Docker/Podman Stage A container wrapper enforcing `--cap-drop=ALL`, `no-new-privileges`, `--network=none`, `--read-only`, and CPU/memory/PID resource caps.
7. **Deterministic Pattern Mining & Self-Learning Rule Library (`amstralift discover` / `amstralift learn`) (P27–P28)**:
   - Mines recurring legacy patterns across Python AST, Angular, React, .NET, Go, Java, Rust, Node.js/Vue, Ruby, and PHP repositories plus isolated `.amstralift/corpus/` bundles (`PENDING_HUMAN_REVIEW`, zero LLM dependencies).
   - Validates candidates against regression and negative-control fixtures (`ValidationFixture`) and enforces cryptographic HMAC-SHA256 human sign-off (`GovernanceViolationError` blocks automated promotion) before generating trusted `TransformationNode` rules.
8. **Universal Semantic Model (`amstralift usm`) & Autonomous Modernization Agent (`amstralift agent`) (P29–P30)**:
   - Extracts and diffs ecosystem-independent contracts (`service`, `api`, `route`, `symbol`, `dependency`, `configuration`, `database`, `event`, `queue`, `auth_boundary`) across 10 ecosystems (Angular, React, Node.js/TS/Vue, Python, .NET, Java, Go, Rust, Ruby, and PHP).
   - Orchestrates the complete deterministic pipeline (USM -> Plan -> P18 Conflicts -> P20 Policy -> P19 Checkpointed Execution -> Gates + P25 Risk + P26 Runtime -> P23 Human Approval Gate -> P24 Provenance) via pluggable `ReasoningBackend`.


---

## Real Proof: Angular 15 $\to$ 18 Modernization
 
Here is an actual code transformation performed by AMstraLift's deterministic AST transformer:

### Before: Legacy Template & Structural Directives
```html
<div *ngIf="user$ | async as user">
  <span>Welcome, {{ user.name }}</span>
</div>

<ng-container *ngIf="isAdmin">
  <admin-panel></admin-panel>
</ng-container>

<ul>
  <li *ngFor="let item of items; trackBy: customTrack">
    {{ item }}
  </li>
</ul>
```

### After: Migrated Modern Control-Flow Syntax
```html
@if (user$ | async; as user) {
  <div>
    <span>Welcome, {{ user.name }}</span>
  </div>
}

@if (isAdmin) {
  <admin-panel></admin-panel>
}

<ul>
  @for (item of items; track customTrack($index, item)) {
    <li>{{ item }}</li>
  }
</ul>
```

### Accompanying Manifest & Configuration Updates
- `@angular/core`, `@angular/common`, `@angular/cli`: bumped to `^18.2.0`
- `typescript`: pinned to `^5.4.5` (aligned with Angular 18 requirements)
- `angular.json`: migrated `browserTarget` to `buildTarget`; updated to `@angular/build`
- `tsconfig.json`: purged obsolete `baseUrl` deprecations
- `package-lock.json`: rebuilt cleanly with companion devkits aligned

### Verification Gate Output Log *(Captured from Angular 15 → 18 evaluation repository)*
```text
[AMstraLift] Executing Stage A workspace verification...
  ↳ [Gate 1/6] Clean Install ('npm ci').......................... [PASSED] (18.4s)
  ↳ [Gate 2/6] Project Build ('ng build')........................ [PASSED] (14.2s)
  ↳ [Gate 3/6] Unit Tests ('ng test --watch=false').............. [PASSED] (8.9s)
  ↳ [Gate 4/6] Security Rescan (OSV.dev)......................... [PASSED] (0 vulnerabilities found)
  ↳ [Gate 5/6] Strict Diff Validation............................ [PASSED] (No unauthorized paths)
  ↳ [Gate 6/6] Semantic & Contract Diff.......................... [PASSED] (0 breaking route/symbol violations)

✔ All 6 verification gates passed.
✔ Cryptographically attested evidence bundle generated.
✔ Stage B: PR proposal created on branch 'amstralift/upgrade-angular-18'.
```

---

## Why AMstraLift is Different

| Feature | Dependabot / Renovate | Copilot / AI Bots | `ng update` / `.NET Upgrade Assistant` | AMstraLift |
| :--- | :---: | :---: | :---: | :---: |
| **Execution Mechanism** | String replacement | Probabilistic LLM | Official CLI schematics | Deterministic AST & Codemods |
| **Code Migration (Syntax)** | ❌ No | ⚠️ Inconsistent / Hallucinates | ✔️ Yes (Framework specific) | ✔️ Yes (Standalone, Control Flow, Configs) |
| **Isolated Workspace** | ❌ None | ❌ None | ❌ In-place (mutates repo) | ✔️ Isolated copy + scrubbed credentials |
| **Build & Test Verification** | ❌ (leaves for CI) | ❌ No | ❌ None (user verifies) | ✔️ 6 sequential local verification gates |
| **Peer Conflict Resolution** | ❌ Aborts on failure | ❌ No | ⚠️ Strict check (fails by default; --force risks breakage) | ✔️ Lockfile healing & companion devkit alignment |
| **Semantic Contract Diff** | ❌ No | ❌ No | ❌ No | ✔️ Checks routes, symbols, configs |
| **Vulnerability Remediation** | Bump only | Text fix | ❌ None | OSV.dev dependency graph + overrides |
| **Attested Evidence Bundle** | ❌ No | ❌ No | ❌ No | ✔️ HMAC-SHA256 signed evidence bundle |

### How is this different from `ng update` or `.NET Upgrade Assistant`?
Official CLI tools like `ng update` and Microsoft's `.NET Upgrade Assistant` are excellent at running framework-specific code transformations, but they modify your source files directly in-place and assume clean dependency resolution. In complex enterprise codebases with deep dependency trees or private registries, they can fail due to peer dependency deadlocks or require manual `--force` workarounds that introduce broken companion packages. 

**AMstraLift does not replace framework schematics—it orchestrates and verifies them.** It runs the migration inside an isolated workspace, resolves peer conflicts, applies companion AST transformations, executes 6 compiler and test gates, and only creates a PR if the resulting build actually passes tests.

---

## Supported Ecosystems & Truthful Status Matrix

We believe in being 100% transparent about what the codebase can demonstrably do today versus what requires external tooling or is in active development:

| Ecosystem | Detection | Version Upgrade | Code Modernization (AST/Codemods) | Workspace Build Gate | Workspace Test Gate | CVE Remediation | Maturity Level |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Angular** | ✔️ `angular.json` & `package.json` | ✔️ v12 $\to$ v18 (highest tested: 18.2; v19+ tracking) | ✔️ Standalone, Control Flow, Signals (`input()`, `output()`, `viewChild()`), `inject()` DI, Self-closing tags, M2 theming, tsconfig, scripts | ✔️ Library-first build ordering | ✔️ Karma (headless Chrome), Jest, Vitest | ✔️ Direct & transitive npm overrides | **Beta (Production Candidate)** |
| **.NET** | ✔️ `.csproj` & `Directory.Build.props` | ✔️ NuGet + Central Package Mgmt (CPM) | ⚠️ Delegates to `dotnet format` (style, whitespace, analyzers) | ✔️ `dotnet build` | ✔️ `dotnet test` | ✔️ NuGet pin overrides | **Beta** (Requires .NET SDK) |
| **Python** | ✔️ `requirements.txt` & `pyproject.toml` | ✔️ PyPI stable releases | ⚠️ Delegates to `ruff` / `pyupgrade` when installed | ✔️ Syntax & imports check | ✔️ `pytest` | ✔️ Pinned dependency updates | **Beta** (Requires Python runtime) |
| **React** | ✔️ `package.json` (React/Next.js) | ✔️ npm registry stable | ⚠️ Updates JSX transform (`react-jsx`), runs `eslint --fix` | ✔️ `npm run build` | ✔️ `npm test` | ✔️ Direct & transitive npm overrides | **Alpha** (No class $\to$ hook refactoring) |
| **Go** | ✔️ `go.mod` / `go.sum` | ✔️ `proxy.golang.org` stable tags | ⚠️ P16/P27 `go fmt`/`vet` & `ioutil` pattern mining | ✔️ `go build ./...` | ✔️ `go test ./...` | ✔️ OSV `Go` scan & module bumps | **Alpha** (Requires Go toolchain) |
| **Java** | ✔️ `pom.xml` / `build.gradle*` | ✔️ Maven Central metadata | ⚠️ P16/P27 JUnit 4 $\to$ 5 pattern mining | ✔️ `mvn`/`gradle` compile | ✔️ `mvn`/`gradle` test | ✔️ OSV `Maven` scan & coordinate updates | **Alpha** (Requires JDK + Maven/Gradle) |
| **Rust** | ✔️ `Cargo.toml` / `Cargo.lock` | ✔️ `crates.io` non-yanked stable | ⚠️ P16/P27 `clippy`/`rustfmt` & `try!` pattern mining | ✔️ `cargo check` | ✔️ `cargo test` | ✔️ OSV `crates.io` scan & Cargo bumps | **Alpha** (Requires Rust/Cargo toolchain) |
| **Node.js / TS / Vue** | ✔️ `package.json` (non-Angular/React) | ✔️ npm registry stable | ⚠️ P16/P27 ESM/CommonJS & ESLint flat config | ✔️ `npm run build` | ✔️ `npm run test` | ✔️ Direct & transitive npm overrides | **Alpha** (Requires Node/npm) |
| **Ruby** | ✔️ `Gemfile` / `Gemfile.lock` | ✔️ `rubygems.org` stable gems | ⚠️ P16/P27 `rubocop` & `URI.escape` mining | ✔️ `bundle check` | ✔️ `rspec` / `rake test` | ✔️ OSV `RubyGems` scan & Gemfile updates | **Alpha** (Requires Ruby/Bundler) |
| **PHP** | ✔️ `composer.json` / `composer.lock` | ✔️ Packagist v2 stable releases | ⚠️ P16/P27 PSR-12 & removed `mysql_*` mining | ✔️ `composer validate` | ✔️ `composer test` / `phpunit` | ✔️ OSV `Packagist` scan & Composer updates | **Alpha** (Requires PHP/Composer) |

> **Angular Version Support Policy:** AMstraLift supports modern Angular from v12 through v18 (highest version tested end-to-end: Angular 18.2; Angular 19+ in active preview tracking). Migrations are applied incrementally one major version at a time (e.g. 15 $\to$ 16 $\to$ 17 $\to$ 18) to ensure every intermediate version compiles and passes tests before advancing. Legacy AngularJS 1.x is not supported.

---

## The 6 Verification Gates

Every upgrade must survive 6 sequential gates in an isolated workspace before AMstraLift will propose a pull request:

1. **Gate 1: Clean Install** — Can the upgraded dependency graph resolve from scratch? Ensures zero peer dependency deadlocks (`npm ci`, `dotnet restore`).
2. **Gate 2: Project Build** — Does the application and all internal libraries compile? In Angular workspaces, libraries are compiled first so dependent applications resolve cleanly.
3. **Gate 3: Regression Tests** — Does your existing test suite still pass? Injects headless browser flags (`--browsers=ChromeHeadless --watch=false`) to prevent test runners from hanging.
4. **Gate 4: Security Rescan** — Did the targeted vulnerability actually disappear? Did the upgraded packages accidentally introduce new CVEs? Verified against Google's OSV.dev database.
5. **Gate 5: Strict Diff Validation** — Did the modernization touch only intended files? Rejects unauthorized file creation, path traversal attempts, or accidental build artifact leakage.
6. **Gate 6: Semantic & Contract Diff** — Did the modernization break your public contract? Extracts HTTP API routes, exported classes/symbols, and environment configuration keys before and after modernization. Flags breaking changes as verification failures even if the code builds.

### Handling Test Failures and Missing Tests (`UNCERTAIN` / `SKIPPED`)
- **Default Strict Enforcement**: In a live run (without `--dry-run`), all required gates must pass before AMstraLift will create or publish an upgrade branch.
- **Default Behavior for Missing Tests (`SKIPPED`)**: If a project has no test script defined in its manifest, Gate 3 reports `SKIPPED`. By default, a `SKIPPED` gate does **not** block PR generation (since Gate 1 Clean Install and Gate 2 Build have passed). If your team requires that tests must exist and pass, pass `--require-tests`, which treats `SKIPPED` as a failure and blocks the upgrade.
- **Behavior for `UNCERTAIN` Gates**: An `UNCERTAIN` status (e.g. Chrome Headless is not installed on the host for Karma tests) is treated as a gate failure by default, blocking PR generation unless `--allow-failed-gates` or `--skip-tests` is passed.
- **Preserve Progress on a Draft Branch (`--draft-on-fail`)**: If a gate fails, AMstraLift can commit the partial migration to an isolated `draft/*` branch with smart compiler failure diagnostics for senior engineer review (`amstralift run --draft-on-fail`).
- **Bypass Failed Gates (`--allow-failed-gates` / `--skip-tests`)**: For repositories where you want to accept compilation without enforcing test suites.
- **Safe Rollback**: By default, if gates fail, your working tree remains byte-identical to the original source.

---

## Quickstart: Try It Safely in 60 Seconds

### Prerequisites & Requirements

| Component | For Standalone Binary (`amstralift.exe`) | For Python Package / Source |
| :--- | :--- | :--- |
| **AMstraLift Runtime** | **None** (Self-contained, includes Python & GUI) | Python 3.11+ and `uv` or `pip` |
| **Target Project Tooling** | Requires the CLI/runtime for your target repo (e.g., `node`/`npm`, `dotnet`, `python`, `go`, `mvn`/`gradle`, `cargo`, `bundle`, or `php`/`composer`) | Requires the CLI/runtime for your target repo |

---

### Option A: Standalone Windows Executable (Zero Python Setup)

1. Download **`amstralift.exe`** from [GitHub Releases](https://github.com/code-amalps/AMstraLift/releases).
2. Double-click **`amstralift.exe`** to launch the Desktop GUI.
3. Select your repository folder, choose **Preview Mode**, and click **Run Security Audit** or **Run AMstraLift Upgrade**.

---

### Option B: CLI Quickstart (Windows, Linux, macOS)

```bash
# 1. Clone the repository
git clone https://github.com/code-amalps/AMstraLift.git
cd AMstraLift

# 2. Install dependencies with uv (or pip)
uv sync --group dev

# 3. (Optional) Scaffold a starter repository (angular, react, dotnet, python, go, java, rust, nodejs, ruby, php)
uv run amstralift init --repo ./my-starter --ecosystem angular

# 4. Test on a repository in SAFE PREVIEW MODE (zero files modified)
uv run amstralift audit --repo /path/to/your/project --mode preview

# 5. Run a full modernization DRY-RUN
uv run amstralift run --repo /path/to/your/project --dry-run

# 6. Run automated self-healing environment diagnostics & maintenance
uv run amstralift doctor --fix

# 7. Check for application version updates
uv run amstralift update --check

# 8. Inspect the Transformation Dependency Graph (P16 DAG, phases, and rollback boundaries)
uv run amstralift graph --phases

# 9. Generate a Declarative Modernization Plan (P17 staged waves, risk breakdown, YAML export)
uv run amstralift plan --target 18

# 10. Detect Pre-Execution Cross-Transformation Conflicts (P18 file, symbol, and config collisions)
uv run amstralift conflicts --ecosystem angular

# 11. Resume an Interrupted Modernization Run (P19 checkpointing and instant recovery)
uv run amstralift checkpoints
uv run amstralift resume

# 12. Enforce Policy-as-Code (P20 declarative enterprise rules and compliance)
uv run amstralift policy init
uv run amstralift policy check --ecosystem angular

# 13. Coordinate Multi-Repository Modernization (P21 cross-repo topology, cycle checks, and execution waves)
uv run amstralift fleet scan --dir ./enterprise-repos
uv run amstralift fleet graph --dir ./enterprise-repos
uv run amstralift fleet plan --dir ./enterprise-repos --target 18

# 14. Launch Modernization Campaigns (P22 org-wide campaigns, dashboard metrics, and executive reports)
uv run amstralift campaign init --name "Q1 2027 Modernization" --dir ./enterprise-repos
uv run amstralift campaign run --dir ./enterprise-repos --dry-run
uv run amstralift campaign status --dir ./enterprise-repos
uv run amstralift campaign report --dir ./enterprise-repos -o campaign-report.md

# 15. Manage Human Approval Workflows (P23 risk tiers, sign-off gates, and HMAC decision attestation)
uv run amstralift approve check --repo ./my-project --submit
uv run amstralift approve list --status pending
uv run amstralift approve show <request-id>
uv run amstralift approve accept <request-id> --reviewer "Lead Architect <lead@corp.com>" --rationale "Staging verified"

# 16. Generate, Verify, Query, and Export Supply-Chain Provenance & Signed SBOMs (P24)
uv run amstralift provenance generate --repo ./my-project --signer hmac
uv run amstralift provenance generate --repo ./my-project --signer ed25519 --key ./ed25519_priv.pem
uv run amstralift provenance verify --repo ./my-project --key ./ed25519_pub.pem
uv run amstralift provenance query src/app/user.component.ts --repo ./my-project
uv run amstralift provenance export --repo ./my-project --format cyclonedx --out sbom.cdx.json

# 17. Assess Semantic Risk Quantification for Gate 6 Changes (P25)
uv run amstralift risk assess --repo ./my-project

# 18. Verify Runtime Behavioral Equivalence Under Synthetic Workloads (P26)
uv run amstralift runtime probes --repo ./my-project
uv run amstralift runtime verify --before-url http://127.0.0.1:8001 --after-url http://127.0.0.1:8002 --health-path /health

# 19. Mine Multi-Repository Modernization Patterns Deterministically (P27)
uv run amstralift discover scan --repo ./svc-a --repo ./svc-b

# 20. Self-Learning Transformation Library with Human Approval Gate (P28)
uv run amstralift learn ingest --bundle ./bundle.json --directory .
uv run amstralift learn extract --directory .
uv run amstralift learn validate <rule-id> --fixtures ./fixtures.json
uv run amstralift learn approve <rule-id> --approver "Lead Architect"

# 21. Extract & Diff Universal Software Contract Models Across 6 Ecosystems (P29)
uv run amstralift usm extract --repo ./my-project
uv run amstralift usm diff --before ./v1-repo --after ./v2-repo

# 22. Run the Safety-Bounded Autonomous Modernization Agent Pipeline (P30)
uv run amstralift agent plan --repo ./my-project
uv run amstralift agent run --repo ./my-project --dry-run

# 23. Launch the Desktop GUI
uv run amstralift gui
```

---

## Current Limitations (Brutal Honesty)

To save you time, here is what AMstraLift **cannot** or does **not** do today:

1. **AngularJS (1.x) is not supported**: AMstraLift supports modern Angular from v12 through v18 (highest version tested end-to-end: Angular 18.2; Angular 19+ in active preview tracking). It cannot migrate legacy AngularJS 1.x directives to Angular 2+.
2. **React does not refactor component syntax**: The React adapter upgrades packages, sets up modern JSX transforms, and fixes lint issues. It will not rewrite legacy React class components into functional components with hooks.
3. **No test generation**: AMstraLift executes your *existing* test suite. If your project has 0% test coverage, Gate 3 will report `SKIPPED`—it cannot fabricate tests for you.
4. **Karma requires a headless browser**: Angular unit tests running Karma need Chrome or Chromium installed on the host machine to execute headless tests. If missing, Gate 3 flags `UNCERTAIN`.
5. **Does not prove mathematical correctness**: AMstraLift proves that your code compiles, tests pass, dependencies resolve, and semantic contracts (routes/symbols) are preserved. It does not replace code review.
6. **Local user privileges & network access**: By default, verification gates (`npm install`, `ng build`, `npm test`, `dotnet build`) execute as host child subprocesses under scrubbed credentials (`sanitize_environment`). For stronger isolation, `amstralift.execution.ContainerSandboxRunner` provides hardened least-privilege Docker/Podman container execution (`--cap-drop=ALL`, `no-new-privileges`, `--network=none`, `--read-only`, PID/memory/CPU limits) as an explicit execution envelope (`SandboxIsolationMode.CONTAINER_REQUIRED` / `CONTAINER_IF_AVAILABLE`).

---

## Technical Architecture & Security Model

```text
┌────────────────────────────────────────────────────────┐
│              STAGE A: ISOLATED WORKSPACE               │
│  (Isolated temporary copy of repository)              │
│                                                        │
│   Candidate -> AST Transforms -> 6 Verification Gates   │
│                                                        │
│   Produces: Verified Patch + GateVerificationRecord    │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼
┌────────────────────────────────────────────────────────┐
│             CRYPTOGRAPHIC ATTESTATION                  │
│                                                        │
│   HMAC-SHA256 signature generated over:                │
│   - Patch SHA-256                                      │
│   - Base commit SHA & Head commit SHA                  │
│   - Lockfile hashes before and after                   │
│   - Frozen exact dependency resolutions                │
│   - 6-Gate verification results & semantic diff        │
│   - Execution timestamp & TTL                          │
└──────────────────────────┬─────────────────────────────┘
                           │
                           ▼
┌────────────────────────────────────────────────────────┐
│                   STAGE B: PUBLISHER                   │
│  (Target repository / Git remote)                      │
│                                                        │
│   1. Validates HMAC signature & freshness              │
│   2. Verifies working tree cleanliness                 │
│   3. Applies verified patch & commits                  │
│   4. Opens Pull Request with attested evidence report  │
└────────────────────────────────────────────────────────┘
```

### What Cryptographic Attestation Actually Means
We use HMAC-SHA256 signing between Stage A and Stage B:
- **What it proves:** It cryptographically guarantees that the patch published in Stage B is **byte-for-byte identical** to the patch that executed and passed all 6 gates in the Stage A isolated workspace, and that no third-party process tampered with the patch between stages.
- **What it does NOT prove:** It does *not* prove that the code is free of bugs. Code correctness is verified empirically by your build and test suites, not by cryptographic hashes.

### Key Management & Verifiability (HMAC-SHA256 & Ed25519)
The default HMAC signing key is read from the `AMSTRALIFT_HMAC_SECRET` environment variable (falling back to an ephemeral session secret in memory if omitted).
- **Symmetric Authentication (`HMAC-SHA256`):** Because HMAC is symmetric, any party possessing the secret key can generate or verify bundles. This protects against accidental corruption or unauthorized local tampering between Stage A and Stage B and across provenance envelopes.
- **Asymmetric Verification (`Ed25519` — Supported in P24; Sigstore Roadmap):** Asymmetric public/private key signing (`Ed25519`) is now supported for SLSA/in-toto provenance envelopes and SBOM exports (`amstralift provenance generate --signer ed25519` via optional `cryptography` extra `amstralift[ed25519]`), enabling third-party public-key verification without sharing private secrets. Keyless OIDC/Sigstore transparency log integration remains on the roadmap.

### Privacy, Network Calls & Zero Telemetry
- **Zero Telemetry:** AMstraLift contains no tracking, telemetry, or analytics.
- **Public CVE Lookups:** Vulnerability scanning queries Google's public OSV.dev database over HTTPS. Only package names and version strings are queried; no application source code, repository URLs, internal tokens, or user metadata are ever transmitted.
- **Credential Scrubbing:** Subprocesses executed during Stage A have sensitive environment variables automatically scrubbed:
  - **Git & SCM Tokens:** `GITHUB_TOKEN`, `GH_TOKEN`, `GITLAB_TOKEN`, `GL_TOKEN`, `BITBUCKET_TOKEN`, `GIT_ASKPASS`, `SSH_AUTH_SOCK`, `GIT_CREDENTIAL_HELPER`.
  - **Package Manager Tokens:** `NODE_AUTH_TOKEN`, `NPM_TOKEN`, `NPM_AUTH_TOKEN`, `PYPI_API_TOKEN`, `TWINE_PASSWORD`, `NUGET_API_KEY`.
  - **Cloud Secrets:** `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN`, `AZURE_CLIENT_SECRET`, `AZURE_TENANT_ID`, `GOOGLE_APPLICATION_CREDENTIALS`.

---

## Testing Evidence

AMstraLift is developed with strict test coverage across every adapter, security boundary, verification gate, and self-healing subsystem:

```bash
# Run the full test suite
uv run pytest
```

```text
======================= 540 tests (see CI & local test suite summary below) =======================
```

Key test suites included in the repository:
- `tests/test_expanded_adapters.py` — Go, Java (Maven/Gradle), Rust (Cargo), Node.js/TS/Vue, Ruby, and PHP adapters, OSV/dep graphs, Monorepo/Fleet scanning, Docker updates, and scaffolding
- `tests/test_expanded_intelligence.py` — P16 Graph, P17 Planner, P27 Pattern Mining, P29 Universal Semantic Model, and P30 Agent across Go, Java, Rust, Node.js, Ruby, and PHP
- `tests/test_autonomous_agent.py` — Autonomous Modernization Agent orchestration, custom `ReasoningBackend`, P20 policy blocks, P23 human approval pause, and P24 provenance emission (P30)
- `tests/test_universal_semantic_model.py` — Universal Software Contract Model extraction across ecosystems (Angular, React, Node.js, Python, .NET, Java, Go, Rust, Ruby, PHP) and cross-repo contract diffing (P29)
- `tests/test_self_learning_library.py` — Corpus ingestion, P27 rule extraction, fixture/negative-control regression validation, HMAC human sign-off, and governance bypass blocks (P28)
- `tests/test_pattern_mining.py` — Deterministic multi-repo AST & structural pattern mining and corpus diff rule discovery (P27)
- `tests/test_container_sandbox.py` — Hardened Docker/Podman Stage A container sandbox args, availability probing, and host fallback (Execution Sandbox)
- `tests/test_runtime_verification.py` — Runtime behavioral equivalence via ASGI `TestClient`, subprocess HTTP sandboxes, schema divergence detection, and `amstralift runtime` CLI (P26)
- `tests/test_semantic_risk.py` — Semantic Risk Engine, Gate 6 risk quantification (`LOW`/`MEDIUM`/`HIGH`/`CRITICAL`), P23 approval routing (`AUTO`/`REVIEW`/`BLOCK`), and `amstralift risk` CLI (P25)
- `tests/test_provenance_envelope.py` — Signature-agnostic SLSA v1.0 / in-toto provenance envelopes, HMAC-SHA256 & Ed25519 signers, canonical JSON determinism, tamper detection (P24)
- `tests/test_provenance_lineage.py` — File transformation lineage (`input_sha256` $\to$ rules $\to$ `output_sha256`), Gate 1–6 proofs, P23 HMAC decision linkage (P24)
- `tests/test_provenance_cli.py` — `amstralift provenance` `generate`, `verify`, forensic `query`, and SBOM `export` CLI workflows (P24)
- `tests/test_provenance_sbom.py` — Signed CycloneDX v1.5 and SPDX v2.3 SBOM generation and verification (P24)
- `tests/test_approvals.py` — Human Approval Workflow, risk classification, trigger evaluation, cryptographic HMAC decision attestation (P23)
- `tests/test_campaign.py` — Modernization Campaign Engine, executive KPIs, CVE/EOL reduction metrics, Markdown reports (P22)
- `tests/test_multirepo.py` — Multi-Repository Modernization, cross-repo provider/consumer DAG, topological waves, cycle detection (P21)
- `tests/test_transformation_graph.py` — Transformation Dependency Graph (DAG), Kahn topological waves, rollback blast radius (P16)
- `tests/test_modernization_planner.py` — Declarative modernization planning engine, risk classification, canonical phases (P17)
- `tests/test_conflict_detector.py` — Pre-execution cross-transformation conflict detection, symbol/file collision resolution (P18)
- `tests/test_checkpoints.py` — Resumable checkpointing, SHA-256 evidence integrity, execution resumption (P19)
- `tests/test_policy_as_code.py` — Declarative enterprise policy engine, governance jump limits, CVE thresholds, API preservation (P20)
- `tests/test_angular_adapter.py` — Angular version resolution, lockfile updates, and schematics
- `tests/test_angular_self_closing.py` — Angular void tag and self-closing component AST transformer
- `tests/test_angular_signals.py` — Signal `input()`, `output()`, and query migrations
- `tests/test_angular_inject.py` — Constructor dependency injection to `inject()` function migration
- `tests/test_modernize.py` — Control flow AST codemods and standalone component inference
- `tests/test_resolved_versions.py` — Exact frozen dependency resolution across npm, .NET, and Python
- `tests/test_gate_6_semantic_diff.py` — Route, symbol, and config contract preservation
- `tests/test_safe_remediation.py` — OSV CVE discovery, dependency graph, and overrides
- `tests/test_partial_modernization.py` — Transactional rollback and refusal integrity
- `tests/test_crypto.py` — HMAC signing, tampering rejection, and TTL expiration
- `tests/test_doctor.py` — System doctor health diagnostics and automated self-repair
- `tests/test_self_update.py` — Release registry discovery, version comparison, and in-place self-update
- `tests/test_gui_self_heal.py` — Desktop GUI background update check and 1-click self-heal pill
- `tests/test_security.py` — Path traversal rejection, forbidden file filtering, symlink defense
- `tests/test_monorepo.py` — Polyglot monorepo topology detection
- `tests/test_scaffold.py` — Starter project templates and deep monorepo subproject discovery

---

## 🤝 Help Test AMstraLift

AMstraLift is under active development by **Amal P S**. We are seeking developers maintaining real-world codebases to test AMstraLift against challenging upgrades.

### How You Can Test (5-Minute Workflow)
1. Pick an application with outdated dependencies or known CVEs.
2. Create a disposable test branch (`git checkout -b test/amstralift-eval`).
3. Run `amstralift run --repo . --dry-run` or launch the desktop GUI (`amstralift gui`).
4. Inspect the generated diff and the verification gate summary.
5. Report your findings:
   - If an upgrade failed or crashed: Open an **[Upgrade Failure Report](https://github.com/code-amalps/AMstraLift/issues/new?template=upgrade_failure.md)**.
   - If you found a bug in the CLI/GUI: Open a **[Bug Report](https://github.com/code-amalps/AMstraLift/issues/new?template=bug_report.md)**.
   - If you need support for a specific migration pattern: Open a **[Feature Request](https://github.com/code-amalps/AMstraLift/issues/new?template=feature_request.md)**.

*(Please do not submit private source code or secrets in issue reports).*

---

## Roadmap & Generational Architecture

- **Generation 1 (Completed — v0.1.19)**: Multi-ecosystem upgrade engine, complete Angular AST modernization quartet (control flow, standalone, signals, inject, self-closing), 6 verification gates, OSV CVE remediation, exact resolved versions attestation, self-healing compiler configs, system doctor diagnostics & repairs (`amstralift doctor --fix`), in-place self-update engine (`amstralift update`), desktop GUI with silent background scanner and 1-click update/self-heal pill, monorepo discovery, turnkey CI templates, standalone distribution.
- **Generation 2 (Completed — v0.2.0)**: Modernization Orchestration Platform
  - **P16 (Completed)**: Transformation Dependency Graph (DAG modeling prerequisites, ordering, conflicts, invalidations, execution waves, parallel-safe batches, and atomic rollback boundaries via `amstralift graph`).
  - **P17 (Completed)**: Modernization Planning Engine (declarative upgrade plans, risk classification into safe/dependent/risky/refused, canonical lifecycle phases, parallel batches, and YAML/JSON export via `amstralift plan`).
  - **P18 (Completed)**: Pre-execution Cross-Transformation Conflict Detection (detects and resolves file, symbol, and config collisions before modifying files via `amstralift conflicts`).
  - **P19 (Completed)**: Resumable / Checkpointed Modernization (persistent phase checkpointing with SHA-256 evidence integrity and instant recovery via `amstralift resume` and `amstralift checkpoints`).
  - **P20 (Completed)**: Policy-as-Code (declarative enterprise rules for major jump limits, AST risk tolerance, CVE blocking, and API symbol protection via `amstralift policy check` and `amstralift policy init`).
- **Generation 3 (Completed — v0.3.0 / v0.4.0)**: Enterprise Scale
  - **P21 (Completed — v0.3.0)**: Multi-Repository Modernization (cross-repo dependency graphs, provider/consumer detection, topological waves, cycle validation via `amstralift fleet`).
  - **P22 (Completed — v0.3.0)**: Modernization Campaign Engine (organization-wide upgrade campaigns, executive dashboard KPIs, CVE/EOL reduction tracking, engineering hours saved, Markdown report generation via `amstralift campaign`).
  - **P23 (Completed — v0.3.0)**: Human Approval Workflow (risk classification into `SAFE`/`REVIEW`/`BLOCK`, trigger analysis for API breaking changes, database migrations, multi-major jumps, persistent review queue, and HMAC-SHA256 reviewer decision attestation via `amstralift approve`).
  - **P24 (Completed — v0.4.0)**: Supply-Chain Attestation & Provenance Graph (algorithm-agnostic in-toto Statement v1 & SLSA v1.0 provenance, HMAC-SHA256 & Ed25519 signers, transformation lineage with P23 decision linkage, forensic query engine, signed CycloneDX/SPDX SBOMs via `amstralift provenance`).
  - **P25 (Completed — v0.4.0)**: Semantic Risk Engine (Gate 6 quantitative risk scoring `LOW`/`MEDIUM`/`HIGH`/`CRITICAL` feeding directly into P23 approvals via `amstralift risk assess`).
  - **P26 (Completed — v0.4.0)**: Runtime Verification (synthetic traffic probing across live URLs, localhost sandboxes, or ASGI apps verifying status, JSON schema shape, canonical body equivalence, and latency drift via `amstralift runtime`).
  - **Containerized Stage A Isolation (Completed — v0.4.0)**: Hardened Docker/Podman `ContainerSandboxRunner` in `amstralift.execution` with `--cap-drop=ALL`, `no-new-privileges`, `--read-only`, PID/memory/CPU limits, and `--network=none` default.
- **Generation 4 (Completed — v0.4.0)**: Autonomous Intelligence & Self-Learning
  - **P27 (Completed — v0.4.0 / Expanded on Dev)**: Pattern Mining Engine (deterministic multi-repo AST and structural discovery across Python, Angular, React, .NET, Go, Java, Rust, Node.js/Vue, Ruby, and PHP producing `PENDING_HUMAN_REVIEW` `CandidateRule` proposals via `amstralift discover scan`).
  - **P28 (Completed — v0.4.0)**: Self-Learning Transformation Library (isolated `.amstralift/corpus/` ingestion, validation corpus regression gating, and mandatory HMAC human approval before promotion to trusted `TransformationNode` via `amstralift learn`).
  - **P29 (Completed — v0.4.0 / Expanded on Dev)**: Universal Semantic Model (ecosystem-independent software contract extraction & diff across Angular, React, Node.js/TS/Vue, Python, .NET, Java, Go, Rust, Ruby, and PHP spanning 10 entity classes via `amstralift usm` / `amstralift semantic`).
  - **P30 (Completed — v0.4.0)**: Autonomous Modernization Agent (pluggable `ReasoningBackend` directing USM -> plan -> P18 conflicts -> P20 policy -> P19 execution -> Gates + P25 risk + P26 runtime -> P23 approval -> P24 signed provenance via `amstralift agent`).

---

## Copyright & License

Copyright (C) 2026 **Amal P S**.

Licensed under the **[GNU Affero General Public License v3.0 (AGPL-3.0-or-later)](LICENSE)** with Section 7 author attribution notices.

### Important Notes on License & Usage
- **Free for Developers:** Individual developers, open-source maintainers, researchers, and engineering teams are completely free to inspect, download, use, and evaluate AMstraLift to upgrade their repositories without cost or subscription fees.
- **Your Code Remains Your Code:** Using AMstraLift to transform, upgrade, or remediate your repository **does NOT** subject your application source code to the AGPL license. AMstraLift claims zero copyright over the pull requests, patches, or code changes it generates.
- **Attribution (Section 7b):** All redistributions, forks, and user-facing interfaces (CLI banners and GUI headers) must preserve the original author attribution: *"Engineered by Amal P S"*.
- *The [LICENSE](LICENSE) file is the authoritative legal document.*

---

**Author:** Amal P S  
**GitHub:** [@code-amalps](https://github.com/code-amalps)  
**Repository:** [https://github.com/code-amalps/AMstraLift](https://github.com/code-amalps/AMstraLift)
