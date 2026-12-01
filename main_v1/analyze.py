import csv
import random
from collections import Counter
from statistics import median, quantiles

from generate import LEVELS, ROOT, SEEDS, reference_path
from measure import base, read, save, write


def small_tests():
    cases = []
    for name, grid, board, steps in [
        ("passage",base.Grid(5,10,14),[1]*10+[0]*5+[1]*10,[((),4),((12,),None),((12,),4)]),
        ("shortcut",base.Grid(3,3,5),[0,0,0,0,1,0,0,0,0],[((),4),((4,),2)]),
        ("ties",base.Grid(3,0,8),[0]*9,[((),4)])]:
        side = int(len(board)**.5)
        planners = [cls(grid,board) for cls in (base.DStarLite,base.AStar)]
        if name=="ties":
            assert reference_path(board,grid)==[0,1,2,5,8]
        for batch,expected in steps:
            for u in batch:
                board[u]^=1
            cost = base.bfs(board,side,grid.start,grid.goal)
            assert cost==expected
            paths = [p.answer(batch) for p in planners]
            for path in paths:
                base.validate(path,board,side,grid,cost)
            cases.append(dict(case=name,batch=batch,bfs=cost,paths=paths))
    save("small_tests.json",cases)


def map_result(times):
    med = {g:median(d/a for d,a in times[g]) for g in "CS"}
    return med["C"],med["S"],med["C"]-med["S"]


def interval(deltas):
    rng = random.Random(20261201)
    samples = [median(rng.choices(deltas,k=len(deltas))) for _ in range(50000)]
    q = quantiles(samples,n=40,method="inclusive")
    return median(deltas),q[0],q[-1]


def analyze():
    small_tests()
    fixture = [map_result({"C":[(2,2),(4,2),(18,3)],"S":[(8,2),(15,3),(18,3)]})[-1] for _ in range(3)]
    assert fixture==[-3]*3 and interval(fixture)==(-3,-3,-3)
    plans = read("pairs.json")
    attempts = read("attempts.json")
    write("pair_manifest.csv",[{k:p[k] for k in ("seed","pct","pair","pair_seed","status","attempt")} for p in plans])
    write("geometry.csv",[dict(pair_seed=p["pair_seed"],package=g,change=t,ratio=p["ratio"],radius=p["geometry"][g]["radius"],type_radius=p["geometry"][g][t]["radius"],distance=d,count=n) for p in plans if p["status"]=="formed" for g in "CS" for t in ("open","close") for d,n in p["geometry"][g][t]["distances"].items()])
    with (ROOT/"measurements.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    index = {(int(r["pair_seed"]),r["package"],r["algorithm"],int(r["repeat"])):r for r in rows}
    maps, ratios, spreads, groups, thirds = [],[],[],[],[]
    for seed in SEEDS:
        for pct in LEVELS:
            formed = [p for p in plans if (p["seed"],p["pct"],p["status"])==(seed,pct,"formed")]
            ids = {p["pair_seed"] for p in plans if (p["seed"],p["pct"])==(seed,pct)}
            reasons = Counter(a["reason"] for a in attempts if a["pair_seed"] in ids)
            radii = [p["ratio"] for p in formed]
            group = dict(seed=seed,pct=pct,formed=len(formed),rejects=dict(reasons),minimum=min(radii, default=None),median=median(radii) if radii else None,maximum=max(radii, default=None))
            for t in ("open","close"):
                group[t] = sum(p["geometry"]["C"][t]["distances"]==p["geometry"]["S"][t]["distances"] for p in formed)
            times = {key:{g:[] for g in "CS"} for key in ("all","both_path")}
            for g in "CS":
                group["no_path_"+g]=0
                for t in ("open","close"):
                    total = [sum(p["geometry"][g][t]["thirds"][i] for p in formed) for i in range(3)]
                    thirds.append(dict(seed=seed,pct=pct,package=g,change=t,first=total[0],middle=total[1],last=total[2]))
                for p in formed:
                    k=p["pair_seed"]
                    both=all(index[k,h,"AStar",1]["no_path"]=="0" for h in "CS")
                    group["no_path_"+g]+=int(index[k,g,"AStar",1]["no_path"])
                    for alg in ("DStarLite","AStar"):
                        a,b=[int(index[k,g,alg,r]["ns"]) for r in (1,2)]
                        spreads.append(dict(seed=seed,pct=pct,pair_seed=k,package=g,algorithm=alg,spread=max(a,b)/min(a,b),second_first=b/a))
                    for r in (1,2):
                        d,a=[int(index[k,g,alg,r]["ns"]) for alg in ("DStarLite","AStar")]
                        times["all"][g].append((d,a))
                        if both:
                            times["both_path"][g].append((d,a))
                        ratios.append(dict(pair_seed=k,package=g,repeat=r,R=d/a,both_path=both))
            for subset, ts in times.items():
                c,s,delta = map_result(ts) if ts["C"] else (None, None, None)
                maps.append(dict(seed=seed,pct=pct,subset=subset,pairs=len(ts["C"])//2,C=c,S=s,delta=delta))
            groups.append(group)
    summary=[]
    for pct in LEVELS:
        for subset in ("all","both_path"):
            deltas = [r["delta"] for r in maps if r["pct"]==pct and r["subset"]==subset and r["delta"] is not None]
            m,lo,hi = interval(deltas) if len(deltas) >= 2 else ((deltas[0], None, None) if deltas else (None, None, None))
            summary.append(dict(pct=pct,subset=subset,maps=len(deltas),delta=m,lo=lo,hi=hi))
    for name,data in [("pairs",ratios),("maps",maps),("summary",summary),("repeat_spread",spreads),("thirds",thirds),("groups",groups)]:
        write(name+".csv",data)
    checks=[]
    for pct in LEVELS:
        for alg in ("DStarLite","AStar"):
            for g in "CS":
                subset=[s for s in spreads if (s["pct"],s["algorithm"],s["package"])==(pct,alg,g)]
                checks.append(dict(pct=pct,algorithm=alg,package=g,spread=median(s["spread"] for s in subset),second_first=median(s["second_first"] for s in subset),second_slower=sum(s["second_first"]>1 for s in subset)))
    write("repeat_checks.csv",checks)
    return groups,thirds,checks,spreads


if __name__=="__main__":
    analyze()
