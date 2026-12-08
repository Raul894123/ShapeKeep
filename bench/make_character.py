"""Full-height figure with small hands: damage there is tiny compared with the whole model."""
import os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); src = open(os.path.join(HERE, "make_models.py"), encoding="utf-8").read().split("# 1. Hand")[0]
exec(src)
clear()
parts = [cyl((0, 0, 0.95), (0, 0, 1.4), 0.17), cyl((0, 0, 1.68), (0, 0, 1.72), 0.1), cyl((0, 0, 1.45), (0, 0, 1.65), 0.05), cyl((0, -0.09, 1.69), (0, -0.115, 1.68), 0.012)]
for s in (-1, 1):
    parts += [cyl((s * 0.09, 0, 0.05), (s * 0.09, 0, 0.95), 0.07), cyl((s * 0.09, -0.12, 0.03), (s * 0.09, 0.02, 0.03), 0.035), cyl((s * 0.14, 0, 1.42), (s * 0.62, 0, 1.42), 0.042)]
    palm = cyl((s * 0.66, 0, 1.42), (s * 0.71, 0, 1.42), 0.034); parts.append(palm)
    for i in range(4): y = -0.033 + i * 0.022; parts.append(cyl((s * 0.71, y, 1.42), (s * (0.80 + 0.01 * (i in (1, 2))), y * 1.15, 1.42), 0.0085))
    parts.append(cyl((s * 0.67, -0.03, 1.42), (s * 0.72, -0.075, 1.42), 0.0095))
o = join(parts, "character"); densify(o, 0.0024, 0); save(o)
