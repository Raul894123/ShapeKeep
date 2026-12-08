"""Original in, reduced copy out. A candidate that loses shape is rejected, never returned silently."""
import time

import bpy

from . import clean, metrics, remesh

WORKING_TRIS = 150_000


class Limits:
    """Largest acceptable shape loss: distances as a fraction of the diagonal, lost_pct in percent."""
    def __init__(self, p95=0.003, region=0.003, lost_pct=0.1):
        self.p95, self.region, self.lost_pct = p95, region, lost_pct

    def problems(self, shape, gaps):
        """What is wrong with a result, and where. Empty when the shape was kept."""
        found = []
        lost = max(shape["original_to_result"]["lost_pct"], shape["result_to_original"]["lost_pct"])
        if shape["worst_p95"] > self.p95:
            found.append({"problem": "the whole surface is inaccurate", "value": shape["worst_p95"]})
        if lost > self.lost_pct:
            found.append({"problem": "parts are missing or were added", "value": lost})
        if shape["worst_region"]["mean"] > self.region:
            found.append({"problem": "a small area changed shape", "value": shape["worst_region"]["mean"],
                          "where": shape["worst_region"]["center"]})
        if gaps["filled_regions"]:
            found.append({"problem": "neighbouring parts fused together", "value": gaps["filled_regions"], "where": gaps["center"]})
        return found


def _quads_near_budget(base, target_tris, sharp):
    """QuadriFlow misses its face target by up to a third either way; keep the closest of a few requests."""
    request, best, best_miss = target_tris // 2, None, None
    for _ in range(3):
        work = remesh.duplicate(base, "SK_quads")
        try:
            remesh.quadriflow(work, request, sharp=sharp)
        except remesh.RemeshError:
            bpy.data.objects.remove(work)
            if best:
                return best
            raise
        got = remesh.tri_count(work)
        miss = abs(got - target_tris) / target_tris
        if best is None or miss < best_miss:
            if best:
                bpy.data.objects.remove(best)
            best, best_miss = work, miss
        else:
            bpy.data.objects.remove(work)
        if miss < 0.1:
            break
        request = int(request * (target_tris / got) ** 0.7)
    return best


def _pure_quads(base, target_tris):
    work = _quads_near_budget(base, target_tris, sharp=False)
    remesh.project_back(work, base)
    return work


def _sharp_quads(base, target_tris):
    work = _quads_near_budget(base, target_tris, sharp=True)
    remesh.project_back(work, base)
    return work


def _quad_dominant(base, target_tris):
    work = remesh.duplicate(base, "SK_quad_dominant")
    remesh.decimate(work, target_tris)
    remesh.join_to_quads(work)
    return work


def _triangles(base, target_tris):
    work = remesh.duplicate(base, "SK_triangles")
    remesh.decimate(work, target_tris)
    return work


# Groups are tried in order. Within a group every strategy runs and the most accurate passing one wins.
STRATEGIES = {
    "QUADS": [[("pure_quads", _pure_quads), ("sharp_quads", _sharp_quads)], [("quad_dominant", _quad_dominant)]],
    "TRIS": [[("triangles", _triangles)]],
}


def _try(name, build, base, target_tris, limits, samples):
    started = time.time()
    attempt = {"strategy": name, "passed": False}
    try:
        candidate = build(base, target_tris)
    except remesh.RemeshError as exc:
        attempt["error"] = str(exc)
        return None, attempt
    shape = metrics.compare(base, candidate, samples)
    gaps = metrics.filled_gaps(base, candidate, samples)
    problems = limits.problems(shape, gaps)
    if shape["topology"]["open_edges"] > metrics.topology(base)["open_edges"]:
        problems.append({"problem": "new holes appeared", "value": shape["topology"]["open_edges"]})
    attempt.update(shape=shape, gaps=gaps, problems=problems, passed=not problems,
                   seconds=round(time.time() - started, 1))
    return candidate, attempt


def process(original, target_tris=10_000, mode="QUADS", limits=None, samples=40_000):
    """Returns (object, report). report["passed"] is False when nothing met the limits;
    the object is then the closest attempt and must be shown as a failure."""
    limits = limits or Limits()
    diagonal = metrics.bbox_diagonal(original)
    started = time.time()

    base = remesh.duplicate(original, "SK_base")
    report = {"input": metrics.topology(original), "mode": mode, "target_tris": target_tris, "attempts": []}
    cleaning = {"welded_verts": clean.weld(base, diagonal * 1e-6)}
    remesh.decimate(base, max(WORKING_TRIS, target_tris * 4))
    cleaning.update(clean.repair(base, diagonal))
    cleaning["shape"] = metrics.compare(original, base, samples)
    # Specks are dropped on purpose; anything else missing after cleaning is a real loss.
    unexplained = cleaning["shape"]["original_to_result"]["lost_pct"] - cleaning["speck_surface_pct"]
    cleaning["passed"] = unexplained <= limits.lost_pct
    report["cleaning"] = cleaning

    best = None
    for group in STRATEGIES[mode]:
        for name, build in group:
            candidate, attempt = _try(name, build, base, target_tris, limits, samples)
            report["attempts"].append(attempt)
            if candidate is None:
                continue
            rank = (not attempt["passed"], attempt["shape"]["worst_p95"])
            if best is None or rank < best[2]:
                if best:
                    bpy.data.objects.remove(best[0])
                best = (candidate, attempt, rank)
            else:
                bpy.data.objects.remove(candidate)
        if best and best[1]["passed"]:
            break
    bpy.data.objects.remove(base)
    if best is None:
        raise remesh.RemeshError("every strategy failed: " + "; ".join(a["error"] for a in report["attempts"]))
    result, chosen, _ = best
    result.name = f"{original.name}_SK"
    report.update(passed=chosen["passed"] and cleaning["passed"], strategy=chosen["strategy"],
                  problems=chosen["problems"],
                  shape=metrics.compare(original, result, samples), seconds=round(time.time() - started, 1))
    return result, report
