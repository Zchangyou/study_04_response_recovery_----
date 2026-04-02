from __future__ import annotations

try:
    from xd_supply_chain.studies.study_04_response_recovery.pipeline.orchestrator import (
        run_study_scenarios,
    )
except ImportError:
    from pipeline.orchestrator import run_study_scenarios


class ResponseRecoveryAlgorithm:
    def run(self, input_data: dict, dependency_payloads: dict[str, dict]) -> dict:
        return run_study_scenarios(input_data)
