"""Universal Software Contract Model (P29).

Provides an ecosystem-independent semantic representation of software contracts
across Angular/TypeScript, React/JavaScript, Python, .NET/C#, Java, and Go,
covering services, APIs, routes, exported symbols, dependencies, configs,
databases, events, queues, and authentication boundaries.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import ast
import json
import re
import xml.etree.ElementTree as ET
from enum import Enum
from pathlib import Path
from typing import Any, Optional

import yaml
from pydantic import BaseModel, Field

from amstralift.core.crypto import compute_sha256
from amstralift.core.workspace import safe_rglob


class ContractEntityKind(str, Enum):
    """Canonical contract entity classes across all supported ecosystems."""

    SERVICE = "service"
    API = "api"
    ROUTE = "route"
    SYMBOL = "symbol"
    DEPENDENCY = "dependency"
    CONFIGURATION = "configuration"
    DATABASE = "database"
    EVENT = "event"
    QUEUE = "queue"
    AUTH_BOUNDARY = "auth_boundary"


class UniversalEcosystem(str, Enum):
    """Primary ecosystems modeled by the P29 Universal Semantic Extractor."""

    ANGULAR = "angular"
    REACT = "react"
    NODEJS = "nodejs"
    PYTHON = "python"
    DOTNET = "dotnet"
    JAVA = "java"
    GO = "go"
    RUST = "rust"
    RUBY = "ruby"
    PHP = "php"
    UNKNOWN = "unknown"


class UniversalContractElement(BaseModel):
    """Single ecosystem-independent contract element extracted from a codebase."""

    entity_kind: ContractEntityKind
    canonical_id: str
    name: str
    ecosystem: UniversalEcosystem = UniversalEcosystem.UNKNOWN
    file_path: str = ""
    line_number: Optional[int] = None
    signature: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)


class UniversalSoftwareModel(BaseModel):
    """Complete deterministic software contract snapshot for a repository."""

    model_version: str = "1.0"
    root_path: str
    ecosystems_detected: list[UniversalEcosystem] = Field(default_factory=list)
    elements: list[UniversalContractElement] = Field(default_factory=list)
    counts_by_kind: dict[str, int] = Field(default_factory=dict)
    contract_sha256: str = ""
    author: str = "Amal P S"

    def by_kind(self, kind: ContractEntityKind) -> list[UniversalContractElement]:
        """Return elements filtered to a specific ContractEntityKind."""
        return [el for el in self.elements if el.entity_kind == kind]


class UniversalDiffItem(BaseModel):
    """Structural or breaking difference between two UniversalSoftwareModels."""

    change_type: str  # "added" | "removed" | "modified"
    entity_kind: ContractEntityKind
    canonical_id: str
    before_signature: Optional[str] = None
    after_signature: Optional[str] = None
    file_path: str = ""
    breaking: bool = False
    details: str = ""


class UniversalSemanticDiff(BaseModel):
    """Ecosystem-agnostic contract diff across before and after repository snapshots."""

    before_sha256: str
    after_sha256: str
    equivalent: bool
    breaking_count: int = 0
    items: list[UniversalDiffItem] = Field(default_factory=list)
    summary: str = ""
    author: str = "Amal P S"


_BREAKING_KINDS = {
    ContractEntityKind.API,
    ContractEntityKind.ROUTE,
    ContractEntityKind.DATABASE,
    ContractEntityKind.AUTH_BOUNDARY,
    ContractEntityKind.SYMBOL,
    ContractEntityKind.EVENT,
    ContractEntityKind.QUEUE,
}

_EXCLUDED_PARTS = {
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
    "target",
    ".mypy_cache",
    ".pytest_cache",
}


def _is_ignored_path(rel_path: Path) -> bool:
    return any(part in _EXCLUDED_PARTS for part in rel_path.parts)


def _line_of_offset(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _canonical_sort_key(el: UniversalContractElement) -> tuple[str, str, str]:
    return (el.entity_kind.value, el.canonical_id, el.file_path)


class UniversalSemanticExtractor:
    """Extracts and compares UniversalSoftwareModel contracts across 6 ecosystems."""

    @classmethod
    def detect_ecosystems(cls, repo_path: Path | str) -> list[UniversalEcosystem]:
        """Identify all ecosystems represented inside a repository directory."""
        root = Path(repo_path).resolve()
        if not root.is_dir():
            return []

        found: set[UniversalEcosystem] = set()
        for f in safe_rglob(root, ["*"]):
            if not f.is_file():
                continue
            rel = f.relative_to(root)
            if _is_ignored_path(rel):
                continue
            name = f.name.lower()
            suffix = f.suffix.lower()

            if name == "angular.json":
                found.add(UniversalEcosystem.ANGULAR)
            elif name == "package.json":
                try:
                    pkg = json.loads(f.read_text(encoding="utf-8", errors="ignore"))
                    deps = {**pkg.get("dependencies", {}), **pkg.get("devDependencies", {})}
                    if "@angular/core" in deps:
                        found.add(UniversalEcosystem.ANGULAR)
                    elif "react" in deps or "react-dom" in deps or "next" in deps:
                        found.add(UniversalEcosystem.REACT)
                    elif not (pkg.get("private") and "workspaces" in pkg and not deps) and (
                        deps or pkg.get("scripts") or pkg.get("main") or pkg.get("type")
                    ):
                        found.add(UniversalEcosystem.NODEJS)
                except Exception:
                    pass
            elif suffix in (".tsx", ".jsx"):
                found.add(UniversalEcosystem.REACT)
            elif name in ("pyproject.toml", "setup.py") or re.match(r"requirements.*\.txt$", name) or suffix == ".py":
                found.add(UniversalEcosystem.PYTHON)
            elif suffix in (".csproj", ".cs", ".sln"):
                found.add(UniversalEcosystem.DOTNET)
            elif name in ("pom.xml", "build.gradle", "build.gradle.kts") or suffix == ".java":
                found.add(UniversalEcosystem.JAVA)
            elif name == "go.mod" or suffix == ".go":
                found.add(UniversalEcosystem.GO)
            elif name == "cargo.toml" or suffix == ".rs":
                found.add(UniversalEcosystem.RUST)
            elif name == "gemfile" or suffix == ".rb":
                found.add(UniversalEcosystem.RUBY)
            elif name == "composer.json" or suffix == ".php":
                found.add(UniversalEcosystem.PHP)

        return sorted(found, key=lambda e: e.value)

    @classmethod
    def extract(cls, repo_path: Path | str) -> UniversalSoftwareModel:
        """Build a deterministic UniversalSoftwareModel for the target repository."""
        root = Path(repo_path).resolve()
        if not root.is_dir():
            raise FileNotFoundError(f"Repository directory does not exist: {root}")

        ecosystems = cls.detect_ecosystems(root)
        elements: list[UniversalContractElement] = []

        for f in sorted(safe_rglob(root, ["*"])):
            if not f.is_file():
                continue
            rel = f.relative_to(root)
            if _is_ignored_path(rel):
                continue
            rel_posix = rel.as_posix()
            name = f.name
            lower_name = name.lower()
            suffix = f.suffix.lower()

            if lower_name == "package.json":
                elements.extend(cls._extract_node_package_json(f, rel_posix))
            elif lower_name == "pyproject.toml" or re.match(r"requirements.*\.txt$", lower_name):
                elements.extend(cls._extract_python_deps(f, rel_posix))
            elif suffix == ".csproj":
                elements.extend(cls._extract_csproj(f, rel_posix))
            elif lower_name == "pom.xml":
                elements.extend(cls._extract_pom_xml(f, rel_posix))
            elif lower_name == "build.gradle" or lower_name == "build.gradle.kts":
                elements.extend(cls._extract_gradle(f, rel_posix))
            elif lower_name == "go.mod":
                elements.extend(cls._extract_go_mod(f, rel_posix))
            elif lower_name == "cargo.toml":
                elements.extend(cls._extract_cargo_toml(f, rel_posix))
            elif lower_name == "gemfile":
                elements.extend(cls._extract_gemfile(f, rel_posix))
            elif lower_name == "composer.json":
                elements.extend(cls._extract_composer_json(f, rel_posix))
            elif suffix == ".py":
                elements.extend(cls._extract_python_source(f, rel_posix))
            elif suffix in (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue"):
                eco = (
                    UniversalEcosystem.ANGULAR
                    if UniversalEcosystem.ANGULAR in ecosystems and suffix in (".ts", ".js")
                    else UniversalEcosystem.REACT
                    if suffix in (".tsx", ".jsx") or UniversalEcosystem.REACT in ecosystems
                    else UniversalEcosystem.NODEJS
                    if UniversalEcosystem.NODEJS in ecosystems
                    else UniversalEcosystem.ANGULAR
                )
                elements.extend(cls._extract_ts_js_source(f, rel_posix, eco))
            elif suffix == ".cs":
                elements.extend(cls._extract_csharp_source(f, rel_posix))
            elif suffix == ".java":
                elements.extend(cls._extract_java_source(f, rel_posix))
            elif suffix == ".go":
                elements.extend(cls._extract_go_source(f, rel_posix))
            elif suffix == ".rs":
                elements.extend(cls._extract_rust_source(f, rel_posix))
            elif suffix == ".rb":
                elements.extend(cls._extract_ruby_source(f, rel_posix))
            elif suffix == ".php":
                elements.extend(cls._extract_php_source(f, rel_posix))
            elif suffix == ".sql":
                elements.extend(cls._extract_sql_schema(f, rel_posix, ecosystems))
            elif cls._is_config_file(lower_name):
                elements.extend(cls._extract_config_file(f, rel_posix, ecosystems))

        # Deduplicate deterministically by (entity_kind, canonical_id, file_path)
        deduped: dict[tuple[str, str, str], UniversalContractElement] = {}
        for el in sorted(elements, key=_canonical_sort_key):
            key = _canonical_sort_key(el)
            deduped.setdefault(key, el)
        ordered = list(deduped.values())

        counts: dict[str, int] = {}
        for el in ordered:
            counts[el.entity_kind.value] = counts.get(el.entity_kind.value, 0) + 1

        digest_payload = json.dumps(
            [
                {
                    "kind": e.entity_kind.value,
                    "id": e.canonical_id,
                    "name": e.name,
                    "eco": e.ecosystem.value,
                    "sig": e.signature,
                }
                for e in ordered
            ],
            sort_keys=True,
            separators=(",", ":"),
        )
        contract_hash = compute_sha256(digest_payload)

        return UniversalSoftwareModel(
            root_path=root.as_posix(),
            ecosystems_detected=ecosystems,
            elements=ordered,
            counts_by_kind=dict(sorted(counts.items())),
            contract_sha256=contract_hash,
        )

    @classmethod
    def diff(
        cls,
        before_model: UniversalSoftwareModel,
        after_model: UniversalSoftwareModel,
    ) -> UniversalSemanticDiff:
        """Compute an ecosystem-agnostic contract diff between before and after models."""
        b_map = {(e.entity_kind, e.canonical_id): e for e in before_model.elements}
        a_map = {(e.entity_kind, e.canonical_id): e for e in after_model.elements}
        all_keys = sorted(set(b_map.keys()) | set(a_map.keys()), key=lambda k: (k[0].value, k[1]))

        items: list[UniversalDiffItem] = []
        breaking_count = 0

        for key in all_keys:
            kind, cid = key
            b_el = b_map.get(key)
            a_el = a_map.get(key)
            if b_el is not None and a_el is None:
                is_breaking = kind in _BREAKING_KINDS
                if is_breaking:
                    breaking_count += 1
                items.append(
                    UniversalDiffItem(
                        change_type="removed",
                        entity_kind=kind,
                        canonical_id=cid,
                        before_signature=b_el.signature,
                        file_path=b_el.file_path,
                        breaking=is_breaking,
                        details=f"Removed {kind.value} contract '{cid}'",
                    )
                )
            elif b_el is None and a_el is not None:
                items.append(
                    UniversalDiffItem(
                        change_type="added",
                        entity_kind=kind,
                        canonical_id=cid,
                        after_signature=a_el.signature,
                        file_path=a_el.file_path,
                        breaking=False,
                        details=f"Added {kind.value} contract '{cid}'",
                    )
                )
            elif b_el is not None and a_el is not None and b_el.signature != a_el.signature:
                is_breaking = kind in (
                    ContractEntityKind.API,
                    ContractEntityKind.ROUTE,
                    ContractEntityKind.AUTH_BOUNDARY,
                    ContractEntityKind.DATABASE,
                    ContractEntityKind.SYMBOL,
                )
                if is_breaking:
                    breaking_count += 1
                items.append(
                    UniversalDiffItem(
                        change_type="modified",
                        entity_kind=kind,
                        canonical_id=cid,
                        before_signature=b_el.signature,
                        after_signature=a_el.signature,
                        file_path=a_el.file_path,
                        breaking=is_breaking,
                        details=f"Modified {kind.value} '{cid}': {b_el.signature} -> {a_el.signature}",
                    )
                )

        eq = len(items) == 0
        summary = (
            "Universal software contracts are identical."
            if eq
            else f"Detected {len(items)} contract change(s) ({breaking_count} breaking)."
        )
        return UniversalSemanticDiff(
            before_sha256=before_model.contract_sha256,
            after_sha256=after_model.contract_sha256,
            equivalent=eq,
            breaking_count=breaking_count,
            items=items,
            summary=summary,
        )

    @classmethod
    def diff_repositories(
        cls,
        before_repo: Path | str,
        after_repo: Path | str,
    ) -> UniversalSemanticDiff:
        """Extract both repositories and compute UniversalSemanticDiff."""
        return cls.diff(cls.extract(before_repo), cls.extract(after_repo))

    # ------------------------------------------------------------------
    # Dependency & manifest extractors
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_node_package_json(path: Path, rel: str) -> list[UniversalContractElement]:
        out: list[UniversalContractElement] = []
        try:
            data = json.loads(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            return out
        all_deps = {**data.get("dependencies", {}), **data.get("devDependencies", {})}
        eco = (
            UniversalEcosystem.ANGULAR
            if "@angular/core" in all_deps
            else UniversalEcosystem.REACT
            if "react" in all_deps or "react-dom" in all_deps
            else UniversalEcosystem.NODEJS
        )
        for dep_name in sorted(all_deps.keys()):
            ver = str(all_deps[dep_name])
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.DEPENDENCY,
                    canonical_id=f"dep:{dep_name}",
                    name=dep_name,
                    ecosystem=eco,
                    file_path=rel,
                    signature=f"{dep_name}@{ver}",
                    attributes={"version": ver},
                )
            )
        return out

    @staticmethod
    def _extract_python_deps(path: Path, rel: str) -> list[UniversalContractElement]:
        out: list[UniversalContractElement] = []
        text = path.read_text(encoding="utf-8", errors="ignore")
        if path.name.lower() == "pyproject.toml":
            in_deps = False
            for idx, raw_line in enumerate(text.splitlines(), start=1):
                line = raw_line.strip()
                if line.startswith("dependencies") and "[" in line:
                    in_deps = True
                if in_deps:
                    for m in re.finditer(r'"([A-Za-z0-9._-]+)([^"]*)"', line):
                        pkg = m.group(1)
                        spec = m.group(2).strip()
                        out.append(
                            UniversalContractElement(
                                entity_kind=ContractEntityKind.DEPENDENCY,
                                canonical_id=f"dep:{pkg.lower()}",
                                name=pkg,
                                ecosystem=UniversalEcosystem.PYTHON,
                                file_path=rel,
                                line_number=idx,
                                signature=f"{pkg}{spec}",
                            )
                        )
                    if "]" in line:
                        in_deps = False
        else:
            for idx, raw_line in enumerate(text.splitlines(), start=1):
                line = raw_line.split("#", 1)[0].strip()
                if not line or line.startswith("-"):
                    continue
                m = re.match(r"^([A-Za-z0-9._-]+)(.*)$", line)
                if m:
                    pkg, spec = m.group(1), m.group(2).strip()
                    out.append(
                        UniversalContractElement(
                            entity_kind=ContractEntityKind.DEPENDENCY,
                            canonical_id=f"dep:{pkg.lower()}",
                            name=pkg,
                            ecosystem=UniversalEcosystem.PYTHON,
                            file_path=rel,
                            line_number=idx,
                            signature=f"{pkg}{spec}",
                        )
                    )
        return out

    @staticmethod
    def _extract_csproj(path: Path, rel: str) -> list[UniversalContractElement]:
        out: list[UniversalContractElement] = []
        try:
            root = ET.fromstring(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            return out
        for elem in root.iter():
            if elem.tag.endswith("PackageReference"):
                pkg = elem.attrib.get("Include") or elem.attrib.get("Update")
                ver = elem.attrib.get("Version", "*")
                if pkg:
                    out.append(
                        UniversalContractElement(
                            entity_kind=ContractEntityKind.DEPENDENCY,
                            canonical_id=f"dep:{pkg}",
                            name=pkg,
                            ecosystem=UniversalEcosystem.DOTNET,
                            file_path=rel,
                            signature=f"{pkg}@{ver}",
                            attributes={"version": ver},
                        )
                    )
        return out

    @staticmethod
    def _extract_pom_xml(path: Path, rel: str) -> list[UniversalContractElement]:
        out: list[UniversalContractElement] = []
        try:
            root = ET.fromstring(path.read_text(encoding="utf-8", errors="ignore"))
        except Exception:
            return out
        for dep in root.iter():
            if dep.tag.endswith("dependency"):
                gid = ""
                aid = ""
                ver = ""
                for child in dep:
                    tag = child.tag.split("}", 1)[-1]
                    if tag == "groupId" and child.text:
                        gid = child.text.strip()
                    elif tag == "artifactId" and child.text:
                        aid = child.text.strip()
                    elif tag == "version" and child.text:
                        ver = child.text.strip()
                if aid:
                    coord = f"{gid}:{aid}" if gid else aid
                    out.append(
                        UniversalContractElement(
                            entity_kind=ContractEntityKind.DEPENDENCY,
                            canonical_id=f"dep:{coord}",
                            name=coord,
                            ecosystem=UniversalEcosystem.JAVA,
                            file_path=rel,
                            signature=f"{coord}:{ver or '*'}",
                        )
                    )
        return out

    @staticmethod
    def _extract_gradle(path: Path, rel: str) -> list[UniversalContractElement]:
        out: list[UniversalContractElement] = []
        text = path.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(
            r"""(?:implementation|api|compileOnly|runtimeOnly)\s*[\(\s]["']([^"':]+:[^"':]+(?::[^"']+)?)["']""",
            text,
        ):
            coord = m.group(1)
            parts = coord.split(":")
            name = ":".join(parts[:2])
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.DEPENDENCY,
                    canonical_id=f"dep:{name}",
                    name=name,
                    ecosystem=UniversalEcosystem.JAVA,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=coord,
                )
            )
        return out

    @staticmethod
    def _extract_go_mod(path: Path, rel: str) -> list[UniversalContractElement]:
        out: list[UniversalContractElement] = []
        text = path.read_text(encoding="utf-8", errors="ignore")
        for idx, raw_line in enumerate(text.splitlines(), start=1):
            line = raw_line.strip()
            if line.startswith("require "):
                line = line[len("require ") :].strip()
            m = re.match(r"^([a-zA-Z0-9.\-_/]+)\s+(v[^\s/]+)", line)
            if m and not line.startswith("go "):
                mod, ver = m.group(1), m.group(2)
                out.append(
                    UniversalContractElement(
                        entity_kind=ContractEntityKind.DEPENDENCY,
                        canonical_id=f"dep:{mod}",
                        name=mod,
                        ecosystem=UniversalEcosystem.GO,
                        file_path=rel,
                        line_number=idx,
                        signature=f"{mod}@{ver}",
                    )
                )
        return out

    # ------------------------------------------------------------------
    # Multi-language source contract extractors
    # ------------------------------------------------------------------

    @classmethod
    def _extract_python_source(cls, path: Path, rel: str) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        out: list[UniversalContractElement] = []
        eco = UniversalEcosystem.PYTHON

        try:
            tree = ast.parse(text)
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    # Check HTTP route decorators
                    for dec in node.decorator_list:
                        if isinstance(dec, ast.Call) and isinstance(dec.func, ast.Attribute):
                            meth = dec.func.attr.lower()
                            if meth in ("get", "post", "put", "delete", "patch", "route"):
                                route_path = "/"
                                if dec.args and isinstance(dec.args[0], ast.Constant) and isinstance(dec.args[0].value, str):
                                    route_path = dec.args[0].value
                                kind = (
                                    ContractEntityKind.API
                                    if route_path.startswith("/api") or meth != "route"
                                    else ContractEntityKind.ROUTE
                                )
                                http_m = "GET" if meth == "route" else meth.upper()
                                out.append(
                                    UniversalContractElement(
                                        entity_kind=kind,
                                        canonical_id=f"{kind.value}:{http_m}:{route_path}",
                                        name=f"{http_m} {route_path}",
                                        ecosystem=eco,
                                        file_path=rel,
                                        line_number=node.lineno,
                                        signature=f"{http_m} {route_path} -> {node.name}({len(node.args.args)} args)",
                                    )
                                )
                            elif meth in ("task", "shared_task"):
                                out.append(
                                    UniversalContractElement(
                                        entity_kind=ContractEntityKind.QUEUE,
                                        canonical_id=f"queue:task:{node.name}",
                                        name=node.name,
                                        ecosystem=eco,
                                        file_path=rel,
                                        line_number=node.lineno,
                                        signature=f"celery:{node.name}",
                                    )
                                )
                        elif isinstance(dec, ast.Name) and "login_required" in dec.id or (
                            isinstance(dec, ast.Attribute) and dec.attr in ("login_required", "requires_auth")
                        ):
                            out.append(
                                UniversalContractElement(
                                    entity_kind=ContractEntityKind.AUTH_BOUNDARY,
                                    canonical_id=f"auth:decorator:{node.name}",
                                    name=node.name,
                                    ecosystem=eco,
                                    file_path=rel,
                                    line_number=node.lineno,
                                    signature=f"auth_guard:{node.name}",
                                )
                            )

                elif isinstance(node, ast.ClassDef):
                    is_service = node.name.endswith("Service")
                    if is_service:
                        out.append(
                            UniversalContractElement(
                                entity_kind=ContractEntityKind.SERVICE,
                                canonical_id=f"service:{node.name}",
                                name=node.name,
                                ecosystem=eco,
                                file_path=rel,
                                line_number=node.lineno,
                                signature=f"class {node.name}",
                            )
                        )
                    elif not node.name.startswith("_"):
                        out.append(
                            UniversalContractElement(
                                entity_kind=ContractEntityKind.SYMBOL,
                                canonical_id=f"symbol:class:{node.name}",
                                name=node.name,
                                ecosystem=eco,
                                file_path=rel,
                                line_number=node.lineno,
                                signature=f"class {node.name}",
                            )
                        )
                    for stmt in node.body:
                        if isinstance(stmt, ast.Assign):
                            for tgt in stmt.targets:
                                if isinstance(tgt, ast.Name) and tgt.id == "__tablename__":
                                    if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                                        tname = stmt.value.value
                                        out.append(
                                            UniversalContractElement(
                                                entity_kind=ContractEntityKind.DATABASE,
                                                canonical_id=f"db:table:{tname}",
                                                name=tname,
                                                ecosystem=eco,
                                                file_path=rel,
                                                line_number=stmt.lineno,
                                                signature=f"table:{tname}({node.name})",
                                            )
                                        )

            # Top-level exported functions
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and not node.name.startswith("_"):
                    args = [a.arg for a in node.args.args]
                    out.append(
                        UniversalContractElement(
                            entity_kind=ContractEntityKind.SYMBOL,
                            canonical_id=f"symbol:def:{rel}:{node.name}",
                            name=node.name,
                            ecosystem=eco,
                            file_path=rel,
                            line_number=node.lineno,
                            signature=f"def {node.name}({', '.join(args)})",
                        )
                    )
        except SyntaxError:
            pass

        out.extend(cls._extract_cross_cutting_patterns(text, rel, eco))
        return out

    @classmethod
    def _extract_ts_js_source(
        cls, path: Path, rel: str, eco: UniversalEcosystem
    ) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        out: list[UniversalContractElement] = []

        # Angular @Injectable service classes
        for m in re.finditer(
            r"@Injectable\b[\s\S]{0,160}?export\s+class\s+([A-Za-z0-9_]+)", text
        ):
            name = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.SERVICE,
                    canonical_id=f"service:{name}",
                    name=name,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"@Injectable class {name}",
                )
            )

        # Exported symbols (components, functions, classes, types)
        for m in re.finditer(
            r"export\s+(?:default\s+)?(?:async\s+)?(?:class|function|const|interface|type)\s+([A-Za-z0-9_]+)",
            text,
        ):
            sym = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.SYMBOL,
                    canonical_id=f"symbol:{rel}:{sym}",
                    name=sym,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"export {sym}",
                )
            )

        # Angular / React routes
        for m in re.finditer(r"""(?:path\s*:\s*|<\s*Route[^>]*\bpath\s*=\s*)["']([^"']+)["']""", text):
            rpath = m.group(1)
            norm = rpath if rpath.startswith("/") else f"/{rpath}"
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.ROUTE,
                    canonical_id=f"route:VIEW:{norm}",
                    name=norm,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"ROUTE {norm}",
                )
            )

        # Angular/React API calls via HttpClient/fetch/axios
        for m in re.finditer(
            r"""(?:http|this\.http|axios)\.(get|post|put|delete|patch)\s*(?:<[^>]*>)?\s*\(\s*["'`]([^"'`$]+)["'`]""",
            text,
            re.IGNORECASE,
        ):
            meth = m.group(1).upper()
            url = m.group(2)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.API,
                    canonical_id=f"api:{meth}:{url}",
                    name=f"{meth} {url}",
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"CLIENT {meth} {url}",
                )
            )

        # Auth boundaries (CanActivate / CanMatch / AuthGuard / PrivateRoute)
        for m in re.finditer(
            r"\b(?:CanActivate|CanMatch|AuthGuard|RequireAuth|PrivateRoute|HttpInterceptor)\b",
            text,
        ):
            tok = m.group(0)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.AUTH_BOUNDARY,
                    canonical_id=f"auth:{rel}:{tok}",
                    name=tok,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"auth:{tok}",
                )
            )

        # Events (Output EventEmitter, Subject, dispatchEvent)
        for m in re.finditer(r"@Output\s*\(\s*\)\s+([A-Za-z0-9_]+)\s*=\s*new\s+EventEmitter", text):
            ev = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.EVENT,
                    canonical_id=f"event:{rel}:{ev}",
                    name=ev,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"@Output {ev}",
                )
            )

        out.extend(cls._extract_cross_cutting_patterns(text, rel, eco))
        return out

    @classmethod
    def _extract_csharp_source(cls, path: Path, rel: str) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        out: list[UniversalContractElement] = []
        eco = UniversalEcosystem.DOTNET

        # Minimal APIs & Http attributes
        for m in re.finditer(
            r'app\.Map(Get|Post|Put|Delete|Patch)\s*\(\s*"([^"]+)"',
            text,
        ):
            meth, rpath = m.group(1).upper(), m.group(2)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.API,
                    canonical_id=f"api:{meth}:{rpath}",
                    name=f"{meth} {rpath}",
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"{meth} {rpath}",
                )
            )

        for m in re.finditer(
            r"""\[Http(Get|Post|Put|Delete|Patch)(?:\("([^"]*)"\))?\]""",
            text,
        ):
            meth = m.group(1).upper()
            rpath = "/" + (m.group(2) or "").lstrip("/")
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.API,
                    canonical_id=f"api:{meth}:{rpath}",
                    name=f"{meth} {rpath}",
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"[Http{meth.title()}] {rpath}",
                )
            )

        for m in re.finditer(r"public\s+class\s+([A-Za-z0-9_]+)", text):
            cname = m.group(1)
            kind = (
                ContractEntityKind.SERVICE
                if cname.endswith("Service")
                else ContractEntityKind.DATABASE
                if cname.endswith("DbContext")
                else ContractEntityKind.SYMBOL
            )
            out.append(
                UniversalContractElement(
                    entity_kind=kind,
                    canonical_id=f"{kind.value}:{cname}",
                    name=cname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"public class {cname}",
                )
            )

        for m in re.finditer(r"DbSet<\s*([A-Za-z0-9_]+)\s*>\s+([A-Za-z0-9_]+)", text):
            entity, tname = m.group(1), m.group(2)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.DATABASE,
                    canonical_id=f"db:table:{tname}",
                    name=tname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"DbSet<{entity}> {tname}",
                )
            )

        for m in re.finditer(r"\[Authorize\b[^\]]*\]|\bAddJwtBearer\b|\bAddAuthentication\b", text):
            tok = m.group(0)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.AUTH_BOUNDARY,
                    canonical_id=f"auth:{rel}:{tok}",
                    name=tok,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=tok,
                )
            )

        out.extend(cls._extract_cross_cutting_patterns(text, rel, eco))
        return out

    @classmethod
    def _extract_java_source(cls, path: Path, rel: str) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        out: list[UniversalContractElement] = []
        eco = UniversalEcosystem.JAVA

        for m in re.finditer(
            r"""@(Get|Post|Put|Delete|Patch|Request)Mapping\s*\(\s*(?:value\s*=\s*)?["']([^"']+)["']""",
            text,
        ):
            verb = m.group(1).upper()
            meth = "GET" if verb == "REQUEST" else verb
            rpath = m.group(2)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.API,
                    canonical_id=f"api:{meth}:{rpath}",
                    name=f"{meth} {rpath}",
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"@{m.group(1)}Mapping {rpath}",
                )
            )

        for m in re.finditer(r"@Service[\s\S]{0,80}?public\s+class\s+([A-Za-z0-9_]+)", text):
            sname = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.SERVICE,
                    canonical_id=f"service:{sname}",
                    name=sname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"@Service class {sname}",
                )
            )

        for m in re.finditer(
            r"""@Table\s*\(\s*name\s*=\s*["']([^"']+)["']\s*\)""",
            text,
        ):
            tname = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.DATABASE,
                    canonical_id=f"db:table:{tname}",
                    name=tname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"@Table({tname})",
                )
            )

        for m in re.finditer(r"@PreAuthorize\b[^\n]*|SecurityFilterChain\b", text):
            tok = m.group(0).strip()
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.AUTH_BOUNDARY,
                    canonical_id=f"auth:{rel}:{tok[:40]}",
                    name=tok,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=tok,
                )
            )

        for m in re.finditer(
            r"""@(KafkaListener|RabbitListener|JmsListener)\s*\([^)]*topics?\s*=\s*["']([^"']+)["']""",
            text,
        ):
            topic = m.group(2)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.QUEUE,
                    canonical_id=f"queue:topic:{topic}",
                    name=topic,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"@{m.group(1)}({topic})",
                )
            )

        out.extend(cls._extract_cross_cutting_patterns(text, rel, eco))
        return out

    @classmethod
    def _extract_go_source(cls, path: Path, rel: str) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        out: list[UniversalContractElement] = []
        eco = UniversalEcosystem.GO

        # Routes: mux/http/gin/echo
        for m in re.finditer(
            r'(?:\.(GET|POST|PUT|DELETE|PATCH)|HandleFunc)\s*\(\s*"([^"]+)"',
            text,
        ):
            meth = (m.group(1) or "GET").upper()
            rpath = m.group(2)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.API,
                    canonical_id=f"api:{meth}:{rpath}",
                    name=f"{meth} {rpath}",
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"{meth} {rpath}",
                )
            )

        # Exported funcs & Service structs
        for m in re.finditer(r"func\s+(?:\([^)]+\)\s+)?([A-Z][A-Za-z0-9_]*)\s*\(([^)]*)\)", text):
            fname, params = m.group(1), m.group(2).strip()
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.SYMBOL,
                    canonical_id=f"symbol:func:{fname}",
                    name=fname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"func {fname}({params})",
                )
            )

        for m in re.finditer(r"type\s+([A-Z][A-Za-z0-9_]*Service)\s+struct", text):
            sname = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.SERVICE,
                    canonical_id=f"service:{sname}",
                    name=sname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"type {sname} struct",
                )
            )

        out.extend(cls._extract_cross_cutting_patterns(text, rel, eco))
        return out

    @staticmethod
    def _extract_sql_schema(
        path: Path, rel: str, ecosystems: list[UniversalEcosystem]
    ) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        eco = ecosystems[0] if ecosystems else UniversalEcosystem.UNKNOWN
        out: list[UniversalContractElement] = []
        for m in re.finditer(r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?([`\"A-Za-z0-9_.]+)", text, re.IGNORECASE):
            tname = m.group(1).strip('`"')
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.DATABASE,
                    canonical_id=f"db:table:{tname}",
                    name=tname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"SQL TABLE {tname}",
                )
            )
        return out

    @staticmethod
    def _is_config_file(lower_name: str) -> bool:
        return (
            lower_name.startswith(".env")
            or lower_name.startswith("appsettings")
            or lower_name in ("application.yml", "application.yaml", "application.properties", "config.yaml", "config.json")
        )

    @staticmethod
    def _extract_config_file(
        path: Path, rel: str, ecosystems: list[UniversalEcosystem]
    ) -> list[UniversalContractElement]:
        eco = ecosystems[0] if ecosystems else UniversalEcosystem.UNKNOWN
        text = path.read_text(encoding="utf-8", errors="ignore")
        lower = path.name.lower()
        keys: list[str] = []

        if lower.startswith(".env") or lower.endswith(".properties"):
            for line in text.splitlines():
                clean = line.strip()
                if not clean or clean.startswith("#") or "=" not in clean:
                    continue
                keys.append(clean.split("=", 1)[0].strip())
        elif lower.endswith(".json"):
            try:
                data = json.loads(text)
                if isinstance(data, dict):
                    keys.extend(sorted(str(k) for k in data.keys()))
            except Exception:
                pass
        elif lower.endswith((".yml", ".yaml")):
            try:
                data = yaml.safe_load(text)
                if isinstance(data, dict):
                    keys.extend(sorted(str(k) for k in data.keys()))
            except Exception:
                pass

        return [
            UniversalContractElement(
                entity_kind=ContractEntityKind.CONFIGURATION,
                canonical_id=f"cfg:{rel}:{k}",
                name=k,
                ecosystem=eco,
                file_path=rel,
                signature=f"{rel}:{k}",
            )
            for k in sorted(set(keys))
        ]

    @staticmethod
    def _extract_cross_cutting_patterns(
        text: str, rel: str, eco: UniversalEcosystem
    ) -> list[UniversalContractElement]:
        """Extract language-agnostic event, queue, auth boundary, and SQL constructs."""
        out: list[UniversalContractElement] = []

        # Queue topics/channels across languages (Kafka, RabbitMQ, SQS, Redis, NATS)
        for m in re.finditer(
            r"""(?:queue|topic|channel)\s*(?:=|:)\s*["']([a-zA-Z0-9._:/-]+)["']""",
            text,
            re.IGNORECASE,
        ):
            qname = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.QUEUE,
                    canonical_id=f"queue:{qname}",
                    name=qname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"queue:{qname}",
                )
            )

        # Event emissions/subscriptions
        for m in re.finditer(
            r"""\.(?:publish|emit|dispatchEvent)\s*\(\s*["']([a-zA-Z0-9._:-]+)["']""",
            text,
        ):
            ev = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.EVENT,
                    canonical_id=f"event:{ev}",
                    name=ev,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"event:{ev}",
                )
            )

        # Auth boundaries (JWT / OAuth / RBAC decorators & guards)
        for m in re.finditer(r"\b(OAuth2PasswordBearer|HTTPBearer|JwtStrategy|PassportStrategy)\b", text):
            auth_tok = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.AUTH_BOUNDARY,
                    canonical_id=f"auth:{auth_tok}",
                    name=auth_tok,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"auth:{auth_tok}",
                )
            )

        return out

    @staticmethod
    def _extract_cargo_toml(path: Path, rel: str) -> list[UniversalContractElement]:
        from amstralift.adapters.rust import RustAdapter

        out: list[UniversalContractElement] = []
        deps = RustAdapter().get_declared_dependencies(path.parent)
        for pkg in sorted(deps.keys()):
            ver = deps[pkg]
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.DEPENDENCY,
                    canonical_id=f"dep:{pkg}",
                    name=pkg,
                    ecosystem=UniversalEcosystem.RUST,
                    file_path=rel,
                    signature=f"{pkg}@{ver}",
                )
            )
        return out

    @staticmethod
    def _extract_gemfile(path: Path, rel: str) -> list[UniversalContractElement]:
        from amstralift.adapters.ruby import RubyAdapter

        out: list[UniversalContractElement] = []
        deps = RubyAdapter().get_declared_dependencies(path.parent)
        for gem_name in sorted(deps.keys()):
            ver = deps[gem_name]
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.DEPENDENCY,
                    canonical_id=f"dep:{gem_name}",
                    name=gem_name,
                    ecosystem=UniversalEcosystem.RUBY,
                    file_path=rel,
                    signature=f"{gem_name}@{ver}",
                )
            )
        return out

    @staticmethod
    def _extract_composer_json(path: Path, rel: str) -> list[UniversalContractElement]:
        from amstralift.adapters.php import PhpAdapter

        out: list[UniversalContractElement] = []
        deps = PhpAdapter().get_declared_dependencies(path.parent)
        for pkg in sorted(deps.keys()):
            ver = deps[pkg]
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.DEPENDENCY,
                    canonical_id=f"dep:{pkg}",
                    name=pkg,
                    ecosystem=UniversalEcosystem.PHP,
                    file_path=rel,
                    signature=f"{pkg}@{ver}",
                )
            )
        return out

    @classmethod
    def _extract_rust_source(cls, path: Path, rel: str) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        out: list[UniversalContractElement] = []
        eco = UniversalEcosystem.RUST

        for m in re.finditer(r"#\[(?:get|post|put|delete|patch)\(\s*\"([^\"]+)\"", text, re.IGNORECASE):
            verb = m.group(0).split("(")[0].lstrip("#[").upper()
            rpath = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.API,
                    canonical_id=f"api:{verb}:{rpath}",
                    name=f"{verb} {rpath}",
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"{verb} {rpath}",
                )
            )
        for m in re.finditer(r"\bpub\s+(?:async\s+)?fn\s+([a-zA-Z0-9_]+)\s*\(", text):
            fn = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.SYMBOL,
                    canonical_id=f"symbol:fn:{fn}",
                    name=fn,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"pub fn {fn}()",
                )
            )
        for m in re.finditer(r"\bpub\s+struct\s+([A-Z][A-Za-z0-9_]*Service)\b", text):
            sname = m.group(1)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.SERVICE,
                    canonical_id=f"service:{sname}",
                    name=sname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"pub struct {sname}",
                )
            )
        out.extend(cls._extract_cross_cutting_patterns(text, rel, eco))
        return out

    @classmethod
    def _extract_ruby_source(cls, path: Path, rel: str) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        out: list[UniversalContractElement] = []
        eco = UniversalEcosystem.RUBY

        for m in re.finditer(r"""^\s*(get|post|put|delete|patch)\s+["']([^"']+)["']""", text, re.MULTILINE):
            verb, rpath = m.group(1).upper(), m.group(2)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.API,
                    canonical_id=f"api:{verb}:{rpath}",
                    name=f"{verb} {rpath}",
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"{verb} {rpath}",
                )
            )
        for m in re.finditer(r"^\s*class\s+([A-Z][A-Za-z0-9_:]*)", text, re.MULTILINE):
            cname = m.group(1)
            kind = ContractEntityKind.SERVICE if cname.endswith("Service") else ContractEntityKind.SYMBOL
            out.append(
                UniversalContractElement(
                    entity_kind=kind,
                    canonical_id=f"{kind.value}:{cname}",
                    name=cname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"class {cname}",
                )
            )
        out.extend(cls._extract_cross_cutting_patterns(text, rel, eco))
        return out

    @classmethod
    def _extract_php_source(cls, path: Path, rel: str) -> list[UniversalContractElement]:
        text = path.read_text(encoding="utf-8", errors="ignore")
        out: list[UniversalContractElement] = []
        eco = UniversalEcosystem.PHP

        for m in re.finditer(
            r"""Route::(get|post|put|delete|patch)\s*\(\s*["']([^"']+)["']""",
            text,
            re.IGNORECASE,
        ):
            verb, rpath = m.group(1).upper(), m.group(2)
            out.append(
                UniversalContractElement(
                    entity_kind=ContractEntityKind.API,
                    canonical_id=f"api:{verb}:{rpath}",
                    name=f"{verb} {rpath}",
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"Route::{verb.lower()}({rpath})",
                )
            )
        for m in re.finditer(r"^\s*class\s+([A-Z][A-Za-z0-9_]*)", text, re.MULTILINE):
            cname = m.group(1)
            kind = ContractEntityKind.SERVICE if cname.endswith("Service") else ContractEntityKind.SYMBOL
            out.append(
                UniversalContractElement(
                    entity_kind=kind,
                    canonical_id=f"{kind.value}:{cname}",
                    name=cname,
                    ecosystem=eco,
                    file_path=rel,
                    line_number=_line_of_offset(text, m.start()),
                    signature=f"class {cname}",
                )
            )
        out.extend(cls._extract_cross_cutting_patterns(text, rel, eco))
        return out
