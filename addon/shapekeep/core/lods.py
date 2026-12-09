"""Lighter copies of a finished result for distant views: LOD1 has half the triangles, LOD2 a quarter, and so on.

They are reduced from the finished result, not from the original, so they share its UVs and baked textures.
"""
from . import metrics, remesh

MOST = 3
SMALLEST = 200


def make(original, result, target_tris, count, limits, samples=20_000):
    """Returns ([objects], [reports]). Each LOD is compared with the original; its limits grow with the level,
    because a LOD is meant to be seen from further away."""
    objects, reports = [], []
    for level in range(1, min(count, MOST) + 1):
        lod = remesh.duplicate(result, f"{result.name}_LOD{level}")
        remesh.decimate(lod, max(SMALLEST, target_tris >> level))
        shape = metrics.compare(original, lod, samples)
        scale = 2 ** level
        loose = type(limits)(p95=limits.p95 * scale, region=limits.region * scale, lost_pct=limits.lost_pct * scale)
        problems = loose.problems(shape, {"filled_regions": 0}, {"area_pct": 0.0, "thin_pct": 0.0})
        objects.append(lod)
        reports.append({"level": level, "tris": shape["topology"]["tris"], "worst_p95": shape["worst_p95"],
                        "worst_region": shape["worst_region"]["mean"], "lost_pct": shape["original_to_result"]["lost_pct"],
                        "limit_p95": loose.p95, "passed": not problems, "problems": problems})
    return objects, reports
