import csv
import hashlib
import inspect
import json
import os
import platform
import sys
from collections import Counter
from time import perf_counter_ns as clock

from generate import LEVELS, ROOT, SEEDS, bfs, grid, input_hashes, save, validate
import experiment as base


def read(name):
    return json.loads((ROOT/name).read_text(encoding="utf-8"))


def write(name, rows):
    with (ROOT/name).open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def diagnostic_classes():
    # Insert counters and stage boundaries in a private copy of the archived classes.
    classes = {}
    for cls in (base.DStarLite, base.AStar):
        source = inspect.getsource(cls)
        lines = []
        for line in source.splitlines():
            indent = line[:len(line)-len(line.lstrip())]
            statement = line.strip()
            before, after = [], []
            if statement == "self.apply(batch)":
                before.append("tick = clock()")
                after.extend(["m['apply_ns'] = clock()-tick", "tick = clock()"])
            if statement == "start = self.grid.start":
                before.extend(["m['local_ns'] = clock()-tick", "m['affected'] = len(affected)", "tick = clock()"])
            if statement.startswith("def update("):
                after.append("    m['updates'] += 1")
            for operation, column in (("heapq.heappush(", "push"), ("heapq.heappop(", "pop")):
                if operation in statement:
                    before.append(f"m['{column}'] += 1")
            if statement in ("if costs[u] != cost:", "if self.active.get(u) != (a, b):"):
                after.append("    m['stale'] += 1")
            if statement in ("if self.g[start] == inf:", "if u == goal:"):
                code = ["m['search_ns'] = clock()-tick", "tick = clock()"]
                if statement.startswith("if u"):
                    after.extend("    "+s for s in code)
                else:
                    before.extend(code)
            if statement == "return path":
                before.append("m['restore_ns'] = clock()-tick")
            if statement == "return None" and cls is base.AStar:
                before.append("m['search_ns'] = clock()-tick")
            lines.extend([indent+s for s in before]+[line]+[indent+s for s in after])
        env = dict(vars(base), clock=clock, m=Counter())
        exec("\n".join(lines), env)
        classes[cls.__name__] = env[cls.__name__], env["m"]
    return classes


def main():
    if not __debug__:
        raise RuntimeError("Run Python with assertions enabled")
    if (ROOT / "measurements.csv").exists():
        raise FileExistsError("Preserve the original measurement run; reproduce in a fresh copy")
    hashes = input_hashes()
    assert hashes == read("frozen_inputs.json")["input_hashes"]
    plans = read("pairs.json")
    boards = {s:bytes(read(f"map_{s}.json")["board"]) for s in SEEDS}
    original = {s:digest(b) for s,b in boards.items()}
    snapshot = {}
    outputs = {}
    rows, diagnostics = [], []
    classes = {"DStarLite":base.DStarLite, "AStar":base.AStar}
    # One discarded warm-up per algorithm, map and level, on the first saved C.
    for s,b in boards.items():
        for pct in LEVELS:
            p = next((p for p in plans if p["seed"]==s and p["pct"]==pct and p["status"]=="formed"), None)
            if p is None:
                continue
            for cls in classes.values():
                planner = cls(grid,b)
                if cls is base.DStarLite:
                    planner.answer(())
                planner.answer(p["C"])
    for diag in (False,True):
        print("Diagnostics" if diag else "Performance measurements", flush=True)
        if diag:
            instrumented = diagnostic_classes()
        for p in plans:
            if p["status"]!="formed":
                continue
            s, key = p["seed"], p["pair_seed"]
            b = boards[s]
            for repeat in range(1,2 if diag else 3):
                forward = (p["pair"]+repeat)%2==0
                for label in ("CS" if forward else "SC"):
                    batch = tuple(sorted(p[label]))
                    target = bytearray(b)
                    for u in batch:
                        target[u] ^= 1
                    assert sum(target)==2000
                    cost = bfs(target,100,grid.start,grid.goal)
                    for alg in (list(classes) if forward else reversed(classes)):
                        cls = instrumented[alg][0] if diag else classes[alg]
                        planner = cls(grid,b)
                        if alg=="DStarLite":
                            planner.answer(())
                            state = digest(repr((planner.g,planner.rhs,planner.active,planner.queue)).encode())
                            assert snapshot.setdefault(s,state)==state
                        else:
                            state = ""
                        assert digest(planner.board)==original[s]
                        if diag:
                            counters = instrumented[alg][1]
                            counters.clear()
                            path = planner.answer(batch)
                        else:
                            start = clock()
                            path = planner.answer(batch)
                            elapsed = clock()-start
                            assert elapsed>0
                        assert planner.board==target and digest(b)==original[s]
                        validate(path,target,100,grid,cost)
                        answer = digest(repr(path).encode())
                        identity = key,label,alg
                        assert outputs.setdefault(identity,answer)==answer
                        row = dict(seed=s,pct=p["pct"],pair=p["pair"],pair_seed=key,package=label,algorithm=alg,
                                   board_hash=original[s],initial_search_hash=state,bfs_cost=cost,no_path=int(cost is None),answer_hash=answer)
                        if diag:
                            for name in ("affected","updates","push","pop","stale","apply_ns","local_ns","search_ns","restore_ns"):
                                row[name] = counters[name]
                            assert row["pop"]>=row["stale"] and row["apply_ns"]>0
                            if alg=="DStarLite":
                                assert row["affected"]==len(set(batch).union(*(grid.neighbors[u] for u in batch)))
                                assert row["updates"]>=row["affected"]
                            diagnostics.append(row)
                        else:
                            rows.append(dict(row,repeat=repeat,ns=elapsed))
        write("diagnostics.csv" if diag else "measurements.csv",diagnostics if diag else rows)
        print(f"Validated {len(diagnostics) if diag else len(rows)} answers against BFS", flush=True)
    identities = {(r["pair_seed"],r["package"],r["algorithm"],r["repeat"]) for r in rows}
    assert len(identities)==len(rows)==8*sum(p["status"]=="formed" for p in plans)
    save("audit.json",dict(input_hashes=hashes,board_hashes=original,initial_search_hashes=snapshot,validated=len(rows),diagnostic_validated=len(diagnostics),unique_rows=len(identities)))
    save("environment.json",dict(python=sys.version,os=platform.platform(),cpu=os.environ.get("PROCESSOR_IDENTIFIER", platform.processor()),logical_cpu=os.cpu_count(),timer="perf_counter_ns",sources={p.name:digest(p.read_bytes()) for p in [*ROOT.glob("*.py"),base.ROOT/"experiment.py"]}))


if __name__=="__main__":
    main()
