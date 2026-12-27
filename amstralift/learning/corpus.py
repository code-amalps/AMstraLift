"""Corpus Storage & Evidence Bundle Ingestion for P28 Self-Learning Library.

Manages isolated `.amstralift/corpus/` storage so historical EvidenceBundles
and modernization patches can be analyzed offline without influencing production runs.

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from amstralift.core.crypto import compute_sha256
from amstralift.learning.models import CorpusEntry, LearnedRuleRecord

CORPUS_REL_DIR = Path(".amstralift") / "corpus"
CORPUS_FILE_NAME = "entries.json"
LEARNING_REL_DIR = Path(".amstralift") / "learning"
LIBRARY_FILE_NAME = "library.json"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class CorpusStore:
    """Persistent store for modernization patch corpora and learned rule records."""

    @classmethod
    def corpus_file(cls, base_dir: Path | str) -> Path:
        return Path(base_dir).resolve() / CORPUS_REL_DIR / CORPUS_FILE_NAME

    @classmethod
    def library_file(cls, base_dir: Path | str) -> Path:
        return Path(base_dir).resolve() / LEARNING_REL_DIR / LIBRARY_FILE_NAME

    @classmethod
    def list_entries(cls, base_dir: Path | str) -> list[CorpusEntry]:
        """Load all ingested corpus entries sorted deterministically by entry_id."""
        path = cls.corpus_file(base_dir)
        if not path.is_file():
            return []
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = [CorpusEntry.model_validate(item) for item in raw]
        return sorted(entries, key=lambda e: e.entry_id)

    @classmethod
    def save_entries(cls, base_dir: Path | str, entries: list[CorpusEntry]) -> Path:
        """Persist corpus entries with stable deterministic JSON ordering."""
        path = cls.corpus_file(base_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        ordered = sorted(entries, key=lambda e: e.entry_id)
        path.write_text(
            json.dumps([e.model_dump(mode="json") for e in ordered], indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return path

    @classmethod
    def ingest_patch(
        cls,
        base_dir: Path | str,
        *,
        repo_name: str,
        ecosystem: str,
        patch_text: str,
        run_id: Optional[str] = None,
        bundle_sha256: str = "",
        metadata: Optional[dict[str, Any]] = None,
        timestamp: Optional[str] = None,
    ) -> CorpusEntry:
        """Store a unified patch/diff snippet in `.amstralift/corpus/`."""
        if not patch_text.strip():
            raise ValueError("Cannot ingest an empty patch into the learning corpus.")

        entry_id = "corp-" + compute_sha256(f"{repo_name}:{ecosystem}:{patch_text}")[:12]
        entry = CorpusEntry(
            entry_id=entry_id,
            repo_name=repo_name,
            ecosystem=ecosystem,
            patch_text=patch_text,
            source_run_id=run_id,
            source_bundle_sha256=bundle_sha256 or compute_sha256(patch_text),
            ingested_at=timestamp or _utc_now_iso(),
            metadata=metadata or {},
        )

        existing = {e.entry_id: e for e in cls.list_entries(base_dir)}
        existing[entry.entry_id] = entry
        cls.save_entries(base_dir, list(existing.values()))
        return entry

    @classmethod
    def ingest_bundle(
        cls,
        base_dir: Path | str,
        bundle_or_path: Any,
        *,
        repo_name: Optional[str] = None,
        ecosystem: Optional[str] = None,
        patch_text: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> CorpusEntry:
        """Ingest an EvidenceBundle model, dict, or JSON file path into `.amstralift/corpus/`."""
        if isinstance(bundle_or_path, (str, Path)):
            p = Path(bundle_or_path).resolve()
            if not p.is_file():
                raise FileNotFoundError(f"Evidence bundle file not found: {p}")
            data: dict[str, Any] = json.loads(p.read_text(encoding="utf-8"))
        elif hasattr(bundle_or_path, "model_dump"):
            data = bundle_or_path.model_dump(mode="json")
        elif isinstance(bundle_or_path, dict):
            data = dict(bundle_or_path)
        else:
            raise TypeError("bundle_or_path must be a Path, dict, or Pydantic model.")

        resolved_repo = (
            repo_name
            or str(data.get("repo_name") or data.get("repo_url") or data.get("repository") or "unknown-repo")
        )
        # Normalize repository URLs down to final repo name segment for clean grouping
        if "/" in resolved_repo:
            resolved_repo = resolved_repo.rstrip("/").rsplit("/", 1)[-1]

        resolved_eco = ecosystem or str(data.get("ecosystem") or "python")
        resolved_patch = patch_text or str(
            data.get("patch") or data.get("unified_diff") or data.get("patch_diff") or ""
        )

        if not resolved_patch.strip():
            # Synthesize unified patch hunks from transformation records if full patch was omitted
            hunks: list[str] = []
            for t in data.get("transformations", []):
                if isinstance(t, dict) and t.get("before_snippet") and t.get("after_snippet"):
                    fpath = t.get("file_path") or "module.txt"
                    hunks.append(
                        f"--- a/{fpath}\n+++ b/{fpath}\n@@ -1 +1 @@\n"
                        f"-{t['before_snippet']}\n+{t['after_snippet']}\n"
                    )
            resolved_patch = "\n".join(hunks)

        bundle_sha = str(data.get("bundle_sha256") or compute_sha256(json.dumps(data, sort_keys=True)))
        return cls.ingest_patch(
            base_dir,
            repo_name=resolved_repo,
            ecosystem=resolved_eco,
            patch_text=resolved_patch,
            run_id=data.get("run_id"),
            bundle_sha256=bundle_sha,
            metadata={"ingested_from": "evidence_bundle"},
            timestamp=timestamp,
        )

    @classmethod
    def list_rules(cls, base_dir: Path | str) -> list[LearnedRuleRecord]:
        """Load persisted LearnedRuleRecords sorted deterministically by rule_id."""
        path = cls.library_file(base_dir)
        if not path.is_file():
            return []
        raw = json.loads(path.read_text(encoding="utf-8"))
        rules = [LearnedRuleRecord.model_validate(item) for item in raw]
        return sorted(rules, key=lambda r: r.candidate.rule_id)

    @classmethod
    def save_rules(cls, base_dir: Path | str, rules: list[LearnedRuleRecord]) -> Path:
        """Persist LearnedRuleRecords deterministically."""
        path = cls.library_file(base_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        ordered = sorted(rules, key=lambda r: r.candidate.rule_id)
        path.write_text(
            json.dumps([r.model_dump(mode="json") for r in ordered], indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return path
