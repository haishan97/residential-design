"""Trusted Blender-side builder for DeepSeek procedural furniture specs.

This script is executed by ``blender --background --python``. It never
evaluates model output as Python: the JSON spec only supplies primitive shapes,
normalised positions/sizes and material parameters. The resulting mesh is
scaled to the requested millimetre dimensions, placed with its pivot at the
bottom centre, exported as GLB and rendered to a small preview image.
"""
from __future__ import annotations

import json
import math
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Vector

ALLOWED_SHAPES = {"box", "rounded_box", "cushion", "cylinder", "ellipsoid", "cone"}


def srgb_to_linear(channel: float) -> float:
    if channel <= 0.04045:
        return channel / 12.92
    return ((channel + 0.055) / 1.055) ** 2.4


def parse_hex(value: str, fallback: str = "#b8b0a2") -> tuple[float, float, float, float]:
    raw = str(value or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    try:
        if len(raw) != 6:
            raise ValueError
        rgb = [int(raw[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    except ValueError:
        if value != fallback:
            return parse_hex(fallback, fallback)
        rgb = [0.72, 0.69, 0.64]
    linear = [srgb_to_linear(c) for c in rgb]
    return (linear[0], linear[1], linear[2], 1.0)


def clear_scene() -> None:
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for datablocks in (bpy.data.meshes, bpy.data.curves, bpy.data.materials, bpy.data.lights, bpy.data.cameras):
        for block in list(datablocks):
            if block.users == 0:
                datablocks.remove(block)


def make_material(name: str, color: str, roughness: float, metallic: float):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    bsdf = nodes.get("Principled BSDF")
    if bsdf is None:
        for node in nodes:
            if node.type == "BSDF_PRINCIPLED":
                bsdf = node
                break
    if bsdf is not None:
        bsdf.inputs["Base Color"].default_value = parse_hex(color)
        bsdf.inputs["Roughness"].default_value = max(0.0, min(1.0, float(roughness)))
        bsdf.inputs["Metallic"].default_value = max(0.0, min(1.0, float(metallic)))
    mat.diffuse_color = parse_hex(color)
    return mat


def apply_transform(obj) -> None:
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    obj.select_set(False)


def create_part(part: dict, width: float, depth: float, height: float, index: int):
    shape = str(part.get("shape", "box"))
    if shape not in ALLOWED_SHAPES:
        shape = "box"
    center = part.get("center") or [0.5, 0.5, 0.5]
    size = part.get("size") or [0.2, 0.2, 0.2]
    cx = (float(center[0]) - 0.5) * width
    cy = (float(center[1]) - 0.5) * depth
    cz = float(center[2]) * height
    sx = max(0.003, float(size[0]) * width)
    sy = max(0.003, float(size[1]) * depth)
    sz = max(0.003, float(size[2]) * height)
    color = str(part.get("color") or "#b8b0a2")
    roughness = float(part.get("roughness", 0.75))
    metallic = float(part.get("metallic", 0.0))
    bevel = max(0.0, min(0.5, float(part.get("bevel", 0.18))))
    taper = max(0.05, min(1.0, float(part.get("taper", 0.55))))
    rotation = part.get("rotation_deg") or [0.0, 0.0, 0.0]

    if shape == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.5, depth=1.0, location=(cx, cy, cz))
        obj = bpy.context.active_object
        obj.scale = (sx, sy, sz)
        apply_transform(obj)
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
        except Exception:
            pass
    elif shape == "ellipsoid":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16, radius=0.5, location=(cx, cy, cz))
        obj = bpy.context.active_object
        obj.scale = (sx, sy, sz)
        apply_transform(obj)
        bpy.ops.object.shade_smooth()
    elif shape == "cone":
        bpy.ops.mesh.primitive_cone_add(
            vertices=32, radius1=0.5, radius2=0.5 * taper, depth=1.0, location=(cx, cy, cz)
        )
        obj = bpy.context.active_object
        obj.scale = (sx, sy, sz)
        apply_transform(obj)
        try:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(35))
        except Exception:
            pass
    else:
        bpy.ops.mesh.primitive_cube_add(size=1.0, location=(cx, cy, cz))
        obj = bpy.context.active_object
        obj.scale = (sx, sy, sz)
        apply_transform(obj)
        if shape in {"rounded_box", "cushion"}:
            fraction = bevel if shape == "rounded_box" else max(bevel, 0.34)
            bevel_width = min(sx, sy, sz) * min(0.49, max(0.0, fraction))
            if bevel_width > 0.0005:
                mod = obj.modifiers.new(name="SoftEdges", type="BEVEL")
                mod.width = bevel_width
                mod.segments = 4 if shape == "cushion" else 3
                mod.limit_method = "ANGLE"
                mod.angle_limit = math.radians(30)
                bpy.context.view_layer.objects.active = obj
                obj.select_set(True)
                try:
                    bpy.ops.object.modifier_apply(modifier=mod.name)
                except Exception:
                    obj.modifiers.remove(mod)
                obj.select_set(False)
            if shape == "cushion":
                try:
                    bpy.ops.object.shade_smooth()
                except Exception:
                    pass
    obj.name = f"part_{index}_{part.get('name', shape)}"[:60]
    obj.rotation_euler = tuple(math.radians(float(v)) for v in rotation[:3])
    apply_transform(obj)
    mat = make_material(f"mat_{index}_{color.lstrip('#')}", color, roughness, metallic)
    obj.data.materials.append(mat)
    return obj


def compute_bbox(obj):
    bpy.context.view_layer.update()
    corners = [obj.matrix_world @ Vector(corner) for corner in obj.bound_box]
    xs = [c.x for c in corners]
    ys = [c.y for c in corners]
    zs = [c.z for c in corners]
    return min(xs), max(xs), min(ys), max(ys), min(zs), max(zs)


def build_model(spec: dict):
    width = float(spec["width_mm"]) / 1000.0
    depth = float(spec["depth_mm"]) / 1000.0
    height = float(spec["height_mm"]) / 1000.0
    parts = spec.get("parts") or []
    if not isinstance(parts, list) or not parts:
        raise ValueError("procedural spec has no parts")
    objects = []
    for index, part in enumerate(parts[:32]):
        if not isinstance(part, dict):
            continue
        objects.append(create_part(part, width, depth, height, index))
    if not objects:
        raise ValueError("no valid parts")
    bpy.ops.object.select_all(action="DESELECT")
    for obj in objects:
        obj.select_set(True)
    active = objects[0]
    bpy.context.view_layer.objects.active = active
    bpy.ops.object.join()
    obj = bpy.context.active_object
    obj.name = "procedural_furniture"
    apply_transform(obj)
    minx, maxx, miny, maxy, minz, maxz = compute_bbox(obj)
    actual_w, actual_d, actual_h = maxx - minx, maxy - miny, maxz - minz
    if min(actual_w, actual_d, actual_h) <= 1e-6:
        raise ValueError("degenerate mesh bounds")
    obj.scale = (width / actual_w, depth / actual_d, height / actual_h)
    apply_transform(obj)
    minx, maxx, miny, maxy, minz, maxz = compute_bbox(obj)
    obj.location.x -= (minx + maxx) / 2.0
    obj.location.y -= (miny + maxy) / 2.0
    obj.location.z -= minz
    apply_transform(obj)
    bpy.context.view_layer.update()
    minx, maxx, miny, maxy, minz, maxz = compute_bbox(obj)
    measured = [round((maxx - minx) * 1000.0, 2), round((maxy - miny) * 1000.0, 2), round((maxz - minz) * 1000.0, 2)]
    vertex_count = len(obj.data.vertices)
    polygon_count = len(obj.data.polygons)
    return obj, measured, vertex_count, polygon_count


def export_glb(obj, out_glb: Path) -> None:
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.export_scene.gltf(
        filepath=str(out_glb),
        export_format="GLB",
        use_selection=True,
        export_apply=True,
        export_yup=True,
    )


def setup_preview(width: float, depth: float, height: float) -> None:
    scene = bpy.context.scene
    max_dim = max(width, depth, height, 0.2)
    # World
    world = bpy.data.worlds.get("PreviewWorld") or bpy.data.worlds.new("PreviewWorld")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg is not None:
        bg.inputs["Color"].default_value = (0.78, 0.80, 0.84, 1.0)
        bg.inputs["Strength"].default_value = 0.4
    scene.world = world
    # Ground
    bpy.ops.mesh.primitive_plane_add(size=max_dim * 12.0, location=(0, 0, -0.002))
    ground = bpy.context.active_object
    ground.name = "preview_ground"
    ground_mat = make_material("preview_ground_mat", "#d7d9dc", 0.9, 0.0)
    ground.data.materials.append(ground_mat)
    # Camera
    cam_data = bpy.data.cameras.new("PreviewCamera")
    cam = bpy.data.objects.new("PreviewCamera", cam_data)
    scene.collection.objects.link(cam)
    target = Vector((0.0, 0.0, height * 0.45))
    distance = max_dim * 2.15
    cam.location = Vector((distance * 0.68, -distance * 0.95, height * 0.55 + max_dim * 0.72))
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    cam_data.lens = 55
    scene.camera = cam
    # Lights
    def add_area(name, loc, energy, size):
        data = bpy.data.lights.new(name, type="AREA")
        data.energy = energy
        data.shape = "DISK"
        data.size = size
        light = bpy.data.objects.new(name, data)
        scene.collection.objects.link(light)
        light.location = Vector(loc)
        light.rotation_euler = (Vector((0, 0, height * 0.4)) - light.location).to_track_quat("-Z", "Y").to_euler()

    add_area("Key", (max_dim * 1.8, -max_dim * 2.0, max_dim * 2.4), 48.0 * max_dim * max_dim, max_dim * 1.8)
    add_area("Fill", (-max_dim * 2.2, -max_dim * 1.2, max_dim * 1.4), 18.0 * max_dim * max_dim, max_dim * 2.0)
    add_area("Rim", (0.0, max_dim * 2.2, max_dim * 2.0), 28.0 * max_dim * max_dim, max_dim * 1.5)
    # Render settings: CPU Cycles is deterministic in headless background mode.
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 12
    try:
        scene.cycles.use_denoising = True
    except Exception:
        pass
    scene.render.resolution_x = 512
    scene.render.resolution_y = 384
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "JPEG"
    scene.render.image_settings.quality = 84
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "Standard"
    try:
        scene.view_settings.look = "Medium High Contrast"
    except Exception:
        try:
            scene.view_settings.look = "None"
        except Exception:
            pass


def main() -> int:
    argv = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else []
    if len(argv) < 4:
        print("usage: procedural_blender_worker.py input.json out.glb preview.jpg meta.json", file=sys.stderr)
        return 2
    input_path, out_glb, out_preview, out_meta = (Path(p) for p in argv[:4])
    spec = json.loads(input_path.read_text(encoding="utf-8-sig"))
    clear_scene()
    obj, measured, vertex_count, polygon_count = build_model(spec)
    export_glb(obj, out_glb)
    render_ok = False
    render_error = None
    try:
        setup_preview(float(spec["width_mm"]) / 1000.0, float(spec["depth_mm"]) / 1000.0, float(spec["height_mm"]) / 1000.0)
        bpy.context.scene.render.filepath = str(out_preview)
        bpy.ops.render.render(write_still=True)
        render_ok = out_preview.is_file() and out_preview.stat().st_size > 0
    except Exception as exc:  # preview failure must not discard a valid GLB
        render_error = f"{type(exc).__name__}: {exc}"
    meta = {
        "measured_dimensions_mm": measured,
        "target_dimensions_mm": [spec["width_mm"], spec["depth_mm"], spec["height_mm"]],
        "vertex_count": vertex_count,
        "polygon_count": polygon_count,
        "render_ok": render_ok,
        "render_error": render_error,
        "blender_version": bpy.app.version_string,
    }
    out_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if out_glb.is_file() and out_glb.stat().st_size > 0 else 3


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        traceback.print_exc()
        raise SystemExit(1) from None
