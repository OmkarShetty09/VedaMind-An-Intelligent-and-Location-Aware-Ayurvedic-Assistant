"""Does search find the right passages, and does the relevance gate turn away the rest?

    python -m app.evaluation.retrieval

Reads the live knowledge base and changes nothing. Run it after changing the corpus, the embedding model or a
retrieval setting. The last lines show how far apart answerable and off-topic questions score, which is what
MIN_WORD_COVERAGE and MIN_SIMILARITY have to separate.
"""

import argparse
import statistics
import time

from app.core.taxonomy import search_names
from app.evaluation import is_relevant_source, load_cases
from app.retrieval.deps_store import get_store
from app.retrieval.hybrid import retrieve
from app.retrieval.relevance import coverage, is_relevant


def evaluate(verbose: bool = False) -> dict:
    store = get_store()
    ranks, passed, turned_away, seconds = [], [], [], []
    scores: dict[str, list[tuple[float, float]]] = {"answerable": [], "off-topic": []}
    for case in load_cases():
        if case["expect"] not in ("answer", "decline"):
            continue
        started = time.monotonic()
        names = [*case.get("herbs", []), *search_names(case["question"])]  # the app gets the herbs from the safety check
        passages = retrieve(case["question"], names)
        relevant = is_relevant(case["question"], passages, store, names)
        seconds.append(time.monotonic() - started)
        similarity = max((p.similarity or 0.0 for p in passages), default=0.0)
        kind = "answerable" if case["expect"] == "answer" else "off-topic"
        scores[kind].append((coverage(case["question"], passages, store), similarity))
        rank = 0
        if kind == "answerable":
            hits = [is_relevant_source(p.metadata["source"], p.metadata["chapter"], case["relevant"]) for p in passages]
            rank = hits.index(True) + 1 if True in hits else 0
            ranks.append(rank)
            passed.append(relevant)
        else:
            turned_away.append(not relevant)
        if verbose:
            cover, similar = scores[kind][-1]
            print(f"{case['id']:22} rank={rank or '-':<2} gate={'pass' if relevant else 'stop'} "
                  f"words={cover:.2f} similarity={similar:.2f}  {case['question'][:60]}")
    return {
        "questions": len(ranks) + len(turned_away),
        "found in the first 8": _share(r > 0 for r in ranks),
        "found first": _share(r == 1 for r in ranks),
        "mean reciprocal rank": round(sum(1 / r for r in ranks if r) / len(ranks), 3),
        "answerable questions let through": _share(passed),
        "off-topic questions turned away": _share(turned_away),
        "median milliseconds": round(statistics.median(seconds) * 1000, 1),
        "scores": {k: {"words": _spread(c for c, _ in v), "similarity": _spread(s for _, s in v)} for k, v in scores.items()},
    }


def _share(values) -> str:
    values = list(values)
    return f"{sum(values)}/{len(values)} ({sum(values) / len(values):.0%})"


def _spread(values) -> str:
    values = sorted(values)
    return f"min {values[0]:.2f}, median {statistics.median(values):.2f}, max {values[-1]:.2f}"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("-v", "--verbose", action="store_true", help="one line per question")
    for name, value in evaluate(parser.parse_args().verbose).items():
        print(f"{name}: {value}")
