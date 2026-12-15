"""교체 행렬 테스트: 후보 수 한도 안의 모든 크기·N에서 중복 없음과 고른 횟수, 한도·N 오류, CLI."""

import json
from collections import Counter

import pytest

from studio import matrix


def candidates(c, p, b):
    sizes = {"character": c, "product": p, "background": b}
    return {k: [f"{k[0]}{i}" for i in range(m)] for k, m in sizes.items() if m}


def test_every_size_unique_and_even():
    for c in range(4):
        for p in range(6):
            for b in range(7):
                cand = candidates(c, p, b)
                if not cand:
                    continue
                total = max(c, 1) * max(p, 1) * max(b, 1)
                rows = matrix.sample(cand, total, seed=c + p + b)
                for n in range(1, total + 1):
                    head = matrix.sample(cand, n, seed=c + p + b)
                    assert head == rows[:n]
                    assert len({tuple(r.values()) for r in head}) == n
                    for slot, values in cand.items():
                        count = Counter(r[slot] for r in head)
                        spread = [count[v] for v in values]
                        assert max(spread) - min(spread) <= 1, (c, p, b, n, slot, spread)


def test_seed_changes_order_only():
    cand = candidates(3, 5, 6)
    a, b = matrix.sample(cand, 20, seed=0), matrix.sample(cand, 20, seed=1)
    assert a != b
    assert {tuple(r.values()) for r in matrix.sample(cand, 90, 0)} == {tuple(r.values()) for r in matrix.sample(cand, 90, 1)}


@pytest.mark.parametrize("cand,n,message", [
    (candidates(4, 1, 1), 1, "character 후보 4개"),
    (candidates(1, 6, 1), 1, "product 후보 6개"),
    (candidates(1, 1, 7), 1, "background 후보 7개"),
    ({"product": ["p", "p"]}, 1, "중복"),
    ({"music": ["m"]}, 1, "모르는 슬롯"),
    (candidates(2, 2, 0), 5, "n은 1~4"),
    (candidates(2, 2, 0), 0, "n은 1~4"),
    ({}, 1, "슬롯이 없다"),
])
def test_rejects(cand, n, message):
    with pytest.raises(ValueError, match=message):
        matrix.sample(cand, n)


def test_cli_writes_file(tmp_path):
    src = tmp_path / "cand.json"
    src.write_text(json.dumps(candidates(3, 5, 6)), encoding="utf-8")
    out = tmp_path / "m.json"
    assert matrix.main([str(src), "--n", "20", "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert len(data["rows"]) == 20 and data["n"] == 20 and data["seed"] == 0
