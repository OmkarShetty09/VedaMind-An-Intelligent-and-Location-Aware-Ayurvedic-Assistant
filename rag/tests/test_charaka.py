import pytest

from app.ingestion import charaka

FILLER = "The body, the mind and the self support one another like the legs of a tripod. " * 25
PAGE = f"""<html><body><div id="toc" class="toc"><ul><li>1 Contents entry</li></ul></div>
<h2>Introduction</h2><p>Written by the editors.</p>
<h2>Sanskrit Text, Transliteration and English Translation</h2>
<h3>Definition of Nidana</h3>
<div class="mw-collapsible"><p>तत्र निदानं कारणम्||७||</p><div class="mw-collapsible-content"><p>tatra nidānaṁ<br/> kāraṇam</p></div></div>
<p><a href="/x">Nidana</a> is the cause of a disease.<sup class="reference"><a>[12]</a></sup> [7]</p>
<ul><li>Unsuitable contact of the senses. [8-9]</li></ul>
<p>Take two tolas of the powder daily. Rest quietens Vata.</p><p>{FILLER}</p>
<h2>Tattva Vimarsha (Fundamental principles)</h2><p>A cause can be near or remote.</p>
<h2>Vidhi Vimarsha (Applied Inferences)</h2><p>Commentary that is left out.</p>
<a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">licence</a></body></html>"""


def test_translation_and_principles_are_kept():
    text = charaka.chapter_text(PAGE)
    assert text.startswith("## Definition of Nidana\n\nNidana is the cause of a disease. (verse 7)")
    assert "- Unsuitable contact of the senses. (verse 8-9)" in text
    assert "A cause can be near or remote." in text
    for left_out in ("Contents entry", "Written by the editors", "निदानं", "nidānaṁ", "[12]", "Commentary", "tolas"):
        assert left_out not in text
    assert "Rest quietens Vata." in text


def test_a_page_without_the_licence_or_translation_is_refused():
    with pytest.raises(ValueError, match="licence"):
        charaka.chapter_text(PAGE.replace("by-nc-sa", "by-nd"))
    with pytest.raises(ValueError, match="no translation"):
        charaka.chapter_text(PAGE.replace("Sanskrit Text, Transliteration and English Translation", "Notes"))


def test_a_treatment_chapter_is_kept_only_up_to_its_treatments():
    page = PAGE.replace("<h2>Tattva Vimarsha (Fundamental principles)</h2>", "<h3>Management of fever</h3>")
    text = charaka.chapter_text(page, "Management of")
    assert "Nidana is the cause" in text and "A cause can be near" not in text and "Management" not in text
    with pytest.raises(ValueError, match="no heading starts with"):
        charaka.chapter_text(PAGE, "Management of")
