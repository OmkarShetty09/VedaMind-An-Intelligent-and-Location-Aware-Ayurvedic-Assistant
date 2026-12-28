"""Topics: found in any spelling, and turned into the names the texts use."""

import pytest

from app.core.taxonomy import search_names, topics, topics_of


@pytest.mark.parametrize(
    "question, name",
    [
        ("ದಿನಚರ್ಯ ಎಂದರೇನು?", "dinacharya"),
        ("वात दोष क्या है?", "vata"),
        ("ಸಂಪ್ರಾಪ್ತಿಯ ಅರ್ಥವೇನು?", "samprapti"),  # with a case ending
        ("what is my prakruti", "prakriti"),
        ("What is Prakṛti?", "prakriti"),
    ],
)
def test_other_spellings_become_the_name_in_the_texts(question, name):
    assert name in search_names(question)


@pytest.mark.parametrize("question", ["What is the capital of Australia?", "Tell me about dinacharya", "I am a man"])
def test_nothing_is_added_without_need(question):
    assert search_names(question) == []


def test_a_passing_mention_does_not_make_a_topic():
    label = {t.id: t.label for t in topics()}
    found = {label[i] for i in topics_of("Agni digests food. When agni is weak, ama builds up.", "Digestion")}
    assert "Agni" in found and "Ama" not in found


def test_every_topic_has_a_unique_id():
    ids = [t.id for t in topics()]
    assert len(ids) == len(set(ids))
