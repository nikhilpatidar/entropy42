"""Offline cost-aware selector for Entropy42 (v0.3.0 groundwork).

The package picks a representation for a document by **predicted monetary cost per correct
answer**, using separate prices for uncached input, cached input and output tokens. The
decision is deterministic, needs no model call, and returns every number it used.

Nothing in this package is registered in the public CLI or in the default compress path: it
is importable research code. See ``docs/SELECTOR_DESIGN.md`` for the decision rule, the cost
model, the train/evaluation split and the measured results.

Typical use::

    from entropy42.selector import (
        CostModel, Pricing, fit_cost_model, select_representation, relative_regime,
    )

    decision = select_representation(document, relative_regime(5.0), model)
    print(decision.rationale())
"""

from __future__ import annotations

from entropy42.selector.blocks import BlockChoice, BlockPlan, plan_blocks, split_rows
from entropy42.selector.candidates import (
    CANDIDATE_SETS,
    EXTENDED_CANDIDATES,
    PUBLIC_CANDIDATES,
    candidate_names,
    encode_candidate,
)
from entropy42.selector.costmodel import (
    CostModel,
    RepresentationProfile,
    choose_output_quantile,
    fit_cost_model,
)
from entropy42.selector.decision import (
    CandidateDecision,
    Decision,
    decide,
    decide_with_token_counts,
    select_representation,
)
from entropy42.selector.evaluation import (
    ArmResult,
    EvaluationReport,
    evaluate_selector,
    fixed_split,
    leave_one_family_out,
    render_report,
    split_by_family_index,
)
from entropy42.selector.pricing import Pricing, TokenCounts, relative_regime
from entropy42.selector.records import (
    RecordTable,
    TrialRecord,
    load_cases,
    load_trials,
)

__all__ = [
    "ArmResult",
    "BlockChoice",
    "BlockPlan",
    "CANDIDATE_SETS",
    "CandidateDecision",
    "CostModel",
    "Decision",
    "EXTENDED_CANDIDATES",
    "EvaluationReport",
    "PUBLIC_CANDIDATES",
    "Pricing",
    "RecordTable",
    "RepresentationProfile",
    "TokenCounts",
    "TrialRecord",
    "candidate_names",
    "choose_output_quantile",
    "decide",
    "decide_with_token_counts",
    "encode_candidate",
    "evaluate_selector",
    "fit_cost_model",
    "fixed_split",
    "leave_one_family_out",
    "load_cases",
    "load_trials",
    "plan_blocks",
    "relative_regime",
    "render_report",
    "select_representation",
    "split_by_family_index",
    "split_rows",
]
