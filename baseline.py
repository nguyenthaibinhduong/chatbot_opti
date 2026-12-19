"""Offline BM25 baseline on article text. No LLM, vector store, or expected IDs in ranking."""

import csv
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

from evaluate import CASES, ROOT, catalog

STOP = {
    "a",
    "an",
    "the",
    "what",
    "which",
    "whose",
    "for",
    "to",
    "on",
    "from",
    "if",
    "with",
    "of",
    "or",
    "and",
    "can",
    "do",
    "i",
    "is",
    "in",
    "my",
    "how",
    "me",
    "as",
    "it",
    "this",
    "that",
    "all",
    "would",
    "at",
    "does",
    "are",
    "use",
    "should",
    "you",
    "have",
    "only",
    "whole",
    "why",
    "there",
}


def terms(text):
    text = re.sub(r"https?://\S+|Article URL:", " ", text)
    return [w for w in re.findall(r"\w+", text.lower()) if w not in STOP]


def index(paths, *, tokenize=terms, title_boost=0):
    titles = {}
    docs = {}
    df = Counter()
    for aid, path in paths.items():
        title, _, body = path.read_text(encoding="utf8").partition("\n")
        titles[aid] = set(tokenize(title))
        counts = Counter(tokenize((title + " ") * 3 + body))
        docs[aid] = counts
        df.update(counts.keys())
    avg = sum(d.total() for d in docs.values()) / max(1, len(docs)) or 1
    idf = {w: math.log(1 + (len(docs) - n + 0.5) / (n + 0.5)) for w, n in df.items()}

    def rank(query):
        words = sorted(set(tokenize(query)))

        def score(aid):
            d = docs[aid]
            scale = 1.2 * (0.25 + 0.75 * d.total() / avg)
            return sum(
                idf[w]
                * ((d[w] * 2.2) / (d[w] + scale) + title_boost * (w in titles[aid]))
                for w in words
                if w in d
            )

        scores = {key: score(key) for key in docs}
        return sorted(
            (k for k in docs if scores[k] > 0), key=lambda k: (-scores[k], k)
        )[:5]

    return rank


def main():
    corpus = Path("data/en-us")
    pilot = (ROOT / "resources/pilot.txt").read_text().split()
    all_en = list(catalog())
    cases = {c["id"]: c for c in CASES}
    Path("runs").mkdir(exist_ok=True)
    with Path("runs/baseline.csv").open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "corpus",
                "id",
                "top_1",
                "hit_at_5",
                "first_relevant_rank",
                "retrieved_ids",
                "expected_any_id",
            ]
        )
        log = {}
        for mode, ids in [("pilot", pilot), ("full", all_en)]:
            paths = {i: corpus / (i + ".md") for i in ids}
            rank = index(paths)
            ranks = []
            for c in CASES:
                if not c["expected_any_id"]:
                    continue
                query = c["question"]
                if c["after"]:
                    query = cases[c["after"]]["question"] + " " + query
                output = rank(query)
                pos = next(
                    (
                        i
                        for i, aid in enumerate(output, 1)
                        if aid in c["expected_any_id"]
                    ),
                    None,
                )
                ranks.append(pos)
                writer.writerow(
                    [
                        mode,
                        c["id"],
                        pos == 1,
                        bool(pos),
                        pos,
                        " ".join(output),
                        " ".join(c["expected_any_id"]),
                    ]
                )
            log[mode] = {
                "articles": len(ids),
                "cases": len(ranks),
                "top_1": ranks.count(1),
                "hit_at_5": sum(bool(x) for x in ranks),
                "mrr_at_5": round(sum(1 / x for x in ranks if x) / len(ranks), 4),
                "corpus_hash": hashlib.sha256(
                    b"".join(paths[i].read_bytes() for i in sorted(paths))
                ).hexdigest(),
            }
    print(json.dumps(log, indent=2))
    Path("runs/baseline.json").write_text(json.dumps(log, indent=2) + "\n")


if __name__ == "__main__":
    main()
