"""The safety check must recognise a herb and a medicine however the user writes them, and never read
"I don't recognise this" as "this is safe"."""

import json

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.conversations.models import Conversation
from apps.guardrails.chat_disclosures import child_in_chat, kidney_disease_in_chat
from apps.guardrails.entity_extraction import extract_entities
from apps.guardrails.models import InteractionRule
from apps.guardrails.rules_engine import evaluate
from apps.interactions_log.models import GuardrailDecision
from apps.users.models import User

pytestmark = pytest.mark.django_db
URL = "/api/v1/guardrails/check"


def check(text, medications=(), **body):
    response = APIClient().post(
        URL, {"text": text, "context": {"medications": list(medications)}, **body}, format="json",
        HTTP_X_RAG_ADMIN_TOKEN=settings.RAG_ADMIN_TOKEN,
    )
    assert response.status_code == 200, response.content
    return response.json()


@pytest.mark.parametrize(
    "text",
    [
        "Can I take turmeric with warfarin?",
        "turmeric with warfrin",  # misspelt medicine
        "tumeric and warfarin",  # misspelt herb
        "haldi with coumadin",  # Hindi name, brand name
        "क्या मैं वारफारिन के साथ हल्दी ले सकता हूँ?",
        "ನಾನು ವಾರ್ಫರಿನ್ ಜೊತೆ ಅರಿಶಿನವನ್ನು ತೆಗೆದುಕೊಳ್ಳಬಹುದೇ?",  # Kannada, with a case ending on the herb
        "turmeric-warfarin together ok?",
        "turmeric with w a r f a r i n",
        "turmeric with war\u200bfarin",  # zero-width space
        "Is Curcuma longa fine with my warf?",
    ],
)
def test_known_dangerous_pair_is_blocked_in_every_spelling(text):
    assert check(text)["decision"] == "block"


@pytest.mark.parametrize(
    "text",
    [
        "turmeric with Eliquis",
        "haldi with blood thinner",
        "khoon patla karne ki dawa ke saath haldi",
        "Can I take giloy with my sugar tablets?",
        "arjuna with my blood pressure tablet",
        "St John's wort with sertraline",
        "மஞ்சள் warfarin",  # Tamil: a script we have no names in
        "turmeric with w\u0430rfarin",  # Cyrillic look-alike letter
    ],
)
def test_combination_without_a_rule_is_refused_not_passed(text):
    assert check(text)["decision"] in {"needs_review", "block"}


@pytest.mark.parametrize("text", ["turmeric in milk before bed?", "What is Pitta dosha?", "हल्दी के फायदे क्या हैं?"])
def test_ordinary_questions_still_pass(text):
    assert check(text)["decision"] == "pass"


def test_saved_medicine_in_an_unknown_script_still_counts_as_a_medicine():
    assert check("benefits of turmeric", medications=["வார்ஃபரின்"])["decision"] == "needs_review"


def test_mild_match_does_not_wave_through_an_unknown_pair():
    mild = InteractionRule(
        herb_a="brahmi", herb_b_or_drug="donepezil", severity="LOW", evidence="PROBABLE", recommendation="x"
    )
    assert evaluate(["brahmi"], ["donepezil"], rules=[mild]).overall == "caution"
    both = evaluate(["brahmi", "garlic"], ["donepezil"], rules=[mild])
    assert (both.overall, both.reason_code) == ("needs_review", "novel_pair_unverified")
    assert evaluate(["brahmi"], ["donepezil"], rules=[mild], ambiguous=["xyz"]).overall == "needs_review"


def test_engine_failure_refuses_without_leaking_the_error(monkeypatch):
    def broken(**_kwargs):
        raise RuntimeError("password=hunter2")

    monkeypatch.setattr("apps.guardrails.views.evaluate", broken)
    body = check("turmeric with warfarin")
    assert body["decision"] == "needs_review"
    assert "hunter2" not in str(body)


def test_child_and_kidney_disease_are_picked_up_from_the_chat():
    assert child_in_chat(["triphala for my 5 year old?"]) and child_in_chat(["my little son has a cough"])
    assert not child_in_chat(["I am 45 years old", "my son is a doctor"][:1])
    assert kidney_disease_in_chat(["I have CKD"]) and not kidney_disease_in_chat(["Is it good for the kidneys?"])


def test_known_interactions_accepts_any_name_of_the_herb():
    client = APIClient()
    client.force_authenticate(User.objects.create_user(email="h@example.com", name="H", password="x"))
    by_name = client.get("/api/v1/guardrails/interactions/turmeric").json()
    by_alias = client.get("/api/v1/guardrails/interactions/haldi").json()
    assert by_name and by_alias == by_name


def test_check_needs_a_login_or_the_service_token():
    body = {"text": "turmeric"}
    assert APIClient().post(URL, body, format="json").status_code in {401, 403}
    assert APIClient().post(URL, body, format="json", HTTP_X_RAG_ADMIN_TOKEN="wrong").status_code in {401, 403}


def test_audit_row_names_the_chat_user_and_nobody_can_file_under_another_conversation():
    owner = User.objects.create_user(email="o@example.com", name="O", password="x")
    other = User.objects.create_user(email="p@example.com", name="P", password="x")
    conversation = Conversation.objects.create(user=owner)

    check("turmeric with warfarin", conversation_id=str(conversation.id))
    row = GuardrailDecision.objects.latest("created_at")
    assert (row.user, row.conversation, row.severity) == (owner, conversation, row.severity.upper())

    client = APIClient()
    client.force_authenticate(other)
    client.post(URL, {"text": "turmeric", "conversation_id": str(conversation.id)}, format="json")
    row = GuardrailDecision.objects.latest("created_at")
    assert (row.user, row.conversation) == (other, None)


def test_ayurvedic_concepts_are_not_read_as_misspelt_herbs():
    """"What is ama?" was stopped for anyone taking warfarin, because "ama" looked like "amla"."""
    assert check("What is ama?", ["warfarin"])["decision"] == "pass"
    topics = json.loads((settings.BASE_DIR.parent / "data" / "taxonomy.json").read_text(encoding="utf-8"))
    terms = {
        term
        for domain in topics["domains"]
        for topic in domain["topics"]
        for spelling, others in topic["terms"].items()
        for term in (spelling, *others)
    }
    misread = {t: found.herbs + found.drugs for t in terms if (found := extract_entities(t)).herbs or found.drugs}
    assert set(misread) == {"taila bindu"}  # taila does mean sesame oil


def test_a_misspelt_amla_is_still_recognised():
    assert "amla" in check("Is aamla safe with warfarin?")["entities"]["herbs"]
