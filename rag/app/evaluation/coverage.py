"""Which topics of data/taxonomy.json the indexed knowledge base covers, and how well.

    python -m app.evaluation.coverage

A topic counts as thin with fewer than three separate documents: too few to compare what they say.
"""

from collections import defaultdict

from app.core.taxonomy import topics
from app.retrieval.deps_store import get_store

THIN = 3


def coverage_by_topic(rows: list[tuple[dict]]) -> dict[str, dict]:
    """rows: the metadata of every stored passage. Returns {topic id: {"passages": n, "documents": n, "sources": [...]}}."""
    passages, documents, sources = defaultdict(int), defaultdict(set), defaultdict(set)
    for (meta,) in rows:
        for topic in meta.get("topics", []):
            passages[topic] += 1
            documents[topic].add((meta["source"], meta.get("chapter", "")))
            sources[topic].add(meta["source"])
    return {
        t.id: {"passages": passages[t.id], "documents": len(documents[t.id]), "sources": sorted(sources[t.id])}
        for t in topics()
    }


if __name__ == "__main__":
    found = coverage_by_topic(get_store().all_metadata())
    domain = None
    for topic in topics():
        if topic.domain != domain:
            domain = topic.domain
            print(f"\n{domain}")
        row = found[topic.id]
        mark = "  THIN" if row["documents"] < THIN else ""
        print(f"  {topic.id:5} {topic.label:40} {row['passages']:5} passages {row['documents']:4} documents{mark}")
