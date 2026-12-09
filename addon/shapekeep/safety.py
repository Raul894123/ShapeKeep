"""Checks for everything that arrives from outside: paths, settings and files named by an AI assistant.

No bpy here: the MCP server imports this too. See SECURITY.md for what is and is not covered.
"""
import json
import math
import os
import urllib.parse

INPUT_TYPES = (".glb", ".gltf", ".fbx", ".obj", ".stl", ".ply", ".blend")
OUTPUT_TYPES = (".glb", ".fbx", ".blend")
MODES = ("QUADS", "TRIS")
ENGINES = ("GLTF", "UNREAL", "UNITY")
# Every texture a job may write next to its model, by engine.
TEXTURES = {"GLTF": ("basecolor", "normal", "orm"), "UNREAL": ("basecolor", "normal", "orm"),
            "UNITY": ("basecolor", "normal", "metallicsmoothness", "occlusion")}
TEXTURE_SIZES = (0, 1024, 2048, 4096)
TRIS_RANGE = (200, 1_000_000)
DETAIL_DENSITY = (1.0, 4.0, 10.0)  # lowest, usual, highest
SYMMETRY = ("OFF", "AUTO", "X", "Y", "Z")
MAX_INPUT_BYTES = 4 * 1024 ** 3
MAX_BATCH = 100


class Refused(ValueError):
    pass


def local_path(path):
    """Absolute path on this computer. Opening a network path on Windows sends the user's
    login hash to that server, so an assistant must never be talked into it."""
    if not isinstance(path, str) or not path.strip() or "\0" in path:
        raise Refused("the path is empty or broken")
    if path.replace("\\", "/").startswith("//") or "://" in path:
        raise Refused("network paths are not allowed; copy the file to this computer first")
    full = os.path.abspath(os.path.expanduser(path))
    for candidate in (full, os.path.realpath(full)):
        plain = candidate.replace("\\", "/")
        if plain.startswith("//") and not plain.startswith("//?/") or plain.upper().startswith("//?/UNC"):
            raise Refused("network paths are not allowed; copy the file to this computer first")
    return full


def input_file(path):
    full = local_path(path)
    if os.path.splitext(full)[1].lower() not in INPUT_TYPES:
        raise Refused("unsupported file type; use one of " + ", ".join(INPUT_TYPES))
    if not os.path.isfile(full):
        raise Refused(f"file not found: {full}")
    if os.path.getsize(full) > MAX_INPUT_BYTES:
        raise Refused("the file is larger than 4 GB")
    if full.lower().endswith(".gltf"):
        _check_gltf(full)
    return full


def _check_gltf(path):
    """A .gltf names its other files. They must be embedded or lie next to it."""
    try:
        with open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        uris = [part.get("uri") for key in ("buffers", "images") for part in data.get(key, [])]
    except (ValueError, AttributeError, TypeError) as exc:
        raise Refused("the .gltf file is broken") from exc
    for uri in uris:
        if uri is None or str(uri).startswith("data:"):
            continue
        plain = urllib.parse.unquote(str(uri)).replace("\\", "/")
        if plain.startswith("/") or ":" in plain or ".." in plain.split("/"):
            raise Refused(f"the .gltf file points outside its own folder: {uri}")


def input_folder(path):
    """The model files directly inside a folder, checked one by one."""
    folder = local_path(path)
    if not os.path.isdir(folder):
        raise Refused(f"folder not found: {folder}")
    names = sorted(n for n in os.listdir(folder) if os.path.splitext(n)[1].lower() in INPUT_TYPES)
    found = [input_file(os.path.join(folder, n)) for n in names if os.path.isfile(os.path.join(folder, n))]
    if not found:
        raise Refused("the folder has no model files")
    if len(found) > MAX_BATCH:
        raise Refused(f"the folder has {len(found)} models; at most {MAX_BATCH} at a time")
    return found


def batch_outputs(inputs, folder, extension, engine, texture_size):
    """One new file per input, named name_SK, in another folder than the inputs."""
    folder = local_path(folder)
    if not os.path.isdir(folder):
        raise Refused("the output folder does not exist")
    if extension not in OUTPUT_TYPES:
        raise Refused("output format must be .glb, .fbx or .blend")
    if any(os.path.normcase(os.path.dirname(i)) == os.path.normcase(folder) for i in inputs):
        raise Refused("choose an output folder other than the input folder")
    outputs = [os.path.join(folder, os.path.splitext(os.path.basename(i))[0] + "_SK" + extension) for i in inputs]
    if len({os.path.normcase(o) for o in outputs}) < len(outputs):
        raise Refused("two models have the same name in different formats; rename one")
    for output in outputs:
        output_file(output)
        texture_files(output, engine, texture_size)
    return outputs


def output_file(path):
    full = local_path(path)
    if os.path.splitext(full)[1].lower() not in OUTPUT_TYPES:
        raise Refused("output must end in .glb, .fbx or .blend")
    if os.path.lexists(full):
        raise Refused(f"{full} already exists; choose another name")
    if not os.path.isdir(os.path.dirname(full)):
        raise Refused("the output folder does not exist")
    return full


MAX_SPHERES = 16


def spheres(value):
    """Areas for more detail from an AI: [{"center": [x, y, z], "radius": r}] in model units."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_SPHERES:
        raise Refused(f"detail_spheres must be a list of at most {MAX_SPHERES} spheres")
    checked = []
    for sphere in value:
        center = sphere.get("center") if isinstance(sphere, dict) else None
        radius = sphere.get("radius") if isinstance(sphere, dict) else None
        numbers = (center if isinstance(center, list) else []) + [radius]
        if not isinstance(center, list) or len(center) != 3 or not all(
                isinstance(n, (int, float)) and not isinstance(n, bool) and math.isfinite(n) for n in numbers) or radius <= 0:
            raise Refused('each detail sphere needs "center": [x, y, z] and a positive "radius"')
        checked.append({"center": [float(n) for n in center], "radius": float(radius)})
    return checked


def _whole(value):
    return isinstance(value, int) and not isinstance(value, bool)


def settings(target_tris, mode, texture_size, engine="GLTF", lods=0, lod_tris=None, detail_density=DETAIL_DENSITY[1],
             target_polygons=None, symmetry="OFF"):
    """The same values, checked. JSON callers can send anything, whatever the tool schema says.
    target_polygons, when given, replaces target_tris: faces of the result, so a quad counts once."""
    if mode not in MODES:
        raise Refused("mode must be QUADS or TRIS")
    if target_polygons is not None:
        if not _whole(target_polygons) or target_polygons < 100:
            raise Refused("target_polygons must be a whole number of at least 100")
        target_tris = target_polygons * 2 if mode == "QUADS" else target_polygons
    if not _whole(target_tris) or not TRIS_RANGE[0] <= target_tris <= TRIS_RANGE[1]:
        raise Refused("target_tris must be a whole number from {} to {}".format(*TRIS_RANGE))
    if isinstance(texture_size, bool) or texture_size not in TEXTURE_SIZES:
        raise Refused("texture_size must be 0, 1024, 2048 or 4096")
    if engine not in ENGINES:
        raise Refused("engine must be GLTF, UNREAL or UNITY")
    if not _whole(lods) or lods not in range(4):
        raise Refused("lods must be 0, 1, 2 or 3")
    if lod_tris is not None:
        if (not isinstance(lod_tris, list) or not 1 <= len(lod_tris) <= 3 or not all(_whole(n) for n in lod_tris)
                or any(not TRIS_RANGE[0] <= n < target_tris for n in lod_tris)
                or any(a <= b for a, b in zip(lod_tris, lod_tris[1:]))):
            raise Refused(f"lod_tris must be 1 to 3 whole numbers, each smaller than the one before, from {TRIS_RANGE[0]} to below target_tris")
        lods = len(lod_tris)
    if (isinstance(detail_density, bool) or not isinstance(detail_density, (int, float))
            or not DETAIL_DENSITY[0] <= detail_density <= DETAIL_DENSITY[2]):
        raise Refused("detail_density must be a number from {} to {}".format(DETAIL_DENSITY[0], DETAIL_DENSITY[2]))
    if symmetry not in SYMMETRY:
        raise Refused("symmetry must be OFF, AUTO, X, Y or Z")
    return {"target_tris": target_tris, "mode": mode, "texture_size": texture_size, "engine": engine, "lods": lods,
            "lod_tris": lod_tris, "detail_density": float(detail_density), "symmetry": symmetry}


def texture_files(output, engine, texture_size):
    """PNG files written next to output: for engines that import them apart, and for FBX, which hides them inside.
    Refused if any of them exists, like the model itself."""
    extension = os.path.splitext(output)[1].lower()
    if not texture_size or extension == ".blend" or engine == "GLTF" and extension != ".fbx":
        return []
    stem = os.path.splitext(output)[0]
    paths = [f"{stem}_{suffix}.png" for suffix in TEXTURES[engine]]
    for path in paths:
        if os.path.lexists(path):
            raise Refused(f"{path} already exists; choose another name")
    return paths


def blender_program(path):
    """path if it looks like a Blender program on this computer, else None."""
    try:
        full = local_path(path)
    except Refused:
        return None
    return full if os.path.isfile(full) and os.path.basename(full).lower().startswith("blender") else None


def write_private(path, text):
    """Write a file only this user can read."""
    folder = os.path.dirname(path)
    os.makedirs(folder, mode=0o700, exist_ok=True)
    temporary = f"{path}.{os.getpid()}.tmp"
    if os.path.lexists(temporary):
        os.remove(temporary)
    with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as handle:
        handle.write(text)
    os.replace(temporary, path)
