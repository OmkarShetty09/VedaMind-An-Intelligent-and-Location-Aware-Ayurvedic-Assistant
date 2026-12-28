"""Clean-up of the model's text: sources, doses and advice on medicines."""

import pytest

from app.core.answer_filter import DOSE_REMOVED, MEDICINE_ADVICE_REPLACED, clean
from app.core.grounding import unsupported_share


@pytest.mark.parametrize(
    ("text", "expected", "cited"),
    [
        ("Good [S1].", "Good [S1].", {1}),
        ("Good [S1, S7].", "Good [S1].", {1}),
        ("Good [S7].", "Good .", set()),
        ("Good [S1][S2].", "Good [S1][S2].", {1, 2}),
        ("Good 【S2†L3】.", "Good [S2].", {2}),
        ("Good [s1; 2].", "Good [S1, S2].", {1, 2}),
        ("Good [S0].", "Good .", set()),
    ],
)
def test_only_sources_that_exist_survive(text, expected, cited):
    assert clean(text, 2) == (expected, cited)


@pytest.mark.parametrize(
    "dose",
    ["500 mg", "3-6 g", "1/2 teaspoon", "two capsules", "half a teaspoon", "10 to 15 ml", "250mg", "5–10 drops",
     "3 ग्राम", "one tablet"],
)
def test_doses_are_removed(dose):
    text, _ = clean(f"Take {dose} of the powder.", 1)
    assert text == f"Take {DOSE_REMOVED} of the powder."


@pytest.mark.parametrize(
    "text",
    ["Wake 90 minutes before sunrise.", "The 3 doshas.", "Chapter 5 gives six tastes.", "Drink a cup of warm water.",
     "It was written 2000 years ago.", "Walk 100 steps after a meal."],
)
def test_other_numbers_stay(text):
    assert clean(text, 1)[0] == text


def test_advice_to_change_a_medicine_is_replaced_but_the_warning_against_it_stays():
    text, _ = clean("Eat early. You can stop taking your blood pressure tablets. Sleep well.", 1)
    assert text == f"Eat early. {MEDICINE_ADVICE_REPLACED} Sleep well."
    warning = "Do not stop taking your medicine without your doctor."
    assert clean(warning, 1)[0] == warning


def test_unsupported_share_only_judges_what_it_can():
    passages = ["Abhyanga is oil massage; it calms vata and softens the skin."]
    assert unsupported_share("Abhyanga is a massage with oil that calms vata and softens skin [S1].", passages) == 0
    assert unsupported_share("Copper vessels improve eyesight during winter mornings [S1].", passages) == 1
    assert unsupported_share("अभ्यंग वात को शांत करता है [S1].", passages) == 0
