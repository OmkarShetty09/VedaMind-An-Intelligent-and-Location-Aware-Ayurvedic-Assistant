import json

import pytest

from app.ingestion import sushruta

VOLUME = """
CHAPTER XXI.

Now we shall discourse on the Chapter which investigates the nature of bodily humours (Vrana-prashna). i.
The Vdyu, Pittam and Kaphah are the three primary factors in the forma-
tion of the human body and they keep it whole when they are in their normal state.

Chap. XXI.] SUTRASTHANAM. 195

* Different reading in the text of Dallana, which the commentator does not accept at all here.

A person should take two Tolas of the powder with clarified butter each morning for a month. The deranged Vayu
is quieted by rest and by food that is warm and oily, as the wise of former ages have declared.

^ ff#x 7yQ sT^r fl{r q|T zz ~r1 b^k f#a gj^ ddW aXb

CHAPTER XXII.

Now we shall discourse on the Chapter which treats of secretions from boils (Vranasrava).
The skin, the flesh, the veins and the bones are the eight seats of ulcers in the human body, as all agree.
"""


def test_a_chapter_is_cut_out_and_repaired():
    text = sushruta.chapter_text(VOLUME, "nature of bodily humours")
    assert text.startswith("The Vayu, Pitta and Kapha are the three primary factors in the formation of")
    assert "SUTRASTHANAM" not in text and "Dallana" not in text  # page header, footnote
    assert "eight seats" not in text  # the next chapter
    assert "#" not in text  # a line the scanner could not read


def test_amounts_are_left_out_but_the_rest_of_the_paragraph_stays():
    text = sushruta.chapter_text(VOLUME, "nature of bodily humours")
    assert "Tolas" not in text and "clarified butter" not in text
    assert "quieted by rest" in text


def test_a_chapter_that_is_not_found_stops_the_build(tmp_path):
    (tmp_path / "one.txt").write_text(VOLUME, encoding="utf-8")
    chapter = {"volume": 1, "opening": "no such words", "section": "Sutrasthana", "number": 1, "title": "x"}
    selection = {"volumes": {"1": "one"}, "chapters": [chapter]}
    (tmp_path / "selection.json").write_text(json.dumps(selection), encoding="utf-8")
    with pytest.raises(ValueError, match="no such words"):
        sushruta.build(tmp_path, tmp_path)
    assert not (tmp_path / "source.md").exists()
