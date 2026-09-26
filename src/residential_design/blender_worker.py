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


def srgb_hex_to_linear(identifier):
    """Convert a '#rrggbb' sRGB client color to Blender's linear working space.

    Passing sRGB values straight to the Principled BSDF washes dark leathers
    out to pastel caramel two stops brighter than the physical product.
    """
    hex_value = identifier[1:]
    channels = []
    for index in (0, 2, 4):
        channel = int(hex_value[index : index + 2], 16) / 255
        channels.append(
            channel / 12.92
            if channel <= 0.04045
            else ((channel + 0.055) / 1.055) ** 2.4
        )
    return (*channels, 1.0)


def catalog_material(identifier):
    existing = bpy.data.materials.get(identifier)
    if existing:
        return existing
    if identifier and identifier.startswith("#") and len(identifier) == 7:
        # Custom furniture carries client-picked colors as "#rrggbb".
        return principled_material(
            f"Custom {identifier}", srgb_hex_to_linear(identifier), 0.6
        )
    color, roughness, metallic, texture = MATERIAL_PRESETS.get(
        identifier, ((0.45, 0.45, 0.43, 1), 0.65, 0.0, None)
    )
    return principled_material(identifier, color, roughness, metallic, texture)


def wood_floor_material(identifier="Wood plank floor"):
    """Procedural plank flooring: brick-laid planks, grain noise, seam bump."""
    existing = bpy.data.materials.get(identifier)
    if existing:
        return existing
    mat = bpy.data.materials.new(identifier)
    mat.use_nodes = True
    nodes = mat.node_tree.nodes
    links = mat.node_tree.links
    bsdf = nodes.get("Principled BSDF")
    bsdf.inputs["Roughness"].default_value = 0.38
    coord = nodes.new("ShaderNodeTexCoord")
    mapping = nodes.new("ShaderNodeMapping")
    mapping.inputs["Rotation"].default_value = (0, 0, math.radians(90))
    links.new(coord.outputs["Object"], mapping.inputs["Vector"])
    planks = nodes.new("ShaderNodeTexBrick")
    planks.offset = 0.5
    planks.offset_frequency = 2
    planks.squash = 1.0
    for input_name, value in (
        ("Scale", 1.0),
        ("Mortar Size", 0.006),
        ("Mortar Smooth", 0.1),
        ("Brick Width", 1.35),
        ("Row Height", 0.145),
        ("Color1", (0.42, 0.27, 0.14, 1)),
        ("Color2", (0.34, 0.205, 0.10, 1)),
        ("Mortar", (0.16, 0.10, 0.055, 1)),
    ):
        try:
            planks.inputs[input_name].default_value = value
        except KeyError:
            pass
    links.new(mapping.outputs["Vector"], planks.inputs["Vector"])
    grain = nodes.new("ShaderNodeTexNoise")
    grain.inputs["Scale"].default_value = 9.0
    grain.inputs["Detail"].default_value = 8.0
    grain.inputs["Distortion"].default_value = 1.6
    grain_mapping = nodes.new("ShaderNodeMapping")
    grain_mapping.inputs["Scale"].default_value = (1.0, 24.0, 1.0)
    links.new(mapping.outputs["Vector"], grain_mapping.inputs["Vector"])
    links.new(grain_mapping.outputs["Vector"], grain.inputs["Vector"])
    grain_ramp = nodes.new("ShaderNodeValToRGB")
    grain_ramp.color_ramp.elements[0].color = (0.75, 0.72, 0.70, 1)
    grain_ramp.color_ramp.elements[1].color = (1.12, 1.08, 1.05, 1)
    links.new(grain.outputs["Fac"], grain_ramp.inputs["Fac"])
    grain_mix = nodes.new("ShaderNodeMixRGB")
    grain_mix.blend_type = "MULTIPLY"
    grain_mix.inputs["Fac"].default_value = 0.55
    links.new(planks.outputs["Color"], grain_mix.inputs["Color1"])
    links.new(grain_ramp.outputs["Color"], grain_mix.inputs["Color2"])
    links.new(grain_mix.outputs["Color"], bsdf.inputs["Base Color"])
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.22
    bump.inputs["Distance"].default_value = 0.012
    links.new(planks.outputs["Fac"], bump.inputs["Height"])
    links.new(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def shade_smooth(obj):
    """Smooth shading with a bevel-friendly angle limit (Blender 4+/5)."""
    if obj is None or not getattr(obj, "data", None):
        return obj
    try:
        for polygon in obj.data.polygons:
            polygon.use_smooth = True
    except AttributeError:
        return obj
    try:
        modifier = obj.modifiers.new("Smooth by Angle", "NODES")
        node_group = bpy.data.node_groups.get("Smooth by Angle")
        if node_group:
            modifier.node_group = node_group
        else:
            obj.modifiers.remove(modifier)
    except Exception:
        pass
    return obj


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
        modifier.segments = 4
        modifier.limit_method = "ANGLE"
        modifier.angle_limit = math.radians(52)
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    shade_smooth(obj)
    return obj


def sphere(name, location, radius, mat, collection, scale=(1.0, 1.0, 1.0)):
    bpy.ops.mesh.primitive_uv_sphere_add(
        segments=24, ring_count=16, radius=radius, location=location
    )
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    shade_smooth(obj)
    return obj


def cylinder(name, location, radius, depth, mat, collection, rotation=(0, 0, 0), vertices=24):
    bpy.ops.mesh.primitive_cylinder_add(
        vertices=vertices, radius=radius, depth=depth, location=location, rotation=rotation
    )
    obj = bpy.context.object
    obj.name = name
    obj.data.materials.append(mat)
    link_to_collection(obj, collection)
    shade_smooth(obj)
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


def rotate_plan(offset_x, offset_z, angle):
    """Rotate a plan-space (x, z) offset by angle around the Y axis."""
    cos_a, sin_a = math.cos(angle), math.sin(angle)
    return (offset_x * cos_a + offset_z * sin_a, -offset_x * sin_a + offset_z * cos_a)


def add_sofa(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    angle = math.radians(asset.get("rotation_deg", 0))
    params = asset.get("custom_params") or {}
    cushion_count = max(1, min(4, int(params.get("cushion_count", 3) or 3)))
    arm_style = str(params.get("arm_style", "square") or "square")
    leg_style = str(params.get("leg_style", "wood") or "wood")
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    accent = principled_material(f"{asset['id']}_pillow", (0.74, 0.62, 0.48, 1), 0.86, 0.0, "fabric")
    accent2 = principled_material(f"{asset['id']}_pillow2", (0.42, 0.50, 0.46, 1), 0.86, 0.0, "fabric")
    leg_material = catalog_material("mat_metal_black") if leg_style == "metal" else catalog_material("mat_walnut")
    parts = [
        # Plinth base sits on four turned wooden legs.
        cube("Sofa base", (x, height * .24, z), (width * .96, height * .30, depth * .96), mat, collection, .05),
        cube("Sofa back", (x, height * .62, z + depth * .40), (width * .96, height * .68, depth * .17), mat, collection, .07),
]
    if arm_style != "none":
        if arm_style == "round":
            parts.extend((
                cylinder("Sofa arm L", (x - width * .455, height * .40, z), width * .05, height * .72, mat, collection, rotation=(math.pi / 2, 0, 0)),
                cylinder("Sofa arm R", (x + width * .455, height * .40, z), width * .05, height * .72, mat, collection, rotation=(math.pi / 2, 0, 0)),
            ))
        else:
            parts.extend((
                cube("Sofa arm L", (x - width * .455, height * .46, z), (width * .09, height * .50, depth * .94), mat, collection, .06),
                cube("Sofa arm R", (x + width * .455, height * .46, z), (width * .09, height * .50, depth * .94), mat, collection, .06),
            ))
    cushion_width = width / max(1, cushion_count) * .92
    cushion_span = width * .88
    for index in range(cushion_count):
        center_x = x - cushion_span / 2 + cushion_span * (index + .5) / cushion_count
        parts.append(cube(
            f"Sofa seat cushion {index+1}",
            (center_x, height * .44, z - depth * .10),
            (cushion_width * .96, height * .17, depth * .68),
            mat, collection, .075,
        ))
        parts.append(cube(
            f"Sofa back cushion {index+1}",
            (center_x, height * .60, z + depth * .28),
            (cushion_width * .92, height * .34, depth * .13),
            mat, collection, .075,
        ))
    # Throw pillows lean against the arms at a slight angle.
    for sign, pillow_mat in ((-1, accent), (1, accent2)):
        pillow = cube(
            f"Sofa throw pillow {'L' if sign < 0 else 'R'}",
            (x + sign * width * .32, height * .56, z + depth * .18),
            (width * .16, width * .16, depth * .12),
            pillow_mat, collection, .09,
        )
        pillow.rotation_euler[0] = math.radians(-14)
        parts.append(pillow)
    for dx in (-.40, .40):
        for dz in (-.38, .38):
            parts.append(cylinder(
                f"Sofa leg {dx}{dz}",
                (x + width * dx, .11, z + depth * dz),
                .028, .22, leg_material, collection,
            ))
    # Throw blanket draped over one arm.
    blanket = cube(
        "Sofa throw blanket",
        (x - width * .455, height * .60, z - depth * .10),
        (width * .11, height * .10, depth * .55),
        accent, collection, .05,
    )
    parts.append(blanket)
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = angle
    return root


def add_bed(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = principled_material(f"{asset['id']}_bedding", (0.87, 0.85, 0.79, 1), 0.88, 0.0, "fabric")
    parts = [
        cube("Bed frame", (x, .17, z), (width, .30, depth), catalog_material("mat_walnut"), collection, .03),
        cube("Mattress", (x, .42, z), (width * .96, .28, depth * .93), white, collection, .075),
        # Duvet drapes over the sides past the mattress edge, carrying the
        # asset's own fabric tone so beds read in the room palette.
        cube("Duvet", (x, .56, z - depth * .04), (width * 1.04, .13, depth * .82), mat, collection, .09),
        cube("Duvet fold", (x, .63, z + depth * .26), (width * .98, .07, depth * .30), mat, collection, .06),
        cube("Headboard", (x, height * .54, z + depth * .47), (width * 1.02, height, .14), mat, collection, .055),
    ]
    pillow_offsets = (-width * .26, width * .02, width * .27)
    for index, offset in enumerate(pillow_offsets):
        pillow = cube(
            f"Bed pillow {index+1}",
            (x + offset, .665, z + depth * .30),
            (width * .28, .15, depth * .20),
            white, collection, .085,
        )
        pillow.rotation_euler[2] = math.radians((-3, 2, -1)[index % 3])
        parts.append(pillow)
    bolster = cylinder(
        "Bed bolster",
        (x - width * .13, .70, z + depth * .35),
        .07, width * .5, mat, collection,
        rotation=(0, math.radians(90), 0),
    )
    parts.append(bolster)
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_table(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    leg_mat = catalog_material("mat_metal_black")
    is_dining = "dining" in asset.get("catalog_id", "")
    parts = [cube("Table top", (x, height - .04, z), (width, .08, depth), mat, collection, .03)]
    if is_dining:
        # Trestle dining table: two slab legs + stretcher.
        for sign in (-1, 1):
            parts.append(cube(
                f"Table trestle {sign}",
                (x + sign * width * .34, (height - .04) / 2, z),
                (.08, height - .08, depth * .82),
                mat, collection, .02,
            ))
        parts.append(cube(
            "Table stretcher",
            (x, .18, z), (width * .62, .06, .07),
            mat, collection, .015,
        ))
    else:
        # Coffee table: splayed cylinder legs + lower shelf.
        for dx in (-.40, .40):
            for dz in (-.36, .36):
                leg = cylinder(
                    f"Table leg {dx}{dz}",
                    (x + width * dx, (height - .04) / 2, z + depth * dz),
                    .026, height - .08, leg_mat, collection,
                )
                parts.append(leg)
        parts.append(cube(
            "Table shelf",
            (x, height * .28, z), (width * .80, .035, depth * .76),
            mat, collection, .015,
        ))
        # Centerpiece bowl.
        parts.append(cylinder(
            "Table centerpiece",
            (x, height - .01, z), .09, .05,
            principled_material(f"{asset['id']}_ceramic", (0.72, 0.68, 0.60, 1), .28, 0.0, "stone"),
            collection,
        ))
    if is_dining:
        chair_mat = catalog_material("mat_linen_warm")
        for index in (-1, 0, 1):
            for side in (-1, 1):
                chair_x = x + index * width * .29
                chair_z = z + side * depth * .84
                parts.extend([
                    cube("Dining chair seat", (chair_x, .455, chair_z), (width * .20, .09, .42), chair_mat, collection, .04),
                    cube("Dining chair back", (chair_x, .72, chair_z + side * .19), (width * .20, .50, .05), chair_mat, collection, .045),
                    cube("Dining chair back frame", (chair_x, .47, chair_z + side * .21), (width * .18, .12, .04), leg_mat, collection, .012),
                ])
                for leg_dx in (-.075, .075):
                    for leg_dz in (-.16, .16):
                        parts.append(cylinder(
                            "Dining chair leg",
                            (chair_x + leg_dx, .225, chair_z + leg_dz),
                            .014, .45, leg_mat, collection,
                        ))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_cabinet(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = catalog_material("mat_cabinet_white")
    metal = catalog_material("mat_metal_black")
    plinth = principled_material(f"{asset['id']}_plinth", (0.10, 0.10, 0.11, 1), .5)
    door_count = 4 if width > 1.6 else 2
    door_width = (width - .06) / door_count
    parts = [
        cube("Cabinet carcass", (x, height / 2 + .05, z), (width, height - .10, depth), mat, collection, .014),
        cube("Cabinet crown", (x, height - .015, z), (width * 1.02, .03, depth * 1.04), mat, collection, .008),
        cube("Cabinet plinth", (x, .05, z), (width * .96, .10, depth * .92), plinth, collection, .006),
    ]
    for index in range(door_count):
        door_x = x - width / 2 + .03 + door_width * (index + .5)
        parts.append(cube(
            f"Cabinet door {index+1}",
            (door_x, height / 2 + .05, z - depth * .51),
            (door_width - .012, height - .16, .022),
            white, collection, .007,
        ))
        handle_x = door_x + (-1 if index % 2 == 0 else 1) * (door_width / 2 - .035)
        parts.append(cylinder(
            f"Cabinet handle {index+1}",
            (handle_x, height * .55, z - depth * .53),
            .009, height * .34, metal, collection,
        ))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_chair(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    leg_mat = catalog_material("mat_metal_black")
    parts = [
        cube("Chair seat", (x, .45, z), (width, .13, depth), mat, collection, .05),
        cube("Chair back", (x, height * .70, z + depth * .40), (width, height * .56, .06), mat, collection, .05),
        cube("Chair back frame", (x, .48, z + depth * .43), (width * .9, .12, .04), leg_mat, collection, .012),
    ]
    for dx in (-.36, .36):
        for dz in (-.32, .32):
            parts.append(cylinder(
                f"Chair leg {dx}{dz}",
                (x + width * dx, .225, z + depth * dz),
                .014, .45, leg_mat, collection,
            ))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_table_lamp(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, height = asset["width_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    metal = catalog_material("mat_metal_black")
    shade_mat = emissive_material(f"{asset['id']}_warm_shade", (1.0, .66, .32, 1), 2.2)
    parts = [
        cylinder("Lamp base", (x, .022, z), width * .34, .045, metal, collection),
        cylinder("Lamp stem", (x, height * .36, z), .017, height * .68, metal, collection),
    ]
    bpy.ops.mesh.primitive_cone_add(vertices=32, radius1=width * .45, radius2=width * .28, depth=height * .32, location=(x, height * .78, z))
    shade = bpy.context.object; shade.name = "Lamp shade"
    for polygon in shade.data.polygons:
        polygon.use_smooth = True
    shade.data.materials.append(shade_mat); link_to_collection(shade, collection); parts.append(shade)
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_tv(asset, mat, collection):
    """Wall-mounted TV: screen panel, bezel, slim wall bracket."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    angle = math.radians(asset.get("rotation_deg", 0))
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    screen_mat = principled_material(f"{asset['id']}_screen", (0.02, 0.02, 0.025, 1), .12, .4)
    bezel = catalog_material("mat_metal_black")
    center_y = 1.15
    parts = [
        cube("TV panel", (x, center_y, z), (width, height, max(.03, depth * .5)), screen_mat, collection, .004),
        cube("TV bezel", (x, center_y, z + .012), (width + .02, height + .02, .018), bezel, collection, .006),
        cube("TV bracket", (x, center_y, z + .03), (width * .3, height * .3, .05), bezel, collection, .008),
    ]
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = angle
    return root


def add_tv_cabinet(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = catalog_material("mat_cabinet_white")
    metal = catalog_material("mat_metal_black")
    parts = [
        cube("TV cabinet body", (x, height / 2 + .35, z), (width, height - .02, depth), mat, collection, .02),
    ]
    for index in range(3):
        door_x = x - width / 2 + width * (index + .5) / 3
        parts.append(cube(
            f"TV cabinet flap {index+1}",
            (door_x, height / 2 + .35, z - depth * .5),
            (width / 3 - .014, height * .82, .02),
            white, collection, .008,
        ))
    for dx in (-.32, .32):
        parts.append(cube(
            "TV cabinet bracket",
            (x + width * dx, .18, z), (.06, .36, depth * .7), metal, collection, .006,
        ))
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_ac(asset, mat, collection):
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    metal = catalog_material("mat_metal_black")
    louver = principled_material(f"{asset['id']}_louver", (0.72, 0.73, 0.74, 1), .3, .5)
    if height > 1.0:
        # Floor-standing cabinet unit.
        parts = [
            cube("AC body", (x, height / 2, z), (width, height, depth), mat, collection, .05),
            cube("AC outlet", (x, height * .55, z - depth * .52), (width * .8, height * .55, .02), louver, collection, .01),
            cube("AC display", (x + width * .3, height * .88, z - depth * .52), (width * .18, .05, .015), metal, collection, .004),
        ]
    else:
        # Wall-mounted split unit floats at 2.1 m.
        center_y = 2.05
        parts = [
            cube("AC body", (x, center_y, z), (width, height, depth), mat, collection, .06),
            cube("AC outlet flap", (x, center_y - height * .28, z - depth * .52), (width * .9, .035, depth * .6), louver, collection, .01),
            cube("AC display", (x - width * .32, center_y + .04, z - depth * .52), (.05, .12, .012), metal, collection, .004),
        ]
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_counter_sink(asset, root, collection, *, width_m, depth_m, height_m):
    """Top-mounted sink basin + gooseneck faucet on a counter asset."""
    x = asset["position"]["x_mm"] / 1000
    z = asset["position"]["y_mm"] / 1000
    steel = principled_material(f"{asset['id']}_steel", (0.55, 0.57, 0.58, 1), 0.28, 0.85, "metal")
    basin = cube(
        "Sink basin",
        (x, height_m - 0.05, z - depth_m * 0.10),
        (width_m * 0.42, 0.10, depth_m * 0.55),
        steel, collection, 0.02,
    )
    faucet_base = cylinder(
        "Faucet column",
        (x + width_m * 0.26, height_m + 0.12, z + depth_m * 0.30),
        0.018, 0.24, steel, collection,
    )
    spout = cylinder(
        "Faucet spout",
        (x + width_m * 0.26 - 0.09, height_m + 0.24, z + depth_m * 0.30),
        0.014, 0.20, steel, collection,
        rotation=(0, math.radians(90), 0),
    )
    parts = [p for p in (basin, faucet_base, spout) if p is not None]
    parent_parts_at_origin(root, parts, x, z)


def add_vanity_bowl(asset, root, collection, *, width_m, depth_m, height_m):
    """Above-counter basin + faucet for a bathroom vanity."""
    x = asset["position"]["x_mm"] / 1000
    z = asset["position"]["y_mm"] / 1000
    porcelain = principled_material(f"{asset['id']}_porcelain", (0.90, 0.89, 0.86, 1), 0.18)
    chrome = principled_material(f"{asset['id']}_chrome", (0.6, 0.62, 0.64, 1), 0.2, 0.9, "metal")
    bowl = cylinder(
        "Wash basin",
        (x, height_m + 0.05, z),
        width_m * 0.26, 0.10, porcelain, collection,
    )
    faucet = cylinder(
        "Vanity faucet",
        (x, height_m + 0.18, z - depth_m * 0.32),
        0.015, 0.16, chrome, collection,
    )
    parent_parts_at_origin(root, [bowl, faucet], x, z)


def add_toilet(asset, mat, collection):
    """One-piece water closet: pedestal, bowl, tank."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth, height = asset["width_mm"] / 1000, asset["depth_mm"] / 1000, asset["height_mm"] / 1000
    root = bpy.data.objects.new(asset["label"], None); collection.objects.link(root)
    white = principled_material(f"{asset['id']}_porcelain", (0.90, 0.89, 0.86, 1), 0.16)
    parts = [
        cube("WC pedestal", (x, .21, z - depth * .08), (width * .52, .42, depth * .60), white, collection, .06),
        cube("WC bowl rim", (x, .45, z - depth * .12), (width * .62, .08, depth * .70), white, collection, .07),
        cube("WC tank", (x, height * .72, z + depth * .40), (width * .92, height * .5, .19), white, collection, .035),
        cube("WC lid", (x, height * .97, z + depth * .40), (width * .95, .03, .24), white, collection, .015),
    ]
    parent_parts_at_origin(root, parts, x, z)
    root.rotation_euler[1] = math.radians(asset.get("rotation_deg", 0))
    return root


def add_socket_plates(preview, collection):
    """Small wall plates / panels for outlets, data points and switchboards so
    the initial reference design shows the electrical layout in 3D."""
    plate = principled_material("Socket plate", (0.87, 0.87, 0.84, 1), .32)
    panel_mat = principled_material("Distribution panel", (0.16, 0.18, 0.20, 1), .35, .3)
    walls = [
        wall for wall in preview["construction"]["walls"] if wall.get("renderable", True)
    ]
    created = []
    for point in preview["mep"].get("points", []):
        kind = point.get("point_kind") or ""
        if kind not in {"socket", "data_socket", "data_outlet", "switch", "distribution_panel", "manifold"}:
            continue
        px, pz = point["position"]["x_mm"] / 1000, point["position"]["y_mm"] / 1000
        elevation = point.get("elevation_mm", 300) / 1000
        if not walls:
            continue
        nearest = min(
            walls,
            key=lambda wall: point_segment_distance(
                (px, pz),
                (wall["start"]["x_mm"] / 1000, wall["start"]["y_mm"] / 1000),
                (wall["end"]["x_mm"] / 1000, wall["end"]["y_mm"] / 1000),
            ),
        )
        dx = nearest["end"]["x_mm"] - nearest["start"]["x_mm"]
        dz = nearest["end"]["y_mm"] - nearest["start"]["y_mm"]
        angle = -math.atan2(dz, dx)
        if kind == "distribution_panel":
            obj = cube(
                point.get("label", "Panel"), (px, elevation, pz),
                (.30, .42, .09), panel_mat, collection, .012,
            )
        else:
            obj = cube(
                point.get("label", "Socket"), (px, elevation, pz),
                (.086, .086, .014), plate, collection, .006,
            )
        obj.rotation_euler[1] = angle
        # Bind the plate to its host wall so camera cutaway hides both.
        created.append((
            obj,
            (nearest["start"]["x_mm"] / 1000, nearest["start"]["y_mm"] / 1000),
            (nearest["end"]["x_mm"] / 1000, nearest["end"]["y_mm"] / 1000),
        ))
    return created


def add_asset(asset, collection):
    mat = catalog_material(asset["material_id"])
    category = asset["category"]
    if category == "toilet": return add_toilet(asset, mat, collection)
    if category == "sofa": return add_sofa(asset, mat, collection)
    if category == "bed": return add_bed(asset, mat, collection)
    if category == "table": return add_table(asset, mat, collection)
    if category == "chair": return add_chair(asset, mat, collection)
    if category == "table_lamp": return add_table_lamp(asset, mat, collection)
    if category == "tv": return add_tv(asset, mat, collection)
    if category == "tv_cabinet": return add_tv_cabinet(asset, mat, collection)
    if category == "ac": return add_ac(asset, mat, collection)
    root = add_cabinet(asset, mat, collection)
    catalog_id = asset.get("catalog_id") or ""
    if catalog_id.startswith("kitchen_base"):
        add_counter_sink(
            asset, root, collection,
            width_m=asset["width_mm"] / 1000, depth_m=asset["depth_mm"] / 1000,
            height_m=asset["height_mm"] / 1000,
        )
    elif catalog_id.startswith("bath_vanity"):
        add_vanity_bowl(
            asset, root, collection,
            width_m=asset["width_mm"] / 1000, depth_m=asset["depth_mm"] / 1000,
            height_m=asset["height_mm"] / 1000,
        )
    return root


def mm_or(value, default):
    """Preview JSON may carry explicit nulls where dict.get defaults won't fire."""
    return default if value is None else value


def add_rug(asset, collection):
    """Area rug in front of / under a seating or dining group."""
    x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
    width, depth = asset["width_mm"] / 1000, asset["depth_mm"] / 1000
    angle = math.radians(asset.get("rotation_deg", 0))
    is_dining = "dining" in asset.get("catalog_id", "")
    if is_dining:
        rug_w, rug_d = max(1.7, width * 1.35), max(1.7, depth * 2.3)
        offset = (0.0, 0.0)
    else:
        rug_w, rug_d = max(1.9, width * 1.28), max(1.4, depth * 1.9)
        offset = (0.0, -depth * 0.62)
    dx, dz = rotate_plan(*offset, angle)
    rug_w, rug_d = (rug_w, rug_d) if abs(math.sin(angle)) < .7 else (rug_d, rug_w)
    material = principled_material(
        f"rug_{asset['id']}",
        (0.52, 0.46, 0.38, 1) if not is_dining else (0.44, 0.42, 0.38, 1),
        .94, 0.0, "fabric",
    )
    return cube(
        f"Area rug {asset['label']}",
        (x + dx, .012, z + dz),
        (rug_w, .022, rug_d),
        material, collection, .011,
    )


def add_plant(name, x, z, scale, collection):
    pot_mat = principled_material(f"{name} terracotta", (0.32, 0.16, 0.11, 1), .78, 0.0, "stone")
    leaf_a = principled_material(f"{name} leaf dark", (0.09, 0.23, 0.11, 1), .68)
    leaf_b = principled_material(f"{name} leaf light", (0.15, 0.33, 0.15, 1), .66)
    parts = [
        cylinder(f"{name} pot", (x, .15 * scale, z), .125 * scale, .30 * scale, pot_mat, collection, vertices=20),
        cylinder(f"{name} rim", (x, .305 * scale, z), .14 * scale, .03 * scale, pot_mat, collection, vertices=20),
        cylinder(f"{name} soil", (x, .32 * scale, z), .12 * scale, .02 * scale, principled_material(f"{name} soil", (0.10, 0.07, 0.05, 1), .96), collection, vertices=20),
    ]
    # Dense shrub: overlapping flattened spheres from the pot rim up, so the
    # plant reads as foliage mass instead of balloons on a stick.
    clusters = (
        (.0, .46, .0, .17, leaf_a),
        (.11 * scale, .56, .03, .14, leaf_b),
        (-.11 * scale, .58, -.02, .14, leaf_b),
        (.05 * scale, .74, -.09 * scale, .13, leaf_a),
        (-.07 * scale, .76, .08 * scale, .12, leaf_b),
        (.0, .92, .0, .13, leaf_a),
        (.07 * scale, 1.02, .04 * scale, .09, leaf_b),
        (-.06 * scale, 1.04, -.04 * scale, .08, leaf_b),
    )
    for index, (ox, oy, oz, radius, material) in enumerate(clusters, start=1):
        parts.append(sphere(
            f"{name} foliage {index}",
            (x + ox * scale, oy * scale, z + oz * scale),
            radius * scale, material, collection,
            scale=(1.0, 0.88, 1.0),
        ))
    return parts


def add_decorations(preview, collection):
    """Deterministic soft decor derived from placed assets: rugs and plants."""
    assets = preview["render"].get("assets", [])
    created = []
    plant_budget = 3
    for asset in assets:
        if asset.get("provenance") == "catalog_placeholder" and asset.get("confidence", 0) < .55:
            continue
        if asset["category"] in {"sofa", "table"}:
            created.append(add_rug(asset, collection))
            if plant_budget > 0 and asset["category"] == "sofa":
                x, z = asset["position"]["x_mm"] / 1000, asset["position"]["y_mm"] / 1000
                angle = math.radians(asset.get("rotation_deg", 0))
                dx, dz = rotate_plan(asset["width_mm"] / 2000 + .42, asset["depth_mm"] / 2000, angle)
                created.extend(add_plant(f"Plant {plant_budget}", x + dx, z + dz, 1.0, collection))
                plant_budget -= 1
    return created


def add_curtains(preview, collection):
    """Linen curtain panels flanking every eligible window, with a rod."""
    rod = catalog_material("mat_metal_black")
    linen = principled_material("Curtain linen", (0.78, 0.74, 0.66, 1), .92, 0.0, "fabric")
    created = []
    for opening in preview["construction"].get("openings", []):
        if opening["kind"] != "door" and opening.get("eligible_for_blender", True):
            x, z = opening["position"]["x_mm"] / 1000, opening["position"]["y_mm"] / 1000
            width = min(3.2, opening["width_mm"] / 1000)
            top = mm_or(opening.get("sill_height_mm"), 900) / 1000 + mm_or(opening.get("height_mm"), 1420) / 1000
            root = bpy.data.objects.new(f"Curtains {opening['id']}", None)
            collection.objects.link(root)
            parts = [
                cylinder(
                    f"Curtain rod {opening['id']}",
                    (x, top + .09, z), .013, width + .34, rod, collection,
                    rotation=(0, math.radians(90), 0),
                ),
            ]
            panel_width = width * .30
            for sign in (-1, 1):
                panel_center = x + sign * (width / 2 + .06)
                slat_count = 6
                for index in range(slat_count):
                    slat_x = panel_center - panel_width / 2 + panel_width * (index + .5) / slat_count
                    parts.append(cube(
                        f"Curtain slat {opening['id']} {sign} {index}",
                        (slat_x, (top + .06) / 2, z),
                        (panel_width / slat_count * 1.28, top + .04, .055 + (index % 2) * .035),
                        linen, collection, .03,
                    ))
            parent_parts_at_origin(root, parts, x, z)
            root.rotation_euler[1] = math.radians(opening.get("rotation_deg", 0))
            created.append(root)
    return created


def add_baseboards(preview, collection):
    """Skirting strips on both faces of every renderable wall."""
    material = principled_material("Skirting paint", (0.80, 0.79, 0.75, 1), .42)
    created = []
    for wall in preview["construction"]["walls"]:
        if not wall.get("renderable", True):
            continue
        sx, sz = wall["start"]["x_mm"] / 1000, wall["start"]["y_mm"] / 1000
        ex, ez = wall["end"]["x_mm"] / 1000, wall["end"]["y_mm"] / 1000
        dx, dz = ex - sx, ez - sz
        length = math.hypot(dx, dz)
        if length < .3:
            continue
        ux, uz = dx / length, dz / length
        angle = -math.atan2(dz, dx)
        half_thickness = wall["width_mm"] / 2000 + .009
        for sign in (-1, 1):
            strip = cube(
                f"Skirting {wall['id']} {sign}",
                (sx + ux * length / 2 - uz * half_thickness * sign, .05, sz + uz * length / 2 + ux * half_thickness * sign),
                (length, .10, .016),
                material, collection, .004,
            )
            strip.rotation_euler[1] = angle
            created.append(strip)
    return created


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
            part(f"{wall['id']} door head", start_m, end_m, min(height, mm_or(opening.get("height_mm"), 2100) / 1000), height)
        else:
            sill = mm_or(opening.get("sill_height_mm"), 900) / 1000
            opening_top = min(height, sill + min(1.42, mm_or(opening.get("height_mm"), 1420) / 1000))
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
            frame_height = mm_or(opening.get("height_mm"), 2200) / 1000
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
            sill_height = mm_or(opening.get("sill_height_mm"), 900) / 1000
            window_height = mm_or(opening.get("height_mm"), 1420) / 1000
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
    # EEVEE Next: ray-traced soft shadows + screen-space reflections; legacy
    # settings are applied defensively so older engines still start.
    for attribute, value in (
        ("taa_render_samples", 96 if final_quality else 48),
        ("use_raytracing", True),
        ("use_shadows", True),
        ("use_raytraced_shadows", True),
        ("use_gtao", True),
        ("use_ssr", True),
        ("use_ssr_refraction", True),
        ("taa_samples", 32),
    ):
        try:
            setattr(scene.eevee, attribute, value)
        except AttributeError:
            pass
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
    if weather == "sunny" and options.get("daylight", True):
        # Physical Nishita sky gives window views and ambient light real
        # colour gradients instead of a flat backdrop.
        try:
            sky = scene.world.node_tree.nodes.new("ShaderNodeTexSky")
            sky.sky_type = "NISHITA"
            sky.sun_elevation = math.radians(34)
            sky.sun_rotation = math.radians(148)
            sky.altitude = 60
            sky.air_density = 1.4
            sky.dust_density = 1.8
            scene.world.node_tree.links.new(sky.outputs["Color"], background.inputs["Color"])
            background.inputs["Strength"].default_value = 0.55
        except Exception:
            pass
    scene.render.film_transparent = False
    try:
        scene.view_settings.look = "AgX - Medium High Contrast"
        scene.view_settings.exposure = 0.35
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
        finish = cube("Oak floor finish", (slab_width / 2, finish_thickness / 2, slab_depth / 2), (slab_width, finish_thickness, slab_depth), wood_floor_material(), floor_collection, .004)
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
    wall_hex = preview["render"].get("wall_color_hex")
    if wall_hex and isinstance(wall_hex, str) and len(wall_hex) == 7 and wall_hex.startswith("#"):
        wall_rgb = srgb_hex_to_linear(wall_hex)
    else:
        wall_rgb = (0.76, 0.74, 0.68, 1)
    wall_mat = principled_material("Client wall paint", wall_rgb, .72, alpha=.18 if transparent_walls else 1.0)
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
    add_baseboards(preview, architecture)
    asset_records = [
        add_asset(asset, furniture)
        for asset in preview["render"].get("assets", [])
    ]
    add_decorations(preview, furniture)
    add_curtains(preview, openings)
    for stair in preview["render"].get("staircases", []): add_staircase(stair, stairs)
    add_mep(preview, mep)
    wall_records.extend(add_socket_plates(preview, architecture))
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
