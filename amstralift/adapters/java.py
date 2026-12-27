"""Java ecosystem adapter (Maven pom.xml & Gradle build.gradle/.kts).

Engineered by Amal P S for AMstraLift.
"""

from __future__ import annotations

import re
import sys
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

from amstralift.adapters._common import (
    classify_package_tier,
    pick_latest_stable_version,
    resilient_get_text,
    run_gate_commands,
)
from amstralift.adapters.base import BaseAdapter
from amstralift.core.models import DependencyChange, GateSummary
from amstralift.core.workspace import sanitize_environment

MAVEN_CENTRAL_BASE = "https://repo1.maven.org/maven2"

TIER_2_JAVA_PATTERNS = (
    re.compile(
        r"^(org\.springframework\.boot:.*|org\.springframework:.*|io\.quarkus:.*|"
        r"org\.hibernate.*|com\.fasterxml\.jackson\..*|io\.netty:.*)$",
        re.IGNORECASE,
    ),
)

_GRADLE_DEP_RE = re.compile(
    r"""^(\s*(?:implementation|api|compileOnly|runtimeOnly|testImplementation)\s*[\(\s]?["'])"""
    r"""([A-Za-z0-9.\-_]+:[A-Za-z0-9.\-_]+):([A-Za-z0-9.\-_+]+)(["']\)?.*)$"""
)


def parse_maven_dependencies(pom_text: str) -> list[tuple[str, str, str]]:
    """Extract `(coordinate, version, scope)` from a Maven pom.xml string."""
    deps: list[tuple[str, str, str]] = []
    try:
        root = ET.fromstring(pom_text)
    except ET.ParseError:
        return deps

    for elem in root.iter():
        if elem.tag.split("}", 1)[-1] != "dependency":
            continue
        gid = aid = ver = ""
        scope = "compile"
        for child in elem:
            tag = child.tag.split("}", 1)[-1]
            val = (child.text or "").strip()
            if tag == "groupId":
                gid = val
            elif tag == "artifactId":
                aid = val
            elif tag == "version":
                ver = val
            elif tag == "scope":
                scope = val
        if gid and aid and ver and not ver.startswith("${"):
            deps.append((f"{gid}:{aid}", ver, scope))
    return deps


def parse_gradle_dependencies(gradle_text: str) -> list[tuple[str, str, str]]:
    """Extract `(coordinate, version, scope)` from build.gradle or build.gradle.kts."""
    deps: list[tuple[str, str, str]] = []
    for line in gradle_text.splitlines():
        m = _GRADLE_DEP_RE.match(line)
        if m:
            coord, ver = m.group(2), m.group(3)
            scope = "test" if "test" in m.group(1).lower() else "compile"
            deps.append((coord, ver, scope))
    return deps


class JavaAdapter(BaseAdapter):
    """Adapter for Java repositories managed by Maven (`pom.xml`) or Gradle (`build.gradle*`)."""

    def __init__(
        self,
        maven_repo_url: str = MAVEN_CENTRAL_BASE,
        timeout_seconds: float = 10.0,
        incremental: bool = False,
    ) -> None:
        self.maven_repo_url = maven_repo_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.incremental = incremental

    @property
    def name(self) -> str:
        return "java"

    def detect(self, repo_path: Path) -> bool:
        return (
            (repo_path / "pom.xml").is_file()
            or (repo_path / "build.gradle").is_file()
            or (repo_path / "build.gradle.kts").is_file()
        )

    def fetch_latest_version(self, coordinate: str, current_version: str | None = None) -> str | None:
        """Query Maven Central `maven-metadata.xml` for latest stable artifact version."""
        if ":" not in coordinate:
            return None
        group_id, artifact_id = coordinate.split(":", 1)
        group_path = group_id.replace(".", "/")
        meta_url = f"{self.maven_repo_url}/{group_path}/{artifact_id}/maven-metadata.xml"
        xml_text = resilient_get_text(meta_url, timeout=self.timeout_seconds)
        if not xml_text:
            return None
        try:
            root = ET.fromstring(xml_text)
        except ET.ParseError:
            return None

        versions: list[str] = []
        for elem in root.iter():
            tag = elem.tag.split("}", 1)[-1]
            if tag in ("version", "release", "latest") and elem.text:
                versions.append(elem.text.strip())

        return pick_latest_stable_version(
            versions,
            current_version=current_version,
            incremental=self.incremental,
        )

    def discover_candidates(self, repo_path: Path) -> list[DependencyChange]:
        raw_deps: list[tuple[str, str, str]] = []
        pom = repo_path / "pom.xml"
        if pom.is_file():
            raw_deps.extend(parse_maven_dependencies(pom.read_text(encoding="utf-8", errors="ignore")))

        for gname in ("build.gradle", "build.gradle.kts"):
            gf = repo_path / gname
            if gf.is_file():
                raw_deps.extend(parse_gradle_dependencies(gf.read_text(encoding="utf-8", errors="ignore")))

        seen: set[str] = set()
        candidates: list[DependencyChange] = []
        for coord, cur_ver, scope in raw_deps:
            if coord in seen:
                continue
            seen.add(coord)
            latest = self.fetch_latest_version(coord, current_version=cur_ver)
            if latest and latest != cur_ver:
                candidates.append(
                    DependencyChange(
                        package_name=coord,
                        from_version=cur_ver,
                        to_version=latest,
                        change_type="dev" if scope == "test" else "direct",
                        tier=classify_package_tier(coord, TIER_2_JAVA_PATTERNS),
                        rationale=f"Upgrade Maven artifact {coord} to latest stable {latest}",
                    )
                )
        return candidates

    def apply_upgrade(
        self,
        repo_path: Path,
        changes: list[DependencyChange],
        ignore_scripts: bool = True,
    ) -> None:
        pom = repo_path / "pom.xml"
        if pom.is_file():
            pom_text = pom.read_text(encoding="utf-8")
            for ch in changes:
                if ":" not in ch.package_name:
                    continue
                gid, aid = ch.package_name.split(":", 1)
                block_pat = re.compile(
                    rf"(<dependency\b[^>]*>[\s\S]*?<groupId>\s*{re.escape(gid)}\s*</groupId>"
                    rf"[\s\S]*?<artifactId>\s*{re.escape(aid)}\s*</artifactId>[\s\S]*?<version>\s*)"
                    rf"{re.escape(ch.from_version)}(\s*</version>)",
                )
                pom_text = block_pat.sub(rf"\g<1>{ch.to_version}\g<2>", pom_text, count=1)
            pom.write_text(pom_text, encoding="utf-8")

        for gname in ("build.gradle", "build.gradle.kts"):
            gf = repo_path / gname
            if gf.is_file():
                gtext = gf.read_text(encoding="utf-8")
                for ch in changes:
                    target = f"{ch.package_name}:{ch.from_version}"
                    replacement = f"{ch.package_name}:{ch.to_version}"
                    gtext = gtext.replace(target, replacement)
                gf.write_text(gtext, encoding="utf-8")

        from amstralift.adapters.docker_updater import DockerfileUpdater

        DockerfileUpdater.update(repo_path, ecosystem="java", target_version="21")

    def run_build_and_tests(
        self,
        repo_path: Path,
        timeout_seconds: float = 300.0,
        progress_callback: Callable[[str], None] | None = None,
    ) -> GateSummary:
        if (repo_path / "pom.xml").is_file():
            mvnw = repo_path / ("mvnw.cmd" if sys.platform == "win32" else "mvnw")
            exe = str(mvnw) if mvnw.is_file() else "mvn"
            specs = [
                ("build", [exe, "-B", "test-compile"], True),
                ("test", [exe, "-B", "test"], True),
            ]
        else:
            gradlew = repo_path / ("gradlew.bat" if sys.platform == "win32" else "gradlew")
            exe = str(gradlew) if gradlew.is_file() else "gradle"
            specs = [
                ("build", [exe, "classes", "--no-daemon"], True),
                ("test", [exe, "test", "--no-daemon"], True),
            ]
        return run_gate_commands(
            repo_path,
            specs,
            env=sanitize_environment(),
            timeout_seconds=timeout_seconds,
            progress_callback=progress_callback,
        )

    def get_declared_dependencies(self, repo_path: Path) -> dict[str, str]:
        out: dict[str, str] = {}
        pom = repo_path / "pom.xml"
        if pom.is_file():
            for coord, ver, _ in parse_maven_dependencies(pom.read_text(encoding="utf-8", errors="ignore")):
                out[coord] = ver
        for gname in ("build.gradle", "build.gradle.kts"):
            gf = repo_path / gname
            if gf.is_file():
                for coord, ver, _ in parse_gradle_dependencies(gf.read_text(encoding="utf-8", errors="ignore")):
                    out.setdefault(coord, ver)
        return out
