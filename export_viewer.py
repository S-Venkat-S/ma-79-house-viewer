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
