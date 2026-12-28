"""Journal articles: only ones that may be reused and can be read get in, without trial protocols."""

import json

import pytest

from app.ingestion import pmc

META = {
    "pmcid": "PMC1", "doi": "10.1/x", "title": "T", "citation": "Ayu. 2012 Jul;33(3):337.", "license_code": "CC BY-NC-SA",
    "is_retracted": False,
}
TEXT = "Agni is the digestive fire of the body. " * 50


def xml(body=f"<sec><title>Introduction</title><p>{TEXT}</p></sec>", kind="review-article", title="Concept of Agni"):
    return (
        f'<article article-type="{kind}"><front><article-meta><title-group><article-title>{title}</article-title>'
        '</title-group><contrib-group><contrib contrib-type="author"><name><surname>Rao</surname>'
        "<given-names>A.</given-names></name></contrib></contrib-group><abstract><p>Short summary.</p></abstract>"
        f"</article-meta></front><body>{body}</body></article>"
    ).encode()


def test_article_becomes_a_chapter_with_its_own_citation():
    title, text, info = pmc.article(xml(), META, "review")
    assert title == "Concept of Agni (Ayu, 2012)"
    assert "Short summary." in text and "## Introduction" in text
    assert info["url"] == "https://pmc.ncbi.nlm.nih.gov/articles/PMC1/"
    assert info["license"] == "CC BY-NC-SA" and info["authors"] == ["A. Rao"]


@pytest.mark.parametrize(
    "meta, source, reason",
    [
        ({"license_code": "CC BY-NC-ND"}, xml(), "licence"),
        ({"license_code": "TDM"}, xml(), "licence"),
        ({"license_code": None}, xml(), "licence"),
        ({"is_retracted": True}, xml(), "retracted"),
        ({}, xml(kind="retraction"), "retraction"),
        ({}, xml("<p>Too short.</p>"), "words"),
        ({}, xml(f"<p>{TEXT}{'thedietduringthisphaseenablesthis ' * 5}</p>"), "badly scanned"),
    ],
)
def test_unusable_articles_are_refused(meta, source, reason):
    with pytest.raises(pmc.Unusable, match=reason):
        pmc.article(source, META | meta, "review")


def test_clinical_studies_lose_their_treatment_protocol():
    body = (
        f"<sec><title>Introduction</title><p>{TEXT}</p></sec>"
        "<sec><title>Materials and Methods</title><p>Patients took 5 g twice daily.</p></sec>"
        "<sec><title>Discussion</title><p>The study was small.</p></sec>"
    )
    text = pmc.article(xml(body), META, "clinical")[1]
    assert "5 g" not in text and "The study was small." in text


def test_references_and_tables_are_left_out():
    body = f'<p>{TEXT}It is said so.[<xref>1</xref>,<xref>2</xref>]</p><table-wrap><p>Table junk</p></table-wrap>'
    text = pmc.article(xml(body), META, "review")[1]
    assert "It is said so." in text and "[" not in text and "Table junk" not in text


def test_shouted_titles_are_made_readable():
    assert pmc.tidy_title("THE ORIGIN OF YOGIC CLEANSINGS") == "The Origin of Yogic Cleansings"
    assert pmc.tidy_title("Critical appraisal of Srotas") == "Critical appraisal of Srotas"


def test_a_failed_download_leaves_the_corpus_alone(tmp_path, monkeypatch):
    (tmp_path / "articles.json").write_text(json.dumps({"articles": [{"pmcid": "PMC1", "kind": "review"}]}))
    (tmp_path / "source.md").write_text("old")

    def fail(http, pmcid):
        raise pmc.httpx.ConnectError("down")

    monkeypatch.setattr(pmc, "fetch", fail)
    with pytest.raises(pmc.httpx.ConnectError):
        pmc.build(tmp_path)
    assert (tmp_path / "source.md").read_text() == "old"
