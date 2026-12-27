"""Autonomous Modernization Agent Orchestrator (P30).

Coordinates the complete deterministic AMstraLift pipeline:
  Repo Inspection & USM (P29) + Trusted P28 Rules ->
  Planning (P17) & Deterministic Reasoning ->
  Pre-Execution Conflict Check (P18) & Policy Gate (P20) ->
  Checkpointed Sandbox Execution (P19) ->
  Gate 6 + Semantic Risk (P25) + Optional Runtime Equivalence (P26) ->
  P23 Human Approval Gate -> P24 Signed SLSA/in-toto Provenance Attestation

Engineered by Amal P S for AMstraLift Generation 3 (Enterprise Scale).
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path
from typing import Optional

from amstralift.agent.models import (
    AgentExecutionStage,
    AgentGoalSpec,
    AgentRunOutcome,
    AgentRunReport,
    AgentStepTrace,
)
from amstralift.agent.reasoner import HeuristicModernizationReasoner, ReasoningBackend
from amstralift.approvals import ApprovalEvaluator, ApprovalQueue, ApprovalStatus
from amstralift.conflicts import ConflictResolver, PreExecutionConflictDetector
from amstralift.discovery import PatternMiningEngine
from amstralift.learning import SelfLearningLibrary
from amstralift.planning import ModernizationPlanner, PlanExecutor
from amstralift.policy import PolicyEvaluator, load_policy
from amstralift.provenance import ProvenanceGenerator
from amstralift.runtime import RuntimeEquivalenceVerdict, RuntimeVerifier, SyntheticTrafficGenerator
from amstralift.semantic import SemanticDiffEngine, SemanticRiskEngine, UniversalSemanticExtractor
from amstralift.transforms.graph import TransformationGraph
from amstralift.transforms.registry import build_default_graph

_IGNORED_SNAPSHOT_DIRS = {
    ".git",
    ".amstralift",
    "node_modules",
    ".venv",
    "venv",
    "__pycache__",
}


def _copy_clean_snapshot(src: Path, dst: Path) -> None:
    """Copy lightweight source snapshot for deterministic before/after verification."""
    shutil.copytree(
        src,
        dst,
        dirs_exist_ok=True,
        ignore=shutil.ignore_patterns(*sorted(_IGNORED_SNAPSHOT_DIRS)),
    )


class AutonomousModernizationAgent:
    """Safety-bounded orchestrator uniting AMstraLift Generations 1–4."""

    def __init__(
        self,
        *,
        reasoner: Optional[ReasoningBackend] = None,
        graph: Optional[TransformationGraph] = None,
    ) -> None:
        self.reasoner: ReasoningBackend = reasoner or HeuristicModernizationReasoner()
        self.graph = graph

    def run(
        self,
        repo_path: Path | str,
        goal: Optional[AgentGoalSpec] = None,
    ) -> AgentRunReport:
        """Execute or dry-run the full end-to-end modernization pipeline safely."""
        repo = Path(repo_path).resolve()
        if not repo.is_dir():
            raise FileNotFoundError(f"Target repository directory does not exist: {repo}")

        eff_goal = goal or AgentGoalSpec()
        steps: list[AgentStepTrace] = []

        # ------------------------------------------------------------------
        # Stage 1: Inspect, USM (P29), Pattern Mining (P27), Trusted Rules (P28)
        # ------------------------------------------------------------------
        usm = UniversalSemanticExtractor.extract(repo)
        mined_report = PatternMiningEngine.mine_repositories([repo])

        active_graph = self.graph or build_default_graph()
        trusted_learned = (
            SelfLearningLibrary.get_trusted_nodes(repo)
            if eff_goal.include_learned_rules
            else []
        )
        for node in trusted_learned:
            if not active_graph.get_node(node.id):
                active_graph.add_node(node)

        steps.append(
            AgentStepTrace(
                stage=AgentExecutionStage.INSPECT_AND_MODEL,
                status="ok",
                summary=(
                    f"Extracted USM ({len(usm.elements)} contract element(s) across "
                    f"{len(usm.ecosystems_detected)} ecosystem(s)), mined {len(mined_report.candidate_rules)} "
                    f"advisory P27 pattern(s), loaded {len(trusted_learned)} P28 trusted rule(s)."
                ),
                details={
                    "usm_sha256": usm.contract_sha256,
                    "ecosystems": [e.value for e in usm.ecosystems_detected],
                    "trusted_learned_nodes": [n.id for n in trusted_learned],
                },
            )
        )

        # ------------------------------------------------------------------
        # Stage 2: Declarative Planning (P17) & Reasoning Backend
        # ------------------------------------------------------------------
        planner = ModernizationPlanner(graph=active_graph)
        eff_policy = (
            load_policy(repo, explicit_policy_path=eff_goal.policy_path)
            if eff_goal.policy_path
            else load_policy(repo)
        )
        plan = planner.generate_plan(
            repo,
            ecosystem=eff_goal.ecosystem,
            target_major=eff_goal.target_major,
            target_version=eff_goal.target_version,
            policy=eff_policy,
        )
        decision = self.reasoner.reason(
            repo_path=repo,
            goal=eff_goal,
            usm=usm,
            plan=plan,
            mined_report=mined_report,
        )
        steps.append(
            AgentStepTrace(
                stage=AgentExecutionStage.REASONING_AND_PLANNING,
                status="ok",
                summary=decision.rationale,
                details={
                    "plan_id": plan.plan_id,
                    "backend": decision.backend_name,
                    "prioritized": decision.prioritized_transformation_ids,
                    "deferred": decision.deferred_transformation_ids,
                    "safety_notes": decision.safety_notes,
                },
            )
        )

        # ------------------------------------------------------------------
        # Stage 3: Conflict Detection (P18) & Enterprise Policy Gate (P20)
        # ------------------------------------------------------------------
        active_node_ids = [
            t.id
            for phase in plan.phases
            for t in phase.transformations
            if active_graph.get_node(t.id) is not None
        ]
        conflict_report = PreExecutionConflictDetector(active_graph).detect_all(
            active_node_ids, repo_path=repo
        )
        if conflict_report.total_conflicts > 0:
            conflict_report = ConflictResolver(active_graph).resolve(
                conflict_report, active_node_ids
            )

        policy_report = PolicyEvaluator.evaluate(plan, eff_policy)

        if conflict_report.blocking_count > 0 and not conflict_report.safe_to_execute:
            steps.append(
                AgentStepTrace(
                    stage=AgentExecutionStage.CONFLICT_AND_POLICY_GATE,
                    status="blocked",
                    summary=f"Blocked by {conflict_report.blocking_count} unresolved P18 conflict(s).",
                )
            )
            return AgentRunReport(
                outcome=AgentRunOutcome.BLOCKED_BY_CONFLICT,
                repo_path=repo.as_posix(),
                goal=eff_goal,
                reasoning=decision,
                usm_sha256=usm.contract_sha256,
                plan_id=plan.plan_id,
                conflict_blocking_count=conflict_report.blocking_count,
                policy_allowed=policy_report.allowed,
                steps=steps,
                summary=f"Halted before execution due to {conflict_report.blocking_count} blocking conflict(s).",
            )

        if not policy_report.allowed:
            steps.append(
                AgentStepTrace(
                    stage=AgentExecutionStage.CONFLICT_AND_POLICY_GATE,
                    status="blocked",
                    summary=f"Blocked by P20 policy '{policy_report.policy_name}': {policy_report.summary}",
                    details={"blocking_violations": policy_report.blocking_violations},
                )
            )
            return AgentRunReport(
                outcome=AgentRunOutcome.BLOCKED_BY_POLICY,
                repo_path=repo.as_posix(),
                goal=eff_goal,
                reasoning=decision,
                usm_sha256=usm.contract_sha256,
                plan_id=plan.plan_id,
                conflict_blocking_count=conflict_report.blocking_count,
                policy_allowed=False,
                steps=steps,
                summary=f"Halted cleanly: {policy_report.summary}",
            )

        steps.append(
            AgentStepTrace(
                stage=AgentExecutionStage.CONFLICT_AND_POLICY_GATE,
                status="ok",
                summary=f"Passed P18 conflict checks & P20 policy '{policy_report.policy_name}'.",
            )
        )

        # ------------------------------------------------------------------
        # Stage 4 & Stage 5: Checkpointed Execution (P19) + Gates & Risk (P25/P26)
        # ------------------------------------------------------------------
        temp_baseline: Optional[Path] = None
        try:
            if not eff_goal.dry_run:
                temp_baseline = Path(tempfile.mkdtemp(prefix="amstralift_agent_base_"))
                _copy_clean_snapshot(repo, temp_baseline)
                before_dir = temp_baseline
            else:
                before_dir = repo

            exec_result = PlanExecutor().execute_plan(
                plan,
                repo,
                dry_run=eff_goal.dry_run,
                enable_checkpointing=not eff_goal.dry_run,
            )
            if not exec_result.success:
                steps.append(
                    AgentStepTrace(
                        stage=AgentExecutionStage.SANDBOX_EXECUTION,
                        status="failed",
                        summary=f"Plan execution failed: {exec_result.message}",
                    )
                )
                return AgentRunReport(
                    outcome=AgentRunOutcome.FAILED_VERIFICATION,
                    repo_path=repo.as_posix(),
                    goal=eff_goal,
                    reasoning=decision,
                    usm_sha256=usm.contract_sha256,
                    plan_id=plan.plan_id,
                    conflict_blocking_count=conflict_report.blocking_count,
                    policy_allowed=True,
                    execution_success=False,
                    steps=steps,
                    summary=f"Execution failed: {exec_result.message}",
                )

            steps.append(
                AgentStepTrace(
                    stage=AgentExecutionStage.SANDBOX_EXECUTION,
                    status="ok",
                    summary=exec_result.message,
                    details={
                        "dry_run": eff_goal.dry_run,
                        "phases_completed": exec_result.phases_completed,
                        "applied_transformations": exec_result.applied_transformations,
                    },
                )
            )

            gate6 = SemanticDiffEngine().run_gate_6(before_dir, repo)
            risk_report = SemanticRiskEngine.assess_repositories(before_dir, repo)
            gate6_ok = gate6.status != "failed"

            runtime_verdict_val: Optional[str] = None
            if (
                eff_goal.run_runtime_verification
                and eff_goal.before_runtime_url
                and eff_goal.after_runtime_url
            ):
                probes = eff_goal.probes or SyntheticTrafficGenerator.discover_probes(repo)
                rt_report = RuntimeVerifier.verify_urls(
                    eff_goal.before_runtime_url,
                    eff_goal.after_runtime_url,
                    probes,
                )
                runtime_verdict_val = rt_report.verdict.value
                if rt_report.verdict in (
                    RuntimeEquivalenceVerdict.DIVERGENT,
                    RuntimeEquivalenceVerdict.ERROR,
                ):
                    steps.append(
                        AgentStepTrace(
                            stage=AgentExecutionStage.VERIFICATION_AND_RISK,
                            status="failed",
                            summary=f"P26 runtime verification failed: {rt_report.summary}",
                        )
                    )
                    return AgentRunReport(
                        outcome=AgentRunOutcome.FAILED_VERIFICATION,
                        repo_path=repo.as_posix(),
                        goal=eff_goal,
                        reasoning=decision,
                        usm_sha256=usm.contract_sha256,
                        plan_id=plan.plan_id,
                        conflict_blocking_count=conflict_report.blocking_count,
                        policy_allowed=True,
                        execution_success=True,
                        gate6_passed=gate6_ok,
                        semantic_risk_level=risk_report.overall_risk.value,
                        semantic_risk_score=risk_report.risk_score,
                        runtime_verdict=runtime_verdict_val,
                        steps=steps,
                        summary=rt_report.summary,
                    )

            if not gate6_ok:
                steps.append(
                    AgentStepTrace(
                        stage=AgentExecutionStage.VERIFICATION_AND_RISK,
                        status="failed",
                        summary=f"Gate 6 failed: {gate6.summary}",
                    )
                )
                return AgentRunReport(
                    outcome=AgentRunOutcome.FAILED_VERIFICATION,
                    repo_path=repo.as_posix(),
                    goal=eff_goal,
                    reasoning=decision,
                    usm_sha256=usm.contract_sha256,
                    plan_id=plan.plan_id,
                    conflict_blocking_count=conflict_report.blocking_count,
                    policy_allowed=True,
                    execution_success=True,
                    gate6_passed=False,
                    semantic_risk_level=risk_report.overall_risk.value,
                    semantic_risk_score=risk_report.risk_score,
                    runtime_verdict=runtime_verdict_val,
                    steps=steps,
                    summary=gate6.summary,
                )

            steps.append(
                AgentStepTrace(
                    stage=AgentExecutionStage.VERIFICATION_AND_RISK,
                    status="ok",
                    summary=(
                        f"Gate 6={gate6.status}, P25 Semantic Risk={risk_report.overall_risk.value} "
                        f"({risk_report.risk_score}/100)"
                        + (f", P26 Runtime={runtime_verdict_val}" if runtime_verdict_val else "")
                    ),
                )
            )
        finally:
            if temp_baseline is not None and temp_baseline.exists():
                shutil.rmtree(temp_baseline, ignore_errors=True)

        # ------------------------------------------------------------------
        # Stage 6: P23 Human Approval Gate
        # ------------------------------------------------------------------
        approval_req = ApprovalEvaluator.evaluate(
            plan,
            repo_path=repo,
            policy_report=policy_report,
            semantic_risk=risk_report,
        )
        if approval_req.status == ApprovalStatus.BLOCKED:
            steps.append(
                AgentStepTrace(
                    stage=AgentExecutionStage.HUMAN_APPROVAL_GATE,
                    status="blocked",
                    summary=f"P23 governance blocked execution (risk_tier={approval_req.risk_tier.value}).",
                )
            )
            return AgentRunReport(
                outcome=AgentRunOutcome.BLOCKED_BY_POLICY,
                repo_path=repo.as_posix(),
                goal=eff_goal,
                reasoning=decision,
                usm_sha256=usm.contract_sha256,
                plan_id=plan.plan_id,
                conflict_blocking_count=conflict_report.blocking_count,
                policy_allowed=True,
                execution_success=True,
                gate6_passed=True,
                semantic_risk_level=risk_report.overall_risk.value,
                semantic_risk_score=risk_report.risk_score,
                runtime_verdict=runtime_verdict_val,
                approval_request_id=approval_req.request_id,
                approval_status=approval_req.status.value,
                steps=steps,
                summary="Blocked by P23 approval governance tier.",
            )

        if approval_req.status == ApprovalStatus.PENDING:
            ApprovalQueue.submit(approval_req, base_dir=repo)
            steps.append(
                AgentStepTrace(
                    stage=AgentExecutionStage.HUMAN_APPROVAL_GATE,
                    status="halted",
                    summary=(
                        f"Submitted P23 ApprovalRequest '{approval_req.request_id}' "
                        f"(tier={approval_req.risk_tier.value}); awaiting human sign-off."
                    ),
                )
            )
            return AgentRunReport(
                outcome=AgentRunOutcome.AWAITING_HUMAN_APPROVAL,
                repo_path=repo.as_posix(),
                goal=eff_goal,
                reasoning=decision,
                usm_sha256=usm.contract_sha256,
                plan_id=plan.plan_id,
                conflict_blocking_count=conflict_report.blocking_count,
                policy_allowed=True,
                execution_success=True,
                gate6_passed=True,
                semantic_risk_level=risk_report.overall_risk.value,
                semantic_risk_score=risk_report.risk_score,
                runtime_verdict=runtime_verdict_val,
                approval_request_id=approval_req.request_id,
                approval_status=approval_req.status.value,
                steps=steps,
                summary=f"Halted cleanly for P23 human approval ({approval_req.request_id}).",
            )

        steps.append(
            AgentStepTrace(
                stage=AgentExecutionStage.HUMAN_APPROVAL_GATE,
                status="ok",
                summary=f"P23 Approval status={approval_req.status.value} (tier={approval_req.risk_tier.value}).",
            )
        )

        # ------------------------------------------------------------------
        # Stage 7: P24 Signed SLSA v1.0 / in-toto Provenance Attestation
        # ------------------------------------------------------------------
        prov_path_str: Optional[str] = None
        prov_sha: Optional[str] = None
        if eff_goal.generate_provenance:
            try:
                envelope = ProvenanceGenerator.generate(
                    repo,
                    algorithm=eff_goal.provenance_algorithm,
                    key=eff_goal.provenance_key,
                    ecosystem=plan.ecosystem,
                    target_version=plan.target_version,
                    plan=plan,
                    policy_report=policy_report,
                    semantic_risk_report=risk_report,
                    parameters={
                        "agent_backend": decision.backend_name,
                        "dry_run": eff_goal.dry_run,
                        "usm_sha256": usm.contract_sha256,
                    },
                )
                prov_sha = envelope.payload_sha256
                if eff_goal.provenance_output_path or not eff_goal.dry_run:
                    saved = ProvenanceGenerator.save(
                        envelope,
                        output_path=eff_goal.provenance_output_path,
                        repo_path=repo,
                    )
                    prov_path_str = saved.as_posix()
                steps.append(
                    AgentStepTrace(
                        stage=AgentExecutionStage.PROVENANCE_ATTESTATION,
                        status="ok",
                        summary=f"Signed SLSA/in-toto provenance ({eff_goal.provenance_algorithm}).",
                        details={"payload_sha256": prov_sha, "saved_path": prov_path_str},
                    )
                )
            except Exception as exc:
                if eff_goal.dry_run and eff_goal.provenance_key is None:
                    steps.append(
                        AgentStepTrace(
                            stage=AgentExecutionStage.PROVENANCE_ATTESTATION,
                            status="skipped",
                            summary=f"Dry-run skipped signing ({exc}).",
                        )
                    )
                else:
                    raise
        else:
            steps.append(
                AgentStepTrace(
                    stage=AgentExecutionStage.PROVENANCE_ATTESTATION,
                    status="skipped",
                    summary="Provenance attestation disabled by goal.",
                )
            )

        return AgentRunReport(
            outcome=AgentRunOutcome.COMPLETED,
            repo_path=repo.as_posix(),
            goal=eff_goal,
            reasoning=decision,
            usm_sha256=usm.contract_sha256,
            plan_id=plan.plan_id,
            conflict_blocking_count=conflict_report.blocking_count,
            policy_allowed=True,
            execution_success=True,
            gate6_passed=True,
            semantic_risk_level=risk_report.overall_risk.value,
            semantic_risk_score=risk_report.risk_score,
            runtime_verdict=runtime_verdict_val,
            approval_request_id=approval_req.request_id,
            approval_status=approval_req.status.value,
            provenance_path=prov_path_str,
            provenance_sha256=prov_sha,
            steps=steps,
            summary=(
                f"Autonomous modernization run completed cleanly (outcome=completed, "
                f"risk={risk_report.overall_risk.value}, approval={approval_req.status.value})."
            ),
        )
