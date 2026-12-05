"""Check the archived run and print the figures used in the report."""
import csv
import json
import math
from collections import Counter, defaultdict
from itertools import product
from statistics import median

from generate import LEVELS, PAIR_COUNT, ROOT, SEEDS, grid, input_hashes, radius


def load(name):
    return json.loads((ROOT / f"{name}.json").read_text(encoding="utf-8"))


def rows(name):
    with (ROOT / f"{name}.csv").open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def check_inputs():
    frozen, audit = load("frozen_inputs"), load("audit")
    assert frozen["input_hashes"] == audit["input_hashes"] == input_hashes()
    plans, attempts = load("pairs"), load("attempts")
    assert [(p["seed"], p["pct"], p["pair"]) for p in plans] == list(product(SEEDS, LEVELS, range(1, PAIR_COUNT + 1)))
    assert len({p["pair_seed"] for p in plans}) == len(plans) == frozen["planned"]
    formed = [p for p in plans if p["status"] == "formed"]
    assert len(formed) == frozen["formed"]
    maps = {seed: load(f"map_{seed}") for seed in SEEDS}
    signatures = defaultdict(set)
    print("Attempts by outcome:", dict(Counter(a["reason"] for a in attempts)))
    for pair in formed:
        seed, pct = pair["seed"], pair["pct"]
        board, nearest = (maps[seed][key] for key in ("board", "nearest"))
        signature = tuple(pair["C"]), tuple(pair["S"])
        assert signature not in signatures[seed, pct]
        signatures[seed, pct].add(signature)
        c, s = signature
        assert c != s
        ratio = radius(c) / radius(s)
        assert math.isclose(ratio, pair["ratio"], rel_tol=0.0, abs_tol=1e-12)
        assert max(ratio, pair["ratio"]) <= 0.65
        for batch in (c, s):
            assert tuple(sorted(set(batch))) == batch and len(batch) == 100 * pct
            assert all(0 <= u < len(board) and u not in (grid.start, grid.goal) for u in batch)
            assert sum(board[u] for u in batch) == 50 * pct
        assert Counter((board[u], nearest[u][0]) for u in c) == Counter((board[u], nearest[u][0]) for u in s)
    return formed


def answer_key(row):
    return int(row["pair_seed"]), row["package"], row["algorithm"]


def check_answers(formed):
    measured, diagnostic = rows("measurements"), rows("diagnostics")
    expected = []
    for pair in formed:
        for repeat in (1, 2):
            forward = (pair["pair"] + repeat) % 2 == 0
            packages = "CS" if forward else "SC"
            algorithms = ("DStarLite", "AStar") if forward else ("AStar", "DStarLite")
            expected.extend((pair["pair_seed"], pkg, alg, repeat) for pkg, alg in product(packages, algorithms))
    assert [(*answer_key(row), int(row["repeat"])) for row in measured] == expected
    assert [answer_key(row) for row in diagnostic] == [key[:-1] for key in expected if key[-1] == 1]
    identities = {answer_key(row): row for row in diagnostic}
    fields = ("seed", "pct", "pair", "board_hash", "initial_search_hash", "bfs_cost", "no_path", "answer_hash")
    for row in measured:
        check = identities[answer_key(row)]
        assert int(row["ns"]) > 0 and all(row[name] == check[name] for name in fields)
    print(f"Verified {len(formed)} pairs, {len(measured)} measured and {len(diagnostic)} diagnostic answers")
    return diagnostic


def report_stats(formed, diagnostic):
    for name in ("summary", "repeat_checks"):
        for row in rows(name):
            print(name, row)
    by_map = rows("maps")
    thirds = rows("thirds")
    for pct in LEVELS:
        pairs = [p for p in formed if p["pct"] == pct]
        effects = [r for r in by_map if int(r["pct"]) == pct and r["subset"] == "all" and r["delta"]]
        deltas = [float(r["delta"]) for r in effects]
        print(f"Level {pct}%: min/median/max geometry {min(p['ratio'] for p in pairs):.6f} / {median(p['ratio'] for p in pairs):.6f} / {max(p['ratio'] for p in pairs):.6f}")
        print(f"Level {pct}%: negative map deltas {sum(d < 0 for d in deltas)}/{len(deltas)}, range [{min(deltas):.6f}, {max(deltas):.6f}]")
        for subset in ("all", "both_path"):
            selected = [r for r in by_map if int(r["pct"]) == pct and r["subset"] == subset and r["delta"]]
            print(subset, "pairs and medians C/S", sum(int(r["pairs"]) for r in selected), *(median(float(r[k]) for r in selected) for k in "CS"))
        for change in ("open", "close"):
            selected = {(int(r["seed"]), r["package"]): r for r in thirds if int(r["pct"]) == pct and r["change"] == change}
            totals = defaultdict(list)
            disparities = []
            for name in ("first", "middle", "last"):
                for pkg in "CS":
                    totals[pkg].append(sum(int(selected[seed, pkg][name]) for seed in SEEDS))
                for seed in SEEDS:
                    c, s = (selected[seed, pkg] for pkg in "CS")
                    size = sum(int(c[key]) for key in ("first", "middle", "last"))
                    if size:
                        disparities.append((abs(int(c[name]) - int(s[name])) / size, seed, name, int(c[name]) / size, int(s[name]) / size))
            print(change, dict(totals), "largest gap (abs,seed,third,C,S)", max(disparities))
        for pkg in "CS":
            for alg in ("DStarLite", "AStar"):
                selected = [r for r in diagnostic if int(r["pct"]) == pct and r["package"] == pkg and r["algorithm"] == alg]
                print(pkg, alg, "no path", sum(int(r["no_path"]) for r in selected),
                      {k: median(int(r[k]) for r in selected) for k in ("affected", "updates", "push", "pop", "stale", "apply_ns", "local_ns", "search_ns", "restore_ns")})


if __name__ == "__main__":
    pairs = check_inputs()
    report_stats(pairs, check_answers(pairs))
