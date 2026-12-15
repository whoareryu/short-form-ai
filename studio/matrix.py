"""교체 행렬(로드맵 2A, 4장 3단계): 슬롯마다 후보(캐릭터 ≤ 3, 제품 ≤ 5, 배경 ≤ 6)를 받아 조합 N개를 뽑는다.

전체 곱을 다 만들지 않는다. 각 값이 고르게 나오고(슬롯마다 값별 횟수 차이 ≤ 1) 같은 조합이 두 번 나오지 않게 뽑는다.
후보가 없는 슬롯은 빼고 조합한다(예: 캐릭터 없는 제품 영상).

    worker/.venv/bin/python -m studio.matrix <후보.json> --n 20 [--seed 0] [--out 행렬.json]

후보.json: {"character": ["ch-mina"], "product": ["p-001", "p-002"], "background": ["bg-office", "bg-kitchen"]}
"""

import argparse
import json
import math
import random
import sys
from pathlib import Path

LIMITS = {"character": 3, "product": 5, "background": 6}


def limit_problems(candidates: dict[str, list[str]]) -> list[str]:
    out = [f"모르는 슬롯 {k}" for k in candidates if k not in LIMITS]
    for slot, values in candidates.items():
        if slot in LIMITS and len(values) > LIMITS[slot]:
            out.append(f"{slot} 후보 {len(values)}개(최대 {LIMITS[slot]})")
        if len(set(values)) != len(values):
            out.append(f"{slot} 후보 중복")
    return out


def order(sizes: list[int]) -> list[tuple[int, ...]]:
    """크기가 sizes인 격자의 모든 칸을 나열한다. 어느 앞부분을 잘라도 칸마다(슬롯마다) 값별 횟수 차이가 1 이하다.

    두 슬롯(크기 a, b, L = 최소공배수)이면 t번째 = (t mod a, (t + t // L) mod b). L개씩 끊은 묶음 안에서는 중국인의
    나머지 정리로 조합이 겹치지 않고, 묶음마다 둘째 값을 한 칸씩 밀어(묶음 수 = 최대공약수) 앞 묶음과도 겹치지 않는다.
    t가 이어지면 값도 차례로 돌아 앞부분이 늘 고르다. 슬롯이 셋 이상이면 앞 슬롯들의 나열을 한 슬롯처럼 써서 되풀이한다.
    """
    seq: list[tuple[int, ...]] = [()]
    for b in sizes:
        a = len(seq)
        lcm = a * b // math.gcd(a, b)
        seq = [seq[t % a] + ((t + t // lcm) % b,) for t in range(a * b)]
    return seq


def sample(candidates: dict[str, list[str]], n: int, seed: int = 0) -> list[dict[str, str]]:
    """조합 n개(order의 앞 n개). seed는 슬롯마다 값의 순서만 섞는다(고른 정도·중복 없음은 그대로)."""
    found = limit_problems(candidates)
    if found:
        raise ValueError("; ".join(found))
    slots = [s for s in LIMITS if candidates.get(s)]
    if not slots:
        raise ValueError("후보가 있는 슬롯이 없다")
    rng = random.Random(seed)
    values = {s: rng.sample(candidates[s], len(candidates[s])) for s in slots}
    grid = order([len(values[s]) for s in slots])
    if not 1 <= n <= len(grid):
        raise ValueError(f"n은 1~{len(grid)}(조합 전체 수)이어야 한다: {n}")
    return [{s: values[s][i] for s, i in zip(slots, idx)} for idx in grid[:n]]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="슬롯 후보로 교체 행렬 N개를 뽑는다")
    parser.add_argument("candidates", type=Path)
    parser.add_argument("--n", type=int, required=True)
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    candidates = json.loads(args.candidates.read_text(encoding="utf-8"))
    result = {"candidates": candidates, "n": args.n, "seed": args.seed, "rows": sample(candidates, args.n, args.seed)}
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(text, encoding="utf-8")
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main())
