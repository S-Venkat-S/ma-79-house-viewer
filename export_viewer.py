"""
MA # 79 — One-Click Web Viewer Exporter
Run this inside Blender (Text Editor -> Run Script) or from CLI:
    blender --background MA_79_house.blend --python export_viewer.py

Exports:
    viewer/MA_79_house.glb   (all collections, including hidden options, tagged with col_paths)
    viewer/manifest.json     (collection tree, default visibility, and Cam_* viewpoints)
"""

import json
import math
import os
import time
import bpy
from mathutils import Vector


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


if __name__ == "__main__":
    export_web_viewer()
