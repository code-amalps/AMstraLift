"""Deterministic Pattern Mining & Rule Discovery Engine (P27).

Mines recurring legacy API, syntax, and framework modernization patterns across
multi-repository corpora (Python AST + Angular, React, and .NET structural
analyzers) and synthesizes CandidateRule proposals awaiting human review.
Contains zero third-party LLM/AI dependencies.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from amstralift.core.crypto import compute_sha256
from amstralift.core.workspace import safe_rglob
from amstralift.discovery.models import (
    CandidateRule,
    CandidateRuleStatus,
    MinedPatternFinding,
    PatternMatchEvidence,
    PatternMiningReport,
)
from amstralift.transforms.models import TransformationCategory, TransformationRisk

_EXCLUDED_DIRS = {
    ".git",
    ".amstralift",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
    "dist",
    "build",
    "bin",
    "obj",
}


@dataclass(frozen=True)
class _PatternSpec:
    pattern_id: str
    ecosystem: str
    category: TransformationCategory
    risk: TransformationRisk
    title: str
    description: str
    match_pattern: str
    replacement_template: str
    file_globs: tuple[str, ...]
    regex: str | None = None


_STRUCTURAL_SPECS: tuple[_PatternSpec, ...] = (
    # Angular / TypeScript
    _PatternSpec(
        pattern_id="ng-structural-ngif",
        ecosystem="angular",
        category=TransformationCategory.FRAMEWORK,
        risk=TransformationRisk.LOW,
        title="Migrate Angular *ngIf directive to built-in @if control flow",
        description="Detects *ngIf structural directives replaceable by Angular 17+ built-in @if blocks.",
        match_pattern=r'\*ngIf="([^"]+)"',
        replacement_template="@if ($1) { ... }",
        file_globs=("*.html", "*.ts"),
        regex=r'\*ngIf\s*=\s*"[^"]+"',
    ),
    _PatternSpec(
        pattern_id="ng-structural-ngfor",
        ecosystem="angular",
        category=TransformationCategory.FRAMEWORK,
        risk=TransformationRisk.LOW,
        title="Migrate Angular *ngFor directive to built-in @for control flow",
        description="Detects *ngFor loops replaceable by Angular @for (...) { } with explicit track.",
        match_pattern=r'\*ngFor="let ([^"]+) of ([^";]+)',
        replacement_template="@for ($1 of $2; track $1) { ... }",
        file_globs=("*.html", "*.ts"),
        regex=r'\*ngFor\s*=\s*"[^"]+"',
    ),
    _PatternSpec(
        pattern_id="ng-http-module-legacy",
        ecosystem="angular",
        category=TransformationCategory.DEPENDENCY,
        risk=TransformationRisk.MEDIUM,
        title="Replace deprecated HttpClientModule with provideHttpClient()",
        description="Detects legacy HttpClientModule imports deprecated in Angular 18+ standalone configs.",
        match_pattern=r"\bHttpClientModule\b",
        replacement_template="provideHttpClient()",
        file_globs=("*.ts",),
        regex=r"\bHttpClientModule\b",
    ),
    # React / JavaScript / TypeScript
    _PatternSpec(
        pattern_id="react-default-props",
        ecosystem="react",
        category=TransformationCategory.FRAMEWORK,
        risk=TransformationRisk.MEDIUM,
        title="Replace Component.defaultProps with ES6 default parameters",
        description="Detects function component defaultProps assignments deprecated/removed in React 19.",
        match_pattern=r"([A-Z][A-Za-z0-9_]*)\.defaultProps\s*=",
        replacement_template="function $1({ ...defaults })",
        file_globs=("*.js", "*.jsx", "*.ts", "*.tsx"),
        regex=r"\b[A-Z][A-Za-z0-9_]*\.defaultProps\s*=",
    ),
    _PatternSpec(
        pattern_id="react-dom-render-legacy",
        ecosystem="react",
        category=TransformationCategory.FRAMEWORK,
        risk=TransformationRisk.MEDIUM,
        title="Upgrade ReactDOM.render() to createRoot().render()",
        description="Detects legacy ReactDOM.render entrypoints removed in React 19.",
        match_pattern=r"ReactDOM\.render\s*\(",
        replacement_template="createRoot(container).render(",
        file_globs=("*.js", "*.jsx", "*.ts", "*.tsx"),
        regex=r"\bReactDOM\.render\s*\(",
    ),
    _PatternSpec(
        pattern_id="react-proptypes-legacy",
        ecosystem="react",
        category=TransformationCategory.CLEANUP,
        risk=TransformationRisk.LOW,
        title="Migrate legacy prop-types runtime declarations",
        description="Detects PropTypes imports candidates for TypeScript interfaces in modern React.",
        match_pattern=r"from\s+['\"]prop-types['\"]",
        replacement_template="// Replace PropTypes with TypeScript Props interface",
        file_globs=("*.js", "*.jsx", "*.ts", "*.tsx"),
        regex=r"from\s+['\"]prop-types['\"]",
    ),
    # .NET / C#
    _PatternSpec(
        pattern_id="dotnet-newtonsoft-to-stj",
        ecosystem="dotnet",
        category=TransformationCategory.DEPENDENCY,
        risk=TransformationRisk.MEDIUM,
        title="Migrate Newtonsoft.Json JsonConvert to System.Text.Json.JsonSerializer",
        description="Detects Newtonsoft.Json.JsonConvert calls replaceable by built-in System.Text.Json.",
        match_pattern=r"\bJsonConvert\.(SerializeObject|DeserializeObject)\b",
        replacement_template="JsonSerializer.$1",
        file_globs=("*.cs",),
        regex=r"\bJsonConvert\.(?:SerializeObject|DeserializeObject)\b",
    ),
    _PatternSpec(
        pattern_id="dotnet-binary-formatter",
        ecosystem="dotnet",
        category=TransformationCategory.FRAMEWORK,
        risk=TransformationRisk.HIGH,
        title="Remove obsolete BinaryFormatter usage for .NET 8/9 compatibility",
        description="Detects BinaryFormatter usage removed for security in modern .NET.",
        match_pattern=r"\bBinaryFormatter\b",
        replacement_template="JsonSerializer /* safe serializer replacement */",
        file_globs=("*.cs",),
        regex=r"\bBinaryFormatter\b",
    ),
    _PatternSpec(
        pattern_id="dotnet-webclient-to-httpclient",
        ecosystem="dotnet",
        category=TransformationCategory.FRAMEWORK,
        risk=TransformationRisk.LOW,
        title="Replace obsolete WebClient with HttpClient",
        description="Detects legacy System.Net.WebClient usage candidates for HttpClient modernization.",
        match_pattern=r"\bnew\s+WebClient\s*\(",
        replacement_template="new HttpClient(",
        file_globs=("*.cs",),
        regex=r"\bnew\s+WebClient\s*\(",
    ),
    # Go
    _PatternSpec(
        pattern_id="go-ioutil-deprecated",
        ecosystem="go",
        category=TransformationCategory.CLEANUP,
        risk=TransformationRisk.LOW,
        title="Replace deprecated io/ioutil package calls with io and os",
        description="Detects deprecated io/ioutil ReadAll/ReadFile/WriteFile removed/deprecated since Go 1.16.",
        match_pattern=r"\bioutil\.(ReadAll|ReadFile|WriteFile|TempDir|TempFile)\b",
        replacement_template="os.$1 / io.$1",
        file_globs=("*.go",),
        regex=r"\bioutil\.(?:ReadAll|ReadFile|WriteFile|TempDir|TempFile)\b",
    ),
    # Java
    _PatternSpec(
        pattern_id="java-junit4-to-junit5",
        ecosystem="java",
        category=TransformationCategory.AST,
        risk=TransformationRisk.LOW,
        title="Migrate JUnit 4 org.junit imports to JUnit 5 Jupiter",
        description="Detects legacy org.junit.Test / Before / Assert annotations replaceable by org.junit.jupiter.api.",
        match_pattern=r"\bimport\s+org\.junit\.(?:Test|Before|After|Assert)\b",
        replacement_template="import org.junit.jupiter.api.*",
        file_globs=("*.java",),
        regex=r"\bimport\s+org\.junit\.(?:Test|Before|After|Assert)\b",
    ),
    # Rust
    _PatternSpec(
        pattern_id="rust-try-macro-legacy",
        ecosystem="rust",
        category=TransformationCategory.AST,
        risk=TransformationRisk.LOW,
        title="Replace legacy Rust try! macro with ? operator",
        description="Detects deprecated try!(...) macro deprecated in Rust 2018+.",
        match_pattern=r"\btry!\s*\(",
        replacement_template="expr?",
        file_globs=("*.rs",),
        regex=r"\btry!\s*\(",
    ),
    # Node.js / Vue
    _PatternSpec(
        pattern_id="nodejs-commonjs-require",
        ecosystem="nodejs",
        category=TransformationCategory.CONFIG,
        risk=TransformationRisk.MEDIUM,
        title="Migrate CommonJS require() to native ES Module import",
        description="Detects CommonJS require() declarations in Node.js modules eligible for ESM modernization.",
        match_pattern=r"\bconst\s+\w+\s*=\s*require\(",
        replacement_template="import ... from ...",
        file_globs=("*.js", "*.mjs", "*.cjs", "*.ts"),
        regex=r"\b(?:const|let|var)\s+[A-Za-z0-9_{},\s]+\s*=\s*require\s*\(",
    ),
    # Ruby
    _PatternSpec(
        pattern_id="ruby-uri-escape-removed",
        ecosystem="ruby",
        category=TransformationCategory.CLEANUP,
        risk=TransformationRisk.MEDIUM,
        title="Replace removed URI.escape / URI.encode with CGI.escape",
        description="Detects URI.escape removed in Ruby 3.0+.",
        match_pattern=r"\bURI\.(?:escape|encode)\s*\(",
        replacement_template="CGI.escape(",
        file_globs=("*.rb",),
        regex=r"\bURI\.(?:escape|encode)\s*\(",
    ),
    # PHP
    _PatternSpec(
        pattern_id="php-legacy-mysql-ext",
        ecosystem="php",
        category=TransformationCategory.FRAMEWORK,
        risk=TransformationRisk.HIGH,
        title="Migrate removed ext/mysql mysql_query() calls to PDO",
        description="Detects removed mysql_* functions incompatible with PHP 7/8+.",
        match_pattern=r"\bmysql_(?:connect|query|fetch_assoc)\s*\(",
        replacement_template="PDO prepared statement",
        file_globs=("*.php",),
        regex=r"\bmysql_(?:connect|query|fetch_assoc)\s*\(",
    ),
)

_SPEC_BY_ID: dict[str, _PatternSpec] = {s.pattern_id: s for s in _STRUCTURAL_SPECS}

_PY_SPECS: dict[str, _PatternSpec] = {
    "py-typing-optional-union": _PatternSpec(
        pattern_id="py-typing-optional-union",
        ecosystem="python",
        category=TransformationCategory.AST,
        risk=TransformationRisk.LOW,
        title="Modernize typing.Optional / typing.Union to PEP 604 X | None",
        description="Rewrites typing.Optional[T] and Union[A, B] annotations to PEP 604 union syntax.",
        match_pattern="ast:Subscript(Optional|Union)",
        replacement_template="T | None",
        file_globs=("*.py",),
    ),
    "py-typing-collection-generics": _PatternSpec(
        pattern_id="py-typing-collection-generics",
        ecosystem="python",
        category=TransformationCategory.AST,
        risk=TransformationRisk.LOW,
        title="Modernize typing.List / Dict / Set / Tuple to PEP 585 builtins",
        description="Rewrites typing collection generics to built-in list[], dict[], set[], tuple[].",
        match_pattern="ast:Subscript(List|Dict|Set|Tuple)",
        replacement_template="list[...] / dict[...]",
        file_globs=("*.py",),
    ),
    "py-collections-abc-import": _PatternSpec(
        pattern_id="py-collections-abc-import",
        ecosystem="python",
        category=TransformationCategory.AST,
        risk=TransformationRisk.MEDIUM,
        title="Move ABC imports from collections to collections.abc",
        description="Updates deprecated 'from collections import Iterable/Mapping/Callable' for Python 3.10+.",
        match_pattern="ast:ImportFrom(collections -> Iterable|Mapping|Callable|Sequence|MutableMapping)",
        replacement_template="from collections.abc import ...",
        file_globs=("*.py",),
    ),
    "py-unittest-removed-aliases": _PatternSpec(
        pattern_id="py-unittest-removed-aliases",
        ecosystem="python",
        category=TransformationCategory.AST,
        risk=TransformationRisk.LOW,
        title="Replace removed unittest assertEquals / assertRaisesRegexp aliases",
        description="Updates unittest TestCase aliases removed in Python 3.12.",
        match_pattern="ast:Attribute(assertEquals|assertRaisesRegexp|assertRegexpMatches)",
        replacement_template="assertEqual / assertRaisesRegex / assertRegex",
        file_globs=("*.py",),
    ),
}

_ALL_SPECS: dict[str, _PatternSpec] = {**_SPEC_BY_ID, **_PY_SPECS}


def _should_skip(rel: Path) -> bool:
    return any(part in _EXCLUDED_DIRS for part in rel.parts)


def _compute_confidence(occurrences: int, repo_count: int) -> float:
    """Deterministic confidence scoring bounded to [0.35, 0.99]."""
    base = 0.40
    occ_boost = min(occurrences * 0.08, 0.35)
    breadth_boost = min(repo_count * 0.12, 0.24)
    return round(min(base + occ_boost + breadth_boost, 0.99), 2)


class PatternMiningEngine:
    """Deterministically mines modernization patterns and synthesizes candidate rules."""

    @classmethod
    def mine_repositories(
        cls,
        repo_paths: list[Path | str],
        *,
        min_occurrences: int = 1,
        min_repos: int = 1,
    ) -> PatternMiningReport:
        """Scan one or more repositories for recurring modernization patterns."""
        if not repo_paths:
            raise ValueError("At least one repository path is required for pattern mining.")

        resolved_repos = [Path(p).resolve() for p in repo_paths]
        for r in resolved_repos:
            if not r.is_dir():
                raise FileNotFoundError(f"Repository path does not exist: {r}")

        evidences_by_id: dict[str, list[PatternMatchEvidence]] = {}

        for repo_root in resolved_repos:
            repo_label = repo_root.name
            for f in sorted(safe_rglob(repo_root, ["*"])):
                if not f.is_file():
                    continue
                rel = f.relative_to(repo_root)
                if _should_skip(rel):
                    continue
                rel_posix = rel.as_posix()
                suffix = f.suffix.lower()

                if suffix == ".py":
                    cls._scan_python_ast(f, repo_label, rel_posix, evidences_by_id)
                elif suffix in (
                    ".ts",
                    ".tsx",
                    ".js",
                    ".jsx",
                    ".mjs",
                    ".cjs",
                    ".vue",
                    ".html",
                    ".cs",
                    ".go",
                    ".java",
                    ".rs",
                    ".rb",
                    ".php",
                ):
                    cls._scan_structural_file(f, repo_label, rel_posix, suffix, evidences_by_id)

        findings: list[MinedPatternFinding] = []
        candidates: list[CandidateRule] = []

        for pid in sorted(evidences_by_id.keys()):
            spec = _ALL_SPECS[pid]
            ev_list = evidences_by_id[pid]
            repos = sorted({e.repo_name for e in ev_list})
            if len(ev_list) < min_occurrences or len(repos) < min_repos:
                continue

            confidence = _compute_confidence(len(ev_list), len(repos))
            finding = MinedPatternFinding(
                pattern_id=spec.pattern_id,
                ecosystem=spec.ecosystem,
                category=spec.category,
                risk=spec.risk,
                title=spec.title,
                description=spec.description,
                occurrences=len(ev_list),
                repo_count=len(repos),
                repo_names=repos,
                confidence_score=confidence,
                evidences=ev_list,
            )
            findings.append(finding)
            candidates.append(cls._finding_to_candidate(finding, spec))

        digest_src = json.dumps(
            [c.model_dump(mode="json") for c in candidates],
            sort_keys=True,
            separators=(",", ":"),
        )
        return PatternMiningReport(
            scanned_repos=[r.as_posix() for r in resolved_repos],
            mined_patterns=findings,
            candidate_rules=candidates,
            report_sha256=compute_sha256(digest_src),
        )

    @classmethod
    def mine_diff_corpus(
        cls,
        corpus_patches: list[tuple[str, str, str]],
        *,
        min_occurrences: int = 2,
        min_repos: int = 2,
    ) -> list[CandidateRule]:
        """Mine recurring normalized before->after line transitions from corpus diffs.

        Each tuple in ``corpus_patches`` is ``(repo_name, ecosystem, unified_patch)``.
        Synthesized rules always require human approval (``PENDING_HUMAN_REVIEW``).
        """
        grouped: dict[tuple[str, str, str], list[PatternMatchEvidence]] = {}

        for repo_name, ecosystem, patch_text in corpus_patches:
            current_file = "unknown"
            pending_removals: list[str] = []
            for raw_line in patch_text.splitlines():
                if raw_line.startswith("+++ b/"):
                    current_file = raw_line[6:].strip()
                    pending_removals.clear()
                elif raw_line.startswith("-") and not raw_line.startswith("---"):
                    stripped = raw_line[1:].strip()
                    if stripped:
                        pending_removals.append(stripped)
                elif raw_line.startswith("+") and not raw_line.startswith("+++"):
                    added = raw_line[1:].strip()
                    if pending_removals and added:
                        removed = pending_removals.pop(0)
                        if removed != added:
                            key = (ecosystem, removed, added)
                            grouped.setdefault(key, []).append(
                                PatternMatchEvidence(
                                    repo_name=repo_name,
                                    ecosystem=ecosystem,
                                    file_path=current_file,
                                    before_snippet=removed,
                                    after_snippet=added,
                                )
                            )
                else:
                    pending_removals.clear()

        synthesized: list[CandidateRule] = []
        for (eco, before_expr, after_expr), ev_list in sorted(grouped.items()):
            repos = sorted({e.repo_name for e in ev_list})
            if len(ev_list) < min_occurrences or len(repos) < min_repos:
                continue
            sig_hash = compute_sha256(f"{eco}:{before_expr}=>{after_expr}")[:10]
            conf = _compute_confidence(len(ev_list), len(repos))
            synthesized.append(
                CandidateRule(
                    rule_id=f"cand-diff-{eco}-{sig_hash}",
                    pattern_id=f"diff-{eco}-{sig_hash}",
                    name=f"Learned {eco} transform ({sig_hash})",
                    description=f"Mined from {len(ev_list)} corpus delta(s) across {len(repos)} repository(ies).",
                    ecosystem=eco,
                    category=TransformationCategory.AST,
                    risk=TransformationRisk.MEDIUM,
                    match_pattern=before_expr,
                    replacement_template=after_expr,
                    affected_file_patterns=[f"*{Path(ev_list[0].file_path).suffix or '.txt'}"],
                    confidence_score=conf,
                    occurrences=len(ev_list),
                    repo_breadth=len(repos),
                    status=CandidateRuleStatus.PENDING_HUMAN_REVIEW,
                    requires_human_approval=True,
                    metadata={"source": "diff_corpus", "repos": repos},
                )
            )
        return synthesized

    @staticmethod
    def _finding_to_candidate(finding: MinedPatternFinding, spec: _PatternSpec) -> CandidateRule:
        rule_digest = compute_sha256(f"{spec.pattern_id}:{spec.match_pattern}")[:8]
        return CandidateRule(
            rule_id=f"cand-{spec.pattern_id}-{rule_digest}",
            pattern_id=spec.pattern_id,
            name=spec.title,
            description=spec.description,
            ecosystem=spec.ecosystem,
            category=spec.category,
            risk=spec.risk,
            match_pattern=spec.match_pattern,
            replacement_template=spec.replacement_template,
            affected_file_patterns=list(spec.file_globs),
            confidence_score=finding.confidence_score,
            occurrences=finding.occurrences,
            repo_breadth=finding.repo_count,
            status=CandidateRuleStatus.PENDING_HUMAN_REVIEW,
            requires_human_approval=True,
            metadata={"repos": finding.repo_names},
        )

    @classmethod
    def _scan_python_ast(
        cls,
        file_path: Path,
        repo_name: str,
        rel_posix: str,
        out: dict[str, list[PatternMatchEvidence]],
    ) -> None:
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        try:
            tree = ast.parse(text)
        except SyntaxError:
            return
        lines = text.splitlines()

        def _snippet(lineno: int) -> str:
            if 1 <= lineno <= len(lines):
                return lines[lineno - 1].strip()
            return ""

        abc_names = {"Iterable", "Mapping", "Callable", "Sequence", "MutableMapping", "Set"}
        removed_unittest = {"assertEquals", "assertRaisesRegexp", "assertRegexpMatches"}

        for node in ast.walk(tree):
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
                ident = node.value.id
                if ident in ("Optional", "Union"):
                    out.setdefault("py-typing-optional-union", []).append(
                        PatternMatchEvidence(
                            repo_name=repo_name,
                            ecosystem="python",
                            file_path=rel_posix,
                            line_number=node.lineno,
                            before_snippet=_snippet(node.lineno),
                        )
                    )
                elif ident in ("List", "Dict", "Set", "Tuple"):
                    out.setdefault("py-typing-collection-generics", []).append(
                        PatternMatchEvidence(
                            repo_name=repo_name,
                            ecosystem="python",
                            file_path=rel_posix,
                            line_number=node.lineno,
                            before_snippet=_snippet(node.lineno),
                        )
                    )
            elif isinstance(node, ast.ImportFrom) and node.module == "collections":
                if any(alias.name in abc_names for alias in node.names):
                    out.setdefault("py-collections-abc-import", []).append(
                        PatternMatchEvidence(
                            repo_name=repo_name,
                            ecosystem="python",
                            file_path=rel_posix,
                            line_number=node.lineno,
                            before_snippet=_snippet(node.lineno),
                        )
                    )
            elif isinstance(node, ast.Attribute) and node.attr in removed_unittest:
                out.setdefault("py-unittest-removed-aliases", []).append(
                    PatternMatchEvidence(
                        repo_name=repo_name,
                        ecosystem="python",
                        file_path=rel_posix,
                        line_number=node.lineno,
                        before_snippet=_snippet(node.lineno),
                    )
                )

    @classmethod
    def _scan_structural_file(
        cls,
        file_path: Path,
        repo_name: str,
        rel_posix: str,
        suffix: str,
        out: dict[str, list[PatternMatchEvidence]],
    ) -> None:
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        for spec in _STRUCTURAL_SPECS:
            if spec.regex is None:
                continue
            if not any(suffix == g.lstrip("*") for g in spec.file_globs):
                continue
            for m in re.finditer(spec.regex, text):
                lineno = text.count("\n", 0, m.start()) + 1
                out.setdefault(spec.pattern_id, []).append(
                    PatternMatchEvidence(
                        repo_name=repo_name,
                        ecosystem=spec.ecosystem,
                        file_path=rel_posix,
                        line_number=lineno,
                        before_snippet=m.group(0).strip(),
                    )
                )


def register_pattern_detector(spec: _PatternSpec) -> Callable[[_PatternSpec], _PatternSpec]:
    """Internal helper reserved for structured extension tests."""
    _ALL_SPECS[spec.pattern_id] = spec
    return lambda s: s
