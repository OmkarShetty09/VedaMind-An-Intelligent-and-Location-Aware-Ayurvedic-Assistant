"""Deterministic herb-drug interaction evaluator.

The rules engine is the binding safety layer. It is pure, auditable and fully
testable: same inputs -> same DecisionSet. The LLM never participates in a
safety decision here.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from .constants import (
    POLYPHARMACY_ESCALATE_COUNT,
    SEVERITY_BLOCK,
    SEVERITY_CAUTION,
)
from .decision import Decision, ReasonCode
from .models import InteractionRule
from .severity import Evidence, Severity

_UNKNOWN = "unknown"


@dataclass
class Match:
    rule_id: int | None
    pair: str
    severity: str
    evidence: str
    decision: str
    reason_code: str
    recommendation: str = ""


@dataclass
class DecisionSet:
    overall: str = "pass"
    reason_code: str = ReasonCode.NO_RULE
    matches: list[Match] = field(default_factory=list)
    entities: dict = field(default_factory=dict)
    engine_version: str = "1.0.0"

    @property
    def blocked(self) -> bool:
        return self.overall == Decision.BLOCK.label


def _severity_enum(name: str) -> Severity:
    return Severity[name.upper()]


def _evidence_enum(name: str) -> Evidence:
    return Evidence[name.upper()]


_UNIT_TO_MG = {"mcg": 0.001, "mg": 1.0, "g": 1000.0, "gm": 1000.0, "gram": 1000.0, "grams": 1000.0}


def _dose_mg(dose: str | None) -> float | None:
    """Parse a dose string like '5 mg', '>4g' or '500' -> milligrams (unitless numbers are mg)."""
    if not dose:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)\s*([a-zA-Z]*)", dose)
    if not m:
        return None
    factor = _UNIT_TO_MG.get(m.group(2).lower(), 1.0)
    return float(m.group(1)) * factor


def _below_dose_threshold(rule: InteractionRule, herb: str, doses: dict) -> bool:
    """Dose-aware skip: culinary doses never trigger therapeutic rules."""
    dose = doses.get(herb) or doses.get(rule.herb_a)
    mg = _dose_mg(dose)
    if mg is None:
        return False
    threshold = _dose_mg(rule.dose_threshold) if rule.dose_threshold else None
    return threshold is not None and mg < threshold


def _evaluate_rule(rule: InteractionRule, pair: str) -> Match:
    severity = _severity_enum(rule.severity)
    evidence = _evidence_enum(rule.evidence)

    if evidence in (Evidence.CLASSICAL, Evidence.ANECDOTAL):
        decision, reason = Decision.CAUTION, ReasonCode.CLASSICAL_CAUTION
    elif severity in SEVERITY_BLOCK:
        decision = Decision.BLOCK
        if severity.value >= Severity.HIGH.value:
            reason = ReasonCode.INTERACTION_HIGH
        else:
            reason = ReasonCode.INTERACTION_MODERATE
    elif severity in SEVERITY_CAUTION:
        decision, reason = Decision.CAUTION, ReasonCode.INTERACTION_LOW
    else:
        decision, reason = Decision.NEEDS_REVIEW, ReasonCode.NOVEL_PAIR

    return Match(
        rule_id=rule.pk,
        pair=pair,
        severity=rule.severity,
        evidence=rule.evidence,
        decision=decision.label,
        reason_code=reason,
        recommendation=rule.recommendation,
    )


def evaluate(
    herbs: list[str],
    drugs: list[str],
    context: dict | None = None,
    doses: dict | None = None,
    rules: Iterable[InteractionRule] | None = None,
    ambiguous: list[str] | None = None,
    drug_classes: dict[str, set[str]] | None = None,
) -> DecisionSet:
    """Core evaluation. Raises nothing - always returns a DecisionSet.

    Passed a generator of rules so callers control persistence (tests inject
    factories; production uses the DB). `drug_classes` maps a drug to the classes it
    belongs to (from the DrugAlias table), so rules written for a class match its members.
    """
    herbs = [h.lower() for h in herbs]
    drugs = [d.lower() for d in drugs]
    context = context or {}
    doses = doses or {}
    ambiguous = ambiguous or []
    drug_classes = drug_classes or {}
    expanded_drugs = set(drugs) | {c for d in drugs for c in drug_classes.get(d, ())}
    all_subs = set(herbs) | expanded_drugs

    rules = rules if rules is not None else InteractionRule.objects.filter(active=True)
    result = DecisionSet(entities={"herbs": herbs, "drugs": drugs})

    for rule in rules:
        rb = rule.herb_a.lower()
        rpair = (rule.herb_b_or_drug or "").lower()
        matched = False
        pair = ""

        if rule.context_tag:
            # context-specific rule (e.g. pregnancy): fires on herb presence + flag
            flag = rule.context_tag
            if rb in herbs and bool(context.get(flag)):
                matched, pair = True, f"{rb} (context: {flag})"
        elif rb in herbs and (rpair in all_subs):
            matched, pair = True, f"{rb} <-> {rpair}"
        elif rb in drugs and (rpair in all_subs):
            matched, pair = True, f"{rb} <-> {rpair}"

        if not matched:
            continue
        if _below_dose_threshold(rule, rb, doses):
            continue
        result.matches.append(_evaluate_rule(rule, pair))

    # Polypharmacy aggregation: compounding of 2+ moderate/higher matches.
    compounding = [m for m in result.matches if _severity_enum(m.severity) in SEVERITY_BLOCK]
    if len(compounding) >= POLYPHARMACY_ESCALATE_COUNT:
        return DecisionSet(
            overall=Decision.BLOCK.label,
            reason_code=ReasonCode.POLYPHARMACY,
            matches=result.matches,
            entities=result.entities,
            engine_version=result.engine_version,
        )

    if result.matches:
        worst = max(result.matches, key=lambda m: Decision[m.decision.upper()].value)
        # A mild match on one herb must not wave through another herb or a name we know nothing about.
        if Decision[worst.decision.upper()].value < Decision.NEEDS_REVIEW.value:
            covered = {rule_herb for m in result.matches for rule_herb in herbs if m.pair.startswith(rule_herb)}
            unknown_pair = drugs and set(herbs) - covered
            if ambiguous or unknown_pair:
                return DecisionSet(
                    overall=Decision.NEEDS_REVIEW.label,
                    reason_code=ReasonCode.NOVEL_PAIR if unknown_pair else ReasonCode.ENTITY_AMBIGUOUS,
                    matches=result.matches,
                    entities=result.entities,
                    engine_version=result.engine_version,
                )
        return DecisionSet(
            overall=worst.decision,
            reason_code=worst.reason_code,
            matches=result.matches,
            entities=result.entities,
            engine_version=result.engine_version,
        )

    # No rule fired.
    if ambiguous:
        return DecisionSet(
            overall=Decision.NEEDS_REVIEW.label,
            reason_code=ReasonCode.ENTITY_AMBIGUOUS,
            entities=result.entities,
            engine_version=result.engine_version,
        )
    if herbs and drugs:
        return DecisionSet(
            overall=Decision.NEEDS_REVIEW.label,
            reason_code=ReasonCode.NOVEL_PAIR,
            entities=result.entities,
            engine_version=result.engine_version,
        )
    return DecisionSet(
        overall=Decision.PASS.label,
        reason_code=ReasonCode.NO_RULE,
        entities=result.entities,
        engine_version=result.engine_version,
    )


def ruleset_unavailable() -> DecisionSet:
    """No active rules in the database: the check cannot be binding, so refuse rather than pass.

    An unseeded database used to let every herb-drug question through, which looks exactly like
    a clean pass to the pipeline and to the user.
    """
    return DecisionSet(
        overall=Decision.NEEDS_REVIEW.label,
        reason_code=ReasonCode.RULESET_EMPTY,
        entities={},
        engine_version="unloaded",
    )


def fail_closed(error: Exception) -> DecisionSet:
    """Any engine/DB/parse error must fail closed - never silently pass."""
    return DecisionSet(
        overall="needs_review",
        reason_code=ReasonCode.ENGINE_ERROR,
        entities={"error": type(error).__name__},  # returned to the caller, so no exception text
        engine_version="error",
    )
