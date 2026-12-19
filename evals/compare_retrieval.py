"""Compare the original baseline and web retrieval on the same local corpus. No API calls."""

import json

import baseline
import evaluate
from assistant import retrieval

VI_CASES = [
    ("Màn hình bị đen thì làm sao?", "360040943374"),
    ("Tạo lịch phát các ngày trong tuần", "360016981853"),
    ("Làm sao thêm thiết bị mới?", "360016374813"),
    ("Màn hình ngoại tuyến thì sao?", "360016484473"),
    ("Muốn gán danh sách phát cho màn hình", "360016375153"),
    ("Cách xem trước màn hình?", "360035739414"),
    ("Đặt nội dung mặc định cho lịch phát", "360040943374"),
    ("Tôi muốn khôi phục danh sách phát đã xóa", "58353855836307"),
    ("Làm sao nhập mã ghép nối?", "360016374813"),
    ("Cần mở cổng tường lửa nào?", "360047275934"),
]


def measure(cases, rank, web):
    positions = {}
    questions = {c["id"]: c["question"] for c in cases}
    for case in cases:
        if not case["expected_any_id"]:
            continue
        query = case["question"]
        if case.get("after"):
            previous = questions[case["after"]]
            if web:
                query = retrieval.search_query(
                    query, [{"role": "user", "content": previous}]
                )
            else:
                query = previous + " " + query
        hits = rank(query)[:5]
        positions[case["id"]] = next(
            (i for i, aid in enumerate(hits, 1) if aid in case["expected_any_id"]), 0
        )
    ranks = list(positions.values())
    return {
        "cases": len(ranks),
        "top_1": ranks.count(1),
        "hit_at_5": sum(bool(x) for x in ranks),
        "mrr_at_5": round(sum(1 / x for x in ranks if x) / len(ranks), 4),
        "missed": [key for key, pos in positions.items() if not pos],
    }


def main():
    root = evaluate.ROOT / "data" / "en-us"
    paths = {aid: root / f"{aid}.md" for aid in evaluate.catalog()}
    if not paths or not all(path.is_file() for path in paths.values()):
        raise SystemExit("Prepare the local corpus first: python main.py --corpus full")
    vi = [
        {"id": f"VI{n:02}", "question": q, "expected_any_id": [aid]}
        for n, (q, aid) in enumerate(VI_CASES, 1)
    ]
    scores = {"articles": len(paths)}
    for name, build in (("baseline", baseline.index), ("web", retrieval.index)):
        rank = build(paths)
        scores[name] = {
            "existing": measure(evaluate.CASES, rank, name == "web"),
            "vi_examples": measure(vi, rank, name == "web"),
        }
    print(json.dumps(scores, indent=2))


if __name__ == "__main__":
    main()
