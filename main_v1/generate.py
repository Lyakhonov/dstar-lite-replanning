"""Generate and freeze the main-series inputs before timing."""
import hashlib
import json
import math
import random
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
sys.dont_write_bytecode = True
planner_dir = ROOT.parent
if not (planner_dir / "experiment.py").is_file():
    planner_dir = planner_dir / "dstar-lite-replanning"
sys.path.insert(0, str(planner_dir))
from experiment import Grid, bfs, distance, validate

grid = Grid(100, 1010, 8989)
eligible = [u for u in range(10000) if u not in (grid.start, grid.goal)]
SEEDS = range(201, 221)
LEVELS = (1, 5)
PAIR_COUNT = 10
INPUT_NAMES = ("pairs.json", "attempts.json", *(f"map_{seed}.json" for seed in SEEDS))


def save(name, value, directory=ROOT):
    (directory / name).write_text(json.dumps(value, separators=(",", ":")), encoding="utf-8")


def input_hashes(directory=ROOT):
    return {name: hashlib.sha256((directory / name).read_bytes()).hexdigest() for name in INPUT_NAMES}


def initial_map(seed):
    rng = random.Random(seed)
    while True:
        board = bytearray(10000)
        for u in rng.sample(eligible, 2000):
            board[u] = 1
        cost = bfs(board, 100, grid.start, grid.goal)
        if cost is not None:
            break
    path = reference_path(board, grid)
    validate(path, board, 100, grid, cost)
    return board, path


def reference_path(board, grid):
    parent = {grid.start: None}
    queue = deque([grid.start])
    while grid.goal not in parent:
        u = queue.popleft()
        for v in sorted(grid.neighbors[u]):
            if not board[v] and v not in parent:
                parent[v] = u
                queue.append(v)
    path = [grid.goal]
    while path[-1] != grid.start:
        path.append(parent[path[-1]])
    path.reverse()
    return path


def radius(batch):
    x = sum(u % 100 for u in batch) / len(batch)
    y = sum(u // 100 for u in batch) / len(batch)
    return math.sqrt(sum((u % 100-x)**2 + (u // 100-y)**2 for u in batch) / len(batch))


def run(directory):
    plans, attempts = [], []
    for seed in SEEDS:
        board, path = initial_map(seed)
        nearest = [min((distance(u, v, 100), i) for i, v in enumerate(path)) for u in range(10000)]
        save(f"map_{seed}.json", dict(board=list(board), path=path, nearest=nearest), directory)
        pools = defaultdict(list)
        for u in eligible:
            pools[board[u], nearest[u][0]].append(u)
        for level, pct in enumerate(LEVELS, 1):
            seen = set()
            half = 50 * pct
            for k in range(1, PAIR_COUNT + 1):
                key = 2000000 + 1000*seed + 100*level + k
                rng = random.Random(key)
                plan = dict(seed=seed, pct=pct, pair=k, pair_seed=key)
                plans.append(plan)
                for n in range(1, 101):
                    center = rng.choice(eligible)
                    ordered = sorted(eligible, key=lambda u: (distance(center,u,100), rng.random()))
                    c = sorted(u for t in (0,1) for u in [v for v in ordered if board[v]==t][:half])
                    counts = Counter((board[u], nearest[u][0]) for u in c)
                    s = sorted(u for group, count in sorted(counts.items()) for u in rng.sample(pools[group], count))
                    ratio = radius(c)/radius(s)
                    reason = "identical" if c == s else "radius" if ratio > .65 else "accepted"
                    signature = tuple(c), tuple(s)
                    if signature in seen:
                        reason = "duplicate"
                    attempts.append(dict(pair_seed=key, attempt=n, center=center, C=c, S=s, ratio=ratio, reason=reason))
                    if reason != "accepted":
                        continue
                    seen.add(signature)
                    plan.update(status="formed", attempt=n, ratio=ratio, C=c, S=s, geometry={})
                    for label, batch in (("C",c),("S",s)):
                        assert len(set(batch)) == 2*half and set(batch).issubset(eligible)
                        assert Counter((board[u], nearest[u][0]) for u in batch)==counts
                        metrics = dict(radius=radius(batch))
                        for t, name in enumerate(("close","open")):
                            cells = [u for u in batch if board[u]==t]
                            assert len(cells)==half
                            thirds = Counter(3*nearest[u][1]//len(path) for u in cells)
                            metrics[name] = dict(radius=radius(cells), distances=dict(Counter(nearest[u][0] for u in cells)), thirds=[thirds[i] for i in range(3)])
                        plan["geometry"][label] = metrics
                    break
                else:
                    plan.update(status="unformed_pair", attempt=100)
    save("pairs.json", plans, directory)
    save("attempts.json", attempts, directory)
    return plans


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run Python with assertions enabled")
    if (ROOT / "frozen_inputs.json").exists():
        raise FileExistsError("Frozen inputs already exist; use them or reproduce in a fresh copy")
    plans = run(ROOT)
    hashes = input_hashes()
    with TemporaryDirectory(prefix="dstar_reproduce_", dir=ROOT) as folder:
        run(Path(folder))
        assert input_hashes(Path(folder)) == hashes
    counts = Counter((p["seed"], p["pct"]) for p in plans if p["status"] == "formed")
    save("frozen_inputs.json", dict(input_hashes=hashes, planned=len(plans), formed=sum(counts.values())))
    print(f"Formed {sum(counts.values())}/{len(plans)} pairs; least in one map/level: {min(counts[s,p] for s in SEEDS for p in LEVELS)}", flush=True)
