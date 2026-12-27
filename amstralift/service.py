"""End-to-end upgrade orchestration service.

Coordinates source preparation, Stage A sandbox execution, cryptographic signing,
and Stage B publishing while enforcing strict credential separation across all four adapters.
"""

import os
import shutil
import tempfile
from pathlib import Path
from typing import Any

from amstralift.adapters.angular import AngularAdapter
from amstralift.adapters.base import BaseAdapter
from amstralift.adapters.dotnet import DotNetAdapter
from amstralift.adapters.go import GoAdapter
from amstralift.adapters.java import JavaAdapter
from amstralift.adapters.nodejs import NodejsAdapter
from amstralift.adapters.php import PhpAdapter
from amstralift.adapters.python import PythonAdapter
from amstralift.adapters.react import ReactAdapter
from amstralift.adapters.ruby import RubyAdapter
from amstralift.adapters.rust import RustAdapter
from amstralift.core.cancellation import CancellableScope, CancellationToken, check_cancelled
from amstralift.core.crypto import load_hmac_secret, sign_bundle
from amstralift.core.models import DependencyChange, MonorepoTopology, PullRequestProposal, SignedAdvisoryBundle
from amstralift.core.workspace import prepare_stage_a_workspace, run_git
from amstralift.execution.stage_a import run_stage_a
from amstralift.execution.stage_b import run_stage_b
from amstralift.governance.angular_lts import AngularLTSConfig
from amstralift.governance.python_runtime import PythonRuntimeConfig
from amstralift.publisher.base import BaseGitProvider
from amstralift.publisher.github import GitHubProvider, parse_github_repo_id


class OrchestrationError(Exception):
    """Raised when the upgrade orchestration encounters an unrecoverable error."""

    pass


class UpgradeOrchestrator:
    """Coordinates the two-stage execution pipeline across ecosystem adapters."""

    def __init__(
        self,
        secret_key: bytes | None = None,
        angular_lts_config: AngularLTSConfig | None = None,
        python_runtime_config: PythonRuntimeConfig | None = None,
        incremental: bool = False,
    ):
        # The secret HMAC key is held strictly by the orchestrator and Stage B
        self.secret_key = secret_key or load_hmac_secret(allow_ephemeral=True)
        self.incremental = incremental
        self.adapters: dict[str, BaseAdapter] = {
            "angular": AngularAdapter(lts_config=angular_lts_config, incremental=incremental),
            "react": ReactAdapter(incremental=incremental),
            "python": PythonAdapter(runtime_config=python_runtime_config),
            "dotnet": DotNetAdapter(incremental=incremental),
            "go": GoAdapter(incremental=incremental),
            "java": JavaAdapter(incremental=incremental),
            "rust": RustAdapter(incremental=incremental),
            "nodejs": NodejsAdapter(incremental=incremental),
            "ruby": RubyAdapter(incremental=incremental),
            "php": PhpAdapter(incremental=incremental),
        }

    _ALIASES = {
        ".net": "dotnet",
        "golang": "go",
        "maven": "java",
        "gradle": "java",
        "cargo": "rust",
        "crates.io": "rust",
        "node": "nodejs",
        "vue": "nodejs",
        "rubygems": "ruby",
        "composer": "php",
        "packagist": "php",
    }

    def get_adapter(self, name: str) -> BaseAdapter:
        key = name.strip().lower()
        key = self._ALIASES.get(key, key)
        if key not in self.adapters:
            raise OrchestrationError(
                f"Unsupported ecosystem adapter: '{name}'. Supported: {list(self.adapters.keys())}"
            )
        return self.adapters[key]

    def auto_detect_ecosystem(self, repo_path: Path, subproject: str | None = None) -> str:
        """Automatically identify the repository or subproject ecosystem."""
        if subproject:
            target_path = (repo_path / subproject).resolve()
            for name, adapter in self.adapters.items():
                if adapter.detect(target_path):
                    return name
            raise OrchestrationError(f"Unable to auto-detect a supported ecosystem for subproject at {target_path}")

        # Check monorepo topology for multi-project ambiguity
        from amstralift.core.monorepo import MonorepoScanner
        topo = MonorepoScanner.discover(repo_path)
        if len(topo.projects) > 1:
            options = ", ".join(f"'{p.rel_path}' ({p.ecosystem})" for p in topo.projects)
            raise OrchestrationError(
                f"Polyglot monorepo detected with {len(topo.projects)} projects: {options}. "
                f"Please specify which project to upgrade using --project <path> (e.g., --project {topo.projects[0].rel_path})."
            )
        elif len(topo.projects) == 1:
            return topo.projects[0].ecosystem

        # Fallback to direct adapter detection on root repo_path
        for name, adapter in self.adapters.items():
            if adapter.detect(repo_path):
                return name

        raise OrchestrationError(f"Unable to auto-detect a supported ecosystem for repository at {repo_path}")

    def discover_monorepo(self, repo_path: Path) -> MonorepoTopology:
        """Discover all projects and ecosystems in a monorepo or standard repository."""
        from amstralift.core.monorepo import MonorepoScanner
        return MonorepoScanner.discover(repo_path)

    def run_upgrade(
        self,
        repo_path: Path,
        ecosystem: str | None = None,
        subproject: str | None = None,
        target_branch: str = "main",
        dry_run: bool = False,
        publish: bool = False,
        git_provider: BaseGitProvider | None = None,
        git_token: str | None = None,
        repo_id: str | None = None,
        remote_url: str | None = None,
        allow_failed_gates: bool = False,
        explicit_changes: list[DependencyChange] | None = None,
        test_timeout: float = 300.0,
        output_branch: str | None = None,
        draft_on_fail: bool = False,
        modernize: list[str] | None = None,
        remediate_cves: bool = True,
        incremental: bool | None = None,
        progress_callback: Any | None = None,
        cancellation_token: Any | None = None,
        ignore_scripts: bool = True,
    ) -> tuple[SignedAdvisoryBundle, PullRequestProposal]:
        """Execute complete upgrade workflow for a repository."""
        repo_path = repo_path.resolve()

        if cancellation_token:
            cancellation_token.check_cancelled()

        target_project_path = (repo_path / subproject).resolve() if subproject else repo_path
        if subproject and not target_project_path.exists():
            raise OrchestrationError(f"Subproject path '{subproject}' does not exist inside {repo_path}")

        ecosystem_name = ecosystem or self.auto_detect_ecosystem(repo_path, subproject=subproject)
        adapter = self.get_adapter(ecosystem_name)
        if incremental is not None:
            self.incremental = incremental
            if hasattr(adapter, "incremental"):
                adapter.incremental = incremental

        if not adapter.detect(target_project_path):
            raise OrchestrationError(
                f"Project at {target_project_path} is not recognized as a valid {ecosystem_name} project."
            )

        # Provider and remote setup if publishing requested
        effective_provider = git_provider
        effective_token = git_token or os.environ.get("GITHUB_TOKEN")
        effective_remote_url = remote_url
        effective_repo_id = repo_id

        if publish:
            if not effective_remote_url:
                res = run_git(["remote", "get-url", "origin"], cwd=repo_path)
                if res.returncode == 0:
                    effective_remote_url = (res.stdout or "").strip()

            if effective_remote_url and not effective_repo_id:
                try:
                    effective_repo_id = parse_github_repo_id(effective_remote_url)
                except ValueError:
                    pass

            if effective_provider is None:
                effective_provider = GitHubProvider(token=effective_token)

        # Create temporary, isolated workspace for Stage A
        sandbox_dir = Path(tempfile.mkdtemp(prefix="amstralift_stage_a_"))

        try:
            with CancellableScope(cancellation_token):
                # 1. Trusted Bootstrap: Prepare and scrub workspace
                prepare_stage_a_workspace(
                    source_repo_path=repo_path,
                    target_workspace_path=sandbox_dir,
                    target_branch=target_branch,
                )

                # 2. Stage A Execution (Untrusted sandbox: no credentials, no HMAC key)
                unsigned_bundle = run_stage_a(
                    workspace_path=sandbox_dir,
                    adapter=adapter,
                    repo_url=str(repo_path),
                    target_branch=target_branch,
                    explicit_changes=explicit_changes,
                    test_timeout=test_timeout,
                    modernize=modernize,
                    remediate_cves=remediate_cves,
                    progress_callback=progress_callback,
                    cancellation_token=cancellation_token,
                    subproject=subproject,
                    ignore_scripts=ignore_scripts,
                )

                if cancellation_token:
                    cancellation_token.check_cancelled()

                # 3. Trusted Host: Sign the bundle with HMAC-SHA256
                signed_bundle = sign_bundle(
                    bundle=unsigned_bundle,
                    secret_key=self.secret_key,
                    ttl_seconds=7200,
                )

                # 4. Stage B Execution (Trusted publisher: verifies signature and publishes PR)
                pr_proposal = run_stage_b(
                    signed_bundle=signed_bundle,
                    target_repo_path=repo_path,
                    secret_key=self.secret_key,
                    dry_run=dry_run,
                    provider=effective_provider,
                    repo_id=effective_repo_id,
                    remote_url=effective_remote_url,
                    git_token=effective_token,
                    publish=publish,
                    allow_failed_gates=allow_failed_gates,
                    output_branch=output_branch,
                    draft_on_fail=draft_on_fail,
                )

                if progress_callback:
                    try:
                        progress_callback(100, f"Upgrade completed: {pr_proposal.branch_name}")
                    except Exception:
                        pass

                return signed_bundle, pr_proposal

        finally:
            # Always destroy the untrusted sandbox workspace
            shutil.rmtree(sandbox_dir, ignore_errors=True)
