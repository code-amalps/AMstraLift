"""P25 Semantic Risk Engine: Gate 6 Risk Quantification & P23 Approval Routing.

Transforms Gate 6 from binary pass/fail into quantified risk classification:
- Added private helper       -> LOW
- Added public method        -> LOW
- Changed internal config    -> MEDIUM
- Changed API response shape -> HIGH
- Removed API route          -> CRITICAL
- Changed DB schema          -> CRITICAL

Feeds directly into P23 Human Approval Workflow:
- CRITICAL -> BLOCK
- HIGH     -> REVIEW
- MEDIUM   -> REVIEW
- LOW      -> AUTO

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path
from typing import Iterable

from amstralift.semantic.models import ContractChangeType, SemanticDiffItem
from amstralift.semantic.risk_models import (
    ApprovalRecommendation,
    SemanticChangeKind,
    SemanticRiskFinding,
    SemanticRiskLevel,
    SemanticRiskReport,
)

_LEVEL_ORDER: dict[SemanticRiskLevel, int] = {
    SemanticRiskLevel.LOW: 0,
    SemanticRiskLevel.MEDIUM: 1,
    SemanticRiskLevel.HIGH: 2,
    SemanticRiskLevel.CRITICAL: 3,
}

_LEVEL_CAP: dict[SemanticRiskLevel, int] = {
    SemanticRiskLevel.LOW: 25,
    SemanticRiskLevel.MEDIUM: 59,
    SemanticRiskLevel.HIGH: 84,
    SemanticRiskLevel.CRITICAL: 100,
}

_RISK_RULES: dict[SemanticChangeKind, tuple[SemanticRiskLevel, int]] = {
    SemanticChangeKind.ADDED_PRIVATE_HELPER: (SemanticRiskLevel.LOW, 10),
    SemanticChangeKind.ADDED_PUBLIC_METHOD: (SemanticRiskLevel.LOW, 20),
    SemanticChangeKind.ADDED_API_ROUTE: (SemanticRiskLevel.LOW, 20),
    SemanticChangeKind.CHANGED_INTERNAL_CONFIG: (SemanticRiskLevel.MEDIUM, 45),
    SemanticChangeKind.CHANGED_API_RESPONSE_SHAPE: (SemanticRiskLevel.HIGH, 75),
    SemanticChangeKind.REMOVED_CONFIG_KEY: (SemanticRiskLevel.HIGH, 70),
    SemanticChangeKind.REMOVED_PUBLIC_SYMBOL: (SemanticRiskLevel.HIGH, 80),
    SemanticChangeKind.REMOVED_API_ROUTE: (SemanticRiskLevel.CRITICAL, 95),
    SemanticChangeKind.CHANGED_DB_SCHEMA: (SemanticRiskLevel.CRITICAL, 100),
}

_IGNORED_DIRS: frozenset[str] = frozenset(
    {".git", ".amstralift", "node_modules", "bin", "obj", ".venv", "dist", "build", "__pycache__"}
)

_DB_SCHEMA_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(^|/)migrations?/.*\.py$", re.IGNORECASE),
    re.compile(r"(^|/)alembic/.*\.py$", re.IGNORECASE),
    re.compile(r"\.sql$", re.IGNORECASE),
    re.compile(r"(^|/)schema\.prisma$", re.IGNORECASE),
    re.compile(r"DbContext.*\.cs$", re.IGNORECASE),
)

_DDL_REGEX = re.compile(
    r"\b(CREATE\s+TABLE|ALTER\s+TABLE|DROP\s+TABLE|DROP\s+COLUMN|ADD\s+COLUMN)\b",
    re.IGNORECASE,
)

_INTERNAL_CONFIG_NAMES: frozenset[str] = frozenset(
    {
        "angular.json",
        "tsconfig.json",
        "tsconfig.app.json",
        "tsconfig.spec.json",
        "pyproject.toml",
        "ruff.toml",
        ".eslintrc.json",
        "eslint.config.js",
        "eslint.config.mjs",
    }
)


def _norm_rel(repo_root: Path, file_path: Path) -> str:
    return file_path.relative_to(repo_root).as_posix()


def _iter_repo_files(repo_root: Path) -> dict[str, Path]:
    files: dict[str, Path] = {}
    if not repo_root.is_dir():
        return files
    for p in sorted(repo_root.rglob("*")):
        if not p.is_file():
            continue
        if any(part in _IGNORED_DIRS for part in p.parts):
            continue
        files[_norm_rel(repo_root, p)] = p
    return files


def _is_db_schema_file(rel_path: str, content: str = "") -> bool:
    if any(pat.search(rel_path) for pat in _DB_SCHEMA_PATTERNS):
        return True
    if content and _DDL_REGEX.search(content):
        return True
    return False


def _is_internal_config_file(rel_path: str) -> bool:
    name = Path(rel_path).name.lower()
    if name in _INTERNAL_CONFIG_NAMES:
        return True
    if name.startswith("tsconfig.") and name.endswith(".json"):
        return True
    if name.startswith("appsettings") and name.endswith(".json"):
        return True
    if name.startswith(".env"):
        return True
    return False


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _extract_python_facts(content: str) -> dict[str, object]:
    """Extract helpers, class methods, route response shapes, and DTO model fields via Python AST."""
    private_helpers: set[str] = set()
    public_methods: set[str] = set()
    response_shapes: dict[str, str] = {}

    try:
        tree = ast.parse(content)
    except SyntaxError:
        return {
            "private_helpers": private_helpers,
            "public_methods": public_methods,
            "response_shapes": response_shapes,
        }

    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            is_route = any(
                (
                    isinstance(d, ast.Call)
                    and isinstance(d.func, ast.Attribute)
                    and d.func.attr.lower() in {"get", "post", "put", "delete", "patch", "route"}
                )
                for d in node.decorator_list
            )
            if node.name.startswith("_"):
                private_helpers.add(node.name)
            elif is_route:
                shape_parts: list[str] = []
                if node.returns is not None:
                    shape_parts.append(f"ret={ast.unparse(node.returns)}")
                for dec in node.decorator_list:
                    if isinstance(dec, ast.Call):
                        for kw in dec.keywords:
                            if kw.arg == "response_model":
                                shape_parts.append(f"model={ast.unparse(kw.value)}")
                for sub in ast.walk(node):
                    if isinstance(sub, ast.Return) and sub.value is not None:
                        if isinstance(sub.value, ast.Dict):
                            keys = [ast.unparse(k) if k is not None else "**" for k in sub.value.keys]
                            shape_parts.append(f"dict_keys={','.join(sorted(keys))}")
                if shape_parts:
                    response_shapes[f"route:{node.name}"] = "|".join(sorted(shape_parts))

        elif isinstance(node, ast.ClassDef):
            is_response_dto = node.name.endswith(("Response", "Dto", "DTO", "Schema"))
            dto_fields: list[str] = []
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    if item.name.startswith("_") and not (
                        item.name.startswith("__") and item.name.endswith("__")
                    ):
                        private_helpers.add(f"{node.name}.{item.name}")
                    elif not item.name.startswith("_"):
                        public_methods.add(f"{node.name}.{item.name}")
                elif is_response_dto and isinstance(item, ast.AnnAssign) and isinstance(
                    item.target, ast.Name
                ):
                    dto_fields.append(f"{item.target.id}:{ast.unparse(item.annotation)}")
            if is_response_dto and dto_fields:
                response_shapes[f"dto:{node.name}"] = "|".join(sorted(dto_fields))

    return {
        "private_helpers": private_helpers,
        "public_methods": public_methods,
        "response_shapes": response_shapes,
    }


def _extract_ts_cs_facts(content: str, ext: str) -> dict[str, object]:
    """Extract helpers, methods, and API response shapes for TypeScript/JS/C#."""
    private_helpers: set[str] = set()
    public_methods: set[str] = set()
    response_shapes: dict[str, str] = {}

    if ext in {".ts", ".tsx", ".js", ".jsx"}:
        for m in re.finditer(r"\bprivate\s+(?:async\s+)?([A-Za-z0-9_$]+)\s*\(", content):
            private_helpers.add(m.group(1))
        for m in re.finditer(r"^\s*(?:async\s+)?function\s+(_[A-Za-z0-9_$]+)\s*\(", content, re.MULTILINE):
            private_helpers.add(m.group(1))
        for m in re.finditer(r"\bpublic\s+(?:async\s+)?([A-Za-z0-9_$]+)\s*\(", content):
            public_methods.add(m.group(1))
        for m in re.finditer(
            r"\b(?:export\s+)?(?:interface|type)\s+([A-Za-z0-9_$]*(?:Response|Dto))\b[^={]*[=]?\s*\{([^}]*)\}",
            content,
            re.DOTALL,
        ):
            fields = re.sub(r"\s+", " ", m.group(2)).strip()
            response_shapes[f"dto:{m.group(1)}"] = fields
        for m in re.finditer(
            r"^\s*(?:public\s+|async\s+)*([A-Za-z0-9_$]+)\s*\([^)]*\)\s*:\s*(Observable<[^>]+>|Promise<[^>]+>)",
            content,
            re.MULTILINE,
        ):
            response_shapes[f"method:{m.group(1)}"] = re.sub(r"\s+", "", m.group(2))

    elif ext == ".cs":
        for m in re.finditer(
            r"\bprivate\s+(?:static\s+|async\s+)?[\w<>\[\]?]+\s+([A-Za-z0-9_]+)\s*\(",
            content,
        ):
            private_helpers.add(m.group(1))
        for m in re.finditer(
            r"\bpublic\s+(?:static\s+|async\s+|virtual\s+|override\s+)?[\w<>\[\]?]+\s+([A-Za-z0-9_]+)\s*\(",
            content,
        ):
            public_methods.add(m.group(1))
        for m in re.finditer(
            r"\bpublic\s+(?:record|class)\s+([A-Za-z0-9_]*(?:Response|Dto))\b([^;{]*\{[^}]*\})?",
            content,
            re.DOTALL,
        ):
            body = re.sub(r"\s+", " ", m.group(2) or "").strip()
            response_shapes[f"dto:{m.group(1)}"] = body

    return {
        "private_helpers": private_helpers,
        "public_methods": public_methods,
        "response_shapes": response_shapes,
    }


def _recommendation_for_level(level: SemanticRiskLevel) -> ApprovalRecommendation:
    if level == SemanticRiskLevel.CRITICAL:
        return ApprovalRecommendation.BLOCK
    if level in (SemanticRiskLevel.HIGH, SemanticRiskLevel.MEDIUM):
        return ApprovalRecommendation.REVIEW
    return ApprovalRecommendation.AUTO


def _build_report(findings: Iterable[SemanticRiskFinding]) -> SemanticRiskReport:
    ordered = sorted(
        list(findings),
        key=lambda f: (-_LEVEL_ORDER[f.risk_level], -f.score, f.file_path, f.target),
    )

    counts: dict[str, int] = {lvl.value: 0 for lvl in SemanticRiskLevel}
    for f in ordered:
        counts[f.risk_level.value] = counts.get(f.risk_level.value, 0) + 1

    if not ordered:
        return SemanticRiskReport(
            overall_risk=SemanticRiskLevel.LOW,
            risk_score=0,
            approval_recommendation=ApprovalRecommendation.AUTO,
            findings=[],
            counts_by_level=counts,
            summary="Semantic risk LOW (score=0): no risky contract, schema, or config changes detected -> AUTO.",
        )

    max_finding = max(ordered, key=lambda f: (_LEVEL_ORDER[f.risk_level], f.score))
    overall = max_finding.risk_level
    # Deterministic score: primary risk score plus bounded breadth bonus capped inside overall band
    breadth_bonus = min(10, max(0, (len(ordered) - 1) * 2))
    capped_score = min(_LEVEL_CAP[overall], max_finding.score + breadth_bonus)
    recommendation = _recommendation_for_level(overall)

    summary = (
        f"Semantic risk {overall.value.upper()} (score={capped_score}/100, "
        f"{len(ordered)} finding(s)) -> P23 routing: {recommendation.value.upper()}."
    )
    return SemanticRiskReport(
        overall_risk=overall,
        risk_score=capped_score,
        approval_recommendation=recommendation,
        findings=ordered,
        counts_by_level=counts,
        summary=summary,
    )


class SemanticRiskEngine:
    """Quantifies semantic changes into LOW / MEDIUM / HIGH / CRITICAL risk and P23 routing."""

    @classmethod
    def classify_change(
        cls,
        kind: SemanticChangeKind,
        target: str,
        *,
        file_path: str = "",
        before_value: str | None = None,
        after_value: str | None = None,
        rationale: str = "",
        is_expected: bool = False,
    ) -> SemanticRiskFinding:
        """Create a quantified SemanticRiskFinding from a SemanticChangeKind."""
        level, base_score = _RISK_RULES[kind]
        return SemanticRiskFinding(
            kind=kind,
            risk_level=level,
            score=base_score,
            target=target,
            file_path=file_path,
            before_value=before_value,
            after_value=after_value,
            rationale=rationale or f"{kind.value} on '{target}' classified as {level.value.upper()}.",
            is_expected=is_expected,
        )

    @classmethod
    def assess_changes(cls, changes: Iterable[SemanticRiskFinding]) -> SemanticRiskReport:
        """Aggregate pre-classified semantic findings into a SemanticRiskReport."""
        return _build_report(changes)

    @classmethod
    def assess_diffs(
        cls,
        diffs: list[SemanticDiffItem],
    ) -> SemanticRiskReport:
        """Convert Gate 6 SemanticDiffItems into quantified SemanticRiskFindings."""
        findings: list[SemanticRiskFinding] = []
        for diff in diffs:
            if diff.change_type == ContractChangeType.ROUTE_REMOVED:
                kind = SemanticChangeKind.REMOVED_API_ROUTE
            elif diff.change_type == ContractChangeType.ROUTE_CHANGED:
                kind = SemanticChangeKind.CHANGED_API_RESPONSE_SHAPE
            elif diff.change_type == ContractChangeType.ROUTE_ADDED:
                kind = SemanticChangeKind.ADDED_API_ROUTE
            elif diff.change_type == ContractChangeType.SYMBOL_REMOVED:
                kind = SemanticChangeKind.REMOVED_PUBLIC_SYMBOL
            elif diff.change_type == ContractChangeType.SYMBOL_CHANGED:
                kind = SemanticChangeKind.CHANGED_API_RESPONSE_SHAPE
            elif diff.change_type == ContractChangeType.SYMBOL_ADDED:
                raw_name = diff.after_value or diff.item_id
                kind = (
                    SemanticChangeKind.ADDED_PRIVATE_HELPER
                    if raw_name.startswith("_")
                    else SemanticChangeKind.ADDED_PUBLIC_METHOD
                )
            elif diff.change_type == ContractChangeType.CONFIG_KEY_REMOVED:
                kind = SemanticChangeKind.REMOVED_CONFIG_KEY
            else:
                kind = SemanticChangeKind.CHANGED_INTERNAL_CONFIG

            findings.append(
                cls.classify_change(
                    kind=kind,
                    target=diff.item_id,
                    file_path=diff.file_path,
                    before_value=diff.before_value,
                    after_value=diff.after_value,
                    rationale=diff.explanation,
                    is_expected=diff.is_expected,
                )
            )
        return _build_report(findings)

    @classmethod
    def assess_repositories(
        cls,
        repo_before: Path | str,
        repo_after: Path | str,
        *,
        diffs: list[SemanticDiffItem] | None = None,
    ) -> SemanticRiskReport:
        """Analyze before/after repository snapshots to detect and quantify semantic risk."""
        from amstralift.semantic.engine import SemanticDiffEngine

        before_root = Path(repo_before).resolve()
        after_root = Path(repo_after).resolve()

        if diffs is None:
            diff_engine = SemanticDiffEngine()
            before_snap = diff_engine.take_snapshot(before_root)
            after_snap = diff_engine.take_snapshot(after_root)
            diffs = diff_engine.diff_snapshots(before_snap, after_snap)

        findings = list(cls.assess_diffs(diffs).findings)
        seen_keys: set[tuple[str, str, str]] = {
            (f.kind.value, f.file_path, f.target) for f in findings
        }

        def _add_unique(finding: SemanticRiskFinding) -> None:
            key = (finding.kind.value, finding.file_path, finding.target)
            if key not in seen_keys:
                seen_keys.add(key)
                findings.append(finding)

        before_files = _iter_repo_files(before_root)
        after_files = _iter_repo_files(after_root)
        all_paths = sorted(set(before_files.keys()) | set(after_files.keys()))

        for rel in all_paths:
            b_path = before_files.get(rel)
            a_path = after_files.get(rel)
            b_text = b_path.read_text(encoding="utf-8", errors="ignore") if b_path else ""
            a_text = a_path.read_text(encoding="utf-8", errors="ignore") if a_path else ""

            if b_path and a_path and _sha256_text(b_text) == _sha256_text(a_text):
                continue

            # 1. Database schema changes -> CRITICAL
            if _is_db_schema_file(rel, a_text or b_text):
                _add_unique(
                    cls.classify_change(
                        SemanticChangeKind.CHANGED_DB_SCHEMA,
                        target=rel,
                        file_path=rel,
                        rationale=f"Database schema/migration file '{rel}' was modified or added.",
                    )
                )

            # 2. Internal configuration file changes -> MEDIUM
            if _is_internal_config_file(rel):
                _add_unique(
                    cls.classify_change(
                        SemanticChangeKind.CHANGED_INTERNAL_CONFIG,
                        target=rel,
                        file_path=rel,
                        rationale=f"Internal configuration file '{rel}' changed.",
                    )
                )

            # 3. Language-level helper / method / API response shape inspection
            ext = Path(rel).suffix.lower()
            if ext == ".py":
                b_facts = _extract_python_facts(b_text) if b_text else {
                    "private_helpers": set(),
                    "public_methods": set(),
                    "response_shapes": {},
                }
                a_facts = _extract_python_facts(a_text) if a_text else {
                    "private_helpers": set(),
                    "public_methods": set(),
                    "response_shapes": {},
                }
            elif ext in {".ts", ".tsx", ".js", ".jsx", ".cs"}:
                b_facts = _extract_ts_cs_facts(b_text, ext)
                a_facts = _extract_ts_cs_facts(a_text, ext)
            else:
                continue

            for helper in sorted(a_facts["private_helpers"] - b_facts["private_helpers"]):  # type: ignore[operator]
                _add_unique(
                    cls.classify_change(
                        SemanticChangeKind.ADDED_PRIVATE_HELPER,
                        target=helper,
                        file_path=rel,
                        rationale=f"Added private helper '{helper}' in '{rel}'.",
                    )
                )

            for method in sorted(a_facts["public_methods"] - b_facts["public_methods"]):  # type: ignore[operator]
                _add_unique(
                    cls.classify_change(
                        SemanticChangeKind.ADDED_PUBLIC_METHOD,
                        target=method,
                        file_path=rel,
                        rationale=f"Added public method '{method}' in '{rel}'.",
                    )
                )

            b_shapes: dict[str, str] = b_facts["response_shapes"]  # type: ignore[assignment]
            a_shapes: dict[str, str] = a_facts["response_shapes"]  # type: ignore[assignment]
            for shape_key in sorted(set(b_shapes.keys()) & set(a_shapes.keys())):
                if b_shapes[shape_key] != a_shapes[shape_key]:
                    _add_unique(
                        cls.classify_change(
                            SemanticChangeKind.CHANGED_API_RESPONSE_SHAPE,
                            target=shape_key,
                            file_path=rel,
                            before_value=b_shapes[shape_key],
                            after_value=a_shapes[shape_key],
                            rationale=f"API response shape '{shape_key}' changed in '{rel}'.",
                        )
                    )

        return _build_report(findings)
