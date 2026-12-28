"""Loading the shipped guardrail CSVs into the database.

The safety layer is only binding when its rules are actually in the database, so the
same loader runs from two places: the data migration (every `migrate`, so no deployment
can start with an empty ruleset) and `seed_demo_data` (re-runnable after a CSV edit).
Model classes are passed in, because a migration must use its historical models.
"""

import csv
import hashlib
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent / "data"
HERB_ALIASES = DATA_DIR / "herb_aliases_v1.csv"
DRUG_ALIASES = DATA_DIR / "drug_aliases_v1.csv"
INTERACTIONS = DATA_DIR / "interactions_v1.csv"


def ruleset_digest() -> str:
    """SHA-256 of the interaction CSV: the rule version is pinned to its exact content."""
    return hashlib.sha256(INTERACTIONS.read_bytes()).hexdigest()


def _rows(path: Path):
    with open(path, encoding="utf-8") as fh:
        yield from csv.DictReader(fh)


def load_guardrail_data(
    *, HerbAlias, DrugAlias, InteractionRule, RuleVersion, steward="unassigned", overwrite=True
) -> dict:
    """Load herb aliases, drug aliases and interaction rules. Returns the row counts.

    With overwrite=False only missing rows are added, so rows edited in the admin are kept.
    """
    def save(model, **kwargs):
        (model.objects.update_or_create if overwrite else model.objects.get_or_create)(**kwargs)

    for row in _rows(HERB_ALIASES):
        save(
            HerbAlias,
            canonical_herb=row["canonical_herb"],
            alias=row["alias"],
            defaults={"language": row["language"], "confidence": float(row.get("confidence") or 1.0)},
        )

    for row in _rows(DRUG_ALIASES):
        save(
            DrugAlias,
            alias=row["alias"].strip().lower(),
            defaults={
                "canonical": row["canonical"].strip().lower(),
                "classes": [c.strip().lower() for c in row["classes"].split("|") if c.strip()],
            },
        )

    digest = ruleset_digest()
    version, _ = RuleVersion.objects.get_or_create(
        sha256=digest, defaults={"version": f"csv-{digest[:12]}", "steward": steward}
    )
    for row in _rows(INTERACTIONS):
        save(
            InteractionRule,
            herb_a=row["herb_a"],
            herb_b_or_drug=row["herb_b_or_drug"],
            context_tag=row["context_tag"] or "",
            defaults={
                "direction": row["direction"],
                "interaction_type": row["interaction_type"],
                "mechanism": row["mechanism"],
                "recommendation": row["recommendation"],
                "severity": row["severity"].upper(),
                "evidence": row["evidence"].upper(),
                "dose_threshold": row["dose_threshold"],
                "source_uri": row["source_uri"],
                "rule_version": version,
            },
        )

    return {
        "herb_aliases": HerbAlias.objects.count(),
        "drug_aliases": DrugAlias.objects.count(),
        "rules": InteractionRule.objects.count(),
        "rule_version": version.version,
    }
