"""Original in, reduced copy out. A candidate that loses shape is rejected, never returned silently."""
import time

import bpy

from . import clean, metrics, quads, remesh, symmetry

WORKING_TRIS = 200_000


class Limits:
    """Largest acceptable shape loss: distances as a fraction of the diagonal, lost_pct in percent."""
    def __init__(self, p95=0.003, region=0.003, lost_pct=0.1, folded_pct=0.1, folded_thin_pct=0.3):
        self.p95, self.region, self.lost_pct = p95, region, lost_pct
        self.folded_pct, self.folded_thin_pct = folded_pct, folded_thin_pct

    def problems(self, shape, gaps, folds):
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
        if folds["area_pct"] > self.folded_pct or folds["thin_pct"] > self.folded_thin_pct:
            found.append({"problem": "the mesh is folded or torn", "value": folds["area_pct"] + folds["thin_pct"], "where": folds["places"][0]})
        if gaps["filled_regions"]:
            found.append({"problem": "neighbouring parts fused together", "value": gaps["filled_regions"], "where": gaps["center"]})
        return found


QUAD_ROUNDS = 4
HOPELESS_PLACES = 25
HOPELESS_THIN = 10  # left after the local repair
HOPELESS_LOSS = 4.0  # percent of the surface; enlarging a few places cannot repair more than this


def _quads(base, target_tris, places=(), seed=0, lenses=()):
    diagonal = metrics.bbox_diagonal(base)
    return quads.even_quads(base, target_tris, diagonal, places=quads.merge_places(places, diagonal * 0.03), seed=seed, lenses=lenses)


def _quad_dominant(base, target_tris, density=remesh.DETAIL_DENSITY):
    work = remesh.duplicate(base, "SK_quad_dominant")
    remesh.decimate(work, target_tris, density)
    remesh.join_to_quads(work)
    return work


def _triangles(base, target_tris, density=remesh.DETAIL_DENSITY):
    work = remesh.duplicate(base, "SK_triangles")
    remesh.decimate(work, target_tris, density)
    return work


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
    solid = None
    if name == "even_quads":
        solid = quads.solid_faces(candidate, quads.Surface(base), quads.usual_size(base, target_tris))
    folds = metrics.folds(base, candidate, solid)
    thin, _ = metrics.thin_damage(base, candidate)
    problems = limits.problems(shape, gaps, folds)
    # Only for even quads, because a better mesh can replace them. Reduced triangles are the closest there is
    # for a budget, so there the user is told instead.
    if name == "even_quads" and thin["regions"]:
        problems.append({"problem": "thin parts lost their shape", "value": thin["regions"], "where": thin["places"][0]})
    if shape["topology"]["open_edges"] > metrics.topology(base)["open_edges"]:
        problems.append({"problem": "new holes appeared", "value": shape["topology"]["open_edges"]})
    attempt.update(shape=shape, gaps=gaps, folds=folds, thin=thin, problems=problems, passed=not problems,
                   seconds=round(time.time() - started, 1))
    return candidate, attempt


class _Best:
    """Keeps the best candidate so far and deletes the others."""
    def __init__(self, base, target_tris, limits, samples, attempts, plane=None):
        self.setup = (base, target_tris, limits, samples)
        self.attempts, self.object, self.attempt, self.rank = attempts, None, None, None
        self.plane = plane

    def run(self, name, build):
        if not self.plane:
            candidate, attempt = _try(name, build, *self.setup)
            attempt["symmetric"] = False
            return self._keep(candidate, attempt)
        # Mirrored: build once, then check each half mirrored in full and keep the better.
        base, diagonal, made = self.setup[0], metrics.bbox_diagonal(self.setup[0]), {}

        def half(side):
            def mirrored(base, tris):
                if "object" not in made:
                    made["object"] = build(base, tris)
                copy = remesh.duplicate(made["object"], made["object"].name + "_half")
                try:
                    symmetry.make(copy, base, self.plane, diagonal, side)
                except remesh.RemeshError:
                    bpy.data.objects.remove(copy)
                    raise
                return copy
            return mirrored

        tried = []
        for side in (1, -1):
            candidate, attempt = _try(name, half(side), *self.setup)
            attempt.update(symmetric=True, side=side)
            tried.append(self._keep(candidate, attempt))
            if "object" not in made:
                break  # the mesh itself could not be built
        if made.get("object"):
            bpy.data.objects.remove(made["object"])
        return min(tried, key=lambda a: (not a["passed"], a.get("shape", {}).get("worst_p95", float("inf"))))

    def _keep(self, candidate, attempt):
        self.attempts.append(attempt)
        if candidate is None:
            return attempt
        rank = (not attempt["passed"], attempt["shape"]["worst_p95"])
        if self.object is None or rank < self.rank:
            if self.object:
                bpy.data.objects.remove(self.object)
            self.object, self.attempt, self.rank = candidate, attempt, rank
        else:
            bpy.data.objects.remove(candidate)
        return attempt

    @property
    def passed(self):
        return bool(self.attempt and self.attempt["passed"])


# Rounds of even quads with the mirror. Where the two sides differ, as with hair on one side, more rounds do not
# help, and process() goes on without the mirror; a symmetric model usually passes in one or two.
MIRROR_ROUNDS = 2


def _run_quads(best, lenses=(), density=remesh.DETAIL_DENSITY):
    """Even quads first. Each retry enlarges the places where the earlier ones damaged the shape."""
    if best.plane:
        lenses = list(lenses) + symmetry.mirror_lenses(lenses, best.plane)
    places, misses = [], 0
    for seed in range(MIRROR_ROUNDS if best.plane else QUAD_ROUNDS):
        attempt = best.run("even_quads", lambda base, tris: _quads(base, tris, places, seed, lenses))
        if best.passed:
            break
        wrong = []
        if "shape" in attempt:
            wrong = attempt["shape"]["bad_places"] + attempt["gaps"]["places"] + attempt["thin"]["places"]
        attempt["hopeless"] = ("shape" not in attempt or len(wrong) > HOPELESS_PLACES
                               or attempt["thin"]["regions"] > HOPELESS_THIN
                               or attempt["shape"]["original_to_result"]["lost_pct"] > HOPELESS_LOSS)
        if attempt["hopeless"]:
            # One bad start can be bad luck, two mean the model does not suit this method.
            misses += 1
            if misses == 2:
                break
        else:
            places = places + (symmetry.mirror_places(wrong, best.plane) if best.plane and wrong else wrong)
    if not best.passed:
        best.run("quad_dominant", lambda base, tris: _quad_dominant(base, tris, density))


def _strategies(best, mode, base, diagonal, detail_density):
    if mode == "QUADS":
        _run_quads(best, quads.detail_lenses(base, diagonal, detail_density), detail_density)
    else:
        best.run("triangles", lambda base, tris: _triangles(base, tris, detail_density))


def process(original, target_tris=10_000, mode="QUADS", limits=None, samples=40_000, detail_density=remesh.DETAIL_DENSITY,
            mirror="OFF"):
    """Returns (object, report). report["passed"] is False when nothing met the limits;
    the object is then the closest attempt and must be shown as a failure.
    mirror: OFF, AUTO, X, Y or Z, for the same edge loops on both sides."""
    limits = limits or Limits()
    diagonal = metrics.bbox_diagonal(original)
    started = time.time()

    base = remesh.duplicate(original, "SK_base")
    report = {"input": metrics.topology(original), "mode": mode, "target_tris": target_tris, "attempts": []}
    cleaning = {"welded_verts": clean.weld(base, diagonal * 1e-6)}
    # The working mesh keeps the painted part dense whatever the final density, so it is not lost before it counts.
    report["detail_painted_pct"] = round(remesh.decimate(base, max(WORKING_TRIS, target_tris * 4), max(detail_density, remesh.DETAIL_DENSITY)), 2)
    cleaning.update(clean.repair(base, diagonal))
    cleaning["shape"] = metrics.compare(original, base, samples)
    # Specks are dropped on purpose; anything else missing after cleaning is a real loss.
    unexplained = cleaning["shape"]["original_to_result"]["lost_pct"] - cleaning["speck_surface_pct"]
    cleaning["passed"] = unexplained <= limits.lost_pct
    report["cleaning"] = cleaning

    plane, report["symmetry"] = symmetry.choose(base, mirror)
    if plane:
        symmetry.mirror_weights(base, plane, remesh.DETAIL_GROUP)
    best = _Best(base, target_tris, limits, samples, report["attempts"], plane)
    _strategies(best, mode, base, diagonal, detail_density)
    if plane and not best.passed:
        # The model is less symmetric than it looked (one arm raised, a bag on one side): without the mirror.
        best.plane = None
        _strategies(best, mode, base, diagonal, detail_density)
    if report["symmetry"]:
        report["symmetry"]["applied"] = bool(best.attempt and best.attempt.get("symmetric"))
    bpy.data.objects.remove(base)
    if best.object is None:
        raise remesh.RemeshError("every strategy failed: " + "; ".join(a["error"] for a in report["attempts"]))
    result, chosen = best.object, best.attempt
    if chosen["strategy"] == "quad_dominant":
        hopeless = all(a.get("hopeless") for a in report["attempts"][:-1])
        # MORE_TRIS: a larger budget may give pure quads. USE_TRIS: this model is thin all over.
        report["hint"] = "USE_TRIS" if hopeless or target_tris >= 80_000 else "MORE_TRIS"
    report["coarse_thin_parts"] = chosen["thin"]["regions"]
    result.name = f"{original.name}_SK"
    report.update(passed=chosen["passed"] and cleaning["passed"], strategy=chosen["strategy"],
                  problems=chosen["problems"],
                  shape=metrics.compare(original, result, samples), seconds=round(time.time() - started, 1))
    return result, report
