"""Additional time-weighted occupancy for the two candidate operating points."""

from compare import *
from week2.batching import DEFAULT_CAPS


def load(job):
    name, n, seed, T, w = job
    original = router.simulate
    occupied = dict.fromkeys("HML", 0.0)

    def capture(*args, **kwargs):
        out = original(*args, **kwargs)
        cfg = args[3]
        for c in out[2]:
            occupied[c.model] += (
                max(0, min(T, c.end) - max(w, c.start))
                / (T - w)
                / (cfg.limit(c.model) * cfg.layout[c.model])
            )
        return out

    with patch.object(router, "simulate", capture):
        r = simulate(job)
    return dict(**r, **occupied)


if __name__ == "__main__":
    items = [
        (mode, n, s, 3600, 600)
        for n, mode in [(350, "p97"), (415, "p97"), (415, "p95")]
        for s in spec["seeds"]
    ]
    with ProcessPoolExecutor(4) as ex, (HERE / "occupancy.csv").open(
        "w", newline=""
    ) as f:
        for i, r in enumerate(ex.map(load, items)):
            if not i:
                writer = csv.DictWriter(f, fieldnames=r)
                writer.writeheader()
            writer.writerow(r)
            f.flush()
