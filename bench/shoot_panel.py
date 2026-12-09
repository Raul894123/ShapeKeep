"""python shoot_panel.py model.blend out.png: install the built add-on in the test profile and screenshot the panel after a real run."""
import os, subprocess, sys
HERE = os.path.dirname(os.path.abspath(__file__))
B = r"C:\Program Files (x86)\Steam\steamapps\common\Blender\blender.exe"
model, out = map(os.path.abspath, sys.argv[1:3])
prof = os.path.join(HERE, "profile"); env = dict(os.environ, BLENDER_USER_RESOURCES=prof)
dist = os.path.join(HERE, "..", "dist"); zipf = os.path.join(dist, [f for f in os.listdir(dist) if f.endswith(".zip")][0])
print(subprocess.run([B, "--command", "extension", "install-file", "-r", "user_default", "--enable", zipf], env=env, capture_output=True, text=True, errors="replace").stdout[-120:])
with open(out + ".log", "w", encoding="utf-8", errors="replace") as log:
    subprocess.run([B, "--enable-event-simulate", "--window-geometry", "40", "40", "1600", "900", "--python", os.path.join(HERE, "gui_page.py"), "--", model, out],
                   env=env, stdout=log, stderr=log, timeout=900)
