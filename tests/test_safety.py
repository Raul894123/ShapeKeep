"""Runs without Blender: python -m unittest discover tests"""
import json
import os
import subprocess
import sys
import tempfile
import unittest

ADDON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "addon", "shapekeep")
sys.path.insert(0, ADDON)
import safety


class Paths(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)

    def file(self, name, text="x"):
        path = os.path.join(self.folder.name, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path

    def test_network_paths_are_refused(self):
        for path in (r"\\evil\share\a.glb", "//evil/share/a.glb", r"\\?\UNC\evil\share\a.glb", "smb://evil/a.glb",
                     "https://evil/a.glb", r"\/evil/share/a.glb"):
            for check in (safety.input_file, safety.output_file):
                with self.assertRaises(safety.Refused, msg=path):
                    check(path)

    def test_only_models_can_be_read(self):
        for name in ("id_rsa", "notes.txt", "script.py"):
            with self.assertRaises(safety.Refused):
                safety.input_file(self.file(name))
        self.assertTrue(safety.input_file(self.file("a.glb")))

    def test_empty_and_odd_paths(self):
        for path in ("", "  ", None, 5, "a\0.glb"):
            with self.assertRaises(safety.Refused):
                safety.input_file(path)

    def test_output_never_overwrites(self):
        with self.assertRaises(safety.Refused):
            safety.output_file(self.file("a.glb"))
        with self.assertRaises(safety.Refused):
            safety.output_file(os.path.join(self.folder.name, "a.exe"))
        with self.assertRaises(safety.Refused):
            safety.output_file(os.path.join(self.folder.name, "missing", "a.glb"))
        self.assertTrue(safety.output_file(os.path.join(self.folder.name, "new.glb")))

    def test_gltf_cannot_point_elsewhere(self):
        def gltf(uri):
            return self.file("m.gltf", json.dumps({"buffers": [{"uri": uri}]}))
        for uri in ("../../secret.bin", r"\\evil\x.bin", "//evil/x.bin", "C:/x.bin", "file:///x.bin", "%2e%2e/x.bin", "/etc/passwd"):
            with self.assertRaises(safety.Refused, msg=uri):
                safety.input_file(gltf(uri))
        for uri in ("m.bin", "textures/a b.png", "data:application/octet-stream;base64,AAAA"):
            self.assertTrue(safety.input_file(gltf(uri)))
        with self.assertRaises(safety.Refused):
            safety.input_file(self.file("broken.gltf", "[1"))

    def test_folders(self):
        source = os.path.join(self.folder.name, "in")
        target = os.path.join(self.folder.name, "out")
        os.makedirs(source)
        os.makedirs(target)
        with self.assertRaises(safety.Refused):
            safety.input_folder(source)
        for name in ("a.glb", "b.fbx", "notes.txt"):
            open(os.path.join(source, name), "w").close()
        inputs = safety.input_folder(source)
        self.assertEqual([os.path.basename(p) for p in inputs], ["a.glb", "b.fbx"])
        outputs = safety.batch_outputs(inputs, target, ".fbx", "UNREAL", 2048)
        self.assertEqual([os.path.basename(p) for p in outputs], ["a_SK.fbx", "b_SK.fbx"])
        with self.assertRaises(safety.Refused):
            safety.batch_outputs(inputs, source, ".glb", "GLTF", 2048)
        with self.assertRaises(safety.Refused):
            safety.batch_outputs(inputs, target, ".exe", "GLTF", 2048)
        open(os.path.join(target, "b_SK_orm.png"), "w").close()
        with self.assertRaises(safety.Refused):
            safety.batch_outputs(inputs, target, ".fbx", "UNREAL", 2048)
        open(os.path.join(source, "a.fbx"), "w").close()
        with self.assertRaises(safety.Refused):
            safety.batch_outputs(safety.input_folder(source), target, ".glb", "GLTF", 2048)
        with self.assertRaises(safety.Refused):
            safety.input_folder(r"\\evil\share")

    def test_blender_program(self):
        self.assertIsNone(safety.blender_program(self.file("calc.exe")))
        self.assertIsNone(safety.blender_program(r"\\evil\share\blender.exe"))
        self.assertTrue(safety.blender_program(self.file("blender.exe")))

    def test_private_file(self):
        path = os.path.join(self.folder.name, "state", "bridge.json")
        safety.write_private(path, "one")
        safety.write_private(path, "two")
        with open(path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "two")
        if os.name == "posix":
            self.assertEqual(os.stat(path).st_mode & 0o777, 0o600)


class Settings(unittest.TestCase):
    def test_limits(self):
        self.assertEqual(safety.settings(20000, "QUADS", 2048)["target_tris"], 20000)
        for bad in ((10, "QUADS", 2048), (10 ** 9, "QUADS", 2048), ("20000", "QUADS", 2048), (True, "QUADS", 2048),
                    (20000, "EVIL", 2048), (20000, "QUADS", 99999), (20000, "QUADS", False), (2e4, "QUADS", 2048)):
            with self.assertRaises(safety.Refused, msg=bad):
                safety.settings(*bad)


    def test_engine(self):
        self.assertEqual(safety.settings(20000, "TRIS", 2048, "UNREAL")["engine"], "UNREAL")
        for bad in ("unreal", "EVIL", None, 1):
            with self.assertRaises(safety.Refused, msg=bad):
                safety.settings(20000, "TRIS", 2048, bad)

    def test_own_counts(self):
        self.assertEqual(safety.settings(0, "QUADS", 0, target_polygons=8000)["target_tris"], 16000)
        self.assertEqual(safety.settings(0, "TRIS", 0, target_polygons=8000)["target_tris"], 8000)
        checked = safety.settings(20000, "TRIS", 0, lod_tris=[9000, 3000])
        self.assertEqual((checked["lods"], checked["lod_tris"]), (2, [9000, 3000]))
        self.assertEqual(safety.settings(20000, "TRIS", 0, detail_density=7)["detail_density"], 7.0)
        self.assertEqual(safety.settings(20000, "TRIS", 0)["symmetry"], "OFF")
        self.assertEqual(safety.settings(20000, "TRIS", 0, symmetry="AUTO")["symmetry"], "AUTO")
        for bad in ({"target_polygons": 50}, {"target_polygons": 600_000}, {"target_polygons": 1.5}, {"lod_tris": [20000]},
                    {"lod_tris": [5000, 9000]}, {"lod_tris": [5000, 5000]}, {"lod_tris": [100]}, {"lod_tris": [1, 2, 3, 4]},
                    {"lod_tris": "9000"}, {"lod_tris": [True]}, {"detail_density": 0.5}, {"detail_density": 11},
                    {"detail_density": float("nan")}, {"detail_density": True}, {"symmetry": "x"}, {"symmetry": None}):
            with self.subTest(bad=bad), self.assertRaises(safety.Refused):
                safety.settings(20000, "QUADS", 0, **bad)

    def test_lods(self):
        self.assertEqual(safety.settings(20000, "TRIS", 2048, "GLTF", 3)["lods"], 3)
        for bad in (4, -1, True, 1.0, "2"):
            with self.assertRaises(safety.Refused, msg=bad):
                safety.settings(20000, "TRIS", 2048, "GLTF", bad)

    def test_spheres(self):
        self.assertEqual(safety.spheres(None), [])
        self.assertEqual(safety.spheres([{"center": [0, 1, 2], "radius": 0.5}])[0]["center"], [0.0, 1.0, 2.0])
        for bad in ("x", [1], [{"center": [0, 0], "radius": 1}], [{"center": [0, 0, 0], "radius": 0}], [{"center": [0, 0, float("nan")], "radius": 1}],
                    [{"center": [0, 0, True], "radius": 1}], [{"center": [0, 0, 0], "radius": 1}] * 17, [{"center": "0,0,0", "radius": 1}]):
            with self.assertRaises(safety.Refused, msg=bad):
                safety.spheres(bad)

    def test_texture_files(self):
        folder = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(folder, ignore_errors=True))
        glb, fbx = os.path.join(folder, "a.glb"), os.path.join(folder, "a.fbx")
        self.assertEqual(safety.texture_files(glb, "GLTF", 2048), [])
        self.assertEqual(safety.texture_files(os.path.join(folder, "a.blend"), "UNREAL", 2048), [])
        self.assertEqual(safety.texture_files(fbx, "UNREAL", 0), [])
        self.assertEqual(len(safety.texture_files(fbx, "GLTF", 2048)), 3)
        self.assertEqual(len(safety.texture_files(glb, "UNITY", 2048)), 4)
        open(os.path.join(folder, "a_orm.png"), "w").close()
        with self.assertRaises(safety.Refused):
            safety.texture_files(glb, "UNREAL", 2048)


class Server(unittest.TestCase):
    def ask(self, *messages):
        lines = "".join(json.dumps(m) + "\n" if isinstance(m, dict) else m + "\n" for m in messages)
        home = tempfile.mkdtemp()
        env = dict(os.environ, HOME=home, USERPROFILE=home)
        done = subprocess.run([sys.executable, os.path.join(ADDON, "mcp_server.py")], input=lines, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=30, env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        return [json.loads(line) for line in done.stdout.splitlines()]

    def call(self, tool, **arguments):
        return {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": tool, "arguments": arguments}}

    def test_handshake_and_rubbish(self):
        answers = self.ask("not json", {"jsonrpc": "2.0", "id": 0, "method": "initialize", "params": {}},
                           {"jsonrpc": "2.0", "method": "notifications/initialized"},
                           {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "nope"}, "[]", "5")
        self.assertEqual(answers[0]["result"]["serverInfo"]["name"], "shapekeep")
        self.assertEqual(len(answers[1]["result"]["tools"]), 7)
        self.assertEqual(answers[2]["error"]["code"], -32601)
        self.assertEqual(len(answers), 3)

    def test_refusals(self):
        for message in (self.call("process_model", path=r"\\evil\s\a.glb", output="b.glb"), self.call("analyze_model", path="secrets.txt"),
                        self.call("process_scene_object", object="Cube", mode="EVIL"), self.call("__import__", name="os"), {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": [1]},
                        self.call("list_scene_objects"), self.call("get_report", job_id="job99"),
                        self.call("process_folder", folder=r"\\evil\s", output_folder="x"), self.call("process_folder", folder=".", output_folder=".", output_format="exe")):
            answer = self.ask(message)[0]["result"]
            self.assertTrue(answer["isError"], message)


if __name__ == "__main__":
    unittest.main()
