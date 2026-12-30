"""
MA # 79 — One-Command Web Viewer Exporter & Publisher

Run from VS Code terminal (without opening Blender UI):
    python export_viewer.py
    python export_viewer.py -m "Updated elevation"
    python export_viewer.py --no-push

Also works directly inside Blender (Scripting -> Run Script) or via:
    blender --background MA_79_house.blend --python export_viewer.py
"""

import argparse
import glob
import json
import math
import os
import shutil
import subprocess
import sys
import time

try:
    import bpy
    from mathutils import Vector
    IN_BLENDER = True
except ImportError:
    IN_BLENDER = False


def to_gltf_vec(v):
    """Convert Blender Z-up vector to glTF/Three.js Y-up vector."""
    return [round(float(v.x), 4), round(float(v.z), 4), round(float(-v.y), 4)]


def export_web_viewer():
    blend_dir = os.path.dirname(bpy.data.filepath) if bpy.data.filepath else os.getcwd()
    out_dir = os.path.join(blend_dir, "viewer")
    os.makedirs(out_dir, exist_ok=True)
    glb_path = os.path.join(out_dir, "MA_79_house.glb")
    manifest_path = os.path.join(out_dir, "manifest.json")

    view_layer = bpy.context.view_layer
    orig_lc_hide = {}
    orig_obj_hide = {}
    obj_to_paths = {}

    def walk_lc(lc, parent_path=""):
        col = lc.collection
        path = f"{parent_path}/{col.name}" if parent_path else col.name
        orig_lc_hide[lc] = lc.hide_viewport

        if lc != view_layer.layer_collection:
            for obj in col.objects:
                obj_to_paths.setdefault(obj.name, [])
                if path not in obj_to_paths[obj.name]:
                    obj_to_paths[obj.name].append(path)

        children = [walk_lc(child, path) for child in lc.children]
        if lc == view_layer.layer_collection:
            return children

        return {
            "name": col.name,
            "path": path,
            "hidden": bool(lc.hide_viewport or col.hide_viewport),
            "object_count": len(col.objects),
            "children": children,
        }

    collection_tree = walk_lc(view_layer.layer_collection)

    for obj in bpy.data.objects:
        orig_obj_hide[obj.name] = obj.hide_viewport
        obj["col_paths"] = json.dumps(obj_to_paths.get(obj.name, []))

    cameras = []
    cam_objs = [o for o in bpy.data.objects if o.type == "CAMERA" and o.name.startswith("Cam_")]
    if not cam_objs:
        cam_objs = [o for o in bpy.data.objects if o.type == "CAMERA"]
    cam_objs.sort(key=lambda o: o.name)

    for cam in cam_objs:
        mat = cam.matrix_world
        pos = mat.to_translation()
        forward = (mat.to_3x3() @ Vector((0.0, 0.0, -1.0))).normalized()
        target = pos + forward * 12.0
        if target.z < 0.0:
            target.z = 0.0
        fov_rad = cam.data.angle_y if hasattr(cam.data, "angle_y") else cam.data.angle
        cameras.append({
            "name": cam.name,
            "label": cam.name.replace("Cam_", "").replace("_", " "),
            "position": to_gltf_vec(pos),
            "target": to_gltf_vec(target),
            "fov": round(math.degrees(fov_rad), 2),
            "lens_mm": round(float(cam.data.lens), 1),
        })

    # Unhide everything temporarily so hidden optional collections are included in the GLB
    for lc in orig_lc_hide:
        lc.hide_viewport = False
    for obj in bpy.data.objects:
        obj.hide_viewport = False

    try:
        bpy.ops.export_scene.gltf(
            filepath=glb_path,
            export_format="GLB",
            use_selection=False,
            export_yup=True,
            export_apply=True,
            export_extras=True,
            export_cameras=True,
            export_lights=False,
            export_materials="EXPORT",
        )
    finally:
        for lc, hidden in orig_lc_hide.items():
            lc.hide_viewport = hidden
        for obj_name, hidden in orig_obj_hide.items():
            if obj_name in bpy.data.objects:
                bpy.data.objects[obj_name].hide_viewport = hidden

    manifest = {
        "model": "MA_79_house.glb",
        "version": int(time.time()),
        "title": "MA # 79 — 3D House Model",
        "collections": collection_tree,
        "cameras": cameras,
    }
    with open(manifest_path, "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    size_mb = os.path.getsize(glb_path) / (1024 * 1024)
    print(f"[export_viewer] Exported {glb_path} ({size_mb:.2f} MB) with {len(cameras)} cameras.")
    export_floorplan_json(out_dir, manifest["version"])


def _convex_hull_2d(pts):
    """Andrew's monotone chain 2D convex hull for clean rectangular/diagonal footprints."""
    pts = sorted(set((round(p[0], 3), round(p[1], 3)) for p in pts))
    if len(pts) <= 2:
        return [list(p) for p in pts]

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], p) <= 0:
            lower.pop()
        lower.append(p)
    upper = []
    for p in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], p) <= 0:
            upper.pop()
        upper.append(p)
    return [list(p) for p in (lower[:-1] + upper[:-1])]


def _obj_footprint(obj):
    M_TO_FT = 3.28084
    if obj.type == "MESH" and len(obj.data.vertices) > 0:
        pts = [obj.matrix_world @ v.co for v in obj.data.vertices]
        xs = [p.x * M_TO_FT for p in pts]
        ys = [p.y * M_TO_FT for p in pts]
        zs = [p.z * M_TO_FT for p in pts]
        poly = _convex_hull_2d([(p.x * M_TO_FT, p.y * M_TO_FT) for p in pts])
        return {
            "name": obj.name,
            "cx": round((min(xs) + max(xs)) / 2, 2),
            "cy": round((min(ys) + max(ys)) / 2, 2),
            "cz": round((min(zs) + max(zs)) / 2, 2),
            "minZ": round(min(zs), 2),
            "maxZ": round(max(zs), 2),
            "w": round(max(xs) - min(xs), 2),
            "d": round(max(ys) - min(ys), 2),
            "poly": poly,
        }
    loc = obj.matrix_world.translation
    return {
        "name": obj.name,
        "cx": round(loc.x * M_TO_FT, 2),
        "cy": round(loc.y * M_TO_FT, 2),
        "cz": round(loc.z * M_TO_FT, 2),
        "minZ": round(loc.z * M_TO_FT, 2),
        "maxZ": round(loc.z * M_TO_FT, 2),
        "w": 0.0,
        "d": 0.0,
        "poly": [],
    }


def _classify_mep(name):
    ln = name.lower()
    if "switch" in ln:
        return "switch"
    if "ac_" in ln or "geyser" in ln or "wm_" in ln or "ev_" in ln or "fridge" in ln or "dishwasher" in ln or "chimney" in ln or "mixi" in ln or "island" in ln or "pc_desk" in ln:
        return "power_16a"
    if "solar" in ln or "eb_" in ln or "mcb" in ln:
        return "power_main"
    if "cctv" in ln or "router" in ln or "ha_" in ln or "fiber" in ln or "tv_" in ln:
        return "data_cctv"
    if "plumb" in ln:
        return "plumbing"
    return "socket_6a"


def export_floorplan_json(out_dir, version):
    M_TO_FT = 3.28084
    fp_path = os.path.join(out_dir, "floorplan_data.json")

    def col_objs(name):
        c = bpy.data.collections.get(name)
        if not c:
            return []
        objs = list(c.objects)
        for child in c.children_recursive:
            objs.extend(child.objects)
        return objs

    def empty_floor():
        return {
            "walls": [], "columns": [], "openings": [],
            "furniture": [], "lights": [], "fans": [],
            "mep": [], "labels": [],
        }

    data = {
        "version": version,
        "title": "MA # 79 — 2D Floor Plan & Wiring Diagram",
        "site": {"walls": [], "columns": [], "utilities": [], "slabs": [], "labels": []},
        "gf": empty_floor(),
        "ff": empty_floor(),
    }

    # Site & Compound
    for o in col_objs("01_Site_and_Compound"):
        if o.type != "MESH":
            continue
        fp = _obj_footprint(o)
        ln = o.name.lower()
        if "compound_wall" in ln:
            data["site"]["walls"].append(fp)
        elif "cw_col" in ln:
            data["site"]["columns"].append(fp)
        elif any(k in ln for k in ("bore", "septic", "sump", "leach", "rwh", "shed", "compressor")):
            data["site"]["utilities"].append(fp)

    for o in col_objs("02_Plinth_and_Structure"):
        if o.type != "MESH":
            continue
        ln = o.name.lower()
        if any(k in ln for k in ("porch", "verandah", "step", "pathway", "pad", "rear_door")):
            data["site"]["slabs"].append(_obj_footprint(o))

    # Structural Columns
    for o in col_objs("00_Structural_Fixed"):
        if o.type != "MESH":
            continue
        if o.name.startswith("C") or "col_" in o.name.lower():
            fp = _obj_footprint(o)
            if fp["minZ"] < 16.0 and fp["maxZ"] > 5.5:
                data["gf"]["columns"].append(fp)
            if fp["maxZ"] > 17.5:
                data["ff"]["columns"].append(fp)

    # GF & FF Walls (skip floor/roof slabs so walls stay crisp)
    for o in col_objs("03_Ground_Floor"):
        if o.type != "MESH":
            continue
        ln = o.name.lower()
        if "wall" in ln or "parapet" in ln:
            fp = _obj_footprint(o)
            if "lintel" not in ln:  # lintels sit above doors/windows
                data["gf"]["walls"].append(fp)

    for o in col_objs("04_First_Floor"):
        if o.type != "MESH":
            continue
        ln = o.name.lower()
        if "wall" in ln or "parapet" in ln:
            fp = _obj_footprint(o)
            if "lintel" not in ln:
                data["ff"]["walls"].append(fp)

    # Doors & Windows
    for o in col_objs("08_Door_Window_Placeholders"):
        if o.type != "MESH":
            continue
        if "rail" in o.name.lower():
            continue
        fp = _obj_footprint(o)
        fp["kind"] = "door" if o.name.startswith("Door_") else "window"
        if fp["cz"] < 16.6:
            data["gf"]["openings"].append(fp)
        else:
            data["ff"]["openings"].append(fp)

    # Furniture, Appliances, Panels
    skip_furn = ("_door", "_handle", "_pillow", "_mat", "_leg", "_tap", "_seat", "_frame")
    for o in col_objs("10_Interior_Furniture"):
        if o.type != "MESH":
            continue
        if any(s in o.name.lower() for s in skip_furn) and "maindoor" not in o.name.lower():
            continue
        fp = _obj_footprint(o)
        if fp["cz"] < 16.6:
            data["gf"]["furniture"].append(fp)
        else:
            data["ff"]["furniture"].append(fp)

    # Lights & Fans
    for o in col_objs("11_Ceiling_Lights_Fans"):
        if o.type == "LIGHT" and o.name.startswith("Light_Pt_"):
            fp = _obj_footprint(o)
            target = data["ff"] if "_FF_" in o.name or fp["cz"] > 18.0 else data["gf"]
            target["lights"].append(fp)
        elif o.type == "MESH" and o.name.startswith("Fan_") and o.name.endswith("_Hub"):
            fp = _obj_footprint(o)
            target = data["ff"] if "_FF_" in o.name or fp["cz"] > 18.0 else data["gf"]
            target["fans"].append(fp)

    # MEP Points (skip sub-pin/rocker geometry)
    for o in col_objs("12_MEP_Points"):
        if o.type != "MESH":
            continue
        ln = o.name.lower()
        if any(ln.endswith(suf) for suf in ("_pine", "_pinl", "_pinn", "_rocker", "_rocker1", "_rocker2")):
            continue
        fp = _obj_footprint(o)
        fp["category"] = _classify_mep(o.name)
        if fp["category"] == "plumbing":
            continue
        if fp["cz"] < 16.6:
            fp["ffl"] = round(fp["cz"] - 5.0, 2)
            data["gf"]["mep"].append(fp)
        else:
            fp["ffl"] = round(fp["cz"] - 17.0, 2)
            data["ff"]["mep"].append(fp)

    # Room Labels
    for o in col_objs("06_Room_Labels"):
        if o.type != "FONT":
            continue
        fp = _obj_footprint(o)
        fp["text"] = o.data.body.replace("\n", " ")
        if o.name.startswith("Site_"):
            data["site"]["labels"].append(fp)
        elif o.name.startswith("FF_"):
            data["ff"]["labels"].append(fp)
        else:
            data["gf"]["labels"].append(fp)

    with open(fp_path, "w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    print(f"[export_viewer] Exported 2D floorplan data to {fp_path}")


def find_blender():
    candidates = [
        r"E:\SteamLibrary\steamapps\common\Blender\blender.exe",
        shutil.which("blender"),
    ]
    candidates.extend(
        sorted(glob.glob(r"C:\Program Files\Blender Foundation\Blender*\blender.exe"), reverse=True)
    )
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    raise FileNotFoundError("Could not find blender.exe. Set its path in find_blender().")


def cli_publish():
    parser = argparse.ArgumentParser(description="Headlessly export MA_79_house.blend and push to GitHub Pages.")
    parser.add_argument("-m", "--message", default="Update 3D model", help="Git commit message")
    parser.add_argument("--no-push", action="store_true", help="Export viewer files locally without pushing")
    args = parser.parse_args()

    repo_dir = os.path.dirname(os.path.abspath(__file__))
    blend_file = os.path.join(repo_dir, "MA_79_house.blend")
    blender_exe = find_blender()

    print(f"Exporting GLB + manifest headlessly via: {blender_exe}")
    subprocess.run(
        [blender_exe, "--background", blend_file, "--python", os.path.abspath(__file__)],
        cwd=repo_dir,
        check=True,
    )

    if args.no_push:
        print("Export complete (skipped git push due to --no-push).")
        return

    subprocess.run(["git", "add", "viewer/"], cwd=repo_dir, check=True)
    status = subprocess.run(
        ["git", "status", "--porcelain", "viewer/"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        check=True,
    )
    if not status.stdout.strip():
        print("No changes in viewer/ to push.")
        return

    subprocess.run(["git", "commit", "-m", args.message], cwd=repo_dir, check=True)
    subprocess.run(["git", "push", "origin", "main"], cwd=repo_dir, check=True)
    print("Pushed! Live viewer: https://s-venkat-s.github.io/ma-79-house-viewer/")


if __name__ == "__main__":
    if IN_BLENDER:
        export_web_viewer()
    else:
        cli_publish()
