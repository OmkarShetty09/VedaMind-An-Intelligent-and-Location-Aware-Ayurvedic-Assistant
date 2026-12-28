from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Reload the guardrail data (herb/drug aliases, interaction rules) and the optional demo user."

    def handle(self, *args, **options):
        from apps.guardrails.alias_graph import reset_graph_cache
        from apps.guardrails.data_loader import load_guardrail_data
        from apps.guardrails.models import DrugAlias, HerbAlias, InteractionRule, RuleVersion
        from apps.users.models import User

        # The same loader runs in migration guardrails/0003, so a migrated database already has
        # these rules; running it again picks up edits to the CSVs.
        counts = load_guardrail_data(
            HerbAlias=HerbAlias,
            DrugAlias=DrugAlias,
            InteractionRule=InteractionRule,
            RuleVersion=RuleVersion,
            steward=settings.GUARDRAIL_RULE_STEWARD,
        )
        reset_graph_cache()

        email = settings.DEMO_USER_EMAIL.strip().lower()
        if email and settings.DEMO_USER_PASSWORD:
            if not User.objects.filter(email__iexact=email).exists():
                demo = User.objects.create_user(email=email, name="Demo User", password=settings.DEMO_USER_PASSWORD)
                demo.consent_accepted = True
                demo.save(update_fields=["consent_accepted"])
                self.stdout.write(f"Created demo user {email}")
        else:
            self.stdout.write("DEMO_USER_EMAIL / DEMO_USER_PASSWORD not set; no demo user created.")
        self.stdout.write(
            self.style.SUCCESS(
                "Seeded guardrail data: {rules} interaction rules ({rule_version}), "
                "{herb_aliases} herb aliases, {drug_aliases} drug aliases.".format(**counts)
            )
        )
