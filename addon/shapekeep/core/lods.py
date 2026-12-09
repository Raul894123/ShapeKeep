"""Lighter copies of a finished result for distant views, by default with half, a quarter and an eighth of the triangles.

They are reduced from the finished result, not from the original, so they share its UVs and baked textures.
"""
from . import metrics, remesh

MOST = 3
SMALLEST = 200


def budgets(target_tris, count, step=0.5):
    """Triangles for each LOD when each level keeps step of the one before."""
    return [max(SMALLEST, int(target_tris * step ** level)) for level in range(1, min(count, MOST) + 1)]


def make(original, result, target_tris, lod_tris, limits, samples=20_000, mirror=None):
    """lod_tris: triangles of each LOD. Returns ([objects], [reports]). Each LOD is compared with the original;
    its limits grow as it gets lighter, because a LOD is meant to be seen from further away.
    mirror: the plane of a mirrored result, so its LODs stay mirrored too."""
    objects, reports = [], []
    for level, tris in enumerate(lod_tris[:MOST], 1):
        lod = remesh.duplicate(result, f"{result.name}_LOD{level}")
        remesh.decimate(lod, max(SMALLEST, tris), mirror=mirror)
        shape = metrics.compare(original, lod, samples)
        scale = max(1.0, target_tris / max(SMALLEST, tris))
        loose = type(limits)(p95=limits.p95 * scale, region=limits.region * scale, lost_pct=limits.lost_pct * scale)
        problems = loose.problems(shape, {"filled_regions": 0}, {"area_pct": 0.0, "thin_pct": 0.0})
        objects.append(lod)
        reports.append({"level": level, "tris": shape["topology"]["tris"], "worst_p95": shape["worst_p95"],
                        "worst_region": shape["worst_region"]["mean"], "lost_pct": shape["original_to_result"]["lost_pct"],
                        "limit_p95": loose.p95, "passed": not problems, "problems": problems})
    return objects, reports
