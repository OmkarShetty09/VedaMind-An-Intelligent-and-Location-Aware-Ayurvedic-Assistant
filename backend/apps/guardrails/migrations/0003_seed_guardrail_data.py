"""Load the shipped interaction rules and name vocabulary with `migrate`.

Until now the rules only arrived with `seed_demo_data`. A database that was migrated but
not seeded had an empty ruleset, and an empty ruleset means every herb-drug question
passes the safety check. Loading here makes a working ruleset part of the schema, and the
check endpoint refuses to answer if the table is empty anyway.
"""

from django.conf import settings
from django.db import migrations

from apps.guardrails.data_loader import load_guardrail_data


def load(apps, schema_editor):
    load_guardrail_data(
        HerbAlias=apps.get_model("guardrails", "HerbAlias"),
        DrugAlias=apps.get_model("guardrails", "DrugAlias"),
        InteractionRule=apps.get_model("guardrails", "InteractionRule"),
        RuleVersion=apps.get_model("guardrails", "RuleVersion"),
        steward=getattr(settings, "GUARDRAIL_RULE_STEWARD", "unassigned"),
        overwrite=False,  # an existing database may hold rules edited in the admin
    )


class Migration(migrations.Migration):
    dependencies = [("guardrails", "0002_drug_alias")]
    operations = [migrations.RunPython(load, migrations.RunPython.noop)]
