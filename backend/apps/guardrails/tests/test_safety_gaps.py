"""The four ways an unsafe herb-medicine pair used to get through the check.

1. a medicine the user named in the chat but never saved on their profile
2. a herb the assistant brought up in its answer, which was never checked at all
3. a herb the name vocabulary did not know, so the question looked herb-free
4. a database that was migrated but never seeded, leaving no rules to check against
"""

import pytest
from django.conf import settings
from django.core.management import call_command
from rest_framework.test import APIClient

from apps.guardrails.cautions import herbs_to_avoid
from apps.guardrails.chat_disclosures import medications_in_chat, pregnancy_in_chat
from apps.guardrails.drug_lexicon import get_default_lexicon
from apps.guardrails.models import InteractionRule

pytestmark = pytest.mark.django_db


def check(text, *, medications=(), mentioned=(), conditions=(), text_is_answer=False):
    body = {
        "text": text,
        "context": {
            "medications": list(medications),
            "mentioned_medications": list(mentioned),
            "conditions": list(conditions),
        },
    }
    if text_is_answer:
        body["text_is_answer"] = True
    response = APIClient().post(
        "/api/v1/guardrails/check", body, format="json", HTTP_X_RAG_ADMIN_TOKEN=settings.RAG_ADMIN_TOKEN
    )
    assert response.status_code == 200, response.content
    return response.json()


class TestRulesetIsLoaded:
    """Gap 4: an unseeded database used to pass every herb-drug question."""

    def test_migrating_loads_the_shipped_ruleset(self):
        # No call_command("seed_demo_data") here: migration guardrails/0003 must have loaded these.
        assert InteractionRule.objects.filter(active=True).exists()
        assert check("Can I take turmeric with warfarin?")["decision"] == "block"

    def test_an_empty_ruleset_refuses_instead_of_passing(self):
        InteractionRule.objects.update(active=False)
        body = check("Can I take turmeric with warfarin?")
        assert body["decision"] == "needs_review"
        assert body["reason_code"] == "ruleset_not_loaded"


class TestMedicinesNamedInChat:
    """Gap 1: "I take warfarin" in an earlier turn is a declaration, not small talk."""

    @pytest.fixture(autouse=True)
    def _seed(self):
        call_command("seed_demo_data")

    def test_a_medicine_from_an_earlier_turn_is_checked(self):
        assert check("Is turmeric good for joint pain?")["decision"] == "pass"
        assert check("Is turmeric good for joint pain?", mentioned=["warfarin"])["decision"] == "block"

    def test_medicines_are_read_from_the_users_own_turns(self):
        assert medications_in_chat(["I take warfarin 5mg", "is turmeric good for joints?"]) == ["warfarin"]
        assert medications_in_chat(["can I take ginger with warfarin?"]) == ["warfarin"]
        assert medications_in_chat(["Thyronorm 50 mcg every morning"]) == ["levothyroxine"]
        assert medications_in_chat(["what is triphala good for?"]) == []

    @pytest.mark.parametrize(
        ("turns", "expected"),
        [
            (["I'm not on warfarin"], []),
            (["I don't take any medication"], []),
            (["I take warfarin", "actually I am not taking warfarin any more"], []),
            (["I don't take warfarin", "my doctor restarted warfarin today"], ["warfarin"]),
            # "with food" continues the clause, so this is still someone who takes it.
            (["I don't take warfarin with food"], ["warfarin"]),
        ],
    )
    def test_the_user_can_say_they_do_not_take_something(self, turns, expected):
        assert medications_in_chat(turns) == expected

    @pytest.mark.parametrize(
        ("turns", "expected"),
        [
            (["I am 12 weeks pregnant"], True),
            (["is this safe while breastfeeding?"], True),
            (["I'm not pregnant"], False),
            (["no I'm not pregnant or breastfeeding"], False),
            (["what is dinacharya?"], False),
        ],
    )
    def test_pregnancy_mentioned_in_chat_sets_the_context_flag(self, turns, expected):
        assert pregnancy_in_chat(turns) is expected

    def test_a_misspelled_medicine_is_still_a_medicine(self):
        assert get_default_lexicon().resolve("warfrin") == "warfarin"
        assert get_default_lexicon().resolve("levothyroxin") == "levothyroxine"
        assert check("Can I take turmeric with warfrin?")["decision"] == "block"
        # Short names and ordinary words are matched exactly, so nothing innocent becomes a medicine.
        assert get_default_lexicon().resolve("walking") is None
        assert get_default_lexicon().resolve("morning") is None


class TestTheAnswerIsChecked:
    """Gap 2: the check used to read the question only, never the herb the answer suggested."""

    @pytest.fixture(autouse=True)
    def _seed(self):
        call_command("seed_demo_data")

    def test_a_herb_in_the_answer_is_checked_against_the_saved_medicines(self):
        answer = "Turmeric is warming and supports digestion [S1]."
        assert check(answer, text_is_answer=True)["decision"] == "pass"
        assert check(answer, medications=["warfarin 5 mg"], text_is_answer=True)["decision"] == "block"

    def test_medicines_named_in_the_answer_are_not_read_as_the_users_own(self):
        # Every answer ends with its own "avoid combining with" line; that must not look like a hit.
        answer = "Turmeric is warming [S1]. **Avoid combining with:** warfarin and NSAIDs [S2]."
        assert check(answer, text_is_answer=True)["decision"] == "pass"

    def test_the_model_is_told_which_herbs_it_must_not_suggest(self):
        avoid = herbs_to_avoid(["warfarin 5 mg", "Thyronorm 50mcg"], [])
        assert {item["herb"] for item in avoid} >= {"turmeric", "ashwagandha"}
        assert "interacts with your warfarin" in [item["because"] for item in avoid]
        assert herbs_to_avoid([], ["pregnancy"]) == [
            {"herb": "ashwagandha", "because": "not advised with pregnancy or breastfeeding"}
        ]
        assert herbs_to_avoid([], []) == []


class TestHerbVocabulary:
    """Gap 3: an unknown herb name made the question look herb-free, and a herb-free question passes."""

    @pytest.fixture(autouse=True)
    def _seed(self):
        call_command("seed_demo_data")

    @pytest.mark.parametrize(
        "text",
        [
            "Can I take garlic with warfarin?",
            "Is fenugreek safe with metformin?",
            "Can I take aloe vera with digoxin?",
            "Is cinnamon ok alongside insulin?",
        ],
    )
    def test_a_herb_with_no_rule_is_an_unverified_pair_not_a_pass(self, text):
        body = check(text)
        assert body["decision"] == "needs_review"
        assert body["reason_code"] == "novel_pair_unverified"
        assert body["entities"]["herbs"] and body["entities"]["drugs"]

    @pytest.mark.parametrize(
        "text",
        [
            "What should my morning routine look like?",
            "What herbs help with digestion?",
            "How do I balance vata in autumn?",
            "Can I eat cumin and coriander in my food every day?",
            "Is walking before breakfast good?",
            "What is the classical view on sleeping during the day?",
        ],
    )
    def test_ordinary_questions_still_pass(self, text):
        assert check(text)["decision"] == "pass"
