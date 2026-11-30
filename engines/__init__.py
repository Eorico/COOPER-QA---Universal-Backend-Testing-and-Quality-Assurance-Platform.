"""Engine registry. The order here is the order modules run and appear in reports."""
from __future__ import annotations


def all_engines():
    from engines.api_testing.engine import ApiTestingEngine
    from engines.authentication.engine import AuthenticationEngine
    from engines.consistency.engine import ConsistencyEngine
    from engines.crud.engine import CrudEngine
    from engines.custom.engine import CustomEngine
    from engines.database.engine import DatabaseEngine
    from engines.functional.engine import FunctionalEngine
    from engines.layer_analysis.engine import LayerAnalysisEngine
    from engines.penetration.engine import PenetrationEngine
    from engines.performance.engine import PerformanceEngine
    from engines.security.engine import SecurityEngine
    from engines.unit_testing.engine import UnitTestingEngine
    from engines.vulnerability.engine import VulnerabilityEngine
    from engines.workflow.engine import WorkflowEngine

    return [
        LayerAnalysisEngine(), VulnerabilityEngine(), SecurityEngine(), UnitTestingEngine(), ApiTestingEngine(),
        CrudEngine(), FunctionalEngine(), WorkflowEngine(), AuthenticationEngine(), DatabaseEngine(),
        ConsistencyEngine(), PenetrationEngine(), PerformanceEngine(), CustomEngine(),
    ]
