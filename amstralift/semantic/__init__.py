"""Gate 6: Semantic & Contract Diff Engine for AMstraLift.

Provides observable contract extraction, before/after snapshot diffing,
modernization contract evaluation across APIs, exported symbols, routes,
and configuration keys, plus P25 Risk Quantification and P29 Universal Model.
"""

from amstralift.semantic.engine import SemanticDiffEngine
from amstralift.semantic.extractors.config_extractor import ConfigurationExtractor
from amstralift.semantic.extractors.route_extractor import RouteExtractor
from amstralift.semantic.extractors.symbol_extractor import ExportedSymbolExtractor
from amstralift.semantic.models import (
    AllowedContractRule,
    ConfigItem,
    ContractChangeType,
    Gate6Result,
    ModernizationContract,
    RouteItem,
    SemanticDiffItem,
    SemanticSeverity,
    SemanticSnapshot,
    SymbolItem,
)
from amstralift.semantic.risk_engine import SemanticRiskEngine
from amstralift.semantic.risk_models import (
    ApprovalRecommendation,
    SemanticChangeKind,
    SemanticRiskFinding,
    SemanticRiskLevel,
    SemanticRiskReport,
)
from amstralift.semantic.universal import (
    ContractEntityKind,
    UniversalContractElement,
    UniversalDiffItem,
    UniversalEcosystem,
    UniversalSemanticDiff,
    UniversalSemanticExtractor,
    UniversalSoftwareModel,
)

__all__ = [
    "AllowedContractRule",
    "ApprovalRecommendation",
    "ConfigItem",
    "ConfigurationExtractor",
    "ContractChangeType",
    "ContractEntityKind",
    "ExportedSymbolExtractor",
    "Gate6Result",
    "ModernizationContract",
    "RouteExtractor",
    "RouteItem",
    "SemanticChangeKind",
    "SemanticDiffEngine",
    "SemanticDiffItem",
    "SemanticRiskEngine",
    "SemanticRiskFinding",
    "SemanticRiskLevel",
    "SemanticRiskReport",
    "SemanticSeverity",
    "SemanticSnapshot",
    "SymbolItem",
    "UniversalContractElement",
    "UniversalDiffItem",
    "UniversalEcosystem",
    "UniversalSemanticDiff",
    "UniversalSemanticExtractor",
    "UniversalSoftwareModel",
]
