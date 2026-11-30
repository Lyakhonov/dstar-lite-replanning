import csv
import hashlib
import heapq
import json
import platform
import random
import statistics
import sys
from collections import deque
from math import inf
from pathlib import Path
from time import perf_counter_ns

ROOT = Path(__file__).resolve().parent
INPUT = ROOT / "inputs"
LEVELS = [(1, "0.1", 10), (2, "1", 100), (3, "5", 500), (4, "10", 1000), (5, "30", 3000)]


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def distance(a, b, width):
    return abs(a % width - b % width) + abs(a // width - b // width)


class Grid:
    def __init__(self, side, start, goal):
        self.start, self.goal = start, goal
        self.neighbors = []
        for u in range(side * side):
            self.neighbors.append(tuple(v for v in (u-side, u-1, u+1, u+side)
                                        if 0 <= v < side*side and distance(u, v, side) == 1))
        self.forward = [distance(u, goal, side) for u in range(side*side)]
        self.backward = [distance(u, start, side) for u in range(side*side)]


class Planner:
    def __init__(self, grid, initial):
        self.grid = grid
        self.board = bytearray(initial)

    def apply(self, batch):
        for u in batch:
            self.board[u] ^= 1


class AStar(Planner):
    def answer(self, batch):
        self.apply(batch)
        grid = self.grid
        start, goal = grid.start, grid.goal
        costs = {start: 0}
        parents = {}
        queue = [(grid.forward[start], start, 0)]
        while queue:
            _, u, cost = heapq.heappop(queue)
            if costs[u] != cost:
                continue
            if u == goal:
                path = [u]
                while u != start:
                    u = parents[u]
                    path.append(u)
                path.reverse()
                return path
            for v in grid.neighbors[u]:
                if not self.board[v] and cost+1 < costs.get(v, inf):
                    costs[v] = cost+1
                    parents[v] = u
                    heapq.heappush(queue, (cost+1+grid.forward[v], v, cost+1))
        return None


class DStarLite(Planner):
    def __init__(self, grid, initial):
        super().__init__(grid, initial)
        self.g = [inf] * len(initial)
        self.rhs = self.g.copy()
        self.rhs[grid.goal] = 0
        self.active = {}
        self.queue = []
        self.update(grid.goal)

    def key(self, u):
        best = min(self.g[u], self.rhs[u])
        return best+self.grid.backward[u], best

    def update(self, u):
        if u != self.grid.goal:
            self.rhs[u] = inf if self.board[u] else 1 + min(
                (self.g[v] for v in self.grid.neighbors[u] if not self.board[v]), default=inf)
        if self.g[u] == self.rhs[u]:
            self.active.pop(u, None)
        else:
            key = self.key(u)
            if self.active.get(u) != key:
                self.active[u] = key
                heapq.heappush(self.queue, (*key, u))

    def answer(self, batch):
        self.apply(batch)
        affected = set(batch)
        for u in batch:
            affected.update(self.grid.neighbors[u])
        for u in sorted(affected):
            self.update(u)
        start = self.grid.start
        while self.queue:
            a, b, u = self.queue[0]
            if self.active.get(u) != (a, b):
                heapq.heappop(self.queue)
                continue
            if (a, b) >= self.key(start) and self.rhs[start] == self.g[start]:
                break
            heapq.heappop(self.queue)
            del self.active[u]
            if self.g[u] > self.rhs[u]:
                self.g[u] = self.rhs[u]
            else:
                self.g[u] = inf
                self.update(u)
            for v in self.grid.neighbors[u]:
                self.update(v)
        if self.g[start] == inf:
            return None
        path = [start]
        while path[-1] != self.grid.goal:
            u = path[-1]
            v = min((v for v in self.grid.neighbors[u] if not self.board[v]),
                    key=lambda v: (self.g[v], v))
            assert self.g[v]+1 == self.g[u]
            path.append(v)
        return path


def bfs(board, side, start, goal):
    seen = {start}
    queue = deque([(start, 0)])
    while queue:
        u, cost = queue.popleft()
        if u == goal:
            return cost
        y, x = divmod(u, side)
        for xx, yy in ((x-1,y), (x+1,y), (x,y-1), (x,y+1)):
            if 0 <= xx < side and 0 <= yy < side:
                v = yy*side+xx
                if v not in seen and not board[v]:
                    seen.add(v)
                    queue.append((v, cost+1))
    return None


def validate(path, board, side, grid, cost):
    if cost is None:
        assert path is None
        return
    assert path and (path[0], path[-1]) == (grid.start, grid.goal)
    assert len(path)-1 == cost and all(0 <= u < len(board) and not board[u] for u in path)
    assert all(distance(u, v, side) == 1 for u, v in zip(path, path[1:]))


def small():
    grid = Grid(5, 10, 14)
    board = bytearray([1]*10+[0]*5+[1]*10)
    planners = [cls(grid, board) for cls in (DStarLite, AStar)]
    report = []
    for batch, expected in [((), 4), ((12,), None), ((12,), 4)]:
        for u in batch:
            board[u] ^= 1
        cost = bfs(board, 5, 10, 14)
        assert cost == expected
        row = {"batch": batch, "bfs_cost": cost}
        for p in planners:
            path = p.answer(batch)
            assert p.board == board
            validate(path, board, 5, grid, cost)
            row[type(p).__name__] = path if path else "no_path"
        report.append(row)
    save(ROOT/"small_map.json", report)


def prepare(seed):
    rng = random.Random(seed)
    eligible = [u for u in range(10000) if u not in (1010, 8989)]
    while True:
        board = bytearray(10000)
        for u in rng.sample(eligible, 2000):
            board[u] = 1
        if bfs(board, 100, 1010, 8989) is not None:
            break
    save(INPUT/f"map_{seed}.json", list(board))
    for level, pct, count in LEVELS:
        rng = random.Random(1000+10*seed+level)
        state = board.copy()
        batches = []
        for _ in range(30):
            batch = []
            for old in (0, 1):
                batch.extend(rng.sample([u for u in eligible if state[u] == old], count//2))
            batches.append(batch)
            for u in batch:
                state[u] ^= 1
        save(INPUT/f"batches_{seed}_{pct}.json", batches)


def series(seed, level, pct, count):
    grid = Grid(100, 1010, 8989)
    initial = bytearray(load(INPUT/f"map_{seed}.json"))
    batches = load(INPUT/f"batches_{seed}_{pct}.json")
    assert len(initial) == 10000 and set(initial) == {0, 1} and sum(initial) == 2000
    assert not initial[1010] and not initial[8989] and len(batches) == 30
    state = initial.copy()
    references = []
    initial_cost = bfs(initial, 100, 1010, 8989)
    assert initial_cost is not None
    for batch in batches:
        assert len(batch) == len(set(batch)) == count
        assert all(0 <= u < 10000 and u not in (1010, 8989) for u in batch)
        assert sum(state[u] for u in batch) == count//2
        for u in batch:
            state[u] ^= 1
        assert sum(state) == 2000
        references.append((state.copy(), bfs(state, 100, 1010, 8989)))
    for repeat, order in enumerate(((DStarLite, AStar), (AStar, DStarLite)), 1):
        for position, cls in enumerate(order, 1):
            planner = cls(grid, initial)
            validate(planner.answer(()), initial, 100, grid, initial_cost)
            for index, (batch, (expected, cost)) in enumerate(zip(batches, references), 1):
                before = perf_counter_ns()
                path = planner.answer(batch)
                elapsed = perf_counter_ns()-before
                assert planner.board == expected and elapsed > 0
                validate(path, expected, 100, grid, cost)
                yield (seed, 1000+10*seed+level, pct, index, count, sum(planner.board),
                       hashlib.sha256(planner.board).hexdigest(), repeat, cls.__name__,
                       position, elapsed, "no_path" if path is None else "path",
                       None if path is None else len(path)-1, cost, True)


def main():
    if not __debug__:
        raise RuntimeError("Run without -O for validation")
    small()
    INPUT.mkdir(exist_ok=True)
    for seed in range(101,121):
        prepare(seed)
    # Discard a full series to warm both implementations on pilot-sized inputs.
    list(series(101, *LEVELS[0]))
    rows = [row for s in range(101,121) for level in LEVELS for row in series(s, *level)]
    path = ROOT/"measurements.csv"
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow("map_seed update_seed change_pct update_index changed_count blocked_count map_hash repeat algorithm run_order elapsed_ns status path_cost bfs_cost valid".split())
        writer.writerows(rows)
    print("Measurements saved", flush=True)
    cpu = platform.processor()
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
            cpu = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    save(ROOT/"environment.json", dict(cpu=cpu, os=platform.platform(), python=sys.version,
         executable=sys.executable, code_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()))


if __name__ == "__main__":
    main()

