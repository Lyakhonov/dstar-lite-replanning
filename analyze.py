"""Audit the saved CSV, then summarize matched timings with equal weight per map."""
import csv
import json
import random
from collections import defaultdict
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
SEEDS = range(101, 121)
LEVELS = ["0.1", "1", "5", "10", "30"]
ALGS = ["DStarLite", "AStar"]
B = 50000
BOOT_SEED = 20261130


def write_csv(name, fields, rows):
    with (ROOT/name).open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(fields.split())
        writer.writerows(rows)


def interval(samples):
    samples.sort()
    def quantile(p):
        pos = (len(samples)-1)*p
        i = int(pos)
        return samples[i] + (samples[i+1]-samples[i])*(pos-i)
    return [quantile(.025), quantile(.975)]


def main():
    if not __debug__:
        raise RuntimeError("Validation requires assertions")
    times = {}
    states = {}
    with (ROOT/"measurements.csv").open() as stream:
        for row in csv.DictReader(stream):
            seed, level = int(row["map_seed"]), row["change_pct"]
            idx, rep = int(row["update_index"]), int(row["repeat"])
            alg = row["algorithm"]
            key = seed, level, idx, rep, alg
            assert key not in times and row["valid"] == "True"
            times[key] = int(row["elapsed_ns"])
            assert times[key] > 0 and int(row["blocked_count"]) == 2000
            assert int(row["update_seed"]) == 1000+10*seed+1+LEVELS.index(level)
            assert int(row["changed_count"]) == int(100*float(level))
            assert int(row["run_order"]) == (rep if alg == ALGS[0] else 3-rep)
            status, cost = row["status"], row["path_cost"]
            assert cost == row["bfs_cost"]
            assert (status == "no_path" and cost == "") or (status == "path" and int(cost) >= 158)
            state = seed, level, idx
            sig = row["map_hash"], status, cost
            assert states.setdefault(state, sig) == sig
    assert set(times) == {(s,l,i,r,a) for s in SEEDS for l in LEVELS for i in range(1,31)
                          for r in (1,2) for a in ALGS}
    assert len(states) == 3000 and len(times) == 12000
    pairs, maps, summary = [], [], []
    by_map = {}
    for level in LEVELS:
        durations = defaultdict(list)
        missing = 0
        for seed in SEEDS:
            ratios = []
            for i in range(1,31):
                status = states[seed,level,i][1]
                missing += status == "no_path"
                for rep in (1,2):
                    d, a = [times[seed,level,i,rep,alg] for alg in ALGS]
                    ratio = d/a
                    pairs.append((seed,level,i,rep,status,d,a,ratio))
                    ratios.append(ratio)
                    for alg, ns in zip(ALGS, (d,a)):
                        durations[alg,"all"].append(ns/1e6)
                        durations[alg,status].append(ns/1e6)
            by_map[seed,level] = median(ratios)
            maps.append((seed,level,by_map[seed,level]))
        summary.append((level, missing, missing/600, median(by_map[s,level] for s in SEEDS),
                        *(median(durations[alg,subset]) for subset in ("all","path") for alg in ALGS)))
    write_csv("pairs.csv","map_seed change_pct update_index repeat status d_ns a_ns ratio",pairs)
    write_csv("maps.csv","map_seed change_pct median_ratio",maps)
    write_csv("summary.csv","change_pct no_path_states no_path_fraction median_ratio d_ms a_ms d_path_ms a_path_ms",summary)
    small = [by_map[s,"0.1"] for s in SEEDS]
    delta = [by_map[s,"30"]-by_map[s,"0.1"] for s in SEEDS]
    rng = random.Random(BOOT_SEED)
    small_boot, delta_boot = [], []
    for _ in range(B):
        indices = rng.choices(range(len(small)), k=len(small))
        small_boot.append(median(small[i] for i in indices))
        delta_boot.append(median(delta[i] for i in indices))
    audit = dict(rows=len(times), pairs=len(pairs), states=len(states), duplicates=0,
                 missing_rows=0, bfs_validated_rows=len(times), matching_input_and_output=True,
                 bootstrap="percentile, resampling maps with replacement; paired map differences",
                 resamples=B, seed=BOOT_SEED, low_median=median(small), low_ci=interval(small_boot),
                 delta_median=median(delta), delta_ci=interval(delta_boot))
    (ROOT/"audit.json").write_text(json.dumps(audit,indent=2))
    print(summary, audit)


if __name__ == "__main__":
    main()
