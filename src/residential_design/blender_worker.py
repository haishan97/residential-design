"""Deterministic Blender 5.2 residential scene and multi-camera renderer."""
from __future__ import annotations

import json
import math
import sys
import traceback
from pathlib import Path

import bpy
from mathutils import Matrix, Vector


SYSTEM_COLORS = {
    "cold_water": (0.04, 0.28, 0.75, 1),
    "hot_water": (0.82, 0.10, 0.07, 1),
    "drainage": (0.30, 0.34, 0.32, 1),
    "power": (0.92, 0.50, 0.03, 1),
    "weak_current": (0.38, 0.20, 0.72, 1),
    "gas": (0.04, 0.48, 0.28, 1),
}

MATERIAL_PRESETS = {
    "mat_oak": ((0.36, 0.18, 0.07, 1), 0.46, 0.0, "wood"),
    "mat_walnut": ((0.15, 0.055, 0.025, 1), 0.42, 0.0, "wood"),
    "mat_linen_green": ((0.24, 0.36, 0.30, 1), 0.82, 0.0, "fabric"),
    "mat_linen_warm": ((0.55, 0.47, 0.37, 1), 0.84, 0.0, "fabric"),
    "mat_stone_light": ((0.58, 0.56, 0.51, 1), 0.34, 0.0, "stone"),
    "mat_cabinet_white": ((0.79, 0.76, 0.69, 1), 0.30, 0.0, "paint"),
    "mat_metal_black": ((0.03, 0.04, 0.045, 1), 0.25, 0.78, "metal"),
    "mat_glass": ((0.66, 0.82, 0.80, 1), 0.08, 0.0, "glass"),
    "mat_gray_oak": ((0.34, 0.30, 0.25, 1), 0.52, 0.0, "wood"),
    "mat_herringbone": ((0.48, 0.42, 0.34, 1), 0.50, 0.0, "wood"),
}


def principled_material(name, color, roughness=0.55, metallic=0.0, texture=None, alpha=1.0):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color[:3], alpha)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*color[:3], 1)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if texture in {"wood", "stone", "fabric"}:
        tex = nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = 4.0 if texture != "fabric" else 180.0
        tex.inputs["Detail"].default_value = 3.0
        tex.inputs["Roughness"].default_value = 0.72
        ramp = nodes.new("ShaderNodeValToRGB")
        ramp.color_ramp.elements[0].color = (*tuple(max(0.0, c * 0.55) for c in color[:3]), 1)
        ramp.color_ramp.elements[1].color = (*tuple(min(1.0, c * 1.25 + 0.04) for c in color[:3]), 1)
        links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
        links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = 0.10 if texture != "fabric" else 0.18
        bump.inputs["Distance"].default_value = 0.04 if texture != "fabric" else 0.008
        links.new(tex.outputs["Fac"], bump.inputs["Height"])
        links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    if texture == "glass":
        bsdf.inputs["Transmission Weight"].default_value = 0.82
        bsdf.inputs["IOR"].default_value = 1.45
    if alpha < 1:
        bsdf.inputs["Alpha"].default_value = alpha
        mat.surface_render_method = "DITHERED"
    return mat


def emissive_material(name, color, strength):
    mat = principled_material(name, color, .24)
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    emission_color = bsdf.inputs.get("Emission Color") or bsdf.inputs.get("Emission")
    emission_strength = bsdf.inputs.get("Emission Strength")
    if emission_color:
        emission_color.default_value = (*color[:3], 1)
    if emission_strength:
        emission_strength.default_value = strength
    return mat


def catalog_material(identifier):
    existing = bpy.data.materials.get(identifier)
    if existing:
        return existing
    color, roughness, metallic, texture = MATERIAL_PRESETS.get(
        identifier, ((0.45, 0.45, 0.43, 1), 0.65, 0.0, None)
    )
    return principled_material(identifier, color, roughness, metallic, texture)


def link_to_collection(obj, collection):
    collection.objects.link(obj)
    bpy.context.collection.objects.unlink(obj)


def cube(name, location, dimensions, mat, collection, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(location=location)
    obj = bpy.context.object
    obj.name = name
    obj.dimensions = dimensions
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    if bevel > 0:
        modifier = obj.modifiers.new("Soft edges", "BEVEL")
        modifier.width = bevel
        modifier.segments = 3
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    return obj


def cylinder_between(name, start, end, radius, mat, collection):
    start_v, end_v = Vector(start), Vector(end)
    direction = end_v - start_v
    if direction.length < 0.001:
        return None
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=radius, depth=direction.length, location=(start_v + end_v) / 2)
    obj = bpy.context.object
    obj.name = name
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = direction.to_track_quat("Z", "Y")
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    return obj


def parent_parts_at_origin(root, parts, x, z):
    root.location = (x, 0, z)
    for part in parts:
        part.parent = root
        part.location.x -= x
        part.location.z -= z


def add_sofa(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    parts = [
        cube("Sofa base", (x, height * .23, z), (width, height * .32, depth), mat, collection, .045),
        cube("Sofa back", (x, height * .65, z + depth * .41), (width, height * .70, depth * .18), mat, collection, .055),
        cube("Sofa arm L", (x - width * .46, height * .48, z), (width * .10, height * .55, depth), mat, collection, .05),
        cube("Sofa arm R", (x + width * .46, height * .48, z), (width * .10, height * .55, depth), mat, collection, .05),
    ]
    cushion_width = width * .27
    for index in range(3):
        parts.append(cube(f"Sofa cushion {index+1}", (x + (index - 1) * cushion_width, height * .46, z - depth * .08), (cushion_width * .92, height * .18, depth * .70), mat, collection, .045))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_bed(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = principled_material(f"{asset['id']}_bedding", (0.82, 0.80, 0.73, 1), 0.88, 0.0, "fabric")
    parts = [
        cube("Bed frame", (x, .16, z), (width, .30, depth), catalog_material("mat_walnut"), collection, .025),
        cube("Mattress", (x, .40, z), (width * .96, .28, depth * .93), white, collection, .06),
        cube("Headboard", (x, height * .54, z + depth * .47), (width, height, .16), mat, collection, .05),
        cube("Pillow L", (x - width * .24, .64, z + depth * .29), (width * .38, .14, depth * .22), white, collection, .05),
        cube("Pillow R", (x + width * .24, .64, z + depth * .29), (width * .38, .14, depth * .22), white, collection, .05),
        cube("Folded duvet", (x, .61, z - depth * .20), (width * .92, .08, depth * .46), mat, collection, .035),
    ]
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_table(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    parts = [cube("Table top", (x, height - .045, z), (width, .09, depth), mat, collection, .025)]
    leg_mat = catalog_material("mat_metal_black")
    for dx in (-.42, .42):
        for dz in (-.36, .36):
            parts.append(cube("Table leg", (x + width * dx, height * .47, z + depth * dz), (.055, height * .90, .055), leg_mat, collection, .008))
    if "dining" in asset.get("catalog_id", ""):
        chair_mat = catalog_material("mat_linen_warm")
        for index in (-1, 0, 1):
            for side in (-1, 1):
                chair_x = x + index * width * .29
                chair_z = z + side * depth * .82
                parts.extend(
                    [
                        cube("Dining chair seat", (chair_x, .46, chair_z), (width * .21, .10, .42), chair_mat, collection, .025),
                        cube("Dining chair back", (chair_x, .70, chair_z + side * .18), (width * .21, .48, .08), chair_mat, collection, .025),
                        cube("Dining chair base", (chair_x, .23, chair_z), (.045, .46, .045), leg_mat, collection, .006),
                    ]
                )
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_cabinet(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = catalog_material("mat_cabinet_white")
    metal = catalog_material("mat_metal_black")
    parts = [
        cube("Cabinet carcass", (x, height / 2, z), (width, height, depth), mat, collection, .018),
        cube("Cabinet door L", (x - width * .245, height / 2, z - depth * .51), (width * .48, height * .94, .025), white, collection, .006),
        cube("Cabinet door R", (x + width * .245, height / 2, z - depth * .51), (width * .48, height * .94, .025), white, collection, .006),
        cube("Cabinet handle L", (x - .035, height * .53, z - depth * .55), (.025, .26, .035), metal, collection, .004),
        cube("Cabinet handle R", (x + .035, height * .53, z - depth * .55), (.025, .26, .035), metal, collection, .004),
    ]
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_chair(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    parts = [
        cube("Chair seat", (x, .45, z), (width, .15, depth), mat, collection, .04),
        cube("Chair back", (x, height * .72, z + depth * .42), (width, height * .58, .13), mat, collection, .04),
    ]
    for dx in (-.38, .38):
        for dz in (-.34, .34):
            parts.append(cube("Chair leg", (x + width * dx, .22, z + depth * dz), (.045, .44, .045), catalog_material("mat_metal_black"), collection, .006))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_table_lamp(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    metal = catalog_material("mat_metal_black")
    shade_mat = emissive_material(f"{asset['id']}_warm_shade", (1.0, .66, .32, 1), 2.2)
    parts = [
        cube("Lamp base", (x, .035, z), (width * .72, .07, depth * .72), metal, collection, .025),
        cube("Lamp stem", (x, height * .34, z), (.045, height * .62, .045), metal, collection, .012),
    ]
    bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=width * .45, radius2=width * .28, depth=height * .32, location=(x, height * .78, z))
    shade = bpy.context.object; shade.name = "Lamp shade"; shade.data.materials.append(shade_mat); link_to_collection(shade, collection); parts.append(shade)
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_asset(asset, collection):
    mat = catalog_material(asset["material_id"])
    category = asset["category"]
    if category == "sofa": return add_sofa(asset, mat, collection)
    if category == "bed": return add_bed(asset, mat, collection)
    if category == "table": return add_table(asset, mat, collection)
    if category == "chair": return add_chair(asset, mat, collection)
    if category == "table_lamp": return add_table_lamp(asset, mat, collection)
    return add_cabinet(asset, mat, collection)


def add_wall_with_openings(wall, preview, height, material, collection):
    sx, sz = wall["start"]["x_mm"] / 1000, wall["start"]["y_mm"] / 1000
    ex, ez = wall["end"]["x_mm"] / 1000, wall["end"]["y_mm"] / 1000
    dx, dz = ex - sx, ez - sz
    length = math.hypot(dx, dz)
    if length < .12:
        return []
    ux, uz = dx / length, dz / length
    angle = -math.atan2(dz, dx)
    thickness = wall["width_mm"] / 1000
    records = []

    def part(name, start_m, end_m, bottom_m, top_m):
        if end_m - start_m < .03 or top_m - bottom_m < .03:
            return
        center = (start_m + end_m) / 2
        obj = cube(
            name,
            (sx + ux * center, (bottom_m + top_m) / 2, sz + uz * center),
            (end_m - start_m, top_m - bottom_m, thickness),
            material,
            collection,
            .006,
        )
        obj.rotation_euler[1] = angle
        obj["host_wall_id"] = wall["id"]
        records.append((obj, (sx, sz), (ex, ez)))

    hosted = []
    source_is_cad = preview["construction"].get("source") == "cad_import"
    for opening in preview["construction"].get("openings", []):
        if source_is_cad or not opening.get("eligible_for_blender", True):
            continue
        if opening.get("host_wall_id") != wall["id"]:
            continue
        px = opening["position"]["x_mm"] / 1000 - sx
        pz = opening["position"]["y_mm"] / 1000 - sz
        hosted.append((max(0.0, min(length, px * ux + pz * uz)), opening))
    hosted.sort(key=lambda item: item[0])
    cursor = 0.0
    for index, (center, opening) in enumerate(hosted, start=1):
        half = min(opening["width_mm"] / 2000, length / 2)
        start_m, end_m = max(cursor, center - half), min(length, center + half)
        part(f"{wall['id']} segment {index}", cursor, start_m, 0, height)
        if opening["kind"] == "door":
            part(f"{wall['id']} door head", start_m, end_m, min(height, opening.get("height_mm", 2100) / 1000), height)
        else:
            sill = opening.get("sill_height_mm", 900) / 1000
            opening_top = min(height, sill + min(1.42, opening.get("height_mm", 1420) / 1000))
            part(f"{wall['id']} window sill wall", start_m, end_m, 0, sill)
            part(f"{wall['id']} window head", start_m, end_m, opening_top, height)
        cursor = max(cursor, end_m)
    part(f"{wall['id']} final segment", cursor, length, 0, height)
    return records


def add_staircase(stair, collection):
    cx, cz = stair["center"]["x_mm"] / 1000, stair["center"]["y_mm"] / 1000
    width, length = stair["width_mm"] / 1000, stair["length_mm"] / 1000
    total_height = stair["floor_height_mm"] / 1000
    steps = stair["steps_per_flight"]
    landing_depth = max(1.0, min(length * .28, width * .62))
    run_length = length - landing_depth
    tread = run_length / steps
    run_start = -length / 2
    run_end = run_start + run_length
    flight_width = width * .43
    rise = total_height / (steps * 2)
    concrete = principled_material("Stair stone", (0.42, 0.40, 0.36, 1), .34, 0.0, "stone")
    metal = catalog_material("mat_metal_black")
    root = bpy.data.objects.new(stair["id"], None); collection.objects.link(root)

    def world(local_x, local_z):
        angle = math.radians(stair.get("orientation_deg", 0))
        return (cx + local_x * math.cos(angle) - local_z * math.sin(angle), cz + local_x * math.sin(angle) + local_z * math.cos(angle))

    stair_angle = math.radians(stair.get("orientation_deg", 0))
    half_height = total_height * .5
    slab_length = math.hypot(run_length, half_height)
    slope_angle = math.atan2(half_height, run_length)
    slab_z = (run_start + run_end) / 2
    for name, local_x, center_y, pitch in (
        ("Flight A support slab", -width * .25, half_height * .5 - .08, -slope_angle),
        ("Flight B support slab", width * .25, half_height * 1.5 - .08, slope_angle),
    ):
        slab_x, slab_world_z = world(local_x, slab_z)
        slab = cube(
            name,
            (slab_x, center_y, slab_world_z),
            (flight_width * .92, .16, slab_length),
            concrete,
            collection,
            .012,
        )
        slab.rotation_euler[0] = pitch
        slab.rotation_euler[1] = stair_angle
        slab.parent = root

    tread_thickness = max(.09, min(.14, rise * .72))
    for index in range(steps):
        x, z = world(-width * .25, run_start + tread * (index + .5))
        top_y = rise * (index + 1)
        step = cube(f"Flight A {index+1}", (x, top_y - tread_thickness / 2, z), (flight_width, tread_thickness, tread * 1.08), concrete, collection, .012)
        step.rotation_euler[1] = stair_angle; step.parent = root
    landing_x, landing_z = world(0, run_end + landing_depth / 2)
    landing_thickness = max(.14, rise)
    landing = cube("Half landing", (landing_x, total_height * .5 - landing_thickness / 2, landing_z), (width, landing_thickness, landing_depth), concrete, collection, .012)
    landing.rotation_euler[1] = math.radians(stair.get("orientation_deg", 0)); landing.parent = root
    for index in range(steps):
        x, z = world(width * .25, run_end - tread * (index + .5))
        top_y = half_height + rise * (index + 1)
        step = cube(f"Flight B {index+1}", (x, top_y - tread_thickness / 2, z), (flight_width, tread_thickness, tread * 1.08), concrete, collection, .012)
        step.rotation_euler[1] = stair_angle; step.parent = root

    def railing(name, local_x, start_z, end_z, start_y, end_y):
        start_x, start_world_z = world(local_x, start_z)
        end_x, end_world_z = world(local_x, end_z)
        rail = cylinder_between(name, (start_x, start_y + 1.0, start_world_z), (end_x, end_y + 1.0, end_world_z), .022, metal, collection)
        if rail:
            rail.parent = root
        for post_index in range(5):
            fraction = post_index / 4
            post_z = start_z + (end_z - start_z) * fraction
            step_y = start_y + (end_y - start_y) * fraction
            post_x, post_world_z = world(local_x, post_z)
            post = cylinder_between(
                f"{name} post {post_index + 1}",
                (post_x, step_y + .04, post_world_z),
                (post_x, step_y + 1.0, post_world_z),
                .016,
                metal,
                collection,
            )
            if post:
                post.parent = root

    railing("Flight A outer rail", -width * .48, run_start, run_end, 0, total_height * .5)
    railing("Flight B outer rail", width * .48, run_end, run_start, total_height * .5, total_height)
    platform_y = total_height * .5
    rail_z = run_end + landing_depth * .88
    left_x, left_z = world(-width * .48, rail_z)
    right_x, right_z = world(width * .48, rail_z)
    platform_rail = cylinder_between(
        "Landing guard rail",
        (left_x, platform_y + 1.0, left_z),
        (right_x, platform_y + 1.0, right_z),
        .022,
        metal,
        collection,
    )
    if platform_rail:
        platform_rail.parent = root
    for local_x in (-width * .48, 0, width * .48):
        post_x, post_z = world(local_x, rail_z)
        post = cylinder_between(
            "Landing guard post",
            (post_x, platform_y + .04, post_z),
            (post_x, platform_y + 1.0, post_z),
            .016,
            metal,
            collection,
        )
        if post:
            post.parent = root
    return root


def add_opening_frames(preview, collection):
    wood = catalog_material("mat_walnut")
    entry_mat = principled_material("Entry security door", (0.11, .045, .025, 1), .34, .24, "wood")
    metal = catalog_material("mat_metal_black")
    glass = catalog_material("mat_glass")
    records = []
    selected_openings = sorted(
        (
            opening
            for opening in preview["construction"]["openings"]
            if opening.get("eligible_for_blender", True)
        ),
        key=lambda opening: (not opening.get("is_entry", False), opening["id"]),
    )[:96]
    for opening in selected_openings:
        x, z = opening["position"]["x_mm"] / 1000, opening["position"]["y_mm"] / 1000
        width = min(3.2, opening["width_mm"] / 1000)
        rotation = math.radians(opening.get("rotation_deg", 0))
        if opening["kind"] == "door":
            door_mat = entry_mat if opening.get("is_entry") else wood
            frame_height = opening.get("height_mm", 2200) / 1000
            frame_depth = .18 if opening.get("is_entry") else .12
            root = bpy.data.objects.new(opening["id"], None); collection.objects.link(root)
            root["is_entry"] = bool(opening.get("is_entry"))
            root["host_wall_id"] = opening.get("host_wall_id") or ""
            root["validation_status"] = opening.get("validation_status", "pass")
            source_position = opening.get("source_position") or opening["position"]
            root["source_x_mm"] = source_position["x_mm"]
            root["source_y_mm"] = source_position["y_mm"]
            parts = [
                cube("Entry jamb L" if opening.get("is_entry") else "Door jamb L", (x - width / 2, frame_height / 2, z), (.07, frame_height, frame_depth), door_mat, collection, .008),
                cube("Entry jamb R" if opening.get("is_entry") else "Door jamb R", (x + width / 2, frame_height / 2, z), (.07, frame_height, frame_depth), door_mat, collection, .008),
                cube("Entry door head" if opening.get("is_entry") else "Door head", (x, frame_height, z), (width + .14, .07, frame_depth), door_mat, collection, .008),
            ]
            parent_parts_at_origin(root, parts, x, z)
            if width > 3.0 and not opening.get("is_entry"):
                glazing = catalog_material("mat_glass")
                sliding_parts = []
                panel_width = (width - .16) / 4
                for panel_index in range(4):
                    panel_x = x - width / 2 + .08 + panel_width * (panel_index + .5)
                    sliding_parts.append(
                        cube(
                            f"Sliding glass panel {panel_index + 1}",
                            (panel_x, (frame_height - .14) / 2, z),
                            (panel_width - .035, frame_height - .14, .032),
                            glazing,
                            collection,
                            .006,
                        )
                    )
                parent_parts_at_origin(root, sliding_parts, x, z)
            else:
                leaf_count = 2 if width > 1.4 and not opening.get("is_entry") else 1
                leaf_width = max(.45, (width - .10) / leaf_count)
                hinge_specs = [(-width / 2 + .055, 1, -18)]
                if leaf_count == 2:
                    hinge_specs.append((width / 2 - .055, -1, 18))
                for leaf_index, (hinge_x, direction, open_angle) in enumerate(hinge_specs, start=1):
                    hinge = bpy.data.objects.new(f"Door hinge {leaf_index}", None)
                    collection.objects.link(hinge)
                    hinge.parent = root
                    hinge.location = (hinge_x, 0, 0)
                    leaf = cube(
                        "Entry security door leaf" if opening.get("is_entry") else f"Door leaf {leaf_index}",
                        (x, (frame_height - .10) / 2, z),
                        (leaf_width, frame_height - .10, .055 if opening.get("is_entry") else .045),
                        door_mat,
                        collection,
                        .012,
                    )
                    leaf.parent = hinge
                    leaf.location = (direction * leaf_width / 2, (frame_height - .10) / 2, 0)
                    hinge.rotation_euler[1] = math.radians(open_angle if leaf_count == 2 else -28)
            if opening.get("is_entry"):
                lock = cube("Smart entry lock", (x + width * .27, 1.05, z - .055), (.045, .28, .075), metal, collection, .008)
                threshold = cube("Entry threshold", (x, .018, z), (width + .08, .036, .20), metal, collection, .006)
                parent_parts_at_origin(root, [lock, threshold], x, z)
            root.rotation_euler[1] = rotation
            records.append((root, (x, z)))
        else:
            sill_height = opening.get("sill_height_mm", 900) / 1000
            window_height = opening.get("height_mm", 1420) / 1000
            frame_depth = .10
            center_y = sill_height + window_height / 2
            root = bpy.data.objects.new(opening["id"], None); collection.objects.link(root)
            root["host_wall_id"] = opening.get("host_wall_id") or ""
            root["validation_status"] = opening.get("validation_status", "pass")
            source_position = opening.get("source_position") or opening["position"]
            root["source_x_mm"] = source_position["x_mm"]
            root["source_y_mm"] = source_position["y_mm"]
            frame = [
                cube("Window pane", (x, center_y, z), (width - .10, window_height - .10, .028), glass, collection, .004),
                cube("Window frame L", (x - width / 2, center_y, z), (.055, window_height, frame_depth), wood, collection, .006),
                cube("Window frame R", (x + width / 2, center_y, z), (.055, window_height, frame_depth), wood, collection, .006),
                cube("Window frame top", (x, sill_height + window_height, z), (width + .055, .055, frame_depth), wood, collection, .006),
                cube("Window sill", (x, sill_height, z), (width + .10, .06, frame_depth + .08), wood, collection, .006),
                cube("Window mullion", (x, center_y, z), (.045, window_height - .06, frame_depth), wood, collection, .004),
            ]
            parent_parts_at_origin(root, frame, x, z)
            root.rotation_euler[1] = rotation
            records.append((root, (x, z)))
    return records


def add_mep(preview, collection):
    materials = {system: principled_material(f"MEP {system}", color, .36, .12) for system, color in SYSTEM_COLORS.items()}
    for route in preview["mep"]["routes"]:
        for index in range(len(route["points"]) - 1):
            first, second = route["points"][index], route["points"][index + 1]
            start = (first["x_mm"] / 1000, .10 + index * .006, first["y_mm"] / 1000)
            end = (second["x_mm"] / 1000, .10 + index * .006, second["y_mm"] / 1000)
            cylinder_between(f"{route['label']} {index+1}", start, end, max(.012, (route.get("diameter_mm") or 20) / 2000), materials[route["system"]], collection)


def point_camera(camera, target):
    forward = Vector(target) - camera.location
    if forward.length <= 1e-9:
        # Camera exactly on target would zero the basis vectors; keep the
        # previous orientation instead of crashing the whole render.
        return
    forward = forward.normalized()
    right = forward.cross(Vector((0, 1, 0)))
    if right.length <= 1e-9:
        right = Vector((1, 0, 0))
    right = right.normalized()
    up = right.cross(forward).normalized()
    camera.rotation_euler = Matrix((right, up, -forward)).transposed().to_quaternion().to_euler()


def point_segment_distance(point, start, end):
    px, pz = point
    sx, sz = start
    ex, ez = end
    dx, dz = ex - sx, ez - sz
    length_squared = dx * dx + dz * dz
    if length_squared <= 1e-9:
        return math.hypot(px - sx, pz - sz)
    fraction = max(0.0, min(1.0, ((px - sx) * dx + (pz - sz) * dz) / length_squared))
    return math.hypot(px - (sx + fraction * dx), pz - (sz + fraction * dz))


def segments_intersect(first_start, first_end, second_start, second_end):
    def cross(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def on_segment(a, b, point):
        return (
            min(a[0], b[0]) - 1e-6 <= point[0] <= max(a[0], b[0]) + 1e-6
            and min(a[1], b[1]) - 1e-6 <= point[1] <= max(a[1], b[1]) + 1e-6
        )

    a, b, c, d = first_start, first_end, second_start, second_end
    o1, o2, o3, o4 = cross(a, b, c), cross(a, b, d), cross(c, d, a), cross(c, d, b)
    if (o1 > 0 > o2 or o1 < 0 < o2) and (o3 > 0 > o4 or o3 < 0 < o4):
        return True
    return (
        (abs(o1) <= 1e-6 and on_segment(a, b, c))
        or (abs(o2) <= 1e-6 and on_segment(a, b, d))
        or (abs(o3) <= 1e-6 and on_segment(c, d, a))
        or (abs(o4) <= 1e-6 and on_segment(c, d, b))
    )


def set_camera_wall_cutaway(wall_records, camera_point, target_point, enabled):
    def segment_clearance(start, end):
        return min(
            point_segment_distance(start, camera_point, target_point),
            point_segment_distance(end, camera_point, target_point),
            point_segment_distance(camera_point, start, end),
            point_segment_distance(target_point, start, end),
        )

    for obj, start, end in wall_records:
        blocks_view = (
            point_segment_distance(camera_point, start, end) < 2.0
            or segment_clearance(start, end) < 1.2
            or segments_intersect(camera_point, target_point, start, end)
        )
        obj.hide_render = enabled and blocks_view


def set_camera_opening_cutaway(opening_records, camera_point, target_point, enabled):
    for root, point in opening_records:
        blocks_view = (
            math.hypot(point[0] - camera_point[0], point[1] - camera_point[1]) < 2.4
            or point_segment_distance(point, camera_point, target_point) < 1.35
        )
        hidden = enabled and blocks_view
        root.hide_render = hidden
        for child in root.children_recursive:
            child.hide_render = hidden


def set_object_tree_hidden(root, hidden):
    root.hide_render = hidden
    for child in root.children_recursive:
        child.hide_render = hidden


def configure_presentation_shell(shell, camera_point, target_point, enabled):
    for wall in shell:
        wall.hide_render = not enabled
    if not enabled:
        return
    dx, dz = target_point[0] - camera_point[0], target_point[1] - camera_point[1]
    length = max(.001, math.hypot(dx, dz))
    forward = (dx / length, dz / length)
    right = (-forward[1], forward[0])
    back, left, right_wall = shell
    back.location = (
        target_point[0] + forward[0] * 1.6,
        1.4,
        target_point[1] + forward[1] * 1.6,
    )
    back.rotation_euler[1] = -math.atan2(right[1], right[0])
    for wall, sign in ((left, -1), (right_wall, 1)):
        wall.location = (
            target_point[0] + right[0] * 3.0 * sign - forward[0] * .4,
            1.4,
            target_point[1] + right[1] * 3.0 * sign - forward[1] * .4,
        )
        wall.rotation_euler[1] = -math.atan2(forward[1], forward[0])


def configure_scene(scene, width, depth, options):
    try:
        scene.render.engine = "BLENDER_EEVEE_NEXT"
    except TypeError:
        scene.render.engine = "BLENDER_EEVEE"
    final_quality = options.get("quality") == "final"
    scene.render.resolution_x = 1600 if final_quality else 1120
    scene.render.resolution_y = 1024 if final_quality else 720
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.world = bpy.data.worlds.new("Residential daylight")
    scene.world.use_nodes = True
    background = scene.world.node_tree.nodes.get("Background")
    weather = options.get("weather", "sunny")
    weather_worlds = {
        "sunny": ((0.30, 0.42, 0.62, 1), .72),
        "cloudy": ((0.36, 0.39, 0.42, 1), .46),
        "rainy": ((0.12, 0.17, 0.22, 1), .28),
        "night": ((0.008, 0.014, 0.032, 1), .10),
    }
    world_color, world_strength = weather_worlds.get(weather, weather_worlds["sunny"])
    if not options.get("daylight", True):
        world_strength = min(world_strength, .16)
    background.inputs["Color"].default_value = world_color
    background.inputs["Strength"].default_value = world_strength
    scene.render.film_transparent = False
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass


def add_ceiling_system(preview, collection, options):
    ceiling = principled_material("Ceiling paint", (0.86, 0.85, 0.81, 1), .82)
    lit = emissive_material("Fixture lens on", (1.0, .78, .52, 1), 5.0)
    unlit = principled_material("Fixture lens off", (.16, .17, .17, 1), .38, .22)
    trim = catalog_material("mat_metal_black")
    panels = []
    for zone in preview["render"].get("ceiling_zones", []):
        x = zone["center"]["x_mm"] / 1000
        z = zone["center"]["y_mm"] / 1000
        elevation = zone["elevation_mm"] / 1000
        drop = zone.get("drop_mm", 120) / 1000
        panel = cube(
            zone["label"],
            (x, elevation - drop / 2, z),
            (zone["width_mm"] / 1000, drop, zone["depth_mm"] / 1000),
            ceiling,
            collection,
            .018,
        )
        panel.rotation_euler[1] = math.radians(zone.get("rotation_deg", 0))
        panels.append(panel)
    fixtures = []
    for fixture in preview["render"].get("light_fixtures", []):
        x = fixture["position"]["x_mm"] / 1000
        z = fixture["position"]["y_mm"] / 1000
        y = fixture["elevation_mm"] / 1000
        enabled = (
            options.get("ceiling_lights", True)
            if fixture.get("group", "ceiling") == "ceiling"
            else options.get("accent_lights", True)
        )
        bpy.ops.mesh.primitive_cylinder_add(
            vertices=32,
            radius=.09 if fixture.get("kind") == "pendant" else .065,
            depth=.035,
            location=(x, y, z),
            rotation=(math.pi / 2, 0, 0),
        )
        lens = bpy.context.object
        lens.name = fixture["label"]
        lens.data.materials.append(lit if enabled else unlit)
        link_to_collection(lens, collection)
        rim = cube(
            f"{fixture['label']} trim",
            (x, y + .02, z),
            (.18, .025, .18),
            trim,
            collection,
            .025,
        )
        fixtures.extend((lens, rim))
    return panels, fixtures


def add_lighting(preview, width, depth, height, options):
    size = max(width, depth)
    weather = options.get("weather", "sunny")
    daylight_on = options.get("daylight", True)
    bpy.ops.object.light_add(type="SUN", location=(width * .4, height * 2.2, depth * .3))
    sun = bpy.context.object
    sun.name = f"{weather.title()} daylight"
    sun_energies = {"sunny": 4.2, "cloudy": 1.15, "rainy": .35, "night": 0.0}
    sun.data.energy = sun_energies.get(weather, 4.2) if daylight_on else 0.0
    sun.data.angle = math.radians(7 if weather == "sunny" else 25)
    sun.rotation_euler = (math.radians(28), math.radians(-24), math.radians(-32))
    bpy.ops.object.light_add(type="POINT", location=(width * .50, height * 1.25, depth * .48))
    fill = bpy.context.object
    fill.name = "Natural window fill"
    fill.data.energy = (1100 if weather == "sunny" else 650) if daylight_on else 0
    fill.data.color = (0.72, .84, 1.0)
    fill.data.shadow_soft_size = min(5.0, size * .22)
    for fixture in preview["render"].get("light_fixtures", []):
        group = fixture.get("group", "ceiling")
        enabled = options.get("ceiling_lights", True) if group == "ceiling" else options.get("accent_lights", True)
        bpy.ops.object.light_add(
            type="POINT",
            location=(
                fixture["position"]["x_mm"] / 1000,
                fixture["elevation_mm"] / 1000 - .12,
                fixture["position"]["y_mm"] / 1000,
            ),
        )
        light = bpy.context.object
        light.name = fixture["label"]
        light.data.energy = fixture.get("power_w", 9) * (18 if enabled else 0)
        light.data.color = (1.0, .72, .46) if group == "accent" else (1.0, .84, .65)
        light.data.shadow_soft_size = .32 if group == "accent" else .48


def main(input_path, blend_path, image_path):
    preview = json.loads(Path(input_path).read_text(encoding="utf-8"))
    options = preview.get("render_options", {})
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    width = preview["width_mm"] / 1000
    depth = preview["height_mm"] / 1000
    height = preview["render"]["wall_height_mm"] / 1000
    configure_scene(scene, width, depth, options)

    root = bpy.data.collections.new("Scene IR"); scene.collection.children.link(root)
    architecture = bpy.data.collections.new("Architecture"); root.children.link(architecture)
    floor_collection = bpy.data.collections.new("Floor Slab and Finish"); root.children.link(floor_collection)
    openings = bpy.data.collections.new("Doors and Windows"); root.children.link(openings)
    furniture = bpy.data.collections.new("Catalog Furniture"); root.children.link(furniture)
    presentation = bpy.data.collections.new("Material Presentation Room"); root.children.link(presentation)
    stairs = bpy.data.collections.new("Staircases"); root.children.link(stairs)
    ceiling = bpy.data.collections.new("Ceilings and Lighting"); root.children.link(ceiling)
    mep = bpy.data.collections.new("MEP Coordination"); root.children.link(mep); mep.hide_render = True

    slab_objects = []
    slabs = preview["render"].get("floor_slabs") or [{"id": "floor_slab_main", "label": "Structural floor slab", "width_mm": preview["width_mm"], "depth_mm": preview["height_mm"], "thickness_mm": 140, "finish_thickness_mm": 18, "finish_material_id": "mat_oak"}]
    for slab in slabs:
        slab_thickness = slab.get("thickness_mm", 140) / 1000
        finish_thickness = slab.get("finish_thickness_mm", 18) / 1000
        slab_width, slab_depth = slab["width_mm"] / 1000, slab["depth_mm"] / 1000
        structural = cube(slab.get("label", "Structural floor slab"), (slab_width / 2, -slab_thickness / 2, slab_depth / 2), (slab_width, slab_thickness, slab_depth), principled_material("Structural concrete", (.34, .35, .34, 1), .92, 0, "stone"), floor_collection, .008)
        finish = cube("Oak floor finish", (slab_width / 2, finish_thickness / 2, slab_depth / 2), (slab_width, finish_thickness, slab_depth), catalog_material(slab.get("finish_material_id", "mat_oak")), floor_collection, .004)
        slab_objects.extend((structural, finish))
    for zone in preview["render"].get("floor_zones", []):
        zone_height = max(.006, zone.get("elevation_mm", 22) / 1000)
        zone_object = cube(
            zone["label"],
            (
                zone["center"]["x_mm"] / 1000,
                zone_height / 2 + .018,
                zone["center"]["y_mm"] / 1000,
            ),
            (zone["width_mm"] / 1000, zone_height, zone["depth_mm"] / 1000),
            catalog_material(zone["material_id"]),
            floor_collection,
            .004,
        )
        zone_object.rotation_euler[1] = math.radians(zone.get("rotation_deg", 0))
        slab_objects.append(zone_object)
    show_floor_slab = options.get("show_floor_slab", True)
    for slab_object in slab_objects:
        slab_object.hide_render = not show_floor_slab
    transparent_walls = options.get("transparent_walls", False)
    wall_mat = principled_material("Warm white wall", (0.76, 0.74, 0.68, 1), .72, alpha=.18 if transparent_walls else 1.0)
    presentation_wall = principled_material("Presentation warm wall", (0.72, 0.70, 0.65, 1), .68)
    presentation_shell = [
        cube("Presentation back wall", (0, 1.4, 0), (6.0, 2.8, .12), presentation_wall, presentation, .015),
        cube("Presentation left wall", (0, 1.4, 0), (4.8, 2.8, .12), presentation_wall, presentation, .015),
        cube("Presentation right wall", (0, 1.4, 0), (4.8, 2.8, .12), presentation_wall, presentation, .015),
    ]
    configure_presentation_shell(presentation_shell, (0, 0), (1, 1), False)
    wall_records = []
    for wall in preview["construction"]["walls"]:
        if not wall.get("renderable", True):
            continue
        wall_records.extend(add_wall_with_openings(wall, preview, height, wall_mat, architecture))

    opening_records = add_opening_frames(preview, openings)
    asset_records = [
        add_asset(asset, furniture)
        for asset in preview["render"].get("assets", [])
    ]
    for stair in preview["render"].get("staircases", []): add_staircase(stair, stairs)
    add_mep(preview, mep)
    ceiling_panels, fixture_meshes = add_ceiling_system(preview, ceiling, options)
    add_lighting(preview, width, depth, height, options)
    bpy.ops.object.light_add(type="AREA", location=(width / 2, 2.6, depth / 2))
    presentation_light = bpy.context.object
    presentation_light.name = "Presentation key light"
    presentation_light.data.shape = "DISK"
    presentation_light.data.size = 3.2

    views = preview["render"].get("camera_views", [])
    if not views:
        views = [{"id": "camera_default", "label": "默认视角", "position": {"x_mm": 500, "y_mm": 1600, "z_mm": 500}, "target": {"x_mm": width * 500, "y_mm": 900, "z_mm": depth * 500}, "lens_mm": 28}]
    camera = None
    rendered_paths = []
    for index, view in enumerate(views):
        if camera is None:
            bpy.ops.object.camera_add(); camera = bpy.context.object; camera.name = "Human eye camera"; scene.camera = camera
        camera.location = (view["position"]["x_mm"] / 1000, view["position"]["y_mm"] / 1000, view["position"]["z_mm"] / 1000)
        target = (view["target"]["x_mm"] / 1000, view["target"]["y_mm"] / 1000, view["target"]["z_mm"] / 1000)
        is_human_view = view["id"].startswith("camera_human")
        is_stair_view = view["id"] == "camera_stair"
        needs_cutaway = (is_human_view or is_stair_view) and not transparent_walls
        set_camera_wall_cutaway(
            wall_records,
            (camera.location.x, camera.location.z),
            (target[0], target[2]),
            needs_cutaway,
        )
        set_camera_opening_cutaway(
            opening_records,
            (camera.location.x, camera.location.z),
            (target[0], target[2]),
            needs_cutaway,
        )
        # Low-confidence CAD clusters are useful in overview audits, but their
        # guessed categories should not overlap reviewed case furniture in a
        # presentation image.
        for asset_data, asset_root in zip(
            preview["render"].get("assets", []), asset_records, strict=False
        ):
            hide_placeholder = (
                is_human_view
                and asset_data.get("provenance") == "catalog_placeholder"
                and asset_data.get("confidence", 0) < .55
            )
            set_object_tree_hidden(asset_root, hide_placeholder)
        stairs.hide_render = False
        configure_presentation_shell(
            presentation_shell,
            (camera.location.x, camera.location.z),
            (target[0], target[2]),
            False,
        )
        presentation_light.data.energy = (
            (900 if is_stair_view else 450 if is_human_view else 0)
            if options.get("accent_lights", True)
            else 0
        )
        presentation_light.location = (
            (camera.location.x + target[0]) / 2,
            2.7,
            (camera.location.z + target[2]) / 2,
        )
        point_camera(presentation_light, target)
        camera.data.lens = view.get("lens_mm", 28)
        camera.data.clip_start = .04
        camera.data.sensor_width = 36
        camera.data.dof.use_dof = True
        camera.data.dof.focus_distance = max(1.5, (Vector(target) - camera.location).length)
        camera.data.dof.aperture_fstop = 5.6
        for panel in ceiling_panels:
            panel.hide_render = not is_human_view
        for fixture_mesh in fixture_meshes:
            fixture_mesh.hide_render = not is_human_view
        point_camera(camera, target)
        output = Path(image_path) if index == 0 else Path(image_path).with_name(f"{Path(image_path).stem}-{view['id']}.png")
        scene.render.filepath = str(output)
        bpy.ops.render.render(write_still=True)
        rendered_paths.append(str(output))

    scene["rendered_images"] = json.dumps(rendered_paths, ensure_ascii=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))


if __name__ == "__main__":
    args = sys.argv[sys.argv.index("--") + 1:]
    if len(args) != 3:
        raise SystemExit("expected preview.json blend_path image_path")
    try:
        main(*args)
    except BaseException:
        # Blender's --background exits 0 even when the script raises; turn any
        # worker failure into a nonzero exit so callers never mistake stale
        # output files from a previous render for a fresh result.
        traceback.print_exc()
        sys.exit(1)
