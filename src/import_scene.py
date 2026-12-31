"""Import and validate a version 1 MaxToBlender package in Blender."""

import argparse
import importlib
import json
import math
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import bpy
import bmesh
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector
from mathutils.bvhtree import BVHTree
from mathutils.geometry import delaunay_2d_cdt
from mathutils.kdtree import KDTree


POSITION_TOLERANCE_M = 0.0001
UV_TOLERANCE = 0.000001


def vector(fields):
    return tuple(float(value) for value in fields)


def parse_package(path):
    package = {"nodes": {}, "layers": {}, "assets": [], "notes": [], "viewport": None, "materials": {}}
    node = None
    with path.open(encoding="utf-8-sig") as stream:
        if stream.readline().rstrip("\r\n") != "MAXTOBLENDER\t1":
            raise ValueError("Unsupported MaxToBlender package")
        for line in stream:
            tag, *fields = line.rstrip("\r\n").split("\t")
            fields = [unquote(field) for field in fields]
            if tag == "SOURCE":
                package["source"], package["max_version"] = fields
            elif tag == "SCENE":
                package["scene"] = fields
            elif tag == "RENDERER":
                package["renderer"] = fields[0]
            elif tag == "VRAY_GI":
                package["vray_gi_enabled"] = fields[0] == "true"
            elif tag == "VIEWPORT":
                package["viewport"] = {"type": fields[0], "matrix": vector(fields[1:])}
            elif tag == "SHOT_CAMERA":
                package["shot_camera"] = fields[0]
            elif tag == "EXPOSURE_PROP":
                package.setdefault("exposure_properties", {})[fields[0].lstrip("#").lower()] = fields[1]
            elif tag == "LAYER":
                name, parent, hidden, frozen = fields
                package["layers"][name] = (parent, hidden == "true", frozen == "true")
            elif tag == "ASSET":
                package["assets"].append(dict(zip(("type", "source", "resolved"), fields, strict=True)))
            elif tag == "NODE":
                handle, name, parent, layer, hidden, frozen, head, member, group, kind, cls, category = fields
                if node or handle in package["nodes"]:
                    raise ValueError(f"Repeated or unclosed node {handle}")
                node = {
                    "name": name, "parent": parent, "layer": layer, "group": group, "kind": kind,
                    "class": cls, "category": category, "hidden": hidden == "true",
                    "frozen": frozen == "true", "group_head": head == "true",
                    "group_member": member == "true", "source_id": handle, "vertices": [],
                    "edges": [], "faces": [], "face_ids": [], "smoothing": [], "maps": {},
                    "splines": [], "profile": {}, "modifiers": [], "submaterials": {}, "submaterial_definitions": {},
                    "instance_candidates": [],
                    "triangles": {"vertices": [], "faces": [], "face_ids": [], "smoothing": [], "maps": {}},
                }
                package["nodes"][handle] = node
            elif tag == "NOTE":
                package["notes"].append({"status": fields[0], "message": fields[1],
                                         "source_id": node["source_id"] if node else None})
            elif tag == "MATRIX":
                node["matrix"] = vector(fields)
            elif tag == "RENDERABLE":
                node["renderable"] = fields[0] == "true"
            elif tag == "EMITTER_VISIBILITY":
                node["emitter_visibility"] = tuple(value == "true" for value in fields)
            elif tag == "VERT":
                node["vertices"].append(vector(fields))
            elif tag == "EDGE":
                node["edges"].append(tuple(int(value) - 1 for value in fields))
            elif tag == "FACE":
                mat_id, smooth, *verts = map(int, fields)
                node["face_ids"].append(mat_id)
                node["smoothing"].append(smooth & 0xFFFFFFFF)
                node["faces"].append(tuple(index - 1 for index in verts))
            elif tag == "MAP":
                channel, face = map(int, fields[:2])
                coords = vector(fields[2:])
                node["maps"].setdefault(channel, {})[face - 1] = [
                    coords[i:i + 3] for i in range(0, len(coords), 3)]
            elif tag == "SPLINE":
                node["splines"].append({"closed": fields[0] == "true", "knots": []})
            elif tag == "KNOT":
                coords = vector(fields[2:])
                node["splines"][-1]["knots"].append((fields[0].lstrip("#"), fields[1].lstrip("#"), coords[:3], coords[3:6], coords[6:9]))
            elif tag == "PROFILE":
                node["profile"][fields[0]] = fields[1]
            elif tag == "SHOT_PROP":
                node.setdefault("shot_properties", {})[fields[0].lstrip("#").lower()] = fields[1]
            elif tag == "SHOT_TARGET":
                node["shot_target"] = fields[0]
            elif tag == "SHOT_COLOR":
                node["shot_color"] = vector(fields)
            elif tag == "LIGHT_LINK":
                scope, state, *targets = fields
                node["light_links"] = (scope, state, targets)
            elif tag == "MATERIAL":
                node["material"] = fields
            elif tag == "ANIM_EULER_STATIC":
                axis, degrees = fields
                node.setdefault("euler_tracks", {})[int(axis)] = [(None, float(degrees))]
            elif tag == "ANIM_EULER_KEY":
                axis, frame, degrees = fields
                node.setdefault("euler_tracks", {}).setdefault(int(axis), []).append((float(frame), float(degrees)))
            elif tag == "ANIM_EULER_SAMPLE":
                node.setdefault("animation_samples", {})[float(fields[0])] = vector(fields[1:])
            elif tag == "AUDIT_MATERIAL":
                continue
            elif tag == "MATERIAL_REF":
                node["material_ref"] = fields[0]
                node["material_definition"] = package["materials"].setdefault(fields[0], {"params": {}, "maps": []})
            elif tag == "SUBMAT_REF":
                sub_id, handle = fields
                node["submaterial_definitions"][int(sub_id)] = package["materials"].setdefault(
                    handle, {"params": {}, "maps": []}
                )
            elif tag == "MATERIAL_PARAM":
                handle, key, value = fields
                package["materials"][handle]["params"][key.lstrip("#").lower()] = value
            elif tag == "MATERIAL_MAP":
                handle, slot, name, class_name = fields
                package["materials"][handle]["maps"].append({"slot": int(slot), "name": name, "class": class_name})
            elif tag in {"MATERIAL_BITMAP", "MATERIAL_BUMP_BITMAP", "MATERIAL_NORMAL_BITMAP", "MATERIAL_GLOSS_BITMAP"}:
                handle, slot, path, resolved, channel, default_uv, enabled, amount = fields
                role = {"MATERIAL_BITMAP": "bitmap", "MATERIAL_BUMP_BITMAP": "bump_bitmap",
                        "MATERIAL_NORMAL_BITMAP": "normal_bitmap", "MATERIAL_GLOSS_BITMAP": "gloss_bitmap"}[tag]
                package["materials"][handle][role] = {
                    "slot": int(slot), "path": path, "resolved": resolved, "channel": int(channel),
                    "default_uv": default_uv == "true", "enabled": enabled == "true", "amount": float(amount),
                }
            elif tag == "MATERIAL_NORMAL_FLIP_GREEN":
                handle, flip = fields
                package["materials"][handle]["normal_bitmap"]["flip_green"] = flip == "true"
            elif tag == "MATERIAL_BITMAP_CORRECTION":
                handle, bitmap_tag, *record = fields
                index, key, value = record if len(record) == 3 else ("0", *record)
                role = "bump_bitmap" if bitmap_tag == "MATERIAL_BUMP_BITMAP" else "bitmap"
                corrections = package["materials"][handle][role].setdefault("corrections", {})
                corrections.setdefault(int(index), {})[key.lstrip("#").lower()] = value
            elif tag in {"MATERIAL_BITMAP_UV", "MATERIAL_BUMP_BITMAP_UV", "MATERIAL_GLOSS_BITMAP_UV"}:
                handle, *components = fields
                role = {"MATERIAL_BITMAP_UV": "bitmap", "MATERIAL_BUMP_BITMAP_UV": "bump_bitmap",
                        "MATERIAL_GLOSS_BITMAP_UV": "gloss_bitmap"}[tag]
                package["materials"][handle][role]["uv_transform"] = tuple(
                    tuple(map(float, components[i:i + 3])) for i in range(0, 12, 3)
                )
            elif tag == "MATERIAL_DIRT":
                handle, slot, key, value = fields
                package["materials"][handle].setdefault("dirt", {}).setdefault(int(slot), {})[
                    key.lstrip("#").lower()
                ] = value
            elif tag == "MATERIAL_TILES":
                handle, slot, channel, planar, enabled, amount, has_maps, *matrix = fields
                package["materials"][handle]["tiles"] = {
                    "slot": int(slot), "channel": int(channel), "planar": planar == "true",
                    "enabled": enabled == "true", "amount": float(amount), "has_maps": has_maps == "true",
                    "uv_transform": tuple(tuple(map(float, matrix[i:i + 3])) for i in range(0, 12, 3)),
                    "params": {},
                }
            elif tag == "MATERIAL_TILE_PARAM":
                handle, key, value = fields
                package["materials"][handle]["tiles"]["params"][key.lstrip("#").lower()] = value
            elif tag == "SUBMAT":
                sub_id, name, *details = fields
                material_class, handle = details or (node["material"][1], None)
                node["submaterials"][int(sub_id)] = (name, material_class, handle)
            elif tag == "MODIFIER":
                node["modifiers"].append(fields[0])
            elif tag == "INSTANCE_CANDIDATE":
                node["instance_candidates"].append(fields[0])
            elif tag == "TRIVERT":
                node["triangles"]["vertices"].append(vector(fields))
            elif tag == "TRIFACE":
                mat_id, smooth, *corners = map(int, fields)
                node["triangles"]["faces"].append(tuple(index - 1 for index in corners))
                node["triangles"]["face_ids"].append(mat_id)
                node["triangles"]["smoothing"].append(smooth & 0xFFFFFFFF)
            elif tag == "TRIMAP":
                channel, face = map(int, fields[:2])
                coords = vector(fields[2:])
                node["triangles"]["maps"].setdefault(channel, {})[face - 1] = [
                    coords[i:i + 3] for i in range(0, len(coords), 3)]
            elif tag == "ENDNODE":
                node = None
            elif tag == "END":
                if node or int(fields[0]) != len(package["nodes"]):
                    raise ValueError("Extracted node count does not match completion marker")
                if stream.read().strip():
                    raise ValueError("Unexpected text after package completion")
                return package
            else:
                raise ValueError(f"Unknown package record {tag}")
    raise ValueError("Missing package completion marker")


def scaled(value, unit):
    return Vector(value) * unit


def source_matrix(values, unit):
    return Matrix((
        (*values[0:3], 0.0),
        (*values[3:6], 0.0),
        (*values[6:9], 0.0),
        (*(component * unit for component in values[9:12]), 1.0),
    )).transposed()


def add_note(report, status, message, handle=None):
    report["notes"].append({"status": status, "source_id": handle, "message": message})


def face_key(indices):
    items = tuple(indices)
    return min(items[i:] + items[:i] for i in range(len(items)))


def valid_map_faces(node, channel):
    return all(0 <= index < len(node["faces"]) and
               len(coords) == len(node["faces"][index])
               for index, coords in node["maps"][channel].items())


def replace_bridged_faces(node, unit, report):
    faces = node["faces"]
    bridged = {index for index, face in enumerate(faces) if len(set(face)) < len(face)}
    node["face_origins"] = list(range(1, len(faces) + 1))
    if not bridged:
        return
    triangulated = node["triangles"]
    polygon_vertices = node["vertices"]
    tri_vertices = triangulated["vertices"]
    if not triangulated["faces"]:
        raise ValueError(f"{node['name']}: missing Max triangulation for bridged polygons")
    if len(polygon_vertices) == len(tri_vertices) and all(
        (scaled(a, unit) - scaled(b, unit)).length <= POSITION_TOLERANCE_M / 10
        for a, b in zip(polygon_vertices, tri_vertices, strict=True)
    ):
        vertex_map = list(range(len(tri_vertices)))
    else:
        locations = {}
        for index, point in enumerate(polygon_vertices):
            locations.setdefault(point, []).append(index)
        candidates = [locations.get(point, []) for point in tri_vertices]
        if any(len(options) != 1 for options in candidates):
            raise ValueError(f"{node['name']}: cannot match Max triangle vertices to source vertices")
        vertex_map = [options[0] for options in candidates]

    incident_faces = [set() for _ in polygon_vertices]
    for index, face in enumerate(faces):
        for vertex in face:
            incident_faces[vertex].add(index)
    replacements = {index: [] for index in bridged}
    triangles = [tuple(vertex_map[vertex] for vertex in face) for face in triangulated["faces"]]
    for index, face in enumerate(triangles):
        candidates = set.intersection(*(incident_faces[vertex] for vertex in face))
        if not candidates.intersection(bridged):
            continue
        candidates = {i for i in candidates if node["face_ids"][i] == triangulated["face_ids"][index]
                      and node["smoothing"][i] == triangulated["smoothing"][index]}
        if candidates.intersection(bridged):
            if len(candidates) != 1:
                raise ValueError(f"{node['name']}: a Max triangle belongs to multiple source polygons")
            replacements[candidates.pop()].append(index)
    for index, replacements_for_face in replacements.items():
        if len(replacements_for_face) != len(faces[index]) - 2:
            raise ValueError(f"{node['name']}: Max triangle count for source face {index + 1} differs "
                             f"({len(replacements_for_face)} vs {len(faces[index]) - 2})")

    output_faces, origins, output_ids, output_smooth, output_maps = [], [], [], [], {}
    new_edges = {tuple(sorted(edge)) for edge in node["edges"]}
    for index, polygon in enumerate(faces):
        pieces = [(triangles[i], triangulated["maps"], i) for i in replacements[index]] if index in bridged else [
            (polygon, node["maps"], index)]
        for face, maps, map_index in pieces:
            for channel, values in node["maps"].items():
                if index in values and map_index not in maps.get(channel, {}):
                    raise ValueError(f"{node['name']}: missing map channel {channel} for a replacement triangle")
            for channel, values in maps.items():
                if map_index in values:
                    output_maps.setdefault(channel, {})[len(output_faces)] = values[map_index]
            for i, vertex in enumerate(face):
                new_edges.add(tuple(sorted((vertex, face[i - 1]))))
            output_faces.append(face)
            origins.append(index + 1)
            output_ids.append(node["face_ids"][index])
            output_smooth.append(node["smoothing"][index])
    node.update(faces=output_faces, face_origins=origins, face_ids=output_ids, smoothing=output_smooth,
                maps=output_maps, edges=sorted(new_edges))
    add_note(report, "fallback", f"{len(bridged)} bridged polygons replaced by Max's evaluated triangles. "
             "Original polygon loops remain in the package.", node["source_id"])


def linear_rgb(values):
    srgb = [min(1, max(0, float(value) / 255)) for value in values]
    return tuple(value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in srgb)


def material_rgb(value, source_is_linear=False):
    kind, *components = value.strip("()").split()
    if kind != "color" or len(components) != 3:
        raise ValueError(f"Expected a Max RGB color, got {value!r}")
    return tuple(float(component) / 255 for component in components) if source_is_linear else linear_rgb(components)


def vray_surface_group(with_bump=False, with_transmission=False, with_coat=False, with_sheen=False,
                       diffuse_metal_base=False):
    name = "VRayMtl Glass" if with_transmission else "VRayMtl Opaque Surface"
    group = bpy.data.node_groups.new(name, "ShaderNodeTree")
    for name, socket_type in (
        ("Diffuse Color", "NodeSocketColor"), ("Reflection Color", "NodeSocketColor"),
        ("Metalness", "NodeSocketFloat"), ("Roughness", "NodeSocketFloat"),
        ("Reflection IOR", "NodeSocketFloat"),
    ):
        socket = group.interface.new_socket(name=name, in_out="INPUT", socket_type=socket_type)
        if name in {"Metalness", "Roughness"}:
            socket.min_value, socket.max_value = 0, 1
    if with_bump:
        group.interface.new_socket(name="Normal", in_out="INPUT", socket_type="NodeSocketVector")
    if with_transmission:
        group.interface.new_socket(name="Transmission", in_out="INPUT", socket_type="NodeSocketFloat")
    coat_sockets = (("Coat Weight", "NodeSocketFloat"), ("Coat Roughness", "NodeSocketFloat"),
                    ("Coat IOR", "NodeSocketFloat"), ("Coat Tint", "NodeSocketColor"))
    sheen_sockets = (("Sheen Weight", "NodeSocketFloat"), ("Sheen Roughness", "NodeSocketFloat"),
                     ("Sheen Tint", "NodeSocketColor"))
    layer_sockets = (coat_sockets if with_coat else ()) + (sheen_sockets if with_sheen else ())
    for socket_name, socket_type in layer_sockets:
        group.interface.new_socket(name=socket_name, in_out="INPUT", socket_type=socket_type)
    group.interface.new_socket(name="Surface", in_out="OUTPUT", socket_type="NodeSocketShader")
    nodes, links = group.nodes, group.links
    inputs = nodes.new("NodeGroupInput")
    inputs.location = (-720, 100)
    output = nodes.new("NodeGroupOutput")
    output.location = (530, 130)
    shader = nodes.new("ShaderNodeBsdfPrincipled")
    shader.location = (210, 130)
    if diffuse_metal_base:
        links.new(inputs.outputs["Diffuse Color"], shader.inputs["Base Color"])
    else:
        base = nodes.new("ShaderNodeMixRGB")
        base.label = "Diffuse to metallic reflection"
        base.location = (-250, 200)
        for name, socket in zip(("Metalness", "Diffuse Color", "Reflection Color"), base.inputs, strict=True):
            links.new(inputs.outputs[name], socket)
        links.new(base.outputs[0], shader.inputs["Base Color"])
    for source, target in (("Metalness", "Metallic"), ("Roughness", "Roughness"), ("Reflection IOR", "IOR")):
        links.new(inputs.outputs[source], shader.inputs[target])
    if with_bump:
        links.new(inputs.outputs["Normal"], shader.inputs["Normal"])
    if with_transmission:
        links.new(inputs.outputs["Transmission"], shader.inputs["Transmission Weight"])
    for socket_name, _ in layer_sockets:
        links.new(inputs.outputs[socket_name], shader.inputs[socket_name])
    channels = nodes.new("ShaderNodeSeparateColor")
    channels.location = (-510, -105)
    links.new(inputs.outputs["Reflection Color"], channels.inputs[0])
    max_rg = nodes.new("ShaderNodeMath")
    max_rg.operation = "MAXIMUM"
    max_rg.location = (-310, -100)
    links.new(channels.outputs[0], max_rg.inputs[0])
    links.new(channels.outputs[1], max_rg.inputs[1])
    peak = nodes.new("ShaderNodeMath")
    peak.operation = "MAXIMUM"
    peak.location = (-120, -100)
    links.new(max_rg.outputs[0], peak.inputs[0])
    links.new(channels.outputs[2], peak.inputs[1])
    level = nodes.new("ShaderNodeMath")
    level.operation = "MULTIPLY"
    level.label = "Dielectric specular level"
    level.location = (45, -95)
    level.inputs[1].default_value = 0.5
    links.new(peak.outputs[0], level.inputs[0])
    links.new(level.outputs[0], shader.inputs["Specular IOR Level"])
    tint = nodes.new("ShaderNodeMixRGB")
    tint.blend_type = "DIVIDE"
    tint.label = "Reflection hue"
    tint.location = (45, -275)
    tint.inputs[0].default_value = 1
    links.new(inputs.outputs["Reflection Color"], tint.inputs[1])
    links.new(peak.outputs[0], tint.inputs[2])
    links.new(tint.outputs[0], shader.inputs["Specular Tint"])
    links.new(shader.outputs[0], output.inputs[0])
    return group


def build_dirt_emission(material, node, report, unit):
    source = node["material_definition"]
    params = source["params"]
    maps = source["maps"]
    dirt = source.get("dirt", {}).get(maps[0]["slot"]) if len(maps) == 1 else None
    if (not dirt or maps[0]["name"].lower() != "light color" or params.get("texmap_on") != "true"
            or dirt.get("mode") != "0" or dirt.get("screen_space_radius") == "true"
            or any(name.startswith("texmap_") and not name.endswith(("_on", "_multiplier")) for name in dirt)):
        add_note(report, "unsupported", "VRayLightMtl requires a single enabled VRayDirt Light Color map "
                 "with a world-space AO radius and constant colors for this mapping.", node["source_id"])
        return
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    ao = tree.nodes.new("ShaderNodeAmbientOcclusion")
    ao.location = (-550, 50)
    ao.inputs["Distance"].default_value = float(dirt["radius"]) * unit
    ao.only_local = dirt.get("consider_same_object_only") == "true"
    colors = tree.nodes.new("ShaderNodeMixRGB")
    colors.label = "VRayDirt colors"
    colors.location = (-300, 50)
    colors.inputs[1].default_value = (*material_rgb(dirt["occluded_color"]), 1)
    colors.inputs[2].default_value = (*material_rgb(dirt["unoccluded_color"]), 1)
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.inputs["Strength"].default_value = float(params["multiplier"])
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.location = (230, 50)
    tree.links.new(ao.outputs["AO"], colors.inputs[0])
    tree.links.new(colors.outputs[0], emission.inputs["Color"])
    tree.links.new(emission.outputs[0], output.inputs["Surface"])
    material["max_material_mapping"] = "vraydirt_ao_emission"
    add_note(report, "approximation", "VRayDirt Light Color uses Ambient Occlusion and Emission. "
             "V-Ray falloff, distribution, and ray contribution controls remain source metadata.", node["source_id"])


def bitmap_uv_output(tree, coords, transform, y=150):
    if transform is None:
        return coords.outputs["UV"]
    axes = tree.nodes.new("ShaderNodeCombineXYZ")
    axes.label = "Max UV axes"
    axes.location = (-560, y + 10)
    for index, name in enumerate(("U", "V")):
        dot = tree.nodes.new("ShaderNodeVectorMath")
        dot.operation = "DOT_PRODUCT"
        dot.label = f"Max {name} basis"
        dot.location = (-770, y + 120 - index * 185)
        dot.inputs[1].default_value = tuple(row[index] for row in transform[:3])
        tree.links.new(coords.outputs["UV"], dot.inputs[0])
        tree.links.new(dot.outputs["Value"], axes.inputs[index])
    offset = tree.nodes.new("ShaderNodeVectorMath")
    offset.operation = "ADD"
    offset.label = "Max UV offset"
    offset.location = (-380, y + 10)
    offset.inputs[1].default_value = transform[3]
    tree.links.new(axes.outputs[0], offset.inputs[0])
    return offset.outputs["Vector"]


def has_bitmap_uv_link(socket, uv_name):
    if not socket.is_linked:
        return False
    source = socket.links[0].from_node
    if source.type == "UVMAP":
        return source.uv_map == uv_name
    if source.type != "VECT_MATH" or source.operation != "ADD" or not source.inputs[0].is_linked:
        return False
    axes = source.inputs[0].links[0].from_node
    if axes.type != "COMBXYZ":
        return False
    for axis in ("X", "Y"):
        if not axes.inputs[axis].is_linked:
            return False
        dot = axes.inputs[axis].links[0].from_node
        if dot.type != "VECT_MATH" or dot.operation != "DOT_PRODUCT" or not dot.inputs[0].is_linked:
            return False
        coords = dot.inputs[0].links[0].from_node
        if coords.type != "UVMAP" or coords.uv_map != uv_name:
            return False
    return True


def bitmap_texture(tree, bitmap, image_path, colorspace, y, active_render_uv=False):
    image = next((image for image in bpy.data.images if image.source == "FILE"
                  and image.colorspace_settings.name == colorspace
                  and Path(bpy.path.abspath(image.filepath)) == image_path), None)
    if image is None:
        image = bpy.data.images.load(str(image_path), check_existing=False)
    image.colorspace_settings.name = colorspace
    if not image.packed_file:
        image.pack()
    coords = tree.nodes.new("ShaderNodeUVMap")
    uv_name = f"Max UV {bitmap['channel']}"
    # An empty UV Map name follows the mesh's render UV layer. Keep the source name for reporting.
    coords.uv_map = "" if active_render_uv else uv_name
    transform = bitmap.get("uv_transform")
    coords.location = (-980 if transform else -650, y)
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.location = (-180 if transform else -400, y)
    tree.links.new(bitmap_uv_output(tree, coords, transform, y), texture.inputs["Vector"])
    return texture, uv_name


def bitmap_uses_active_render_uv(source):
    channels = {source[role]["channel"] for role in
                ("bitmap", "normal_bitmap", "bump_bitmap", "gloss_bitmap", "tiles") if role in source}
    return channels == {1}


def supports_bitmap_coordinates(bitmap):
    return (bitmap["default_uv"] or "uv_transform" in bitmap) and all(
        float(correction.get(key, "nan")) == value
        for correction in bitmap.get("corrections", {}).values()
        for key, value in (
            ("rewiremode", 0), ("rewirer", 0), ("rewireg", 1), ("rewireb", 2), ("rewirea", 3),
            ("hueshift", 0), ("saturation", 0), ("tintstrength", 0), ("lightnessmode", 0)
        )
    )


def build_hdri_emission(material, node, report):
    source = node["material_definition"]
    bitmap = source.get("bitmap")
    if bitmap is None or Path(bitmap["path"]).suffix.lower() not in {".hdr", ".exr"}:
        return False
    handle = node["source_id"]
    if (len(source["maps"]) != 1 or source["maps"][0]["name"].lower() != "light color"
            or not bitmap["enabled"] or not supports_bitmap_coordinates(bitmap)):
        add_note(report, "unsupported", "HDRI emission requires a single enabled Light Color bitmap with "
                 "supported explicit UV coordinates.", handle)
        return True
    path = Path(bitmap["resolved"] or bitmap["path"])
    if not path.is_absolute() or not path.is_file():
        add_note(report, "missing", f"HDRI emission bitmap could not be resolved: {bitmap['path']}", handle)
        return True

    params = source["params"]
    material.use_nodes = True
    tree = material.node_tree
    tree.nodes.clear()
    texture, uv_name = bitmap_texture(tree, bitmap, path, "Linear Rec.709", 150)
    emission = tree.nodes.new("ShaderNodeEmission")
    emission.location = (60, 150)
    emission.inputs["Strength"].default_value = float(params["multiplier"])
    tree.links.new(texture.outputs["Color"], emission.inputs["Color"])
    output = tree.nodes.new("ShaderNodeOutputMaterial")
    output.location = (520, 150)
    surface = emission.outputs[0]
    if params.get("twosided") == "false":
        material.use_backface_culling = True
        geometry = tree.nodes.new("ShaderNodeNewGeometry")
        geometry.location = (60, -100)
        transparent = tree.nodes.new("ShaderNodeBsdfTransparent")
        transparent.location = (60, -330)
        mix = tree.nodes.new("ShaderNodeMixShader")
        mix.location = (290, 150)
        tree.links.new(geometry.outputs["Backfacing"], mix.inputs[0])
        tree.links.new(surface, mix.inputs[1])
        tree.links.new(transparent.outputs[0], mix.inputs[2])
        surface = mix.outputs[0]
    tree.links.new(surface, output.inputs["Surface"])
    if params.get("directlight_on") == "false":
        material.cycles.emission_sampling = "NONE"
    material["max_material_mapping"] = "vray_hdri_emission"
    material["max_hdri_bitmap_uv"] = uv_name
    add_note(report, "approximation", "HDRI Light Color is packed as linear RGB and drives mesh emission using "
             "the source UVs and multiplier. V-Ray exposure compensation and renderer-specific HDRI color "
             "transforms remain source metadata.", handle)
    return True


def bitmap_color_output(tree, texture, bitmap):
    color = texture.outputs["Color"]
    for _, correction in sorted(bitmap.get("corrections", {}).items()):
        adjust = tree.nodes.new("ShaderNodeBrightContrast")
        adjust.label = "Max Color Correction"
        adjust.location = color.node.location + Vector((215, 0))
        adjust.inputs["Bright"].default_value = float(correction["brightness"]) / 100
        adjust.inputs["Contrast"].default_value = float(correction["contrast"]) / 100
        tree.links.new(color, adjust.inputs["Color"])
        color = adjust.outputs["Color"]
    return color


def packed_bitmap_feeds(socket, uv_name, colorspace):
    if not socket.is_linked:
        return False
    node = socket.links[0].from_node
    while node.type == "BRIGHTCONTRAST" and node.inputs["Color"].is_linked:
        node = node.inputs["Color"].links[0].from_node
    return (node.type == "TEX_IMAGE" and node.image is not None and node.image.packed_file is not None
            and node.image.colorspace_settings.name == colorspace
            and has_bitmap_uv_link(node.inputs["Vector"], uv_name))


def normal_bitmap_output(tree, texture, uv_name, source):
    normal = tree.nodes.new("ShaderNodeNormalMap")
    normal.label = "Max tangent normal"
    normal.location = (240, -345)
    normal.uv_map = uv_name
    normal.inputs["Strength"].default_value = source["amount"] / 100
    color = texture.outputs["Color"]
    if source["flip_green"]:
        separate = tree.nodes.new("ShaderNodeSeparateColor")
        separate.location = (-185, -310)
        invert = tree.nodes.new("ShaderNodeMath")
        invert.operation = "SUBTRACT"
        invert.label = "Flip green"
        invert.location = (-15, -490)
        invert.inputs[0].default_value = 1
        combine = tree.nodes.new("ShaderNodeCombineColor")
        combine.location = (75, -310)
        tree.links.new(color, separate.inputs[0])
        tree.links.new(separate.outputs["Green"], invert.inputs[1])
        tree.links.new(invert.outputs[0], combine.inputs["Green"])
        for channel in ("Red", "Blue"):
            tree.links.new(separate.outputs[channel], combine.inputs[channel])
        color = combine.outputs[0]
    tree.links.new(color, normal.inputs["Color"])
    return normal.outputs["Normal"]


def build_tiles(tree, tiles):
    params = tiles["params"]
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = f"Max UV {tiles['channel']}"
    uv.location = (-980, 155)
    coords = bitmap_uv_output(tree, uv, tiles["uv_transform"])
    counts = tree.nodes.new("ShaderNodeVectorMath")
    counts.operation = "MULTIPLY"
    counts.label = "Max horizontal and vertical tile counts"
    counts.location = (-170, 190)
    counts.inputs[1].default_value = (float(params["horizontal_count"]), float(params["vertical_count"]), 1)
    tree.links.new(coords, counts.inputs[0])
    brick = tree.nodes.new("ShaderNodeTexBrick")
    brick.label = "Max Tiles approximation"
    brick.location = (30, 215)
    brick.offset = 0
    brick.inputs["Scale"].default_value = 1
    brick.inputs["Brick Width"].default_value = 1
    brick.inputs["Row Height"].default_value = 1
    brick.inputs["Mortar Size"].default_value = float(params["horizontal_gap"]) * 0.015
    brick.inputs["Mortar Smooth"].default_value = 0
    color = (*material_rgb(params["brick_color"]), 1)
    brick.inputs["Color1"].default_value = color
    brick.inputs["Color2"].default_value = color
    brick.inputs["Mortar"].default_value = (*material_rgb(params["mortar_color"]), 1)
    tree.links.new(counts.outputs[0], brick.inputs["Vector"])
    return brick.outputs["Color"], uv.uv_map


def build_arnold_standard_surface(material, node, report):
    source = node["material_definition"]
    params = source["params"]
    scalar_inputs = {
        "metalness": "Metallic", "specular_roughness": "Roughness", "specular_ior": "IOR",
        "coat": "Coat Weight", "coat_roughness": "Coat Roughness", "coat_ior": "Coat IOR",
        "sheen": "Sheen Weight", "sheen_roughness": "Sheen Roughness",
        "emission": "Emission Strength",
    }
    color_inputs = {
        "specular_color": "Specular Tint", "coat_color": "Coat Tint",
        "sheen_color": "Sheen Tint", "emission_color": "Emission Color",
    }
    required = scalar_inputs.keys() | color_inputs.keys() | {"base", "base_color", "specular", "opacity"}
    if required - params.keys() or source["maps"]:
        add_note(report, "unsupported", "Arnold Standard Surface with connected maps or missing surface controls "
                 "uses a placeholder. Source parameters and map slots are retained.", node["source_id"])
        return
    if (any(float(params.get(key, 0)) != 0 for key in ("transmission", "subsurface", "thin_film_thickness"))
            or params.get("thin_walled") == "true" or material_rgb(params["opacity"]) != (1, 1, 1)):
        add_note(report, "unsupported", "Arnold transmission, subsurface, thin film, thin-walled shading, and "
                 "nonopaque opacity are outside the opaque Standard Surface mapping.", node["source_id"])
        return
    material.use_nodes = True
    shader = next(item for item in material.node_tree.nodes if item.type == "BSDF_PRINCIPLED")
    for source_name, socket in scalar_inputs.items():
        shader.inputs[socket].default_value = float(params[source_name])
    for source_name, socket in color_inputs.items():
        shader.inputs[socket].default_value = (*material_rgb(params[source_name]), 1)
    base_weight = float(params["base"])
    if float(params["metalness"]) == 0:
        shader.inputs["Base Color"].default_value = (
            *(channel * base_weight for channel in material_rgb(params["base_color"])), 1)
    else:
        shader.inputs["Base Color"].default_value = (*material_rgb(params["base_color"]), 1)
    shader.inputs["Specular IOR Level"].default_value = float(params["specular"]) * 0.5
    diffuse_roughness = shader.inputs.get("Diffuse Roughness")
    if diffuse_roughness is not None:
        diffuse_roughness.default_value = float(params.get("diffuse_roughness", 0))
    material["max_material_mapping"] = "arnold_standard_surface"
    add_note(report, "approximation", "Opaque Arnold Standard Surface uses Principled BSDF. Dielectric base weight "
             "scales Base Color, and Arnold specular weight 1 maps to Blender's neutral Specular IOR Level 0.5. "
             "Metallic base weight, coat anisotropy and layer interactions, and Arnold-specific controls remain "
             "source metadata.", node["source_id"])


def add_reflection_fade_controls(surface_group, ray, fade, distance, falloff, enabled):
    group = surface_group.node_tree
    for name, value, minimum, maximum, description in (
        ("Dim Amount", float(enabled), 0.0, 1.0, "0 keeps the original shader, 1 applies distance falloff"),
        ("Dim Distance (m)", distance, 0.0001, 1e6, "Distance at which the reflection fade reaches its limit"),
        ("Dim Falloff", falloff, 0.0001, max(2.0, falloff), "Fraction of the distance over which the reflection fades"),
    ):
        socket = group.interface.new_socket(name=name, in_out="INPUT", socket_type="NodeSocketFloat")
        socket.description = description
        socket.min_value = minimum
        socket.max_value = maximum
        socket.default_value = value
        surface_group.inputs[name].default_value = value

    inputs = group.nodes.new("NodeGroupInput")
    inputs.location = (-850, -1050)
    socket_names = {"Dim Amount", "Dim Distance (m)", "Dim Falloff", "Diffuse Color", "Metalness", "Normal"}
    for socket in inputs.outputs:
        socket.hide = socket.name not in socket_names
    distance_input = inputs.outputs["Dim Distance (m)"]
    start_fraction = group.nodes.new("ShaderNodeMath")
    start_fraction.operation = "SUBTRACT"
    start_fraction.label = "1 minus Dim Falloff"
    start_fraction.location = (-620, -1050)
    start_fraction.inputs[0].default_value = 1.0
    group.links.new(inputs.outputs["Dim Falloff"], start_fraction.inputs[1])
    start_distance = group.nodes.new("ShaderNodeMath")
    start_distance.operation = "MULTIPLY"
    start_distance.label = "Fade start distance"
    start_distance.location = (-410, -1050)
    group.links.new(distance_input, start_distance.inputs[0])
    group.links.new(start_fraction.outputs[0], start_distance.inputs[1])
    group.links.new(distance_input, ray.inputs["Length"])
    group.links.new(distance_input, fade.inputs["From Max"])
    group.links.new(start_distance.outputs[0], fade.inputs["From Min"])
    return inputs


def apply_reflection_fade(surface_group, distance, falloff, enabled, transmissive):
    group = surface_group.node_tree
    nodes, links = group.nodes, group.links
    shader = next(node for node in nodes if node.type == "BSDF_PRINCIPLED")
    def node(kind, label, position):
        result = nodes.new(kind)
        result.label = label
        result.location = position
        return result

    geom = node("ShaderNodeNewGeometry", "Shading position and incoming ray", (-850, -585))
    incoming = node("ShaderNodeVectorMath", "Incoming ray direction", (-635, -585))
    incoming.operation = "SCALE"
    incoming.inputs["Scale"].default_value = -1
    links.new(geom.outputs["Incoming"], incoming.inputs[0])
    reflect = node("ShaderNodeVectorMath", "Mirror direction", (-430, -585))
    reflect.operation = "REFLECT"
    links.new(incoming.outputs["Vector"], reflect.inputs[0])
    links.new(geom.outputs["Normal"], reflect.inputs[1])

    offset = node("ShaderNodeVectorMath", "Start 0.1 mm above the surface", (-635, -800))
    offset.operation = "SCALE"
    offset.inputs["Scale"].default_value = 0.0001
    links.new(geom.outputs["True Normal"], offset.inputs[0])
    start = node("ShaderNodeVectorMath", "Reflection probe origin", (-430, -800))
    start.operation = "ADD"
    links.new(geom.outputs["Position"], start.inputs[0])
    links.new(offset.outputs["Vector"], start.inputs[1])

    ray = node("ShaderNodeRaycast", "V-Ray Dim Distance in meters", (-210, -585))
    links.new(start.outputs["Vector"], ray.inputs["Position"])
    links.new(reflect.outputs["Vector"], ray.inputs["Direction"])
    fade = node("ShaderNodeMapRange", "V-Ray Dim Fall-off approximation", (10, -585))
    fade.clamp = True
    fade.inputs["To Min"].default_value = 1
    fade.inputs["To Max"].default_value = 0
    links.new(ray.outputs["Hit Distance"], fade.inputs["Value"])
    inputs = add_reflection_fade_controls(surface_group, ray, fade, distance, falloff, enabled)
    gate = node("ShaderNodeMath", "Fade the reflection", (215, -585))
    gate.operation = "MULTIPLY"
    links.new(ray.outputs["Is Hit"], gate.inputs[0])
    links.new(fade.outputs[0], gate.inputs[1])
    strength = node("ShaderNodeMapRange", "Retain 10% at full distance", (410, -540))
    strength.inputs["To Min"].default_value = 0.1
    links.new(gate.outputs[0], strength.inputs["Value"])
    amount = node("ShaderNodeMixRGB", "Blend reflection dimming amount", (625, -540))
    amount.inputs[1].default_value = (1, 1, 1, 1)
    links.new(inputs.outputs["Dim Amount"], amount.inputs[0])
    links.new(strength.outputs[0], amount.inputs[2])
    if transmissive:
        specular = shader.inputs["Specular IOR Level"]
        scale = node("ShaderNodeMath", "Fade glass specular level", (840, -540))
        scale.operation = "MULTIPLY"
        links.new(specular.links[0].from_socket, scale.inputs[0])
        links.new(amount.outputs[0], scale.inputs[1])
        links.new(scale.outputs[0], specular)
        return
    no_reflection = node("ShaderNodeBsdfDiffuse", "Diffuse beyond the reflection range", (430, -730))
    dielectric = node("ShaderNodeMath", "Diffuse fraction", (20, -1040))
    dielectric.operation = "SUBTRACT"
    dielectric.inputs[0].default_value = 1.0
    links.new(inputs.outputs["Metalness"], dielectric.inputs[1])
    diffuse_color = node("ShaderNodeVectorMath", "Scale diffuse color", (230, -1040))
    diffuse_color.operation = "SCALE"
    links.new(inputs.outputs["Diffuse Color"], diffuse_color.inputs[0])
    links.new(dielectric.outputs[0], diffuse_color.inputs["Scale"])
    links.new(diffuse_color.outputs["Vector"], no_reflection.inputs["Color"])
    if "Normal" in inputs.outputs:
        links.new(inputs.outputs["Normal"], no_reflection.inputs["Normal"])
    mix = node("ShaderNodeMixShader", "Apply reflection falloff", (650, 100))
    links.new(amount.outputs[0], mix.inputs[0])
    links.new(no_reflection.outputs[0], mix.inputs[1])
    links.new(shader.outputs[0], mix.inputs[2])
    output = next(node for node in nodes if node.type == "GROUP_OUTPUT")
    output.location = (870, 100)
    links.new(mix.outputs[0], output.inputs["Surface"])


def build_material_pilot(material, node, report, allow_missing_bitmaps, unit, diffuse_metal_base=False,
                         linear_vray_diffuse=False, linear_vray_reflection=False):
    source = node["material_definition"]
    params = source["params"]
    material["max_material_source_id"] = node["material_ref"]
    material["max_material_definition"] = json.dumps(source, ensure_ascii=False)
    if node["material"][1].lower() == "vraylightmtl":
        if not build_hdri_emission(material, node, report):
            build_dirt_emission(material, node, report, unit)
        return
    if node["material"][1].lower() == "ai_standard_surface":
        build_arnold_standard_surface(material, node, report)
        return
    bitmap = source.get("bitmap")
    normal = source.get("normal_bitmap")
    bump = normal or source.get("bump_bitmap")
    gloss = source.get("gloss_bitmap")
    tiles = source.get("tiles")
    standard = node["material"][1].lower() == "standardmaterial"
    supported_map = (
        bitmap is not None and supports_bitmap_coordinates(bitmap)
        and bitmap["enabled"] and bitmap["amount"] == 100
    )
    supported_slots = {bitmap["slot"]} if supported_map else set()
    use_tiles = False
    if tiles:
        settings = tiles["params"]
        use_tiles = (tiles["planar"] and tiles["enabled"] and tiles["amount"] == 100 and not tiles["has_maps"]
                     and settings.get("tile_type") == "5" and settings.get("holes") == "0"
                     and settings.get("edge_roughness") == "0.0"
                     and settings.get("horizontal_gap") == settings.get("vertical_gap"))
        if use_tiles:
            supported_slots.add(tiles["slot"])
    gloss_path = None
    if gloss and (not gloss["enabled"] or gloss["amount"] == 0 or (
            gloss["amount"] == 100 and (gloss["default_uv"] or "uv_transform" in gloss))):
        supported_slots.add(gloss["slot"])
        if gloss["enabled"] and gloss["amount"]:
            candidate = Path(gloss["resolved"] or gloss["path"])
            if candidate.is_absolute() and candidate.is_file():
                gloss_path = candidate
            else:
                add_note(report, "missing", f"Reflection bitmap could not be resolved: {gloss['path']}. "
                         "Using the source scalar reflection roughness.", node["source_id"])
    bump_path = None
    if bump and (not bump["enabled"] or supports_bitmap_coordinates(bump)):
        supported_slots.add(bump["slot"])
        if bump["enabled"] and bump["amount"]:
            candidate = Path(bump["resolved"] or bump["path"])
            if candidate.is_absolute() and candidate.is_file():
                bump_path = candidate
            else:
                kind = "Normal" if normal else "Bump"
                add_note(report, "missing", f"{kind} bitmap could not be resolved: {bump['path']}", node["source_id"])
    glass = False
    coat = 0
    sheen = (0, 0, 0)
    if standard:
        supported_surface = float(params["opacity"]) == 100 and float(params["selfillumamount"]) == 0
    else:
        refraction = material_rgb(params["refraction"])
        glass = refraction != (0, 0, 0)
        coat = float(params["coat_amount"])
        if "sheen_color" in params and "sheen_glossiness" in params:
            sheen = material_rgb(params["sheen_color"])
        supported_surface = (material_rgb(params["selfillumination"]) == (0, 0, 0)
                             and (not glass or (not source["maps"]
                                               and params.get("refraction_thinwalled") != "true")))
    if any(slot["slot"] not in supported_slots for slot in source["maps"]) or not supported_surface:
        add_note(report, "unsupported", "Material pilot supports opaque Standard and VRayMtl, and unmapped solid VRayMtl glass. "
                 "Unsupported map and surface settings were retained as source metadata. "
                 "The recorded parameters and connected map slots remain in source metadata.", node["source_id"])
        return
    if supported_map:
        image_path = Path(bitmap["resolved"] or bitmap["path"])
        if not image_path.is_absolute() or not image_path.is_file():
            status = "missing" if allow_missing_bitmaps else "failure"
            message = f"Diffuse bitmap could not be resolved: {bitmap['path']}"
            if allow_missing_bitmaps:
                message += ". Using the source diffuse color."
            add_note(report, status, message, node["source_id"])
            if not allow_missing_bitmaps:
                return
            supported_map = False
    if standard:
        metallic = 0
        roughness = 1 - float(params["glossiness"]) / 100
        reflect = material_rgb(params["specular"])
        specular_level = float(params["specularlevel"]) / 200
        ior = 1.5
    else:
        metallic = float(params["reflection_metalness"])
        glossiness = float(params["reflection_glossiness"])
        roughness = glossiness if params["brdf_useroughness"] == "true" else 1 - glossiness
        reflect = material_rgb(params["reflection"], source_is_linear=linear_vray_reflection)
        if linear_vray_reflection:
            material["max_reflection_color_encoding"] = "linear"
            add_note(report, "approximation", "Selected V-Ray reflection swatch is treated as linear RGB.",
                     node["source_id"])
        ior = float(params["reflection_ior"] if params["reflection_lockior"] == "false" else params["refraction_ior"])
    use_linear_diffuse = linear_vray_diffuse and not glass and not supported_map and not use_tiles
    diffuse_metal_base = diffuse_metal_base or (
        metallic > 0 and not glass and not source["maps"]
    )
    diffuse = refraction if glass else material_rgb(params["diffuse"], source_is_linear=use_linear_diffuse)
    if use_linear_diffuse:
        material["max_diffuse_color_encoding"] = "linear"
        add_note(report, "approximation", "Selected V-Ray diffuse swatch is treated as linear RGB.",
                 node["source_id"])
    matte_door = (
        not (standard or glass or source["maps"])
        and re.search(r"(?:^|[^a-z])doors?(?:ext(?:erior)?|int(?:erior)?)?(?:$|[^a-z])",
                      node["material"][0], re.IGNORECASE)
    )
    if matte_door:
        reflect, metallic = (0, 0, 0), 0.0
        coat, sheen = 0.0, (0, 0, 0)
        material["max_matte_door_preset"] = True
        add_note(report, "approximation", "Opaque unmapped door material uses a matte finish with source diffuse RGB.",
                 node["source_id"])
    base = diffuse if diffuse_metal_base else tuple(
        d * (1 - metallic) + r * metallic for d, r in zip(diffuse, reflect, strict=True)
    )
    material.use_nodes = True
    tree = material.node_tree
    shader = next(item for item in tree.nodes if item.type == "BSDF_PRINCIPLED")
    if standard:
        color_input = shader.inputs["Base Color"]
        shader.inputs["Roughness"].default_value = roughness
        shader.inputs["IOR"].default_value = ior
        shader.inputs["Specular IOR Level"].default_value = specular_level
    else:
        tree.nodes.remove(shader)
        shader = tree.nodes.new("ShaderNodeGroup")
        shader.node_tree = vray_surface_group(with_bump=bump_path is not None, with_transmission=glass,
                                              with_coat=coat > 0, with_sheen=max(sheen) > 0,
                                              diffuse_metal_base=diffuse_metal_base)
        shader.width = 230
        shader.inputs["Reflection Color"].default_value = (*reflect, 1)
        shader.inputs["Metalness"].default_value = metallic
        shader.inputs["Roughness"].default_value = roughness
        shader.inputs["Reflection IOR"].default_value = ior
        if coat > 0:
            coat_gloss = float(params["coat_glossiness"])
            shader.inputs["Coat Weight"].default_value = coat
            shader.inputs["Coat Roughness"].default_value = coat_gloss if params["brdf_useroughness"] == "true" else 1 - coat_gloss
            shader.inputs["Coat IOR"].default_value = float(params["coat_ior"])
            shader.inputs["Coat Tint"].default_value = (*material_rgb(params["coat_color"]), 1)
            add_note(report, "approximation", "V-Ray Coat weight, roughness, IOR, and tint use the Principled Coat layer. "
                     "V-Ray coat darkening and anisotropy remain source metadata.", node["source_id"])
        if max(sheen) > 0:
            sheen_gloss = float(params["sheen_glossiness"])
            shader.inputs["Sheen Weight"].default_value = 1
            shader.inputs["Sheen Roughness"].default_value = sheen_gloss if params["brdf_useroughness"] == "true" else 1 - sheen_gloss
            shader.inputs["Sheen Tint"].default_value = (*sheen, 1)
            add_note(report, "approximation", "V-Ray sheen color and glossiness use Principled Sheen tint and roughness. "
                     "VRayMtl exposes no separate sheen weight in this Max version, so weight is set to 1.",
                     node["source_id"])
        if glass:
            shader.inputs["Transmission"].default_value = 1
            shader.inputs["Reflection IOR"].default_value = float(params["refraction_ior"])
            add_note(report, "approximation", "Solid glass uses Principled Transmission with the source refraction tint "
                     "and IOR. V-Ray fog, per-lobe glossiness, and shadow or alpha behavior remain source metadata.",
                     node["source_id"])
        output = next(item for item in tree.nodes if item.type == "OUTPUT_MATERIAL")
        tree.links.new(shader.outputs["Surface"], output.inputs["Surface"])
        color_input = shader.inputs["Diffuse Color"]
        add_note(report, "approximation", "V-Ray reflection RGB drives the metallic color and the dielectric specular "
                 "strength and tint. Fresnel overrides remain source metadata.",
                 node["source_id"])
    color_input.default_value = (*diffuse, 1)
    dim_requested = params.get("reflection_dimdistance_on") == "true"
    if not standard and hasattr(bpy.types, "ShaderNodeRaycast"):
        distance = float(params.get("reflection_dimdistance", 0)) * unit
        falloff = float(params.get("reflection_dimdistance_falloff", 0))
        valid_distance = math.isfinite(distance) and distance > 0
        valid_falloff = math.isfinite(falloff) and 0 < falloff <= 2
        enabled = dim_requested and valid_distance and valid_falloff and not matte_door
        apply_reflection_fade(shader, distance if valid_distance else 1.5, falloff if valid_falloff else 1.0,
                              enabled, glass)
        if enabled:
            add_note(report, "approximation", f"V-Ray reflection distance uses a Cycles Raycast fade over "
                     f"{distance:.3f} m with source falloff {falloff:g}. "
                     + ("The fade scales glass specular level and preserves transmission." if glass else
                        "The probe follows the ideal reflected ray and retains 10% of the shader at full distance."),
                     node["source_id"])
        elif dim_requested and not (valid_distance and valid_falloff):
            add_note(report, "unsupported", "Unsupported V-Ray reflection fade range. The editable fade starts off.",
                     node["source_id"])
    elif dim_requested and not standard:
        add_note(report, "unsupported", "Reflection dimming without the Cycles Raycast node remains source metadata.",
                 node["source_id"])

    if use_tiles:
        shader.location = (285, 155)
        next(item for item in tree.nodes if item.type == "OUTPUT_MATERIAL").location = (590, 155)
        color, uv_name = build_tiles(tree, tiles)
        tree.links.new(color, color_input)
        material["max_tiles_uv"] = uv_name
        add_note(report, "approximation", "Max Tiles uses an editable stacked Brick Texture with source UVs and colors. "
                 "Grout width is approximate; random color and fade variance remain source metadata.", node["source_id"])
    active_render_uv = bitmap_uses_active_render_uv(source)
    if active_render_uv and (supported_map or bump_path is not None or gloss_path is not None):
        material["max_bitmap_uv_mode"] = "active_render"
    if supported_map:
        texture, uv_name = bitmap_texture(tree, bitmap, image_path, "sRGB", 150, active_render_uv)
        tree.links.new(bitmap_color_output(tree, texture, bitmap), color_input)
        material["max_diffuse_bitmap_uv"] = uv_name
        if bitmap["resolved"] and Path(bitmap["path"]) != image_path:
            add_note(report, "remapped", f"Diffuse bitmap resolved from {bitmap['path']} to {image_path}.",
                     node["source_id"])
        add_note(report, "approximation", "Diffuse bitmap is packed as sRGB with Blender's linear texture filtering.",
                 node["source_id"])
    if bump_path is not None:
        texture, uv_name = bitmap_texture(tree, bump, bump_path, "Non-Color", -420, active_render_uv)
    if bump_path is not None and normal:
        tree.links.new(normal_bitmap_output(tree, texture, "" if active_render_uv else uv_name, normal),
                       shader.inputs["Normal"])
        material["max_normal_bitmap_uv"] = uv_name
        add_note(report, "approximation", "Max tangent-space Normal Bump uses Blender's tangent basis. "
                 "The saved green-channel setting and bitmap UV channel are preserved.", node["source_id"])
    elif bump_path is not None:
        bump_node = tree.nodes.new("ShaderNodeBump")
        bump_node.label = "Max grayscale bump"
        bump_node.location = (50, -310)
        bump_node.inputs["Strength"].default_value = min(abs(bump["amount"]) / 100, 1)
        bump_node.inputs["Distance"].default_value = 0.001 * max(abs(bump["amount"]) / 100, 1)
        bump_node.invert = bump["amount"] < 0
        tree.links.new(bitmap_color_output(tree, texture, bump), bump_node.inputs["Height"])
        tree.links.new(bump_node.outputs["Normal"], shader.inputs["Normal"])
        material["max_bump_bitmap_uv"] = uv_name
        add_note(report, "approximation", "The direct bump bitmap is packed as Non-Color. "
                 "Bump distance uses an editable 1 mm reference rather than a calibrated V-Ray depth.",
                 node["source_id"])
    if gloss_path is not None:
        texture, uv_name = bitmap_texture(tree, gloss, gloss_path, "Non-Color", -1050, active_render_uv)
        texture.label = "Max reflection glossiness or roughness"
        value = texture.outputs["Color"]
        if params["brdf_useroughness"] != "true":
            invert = tree.nodes.new("ShaderNodeMath")
            invert.operation = "SUBTRACT"
            invert.use_clamp = True
            invert.label = "Roughness = 1 − glossiness"
            invert.location = (90, -1020)
            invert.inputs[0].default_value = 1
            tree.links.new(value, invert.inputs[1])
            value = invert.outputs[0]
        tree.links.new(value, shader.inputs["Roughness"])
        material["max_reflection_bitmap_uv"] = uv_name
        add_note(report, "approximation", "The reflection bitmap is packed as Non-Color and drives Roughness. "
                 "V-Ray and Cycles can render different highlight shapes at the same roughness.", node["source_id"])
    if (supported_map and bitmap.get("corrections")) or (bump_path is not None and bump.get("corrections")):
        add_note(report, "approximation", "Max basic brightness and contrast are mapped to Blender Brightness/Contrast. "
                 "Renderer color and height response can differ.", node["source_id"])
    material.diffuse_color = (*base, 1)
    material["max_material_mapping"] = "principled_opaque_pilot"
    if standard:
        color_mapping = "Standard diffuse and specular settings were mapped to Principled inputs."
    elif diffuse_metal_base:
        color_mapping = "Selected material uses source diffuse for Base Color and retains source metalness."
    else:
        color_mapping = "Base Color blends the source diffuse and reflection colors by metalness."
    add_note(report, "approximation", f"{material.name} uses Principled BSDF. {color_mapping} "
             "Converted roughness and RGB values are uncalibrated.", node["source_id"])


def material_assignment(node, face_id):
    name, cls = node["material"]
    if cls.lower() == "multimaterial":
        return node["submaterials"].get(face_id, (f"{name} [ID {face_id}]", cls, None))
    return name, cls, node.get("material_ref")


def mesh_from_node(node, unit, materials, report, allow_missing_bitmaps, material_options):
    mesh = bpy.data.meshes.new(node["name"])
    mesh.from_pydata([scaled(v, unit) for v in node["vertices"]], node["edges"], node["faces"])
    if mesh.validate(verbose=False):
        add_note(report, "failure", "Blender repaired invalid mesh data.", node["source_id"])
    if len(mesh.polygons) != len(node["faces"]):
        raise ValueError("Blender changed source polygon count")
    mesh.update()

    slots = {}
    names = node.get("material")
    for material_id in sorted(set(node["face_ids"]) | node["submaterials"].keys()):
        if not names:
            continue
        name, cls, handle = key = material_assignment(node, material_id)
        if names[1].lower() == "multimaterial":
            definition = node["submaterial_definitions"].get(material_id)
            if material_id not in node["submaterials"]:
                add_note(report, "fallback", f"Multi/Sub-Object material ID {material_id} has no assigned submaterial. "
                         "An ID-specific placeholder was kept.", node["source_id"])
        else:
            definition = node.get("material_definition")
        if key not in materials:
            materials[key] = bpy.data.materials.new(name)
            materials[key]["max_material_source_name"] = name
            materials[key]["max_material_class"] = cls
            if handle:
                materials[key]["max_material_source_id"] = handle
            if definition is not None:
                material_node = {"material": (name, cls), "material_ref": handle, "material_definition": definition,
                                 "source_id": node["source_id"]}
                build_material_pilot(materials[key], material_node, report, allow_missing_bitmaps, unit,
                                     **(material_options.get(name.casefold(), {}) if cls.lower() == "vraymtl" else {}))
        material = materials[key]
        if material.name not in mesh.materials:
            mesh.materials.append(material)
        slots[material_id] = mesh.materials.find(material.name)

    mesh.attributes.new("max_face_material_id", "INT", "FACE")
    mesh.attributes.new("max_smoothing_group", "INT", "FACE")
    mesh.attributes.new("max_source_polygon", "INT", "FACE")
    raw_ids = mesh.attributes["max_face_material_id"]
    smooth_groups = mesh.attributes["max_smoothing_group"]
    source_polygons = mesh.attributes["max_source_polygon"]
    by_edge = {}
    for poly, material_id, smoothing in zip(mesh.polygons, node["face_ids"], node["smoothing"], strict=True):
        poly.material_index = slots.get(material_id, 0)
        poly.use_smooth = bool(smoothing)
        raw_ids.data[poly.index].value = material_id
        source_polygons.data[poly.index].value = node["face_origins"][poly.index]
        smooth_groups.data[poly.index].value = smoothing if smoothing < 2**31 else smoothing - 2**32
        for edge_key in poly.edge_keys:
            by_edge.setdefault(tuple(sorted(edge_key)), []).append(smoothing)
    for edge in mesh.edges:
        adjoining = by_edge.get(tuple(sorted(edge.vertices)), ())
        if len(adjoining) >= 2:
            edge.use_edge_sharp = any(not (group & other)
                                      for i, group in enumerate(adjoining) for other in adjoining[i + 1:])

    # Flat shading avoids Cycles shading artifacts on planar faces with face-aligned corner normals.
    # Evaluate the original corner normals before changing any smooth flags.
    corners = mesh.corner_normals
    flat_faces = []
    for poly in mesh.polygons:
        if not poly.use_smooth:
            continue
        normal = poly.normal
        if not normal.length_squared or any(
            (corners[index].vector - normal).length_squared > 1e-8 for index in poly.loop_indices
        ):
            continue
        origin = mesh.vertices[poly.vertices[0]].co
        if all(abs(normal.dot(mesh.vertices[index].co - origin)) <= 1e-5 for index in poly.vertices):
            flat_faces.append(poly)
    for poly in flat_faces:
        poly.use_smooth = False
    if flat_faces:
        mesh["max_planar_faces_shaded_flat"] = len(flat_faces)

    for channel, faces in sorted(node["maps"].items()):
        if not valid_map_faces(node, channel):
            add_note(report, "failure", f"Map channel {channel} has inconsistent corner counts.", node["source_id"])
            continue
        if channel < 1:
            layer = mesh.attributes.new(f"max_map_{channel}", "FLOAT_VECTOR", "CORNER")
            for index, coordinates in faces.items():
                for loop, coord in zip(mesh.polygons[index].loop_indices, coordinates, strict=True):
                    layer.data[loop].vector = coord
            continue
        layer = mesh.uv_layers.new(name=f"Max UV {channel}")
        for index, coordinates in faces.items():
            for loop, coord in zip(mesh.polygons[index].loop_indices, coordinates, strict=True):
                layer.uv[loop].vector = coord[:2]
        if any(coord[2] for coords in faces.values() for coord in coords):
            add_note(report, "approximation", f"Blender UV channel {channel} uses two components. W remains in the package.",
                     node["source_id"])
    if uv := mesh.uv_layers.get("Max UV 1"):
        uv.active_render = True
    return mesh


def curve_handles(contour, unit):
    knots = contour["knots"]
    for index, (_, segment, point, left, right) in enumerate(knots):
        co, left, right = (scaled(value, unit) for value in (point, left, right))
        previous = knots[index - 1]
        if (index or contour["closed"]) and previous[1] == "line":
            left = co.lerp(scaled(previous[2], unit), 1 / 3)
        if segment == "line":
            right = co.lerp(scaled(knots[(index + 1) % len(knots)][2], unit), 1 / 3)
        yield co, left, right


def curve_from_node(node, unit):
    curve = bpy.data.curves.new(node["name"], "CURVE")
    curve.dimensions = "3D"
    for contour in node["splines"]:
        handles = list(curve_handles(contour, unit))
        if not handles:
            continue
        spline = curve.splines.new("BEZIER")
        spline.bezier_points.add(len(handles) - 1)
        spline.use_cyclic_u = contour["closed"]
        for point, (co, left, right) in zip(spline.bezier_points, handles, strict=True):
            point.handle_left_type = point.handle_right_type = "FREE"
            point.co, point.handle_left, point.handle_right = co, left, right
    return curve


def spline_maker_profile_api():
    """Return the optional Spline add-on profile API when it is installed."""
    try:
        return importlib.import_module("spline_maker.profile")
    except (ImportError, ModuleNotFoundError):
        pass
    extension_root = Path(bpy.utils.user_resource("EXTENSIONS"))
    candidates = [Path(repo.directory) / "spline_maker"
                  for repo in bpy.context.preferences.extensions.repos if repo.enabled and repo.directory]
    candidates.extend((extension_root / "user_default" / "spline_maker",
                       Path(bpy.utils.user_resource("SCRIPTS")) / "addons" / "spline_maker"))
    for directory in candidates:
        if not (directory / "__init__.py").is_file():
            continue
        parent = str(directory.parent)
        if parent not in sys.path:
            sys.path.insert(0, parent)
        try:
            return importlib.import_module("spline_maker.profile")
        except (ImportError, ModuleNotFoundError):
            continue
    return None


def apply_spline_maker_profile(obj, node, unit, profile_api, profile_groups, report):
    """Add a live rectangular profile without making the add-on a hard dependency."""
    if profile_api is None:
        add_note(report, "fallback", "Spline add-on unavailable. The editable curve and Max profile settings were retained.", node["source_id"])
        report["spline_profile_fallbacks"] = report.get("spline_profile_fallbacks", 0) + 1
        return
    profile = node["profile"]
    viewport_enabled = profile.get("render_displayRenderMesh", "false").lower() == "true"
    render_enabled = profile.get("render_renderable", "false").lower() == "true"
    use_viewport_dimensions = profile.get("render_useViewportSettings", "false").lower() == "true"
    prefix = "render_viewport_" if viewport_enabled and use_viewport_dimensions else "render_"
    rectangular = profile.get(f"{prefix}rectangular", "false").lower() == "true"
    if not rectangular:
        add_note(report, "unsupported", "Max spline profile is not a supported rectangular profile.", node["source_id"])
        report["spline_profile_fallbacks"] = report.get("spline_profile_fallbacks", 0) + 1
        return
    modifier = None
    try:
        height = float(profile[f"{prefix}length"]) * unit
        width = float(profile[f"{prefix}width"]) * unit
        if height <= 0 or width <= 0:
            raise ValueError("Max spline profile dimensions must be positive")
        if obj.data.bevel_depth or obj.data.extrude:
            raise ValueError("Curve already has native bevel or extrusion")
        modifier = profile_api.add_profile(obj, bpy.context.scene)
        group = modifier.node_group
        if group not in profile_groups:
            flat_group = group.copy()
            flat_group.name = "Max Spline Profile"
            rectangle = next(item.inputs["Rectangle"] for item in flat_group.nodes
                             if item.type == "MENU_SWITCH" and item.inputs.get("Rectangle"))
            source = rectangle.links[0].from_socket
            flat = flat_group.nodes.new("GeometryNodeSetShadeSmooth")
            flat.label = "Flat rectangular faces"
            flat.domain = "FACE"
            flat.inputs["Shade Smooth"].default_value = False
            flat.location = (1120, 410)
            flat_group.links.new(source, flat.inputs["Geometry"])
            flat_group.links.new(flat.outputs["Geometry"], rectangle)
            profile_groups[group] = flat_group
        modifier.node_group = profile_groups[group]
        profile_api.profile_input(modifier, "Shape").value = "Rectangle"
        profile_api.profile_input(modifier, "Height").value = height
        profile_api.profile_input(modifier, "Width").value = width
        modifier.show_viewport = viewport_enabled
        modifier.show_render = render_enabled
        if viewport_enabled and render_enabled and use_viewport_dimensions and any(
            profile.get(f"render_viewport_{field}") != profile.get(f"render_{field}")
            for field in ("rectangular", "length", "width", "angle", "angle2")
        ):
            add_note(report, "approximation", "The live modifier uses viewport dimensions in both contexts; "
                     "the separate Max render profile is retained as metadata.", node["source_id"])
        obj["max_spline_profile_addon"] = "spline_maker"
        obj["max_spline_profile_shape"] = "Rectangle"
        obj["max_spline_profile_dimensions_m"] = json.dumps({"height": height, "width": width})
        report["spline_profiles_applied"] = report.get("spline_profiles_applied", 0) + 1
    except (KeyError, IndexError, StopIteration, TypeError, ValueError, RuntimeError, AttributeError) as error:
        if modifier is not None:
            obj.modifiers.remove(modifier)
        add_note(report, "fallback", f"Spline Profile modifier was not applied: {error}", node["source_id"])
        report["spline_profile_fallbacks"] = report.get("spline_profile_fallbacks", 0) + 1


def same_mesh_data(first, second, unit):
    fields = ("edges", "faces", "face_ids", "smoothing", "maps", "material", "submaterials",
              "submaterial_definitions", "material_ref")
    return (all(first.get(field) == second.get(field) for field in fields)
            and len(first["vertices"]) == len(second["vertices"])
            and all((scaled(a, unit) - scaled(b, unit)).length <= POSITION_TOLERANCE_M / 10
                    for a, b in zip(first["vertices"], second["vertices"], strict=True)))


def configure_scene(scene, settings, renderer):
    unit, system, system_scale, display, frame_start, frame_end, current, fps, width, height, pixel_aspect = settings
    scene.unit_settings.system = "IMPERIAL" if display.lower().lstrip("#") == "us" else "METRIC"
    scene["max_system_units"] = system
    scene["max_system_scale"] = float(system_scale)
    scene["max_display_units"] = display
    scene["max_renderer"] = renderer
    scene.frame_start, scene.frame_end = round(float(frame_start)), round(float(frame_end))
    fps = float(fps)
    scene.render.fps = max(1, round(fps))
    scene.render.fps_base = scene.render.fps / fps
    scene.render.resolution_x, scene.render.resolution_y = int(width), int(height)
    scene.render.resolution_percentage = 100
    ratio = float(pixel_aspect)
    scene.render.pixel_aspect_x, scene.render.pixel_aspect_y = max(1.0, ratio), max(1.0, 1 / ratio)
    frame = float(current)
    scene.frame_set(math.floor(frame), subframe=frame % 1)
    return float(unit)


def configure_last_perspective_view(package, scene, report):
    """Restore Max's saved perspective viewport without changing the render camera."""
    viewport = package.get("viewport")
    if not viewport or viewport.get("type", "").lstrip("#") != "view_persp":
        report["last_perspective_view_restored"] = False
        add_note(report, "not_tested", "Max did not provide a saved interactive perspective viewport transform in batch extraction.")
        return
    matrix = source_matrix(viewport["matrix"], float(package["scene"][0]))
    scene["max_last_perspective_view_matrix"] = json.dumps(list(sum((list(row) for row in matrix), [])))
    scene["max_last_perspective_view_type"] = viewport["type"]
    restored = 0
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type != "VIEW_3D":
                continue
            region_3d = area.spaces.active.region_3d
            region_3d.view_perspective = "PERSP"
            region_3d.view_location = matrix.translation
            region_3d.view_rotation = matrix.to_quaternion()
            region_3d.view_distance = 0.0
            restored += 1
    report["last_perspective_view_restored"] = restored > 0
    report["last_perspective_view_areas"] = restored


def clear_startup_scene(scene):
    """Remove startup-scene content without resetting user workspaces or screens."""
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj, do_unlink=True)
    for collection in list(bpy.data.collections):
        bpy.data.collections.remove(collection)
    for child in list(scene.collection.children):
        scene.collection.children.unlink(child)


def vray_light_rgb(node):
    # Max exposes V-Ray light RGB on a 0–255 scale. The V-Ray export uses it as linear RGB.
    return tuple(channel / 255 for channel in node.get("shot_color", (255, 255, 255)))


def light_power_mapping(props, unit):
    if props["type"] != "0":
        return 100, None, "A point light with a shadow radius approximates the V-Ray sphere."
    area_m2 = float(props["sizelength"]) * float(props["sizewidth"]) * unit**2
    units = props.get("units")
    if units == "3":
        return 1.44, True, "Normalized area light uses the calibrated V-Ray Radiant power mapping."
    if units == "0":
        return 3.16 * area_m2, True, "Normalized area light uses the calibrated V-Ray Default (image) mapping."
    large_area = area_m2 > 1
    return (10 if large_area else 100), not large_area, (
        f"Area light unit mode {units or 'missing'} uses the legacy preview power and normalization."
    )


def shot_data(node, unit, report):
    props = node.get("shot_properties", {})
    handle, name = node["source_id"], node["name"]
    if node["class"].lower() == "physical" and props:
        sensor = float(props["film_width_mm"])
        angle = math.radians(float(props["fov"]))
        if sensor <= 0 or not 0 < angle < math.pi:
            raise ValueError("Invalid Physical Camera sensor or field of view")
        camera = bpy.data.cameras.new(name)
        camera.sensor_fit = "HORIZONTAL"
        camera.sensor_width = sensor
        camera.lens = sensor / (2 * math.tan(angle / 2))
        camera.clip_end = float(props["clip_far"]) * unit
        if props.get("clip_on") == "true":
            camera.clip_start = max(0.0001, float(props["clip_near"]) * unit)
        camera.dof.use_dof = False
        add_note(report, "approximation", "Effective lens matches the reported horizontal field of view. "
                 "Physical exposure, focus effects, lens shift, tilt and distortion remain source metadata.", handle)
        return camera
    if node["class"].lower() == "vraylight" and props and props.get("type") in {"0", "2"}:
        plane = props["type"] == "0"
        light = bpy.data.lights.new(name, "AREA" if plane else "POINT")
        if plane:
            light.shape = "RECTANGLE"
            light.size = float(props["sizelength"]) * unit
            light.size_y = float(props["sizewidth"]) * unit
        else:
            light.shadow_soft_size = float(props["size0"]) * unit
        light.color = vray_light_rgb(node)
        watts_per_multiplier, normalize, description = light_power_mapping(props, unit)
        if plane:
            light.normalize = normalize
        light.energy = max(0, float(props["multiplier"])) * watts_per_multiplier
        light.use_nodes = True
        emission = next(node for node in light.node_tree.nodes if node.type == "EMISSION")
        emission.inputs["Strength"].default_value = 1.0 if props.get("on") == "true" else 0.0
        light.use_shadow = props.get("castshadows") == "true"
        add_note(report, "approximation", f"{description} Power factor is {watts_per_multiplier:.6g} W per source "
                 "multiplier. Renderer-specific light contributions remain source metadata.", handle)
        return light
    if node["category"].lower() in {"camera", "light"}:
        add_note(report, "unsupported", "An empty retains this camera or light transform and available source metadata.", handle)
    return None


def link_light(obj, node, objects, report):
    properties = node.get("shot_properties", {})
    if properties.get("light_excl_layers", "#()") != "#()" or properties.get("light_excl_objectids"):
        add_note(report, "unsupported", "V-Ray layer linking was retained as source metadata.", node["source_id"])
    if "light_links" not in node:
        return
    scope, state, targets = node["light_links"]
    obj["max_light_links"] = json.dumps({"scope": scope, "state": state, "targets": targets})
    if obj.type != "LIGHT" or scope not in {"1", "2", "3"} or state not in {"INCLUDE", "EXCLUDE"} or not targets:
        add_note(report, "failure", "The source object linking list could not be represented.", node["source_id"])
        return
    if any(target not in objects for target in targets):
        add_note(report, "failure", "A light linking target is missing from the imported scene.", node["source_id"])
        return
    for attribute, label, scopes in (("receiver_collection", "Receivers", {"1", "3"}),
                                     ("blocker_collection", "Shadow Blockers", {"2", "3"})):
        if scope not in scopes:
            continue
        collection = bpy.data.collections.new(f"{obj.name} - {label}")
        for handle in dict.fromkeys(targets):
            collection.objects.link(objects[handle])
        for member in collection.collection_objects:
            member.light_linking.link_state = state
        setattr(obj.light_linking, attribute, collection)


def apply_euler_tracks(obj, tracks):
    obj.rotation_mode = "XYZ"
    for axis, keys in tracks.items():
        for frame, degrees in keys:
            obj.rotation_euler[axis] = math.radians(degrees)
            if frame is not None and not obj.keyframe_insert(
                data_path="rotation_euler", index=axis, frame=frame, group="Max Euler XYZ"
            ):
                raise RuntimeError(f"Could not key {obj.name}, axis {axis}")
    animation = obj.animation_data
    animation.action.name = f"{obj.name} - Max Euler keys"
    for curve in animation.action.layers[0].strips[0].channelbag(animation.action_slot).fcurves:
        curve.extrapolation = "CONSTANT"
        for key in curve.keyframe_points:
            key.interpolation = "LINEAR"
        curve.update()


def validate_euler_tracks(scene, nodes, objects, report, unit):
    probes = {}
    animated = 0
    keys = 0
    for handle, node in nodes.items():
        if "euler_tracks" not in node or handle not in objects:
            continue
        obj = objects[handle]
        animation = obj.animation_data
        if animation is None or animation.action is None:
            add_note(report, "failure", "Saved Euler action is missing.", handle)
            continue
        curves = animation.action.layers[0].strips[0].channelbag(animation.action_slot).fcurves
        expected = {axis: track for axis, track in node["euler_tracks"].items() if track[0][0] is not None}
        if (len(curves) != len(expected) or any(
            curve.array_index not in expected or curve.data_path != "rotation_euler" or
            len(curve.keyframe_points) != len(expected[curve.array_index]) or any(
                abs(point.co.x - frame) > 1e-6 or abs(point.co.y - math.radians(degrees)) > 1e-6
                or point.interpolation != "LINEAR"
                for point, (frame, degrees) in zip(curve.keyframe_points, expected[curve.array_index], strict=True)
            ) for curve in curves
        )):
            add_note(report, "failure", "Saved Euler keys differ from the Max keys.", handle)
        animated += 1
        keys += sum(len(curve.keyframe_points) for curve in curves)
        for frame, matrix in node["animation_samples"].items():
            probes.setdefault(frame, []).append((handle, source_matrix(matrix, unit)))
    if not animated:
        return
    original_frame, original_subframe = scene.frame_current, scene.frame_subframe
    error_by_handle = {}
    try:
        for time, targets in sorted(probes.items()):
            frame = math.floor(time)
            scene.frame_set(frame, subframe=time - frame)
            for handle, source in targets:
                actual = objects[handle].matrix_world
                error = max(
                    ((actual @ point) - (source @ point)).length
                    for point in (Vector((0, 0, 0)), Vector((1, 0, 0)), Vector((0, 1, 0)), Vector((0, 0, 1)))
                )
                error_by_handle[handle] = max(error_by_handle.get(handle, 0), error)
    finally:
        scene.frame_set(original_frame, subframe=original_subframe)
    for handle, error in error_by_handle.items():
        if error > POSITION_TOLERANCE_M:
            add_note(report, "failure", f"Animated Max transform probe differs by {error:.9g} m.", handle)
    report.update(animated_nodes=animated, native_euler_keys=keys,
                  animation_transform_probes=sum(len(targets) for targets in probes.values()),
                  max_animation_probe_error_m=max(error_by_handle.values(), default=0))


def import_camera_exposure(scene, package, objects, report, apply_max_camera_exposure):
    settings = package.get("exposure_properties")
    if not settings:
        return
    scene["max_exposure_properties"] = json.dumps(settings)
    if not package["renderer"].casefold().startswith(("v_ray_7", "v_ray_gpu_7")) or (
        settings.get("active"), settings.get("use_physical_camera_controls"), settings.get("use_global_ev"),
        settings.get("physical_scale_mode"), float(settings.get("physical_scale", 0)),
        float(settings.get("ev_compensation", 0)),
    ) != ("true", "true", "0", "1", 1500.0, 0.0):
        add_note(report, "unsupported", "The source exposure settings do not match the calibrated Target EV mode.")
        return
    cameras = {handle: obj for handle, obj in objects.items() if obj.type == "CAMERA"}
    stops = {}
    for handle, camera in cameras.items():
        props = package["nodes"][handle].get("shot_properties", {})
        if props.get("exposure_gain_type") == "1" and "exposure_value" in props:
            stops[handle] = round(9.04 - float(props["exposure_value"]), 6)
            camera.data["max_target_ev_exposure_stops"] = stops[handle]
    selected = package.get("shot_camera")
    value = stops.get(selected)
    if selected is None and stops and stops.keys() == cameras.keys() and len(set(stops.values())) == 1:
        value = next(iter(stops.values()))
    if value is None:
        if stops:
            add_note(report, "approximation", "Calibrated exposure is stored on each supported camera. "
                     "The source does not identify one calibrated exposure for the scene.")
        return
    if not apply_max_camera_exposure:
        report["available_max_camera_exposure_stops"] = value
        return
    scene.view_settings.exposure = value
    report["cycles_target_ev_exposure_stops"] = value
    add_note(report, "approximation", "Scene exposure uses 9.04 minus the source Target EV. "
             "V-Ray tone curves and white balance are outside this calibration.", selected)


def build(package, report, allow_missing_bitmaps, material_options, apply_max_camera_exposure=False,
          disable_hdri_diffuse=False):
    scene = bpy.context.scene
    clear_startup_scene(scene)
    unit = configure_scene(scene, package["scene"], package["renderer"])
    if "vray_gi_enabled" in package:
        report["source_vray_gi_enabled"] = package["vray_gi_enabled"]
        if not package["vray_gi_enabled"]:
            scene.cycles.diffuse_bounces = 0
            world = bpy.data.worlds.new("Black World")
            world.use_nodes = True
            background = next(node for node in world.node_tree.nodes if node.type == "BACKGROUND")
            background.inputs["Color"].default_value = (0, 0, 0, 1)
            background.inputs["Strength"].default_value = 0
            scene.world = world
            add_note(report, "approximation", "Disabled V-Ray GI uses zero Cycles diffuse bounces and a black World. "
                     "Source renderer environment overrides remain unsupported.")
    layers = {name: bpy.data.collections.new(name) for name in package["layers"]}
    for name, (parent, hidden, frozen) in package["layers"].items():
        collection = layers[name]
        (layers.get(parent) or scene.collection).children.link(collection)
        collection["max_layer_name"] = name
        collection["max_layer_hidden"] = hidden
        collection["max_layer_frozen"] = frozen

    matrices, objects, meshes, materials = {}, {}, {}, {}
    profile_api = spline_maker_profile_api()
    profile_groups = {}
    report["spline_profile_addon_available"] = profile_api is not None
    configure_last_perspective_view(package, scene, report)
    for handle, node in package["nodes"].items():
        try:
            data = None
            if node["kind"] in {"mesh", "profile"}:
                replace_bridged_faces(node, unit, report)
                candidates = meshes.setdefault(node["group"], [])
                data = next((mesh for previous, mesh in candidates if same_mesh_data(previous, node, unit)), None)
                if data is None:
                    if candidates:
                        add_note(report, "failure", "Source instances have different extracted mesh data.", handle)
                    if not node["vertices"] or not node["faces"]:
                        raise ValueError("No mesh geometry was extracted")
                    data = mesh_from_node(node, unit, materials, report, allow_missing_bitmaps, material_options)
                    candidates.append((node, data))
            elif node["kind"] == "curve":
                if not node["splines"]:
                    raise ValueError("No spline contours were extracted")
                data = curve_from_node(node, unit)
            elif node["category"].lower() in {"camera", "light"}:
                data = shot_data(node, unit, report)
            obj = bpy.data.objects.new(node["name"], data)
            collection = layers.get(node["layer"]) or scene.collection
            collection.objects.link(obj)
            objects[handle] = obj
            matrices[handle] = source_matrix(node["matrix"], unit)
            obj["max_source_id"] = handle
            obj["max_source_name"] = node["name"]
            obj["max_base_class"] = node["class"]
            obj["max_instance_group"] = node["group"]
            if node["instance_candidates"]:
                obj["max_instance_candidates"] = json.dumps(node["instance_candidates"])
                add_note(report, "unsupported", "Instance Manager returned related nodes with different object stacks. "
                         "Their relationships are retained as source metadata.", handle)
            obj["max_group_head"] = node["group_head"]
            obj["max_group_member"] = node["group_member"]
            obj["max_modifiers"] = json.dumps(node["modifiers"], ensure_ascii=False)
            obj["max_profile"] = json.dumps(node["profile"], ensure_ascii=False)
            if "shot_properties" in node:
                obj["max_shot_properties"] = json.dumps(node["shot_properties"], ensure_ascii=False)
            if "shot_target" in node:
                obj["max_target_source_id"] = node["shot_target"]
            if obj.type == "LIGHT":
                props = node["shot_properties"]
                visible = props.get("invisible") != "true"
                obj.visible_camera = visible
                obj.visible_transmission = visible
                reflections = props.get("affect_reflections")
                if obj.data.type == "AREA" and reflections in {"true", "false"}:
                    obj.visible_glossy = reflections == "true"
                    if not obj.visible_glossy and props.get("affect_specular") == "true":
                        add_note(report, "approximation", "V-Ray Affect Reflections is off. Cycles Glossy is off, "
                                 "which also removes the light's separate V-Ray specular contribution.", handle)
            elif obj.type == "MESH" and any(
                slot.material and slot.material.get("max_material_mapping") == "vray_hdri_emission"
                for slot in obj.material_slots
            ):
                scene.render.engine = "CYCLES"
                if "emitter_visibility" in node:
                    primary, secondary, cull = node["emitter_visibility"]
                    obj.visible_camera = primary
                    obj.visible_diffuse = obj.visible_glossy = obj.visible_transmission = secondary
                    obj["max_viewport_backface_culling"] = cull
                if disable_hdri_diffuse:
                    obj.visible_diffuse = False
                    report.setdefault("hdri_diffuse_disabled", []).append(handle)
                    add_note(report, "approximation", "HDRI mesh diffuse ray visibility was disabled by request.",
                             handle)
            obj.hide_render = node["hidden"] or not node.get("renderable", True)
            obj.hide_select = node["frozen"]
            if obj.name != node["name"]:
                add_note(report, "approximation", f"Blender used the object name {obj.name!r}.", handle)
            if node["kind"] == "profile":
                profile = bpy.data.objects.new(f"{node['name']} (source curve)", curve_from_node(node, unit))
                collection.objects.link(profile)
                profile["max_profile_source_id"] = handle
                profile.parent = obj
                profile.hide_render = True
                apply_spline_maker_profile(profile, node, unit, profile_api, profile_groups, report)
            elif node["kind"] == "curve" and any(
                node["profile"].get(key, "false").lower() == "true"
                for key in ("render_renderable", "render_displayRenderMesh")
            ):
                apply_spline_maker_profile(obj, node, unit, profile_api, profile_groups, report)
        except (ValueError, KeyError, RuntimeError) as error:
            add_note(report, "failure", str(error), handle)

    for handle, obj in objects.items():
        if handle not in matrices:
            continue
        parent = package["nodes"][handle]["parent"]
        world = matrices[handle]
        if parent != "0":
            if parent not in matrices:
                add_note(report, "failure", f"Source parent {parent} is missing.", handle)
                obj.matrix_world = world
                continue
            obj.parent = objects[parent]
            inverse_parent = matrices[parent].inverted_safe()
            local = inverse_parent @ world
            obj.matrix_basis = local
            obj.matrix_parent_inverse = local @ obj.matrix_basis.inverted_safe()
        else:
            obj.matrix_world = world
    bpy.context.view_layer.update()
    for handle, obj in objects.items():
        if tracks := package["nodes"][handle].get("euler_tracks"):
            apply_euler_tracks(obj, tracks)
    if any("euler_tracks" in node for node in package["nodes"].values()):
        scene.frame_set(scene.frame_current, subframe=scene.frame_subframe)
    for handle, obj in objects.items():
        node = package["nodes"][handle]
        if node["category"].lower() == "light":
            link_light(obj, node, objects, report)
        target_id = node.get("shot_target")
        if obj.type != "CAMERA" or not target_id:
            continue
        target = objects.get(target_id)
        if target is None:
            add_note(report, "failure", "The camera target is missing.", handle)
            continue
        if target.type == "EMPTY":
            target.empty_display_type = "CUBE"
            target.empty_display_size = 0.1016 if scene.unit_settings.system == "IMPERIAL" else 0.1
        constraint = obj.constraints.new("TRACK_TO")
        constraint.name = "Max Camera Target"
        constraint.target = target
        constraint.track_axis = "TRACK_NEGATIVE_Z"
        constraint.up_axis = "UP_Y"
    bpy.context.view_layer.update()
    if "shot_camera" in package:
        camera = objects.get(package["shot_camera"])
        if camera is not None and camera.type == "CAMERA":
            scene.camera = camera
            scene.render.engine = "CYCLES"
        else:
            add_note(report, "failure", "The source viewport camera could not be assigned.", package["shot_camera"])
    import_camera_exposure(scene, package, objects, report, apply_max_camera_exposure)
    for handle, obj in objects.items():
        obj.hide_set(package["nodes"][handle]["hidden"])
    for obj in bpy.data.objects:
        if "max_profile_source_id" in obj:
            obj.hide_set(True)


def validate(package, report):
    settings = package["scene"]
    unit = float(settings[0])
    scene = bpy.context.scene
    if "cycles_target_ev_exposure_stops" in report and not math.isclose(
        scene.view_settings.exposure, report["cycles_target_ev_exposure_stops"], abs_tol=1e-5
    ):
        add_note(report, "failure", "Calibrated Target EV exposure did not survive saving.")
    if package.get("vray_gi_enabled") is False:
        if scene.cycles.diffuse_bounces != 0:
            add_note(report, "failure", "V-Ray GI was disabled but Cycles diffuse bounces are enabled.")
        world_tree = scene.world.node_tree if scene.world else None
        background = next((node for node in world_tree.nodes if node.type == "BACKGROUND"), None) if world_tree else None
        if (background is None or tuple(background.inputs["Color"].default_value) != (0, 0, 0, 1)
                or background.inputs["Strength"].default_value != 0):
            add_note(report, "failure", "V-Ray GI was disabled but the saved Cycles World is not black.")
    if "shot_camera" in package:
        if scene.camera is None or scene.camera.get("max_source_id") != package["shot_camera"]:
            add_note(report, "failure", "The selected Max shot camera was not retained.")
        else:
            report["shot_camera"] = scene.camera.name
    if (scene.frame_start, scene.frame_end) != tuple(round(float(value)) for value in settings[4:6]):
        add_note(report, "failure", "Frame range differs.")
    if abs(scene.frame_current_final - float(settings[6])) > 0.00001:
        add_note(report, "failure", "Captured frame differs.")
    if (abs(scene.render.fps / scene.render.fps_base - float(settings[7])) > 0.00001 or
            (scene.render.resolution_x, scene.render.resolution_y) != tuple(map(int, settings[8:10])) or
            abs(scene.render.pixel_aspect_x / scene.render.pixel_aspect_y - float(settings[10])) > 0.00001):
        add_note(report, "failure", "Frame rate, resolution, or pixel aspect differs.")
    objects = {obj["max_source_id"]: obj for obj in bpy.data.objects if "max_source_id" in obj}
    collections = {col["max_layer_name"]: col for col in bpy.data.collections if "max_layer_name" in col}
    groups, data_owners = {}, {}
    profiles = {obj["max_profile_source_id"]: obj for obj in bpy.data.objects if "max_profile_source_id" in obj}
    hidden_objects = [obj for obj in objects.values() if obj.hide_get()]
    try:
        for obj in hidden_objects:
            obj.hide_set(False)
        bpy.context.view_layer.update()
        world_matrices = {handle: obj.matrix_world.copy() for handle, obj in objects.items()}
    finally:
        for obj in hidden_objects:
            obj.hide_set(True)
    for name, (parent, hidden, frozen) in package["layers"].items():
        collection = collections.get(name)
        target_parent = collections.get(parent) if parent else bpy.context.scene.collection
        if (not collection or not target_parent or collection.name not in target_parent.children
                or collection.get("max_layer_hidden") != hidden or collection.get("max_layer_frozen") != frozen):
            add_note(report, "failure", f"Layer structure mismatch: {name!r}")

    for handle, node in package["nodes"].items():
        obj = objects.get(handle)
        if obj is None or "matrix" not in node:
            add_note(report, "failure", "Source node has no validated destination.", handle)
            continue
        if node["parent"] != (obj.parent.get("max_source_id") if obj.parent else "0"):
            add_note(report, "failure", "Parent relationship differs.", handle)
        collection = collections.get(node["layer"])
        if collection is None or collection not in obj.users_collection:
            add_note(report, "failure", "Layer membership differs.", handle)
        if obj.hide_viewport or (obj.hide_get(), obj.hide_render, obj.hide_select) != (
            node["hidden"], node["hidden"] or not node.get("renderable", True), node["frozen"]
        ):
            add_note(report, "failure", "Node visibility or selectability differs.", handle)
        if (obj.get("max_group_head"), obj.get("max_group_member")) != (node["group_head"], node["group_member"]):
            add_note(report, "failure", "Group membership flags differ.", handle)
        source = source_matrix(node["matrix"], unit)
        props = node.get("shot_properties", {})
        if obj.type == "CAMERA":
            target_id = node.get("shot_target")
            if target_id:
                constraint = obj.constraints.get("Max Camera Target")
                if constraint is None or constraint.target != objects.get(target_id):
                    add_note(report, "failure", "Camera target constraint was not retained.", handle)
            horizontal = math.tan(math.radians(float(props["fov"])) / 2)
            aspect = float(settings[8]) * float(settings[10]) / float(settings[9])
            error = 0.0
            for u, v in ((0.0, 0.0), (0.5, 0.5), (1.0, 1.0), (0.15, 0.8)):
                local = Vector(((2 * u - 1) * horizontal, (2 * v - 1) * horizontal / aspect, -1))
                point = world_to_camera_view(scene, obj, source @ local)
                error = max(error, abs(point.x - u) * int(settings[8]), abs(point.y - v) * int(settings[9]))
            report["max_camera_projection_error_px"] = max(report.get("max_camera_projection_error_px", 0), error)
            if error > 0.1:
                add_note(report, "failure", "Camera framing exceeds 0.1 px on the source field-of-view probes.", handle)
        elif obj.type == "LIGHT":
            if any(abs(actual - expected) > 1e-6
                   for actual, expected in zip(obj.data.color, vray_light_rgb(node), strict=True)):
                add_note(report, "failure", "Light color differs from the source linear RGB.", handle)
            visible = props.get("invisible") != "true"
            if (obj.visible_camera, obj.visible_transmission) != (visible, visible):
                add_note(report, "failure", "The light ray visibility differs from its source setting.", handle)
            watts_per_multiplier, normalize, _ = light_power_mapping(props, unit)
            expected_power = max(0, float(props["multiplier"])) * watts_per_multiplier
            expected_strength = 1.0 if props.get("on") == "true" else 0.0
            emission = next((node for node in obj.data.node_tree.nodes if node.type == "EMISSION"), None)
            if (not math.isclose(obj.data.energy, expected_power, rel_tol=1e-7, abs_tol=1e-6) or emission is None
                    or emission.inputs["Strength"].default_value != expected_strength):
                add_note(report, "failure", "Light power or node strength differs from the source mapping.", handle)
            if obj.data.type == "AREA":
                if obj.data.normalize != normalize:
                    add_note(report, "failure", "Area light normalization differs from the source mapping.", handle)
                reflections = props.get("affect_reflections")
                if reflections in {"true", "false"} and obj.visible_glossy != (reflections == "true"):
                    add_note(report, "failure", "Area light Glossy visibility differs from V-Ray Affect Reflections.",
                             handle)
                error = max(abs(obj.data.size - float(props["sizelength"]) * unit),
                            abs(obj.data.size_y - float(props["sizewidth"]) * unit))
            else:
                error = abs(obj.data.shadow_soft_size - float(props["size0"]) * unit)
            report["max_light_dimension_error_m"] = max(report.get("max_light_dimension_error_m", 0), error)
            if error > POSITION_TOLERANCE_M:
                add_note(report, "failure", "Light dimensions differ from the source settings.", handle)
            scope, state, targets = node.get("light_links", ("", "", []))
            for collection, scopes in ((obj.light_linking.receiver_collection, {"1", "3"}),
                                       (obj.light_linking.blocker_collection, {"2", "3"})):
                actual = {
                    member.get("max_source_id"): entry.light_linking.link_state
                    for member, entry in zip(collection.objects, collection.collection_objects, strict=True)
                } if collection is not None else {}
                expected = dict.fromkeys(targets, state) if scope in scopes else {}
                if actual != expected:
                    add_note(report, "failure", "Saved light or shadow linking differs from the Max object list.", handle)
        world = world_matrices[handle]
        max_pivot = (world.translation - source.translation).length
        report["max_pivot_error_m"] = max(report["max_pivot_error_m"], max_pivot)
        if max_pivot > POSITION_TOLERANCE_M:
            add_note(report, "failure", f"Pivot error {max_pivot:.9g} m.", handle)
        basis_error = max((source.col[i] - world.col[i]).length for i in range(3))
        # Euler keys round-trip through degrees and Blender's float rotation channels.
        # Check those one-meter basis vectors at the same tolerance as the animation probes.
        basis_tolerance = POSITION_TOLERANCE_M if "euler_tracks" in node else 0.00001
        if basis_error > basis_tolerance:
            add_note(report, "failure", f"Transform basis error {basis_error:.9g}.", handle)

        if node["kind"] in {"mesh", "profile"} and obj.type == "MESH":
            if "material_ref" in node and any(
                slot.material is None or slot.material.get("max_material_source_id") != node["material_ref"]
                for slot in obj.material_slots
            ):
                add_note(report, "failure", "The material pilot's source identity was not retained on all slots.", handle)
            for slot in obj.material_slots:
                material = slot.material
                if material is None:
                    continue
                active_render_uv = material.get("max_bitmap_uv_mode") == "active_render"
                if active_render_uv:
                    uv = obj.data.uv_layers.get("Max UV 1")
                    if uv is None or not uv.active_render:
                        add_note(report, "failure", "Max UV 1 is missing or is not the active render UV layer.", handle)
                if "max_tiles_uv" in material:
                    uv_name = material["max_tiles_uv"]
                    if obj.data.uv_layers.get(uv_name) is None or not any(
                        link.from_node.type == "TEX_BRICK" and link.to_socket.name in {"Diffuse Color", "Base Color"}
                        for link in material.node_tree.links
                    ):
                        add_note(report, "failure", "Procedural Tiles or its source UV layer was not retained.", handle)
                if "max_reflection_bitmap_uv" in material:
                    uv_name = material["max_reflection_bitmap_uv"]
                    if obj.data.uv_layers.get(uv_name) is None or not any(
                        link.to_socket.name == "Roughness" and link.to_node.type == "GROUP"
                        for link in material.node_tree.links
                    ):
                        add_note(report, "failure", "Reflection bitmap roughness input or source UV binding was not retained.", handle)
                if "max_normal_bitmap_uv" in material:
                    uv_name = material["max_normal_bitmap_uv"]
                    if obj.data.uv_layers.get(uv_name) is None or not any(
                        normal.type == "NORMAL_MAP" and normal.space == "TANGENT"
                        and normal.uv_map == ("" if active_render_uv else uv_name)
                        and normal.inputs["Color"].is_linked and normal.outputs["Normal"].is_linked
                        for normal in material.node_tree.nodes
                    ):
                        add_note(report, "failure", "Tangent normal map or its source UV binding was not retained.", handle)
                if "max_bump_bitmap_uv" in material:
                    uv_name = material["max_bump_bitmap_uv"]
                    if obj.data.uv_layers.get(uv_name) is None or not any(
                        link.to_node.type == "BUMP" and link.to_socket.name == "Height"
                        and packed_bitmap_feeds(link.to_socket, "" if active_render_uv else uv_name, "Non-Color")
                        and any(normal.to_socket.name == "Normal" and normal.to_node.type in {"GROUP", "BSDF_PRINCIPLED"}
                                for normal in link.to_node.outputs["Normal"].links)
                        for link in material.node_tree.links
                    ):
                        add_note(report, "failure", "Packed bump bitmap or its normal and UV connections were not retained.", handle)
                if "max_hdri_bitmap_uv" in material:
                    uv_name = material["max_hdri_bitmap_uv"]
                    if obj.data.uv_layers.get(uv_name) is None or not any(
                        link.to_node.type == "EMISSION" and link.to_socket.name == "Color"
                        and packed_bitmap_feeds(link.to_socket, uv_name, "Linear Rec.709")
                        for link in material.node_tree.links
                    ):
                        add_note(report, "failure", "Packed HDRI emission bitmap or source UV binding was not retained.",
                                 handle)
                    if "emitter_visibility" in node:
                        primary, secondary, _ = node["emitter_visibility"]
                        diffuse = secondary and handle not in report.get("hdri_diffuse_disabled", ())
                        if (obj.visible_camera, obj.visible_diffuse, obj.visible_glossy, obj.visible_transmission) != (
                            primary, diffuse, secondary, secondary
                        ):
                            add_note(report, "failure", "HDRI mesh ray visibility differs from the expected mapping.",
                                     handle)
                    elif handle in report.get("hdri_diffuse_disabled", ()) and obj.visible_diffuse:
                        add_note(report, "failure", "HDRI mesh diffuse override did not survive saving.", handle)
                if "max_diffuse_bitmap_uv" not in material:
                    continue
                uv_name = material["max_diffuse_bitmap_uv"]
                if obj.data.uv_layers.get(uv_name) is None or not any(
                    (
                        (link.to_node.type == "BSDF_PRINCIPLED" and link.to_socket.name == "Base Color")
                        or (link.to_node.type == "GROUP" and link.to_socket.name == "Diffuse Color")
                    ) and packed_bitmap_feeds(link.to_socket, "" if active_render_uv else uv_name, "sRGB")
                    for link in material.node_tree.links
                ):
                    add_note(report, "failure", "Packed diffuse bitmap or source UV binding was not retained.", handle)
            mesh = obj.data
            groups.setdefault(node["group"], set()).add(mesh.name)
            data_owners.setdefault(mesh.name, set()).add(node["group"])
            if len(mesh.vertices) != len(node["vertices"]):
                add_note(report, "failure", "Vertex count differs.", handle)
            else:
                max_vertex = max(((world @ actual.co) - (source @ scaled(expected, unit))).length
                                 for actual, expected in zip(mesh.vertices, node["vertices"], strict=True))
                report["max_vertex_error_m"] = max(report["max_vertex_error_m"], max_vertex)
                if max_vertex > POSITION_TOLERANCE_M:
                    add_note(report, "failure", f"World vertex error {max_vertex:.9g} m.", handle)
            if [face_key(poly.vertices) for poly in mesh.polygons] != [face_key(f) for f in node["faces"]]:
                add_note(report, "failure", "Polygon boundaries or winding differ.", handle)
            if {tuple(sorted(edge.vertices)) for edge in mesh.edges} != {tuple(sorted(e)) for e in node["edges"]}:
                add_note(report, "failure", "Edge endpoints differ.", handle)
            if [item.value for item in mesh.attributes["max_face_material_id"].data] != node["face_ids"]:
                add_note(report, "failure", "Source face material IDs differ.", handle)
            if "material" in node:
                for polygon, material_id in zip(mesh.polygons, node["face_ids"], strict=True):
                    material = obj.material_slots[polygon.material_index].material if obj.material_slots else None
                    if material is None or (
                        material.get("max_material_source_name"), material.get("max_material_class"),
                        material.get("max_material_source_id")
                    ) != material_assignment(node, material_id):
                        add_note(report, "failure", f"Face material assignment differs for source ID {material_id}.", handle)
                        break
            if [item.value for item in mesh.attributes["max_source_polygon"].data] != node["face_origins"]:
                add_note(report, "failure", "Source polygon mapping differs.", handle)
            for channel, faces in node["maps"].items():
                if channel < 1 or not valid_map_faces(node, channel):
                    continue
                layer = mesh.uv_layers.get(f"Max UV {channel}")
                if layer is None or any(
                    (layer.uv[mesh.polygons[index].loop_start + corner].vector - Vector(uv[:2])).length > UV_TOLERANCE
                    for index, coords in faces.items() for corner, uv in enumerate(coords)
                ):
                    add_note(report, "failure", f"UV channel {channel} differs.", handle)
        if node["kind"] in {"curve", "profile"}:
            curve_obj = profiles.get(handle) if node["kind"] == "profile" else obj
            if (curve_obj is None or curve_obj.type != "CURVE" or
                    len(curve_obj.data.splines) != len(node["splines"]) or
                    json.loads(obj["max_profile"]) != node["profile"]):
                add_note(report, "failure", "Spline contours or profile settings differ.", handle)
            else:
                for actual, expected in zip(curve_obj.data.splines, node["splines"], strict=True):
                    handles = list(curve_handles(expected, unit))
                    if (actual.use_cyclic_u != expected["closed"] or len(actual.bezier_points) != len(handles) or any(
                        (world.to_3x3() @ (value - reference)).length > POSITION_TOLERANCE_M
                        for point, expected_handles in zip(actual.bezier_points, handles, strict=True)
                        for value, reference in zip((point.co, point.handle_left, point.handle_right), expected_handles, strict=True)
                    )):
                        add_note(report, "failure", "Spline knots, handles or closure differ.", handle)
    for group, meshes in groups.items():
        if len(meshes) != 1:
            add_note(report, "failure", f"Source mesh instance group {group} did not share one datablock.")
    for mesh, groups_for_mesh in data_owners.items():
        if len(groups_for_mesh) != 1:
            add_note(report, "failure", f"Independent source meshes unexpectedly share {mesh!r}.")
    validate_euler_tracks(scene, package["nodes"], objects, report, unit)
    report["imported_nodes"] = len(objects)
    report["mesh_nodes"] = sum(obj.type == "MESH" for obj in objects.values())
    report["curve_nodes"] = sum(obj.type == "CURVE" for obj in objects.values()) + len(profiles)
    report["camera_nodes"] = sum(obj.type == "CAMERA" for obj in objects.values())
    report["light_nodes"] = sum(obj.type == "LIGHT" for obj in objects.values())
    report["native_materials"] = [
        {"name": material.name, "source_id": material["max_material_source_id"],
         "objects": sum(any(slot.material == material for slot in obj.material_slots) for obj in objects.values())}
        for material in bpy.data.materials if material.get("max_material_mapping") in
        {"principled_opaque_pilot", "vraydirt_ao_emission", "arnold_standard_surface", "vray_hdri_emission"}
    ]
    report["shared_mesh_groups"] = sum(1 for mesh in bpy.data.meshes if mesh.users > 1)


def repair_wall_cap(obj):
    original = obj.data
    coords = [obj.matrix_world @ v.co for v in original.vertices]
    top = max(v.z for v in coords)
    tolerance = POSITION_TOLERANCE_M * 1.5
    original.calc_loop_triangles()
    caps = [t for t in original.loop_triangles if all(abs(coords[i].z - top) < tolerance for i in t.vertices)]
    if not caps:
        return None
    ids = {t.polygon_index for t in caps}
    materials = {original.polygons[i].material_index for i in ids}
    if len(materials) != 1:
        raise ValueError("Top caps use different materials")
    material_index = next(iter(materials))
    if original.materials:
        material = original.materials[material_index]
        if material and material.node_tree and any(n.type in {"TEX_IMAGE", "TEX_BRICK"} for n in material.node_tree.nodes):
            raise ValueError("Textured caps require UV reconstruction")
    used = sorted({i for t in caps for i in t.vertices})
    indices = {v: i for i, v in enumerate(used)}
    uv = [coords[i].xy for i in used]
    faces = []
    for t in caps:
        a, b, c = (indices[i] for i in t.vertices)
        faces.append((a, b, c) if (uv[b] - uv[a]).cross(uv[c] - uv[a]) > 0 else (a, c, b))
    vertices, _, result, _, _, origins = delaunay_2d_cdt(uv, [], faces, 1, 1e-5)
    triangles = [(face, sources) for face, sources in zip(result, origins, strict=True) if sources]
    if not triangles or not any(len(sources) > 1 for _, sources in triangles):
        return None
    old_surface = BVHTree.FromPolygons([Vector((*v, top)) for v in uv], faces, all_triangles=True)
    new_surface = BVHTree.FromPolygons([Vector((*v, top)) for v in vertices],
                                      [face for face, _ in triangles], all_triangles=True)
    lo = [min(v[i] for v in uv) for i in range(2)]
    hi = [max(v[i] for v in uv) for i in range(2)]
    direction = Vector((0, 0, -1))
    for x in range(190):
        for y in range(103):
            point = Vector((lo[0] + (x + .37) * (hi[0] - lo[0]) / 190,
                            lo[1] + (y + .59) * (hi[1] - lo[1]) / 103, top + 1))
            if (old_surface.ray_cast(point, direction)[0] is None) != (new_surface.ray_cast(point, direction)[0] is None):
                raise ValueError("Rebuilt cap changed sampled coverage")
    replacement = original.copy()
    bm = bmesh.new()
    try:
        bm.from_mesh(replacement)
        bm.verts.ensure_lookup_table()
        bm.faces.ensure_lookup_table()
        old_vertices = list(bm.verts)
        attrs = {name: bm.faces.layers.int.get(name) for name in ("max_source_polygon", "max_face_material_id")}
        labels = [{name: bm.faces[t.polygon_index][layer] for name, layer in attrs.items() if layer is not None}
                  for t in caps]
        bmesh.ops.delete(bm, geom=[bm.faces[i] for i in sorted(ids)], context="FACES_ONLY")
        kd = KDTree(len(used))
        for i in used:
            kd.insert(coords[i], i)
        kd.balance()
        inverse = obj.matrix_world.inverted()
        converted = []
        for v in vertices:
            world = Vector((*v, top))
            _, i, distance = kd.find(world)
            converted.append(old_vertices[i] if distance < tolerance else bm.verts.new(inverse @ world))
        kept = 0
        for indices, sources in triangles:
            corners = [converted[i] for i in indices]
            if len(set(corners)) < 3:
                continue
            face = bm.faces.new(corners)
            face.material_index = material_index
            face.smooth = False
            for name, value in labels[sources[0]].items():
                face[attrs[name]] = value
            kept += 1
        bm.normal_update()
        bm.to_mesh(replacement)
        replacement.update()
    except Exception:
        bpy.data.meshes.remove(replacement)
        raise
    finally:
        bm.free()
    original.use_fake_user = True
    obj["max_wall_cap_original_mesh"] = original.name
    obj.data = replacement
    return {"object": obj.name, "removed_faces": len(ids), "new_faces": kept, "coverage_probes": 190 * 103}


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("package", type=Path)
    args.add_argument("blend", type=Path)
    args.add_argument("report", type=Path)
    args.add_argument("--max-exit-code", type=int, default=0)
    args.add_argument("--allow-missing-material-bitmaps", action="store_true")
    args.add_argument("--diffuse-metal-base", default="", help="Comma-separated source V-Ray material names")
    args.add_argument("--linear-vray-diffuse", default="", help="Comma-separated V-Ray materials with linear diffuse swatches")
    args.add_argument("--linear-vray-reflection", default="", help="Comma-separated V-Ray materials with linear reflection swatches")
    exposure = args.add_mutually_exclusive_group()
    exposure.add_argument("--apply-max-camera-exposure", action="store_true",
                          help="Apply calibrated Max camera exposure to the Blender scene")
    exposure.add_argument("--zero-exposure", action="store_true", help="Set Blender scene exposure to zero")
    args.add_argument("--disable-hdri-diffuse", action="store_true",
                      help="Disable diffuse ray visibility for converted HDRI emission meshes")
    args.add_argument("--use-agx", action="store_true", help="Use AgX with no look instead of the startup view transform")
    args.add_argument("--repair-wall-caps", default="", help="Comma-separated source mesh names for optional wall-cap repair")
    options = args.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if options.blend.exists() or options.report.exists():
        raise FileExistsError("Use a new output directory")
    package = parse_package(options.package)
    report = {
        "schema_version": 1, "source": package["source"], "max_version": package["max_version"],
        "blender_version": bpy.app.version_string, "source_nodes": len(package["nodes"]),
        "source_layers": len(package["layers"]), "position_tolerance_m": POSITION_TOLERANCE_M,
        "max_vertex_error_m": 0.0, "max_pivot_error_m": 0.0,
                "assets": package["assets"], "notes": package["notes"],
    }
    report["max_batch_exit_code"] = options.max_exit_code
    if options.max_exit_code:
        add_note(report, "warning", "Max Batch returned a nonzero code after completing extraction. See max.log.")
    add_note(report, "unsupported", "Only supported XYZ Euler rotation animation is imported. "
             "Advanced renderer settings are deferred.")
    if any("material" in node and "material_definition" not in node and (
        node["material"][1].lower() != "multimaterial"
        or set(node["submaterials"]) - node["submaterial_definitions"].keys()
    ) for node in package["nodes"].values()):
        add_note(report, "unsupported", "Materials without a shader mapping use placeholders that preserve slots and face IDs.")
    for asset in package["assets"]:
        if not asset["resolved"] and asset["type"].lower().lstrip("#") != "renderoutput":
            add_note(report, "missing", f"Asset did not resolve in the extraction session: {asset['source']}")
    material_options = {}
    for key in ("diffuse_metal_base", "linear_vray_diffuse", "linear_vray_reflection"):
        for name in getattr(options, key).split(","):
            if name.strip():
                material_options.setdefault(name.strip().casefold(), {})[key] = True
    build(package, report, options.allow_missing_material_bitmaps, material_options, options.apply_max_camera_exposure,
          options.disable_hdri_diffuse)
    if options.use_agx:
        view = bpy.context.scene.view_settings
        view.view_transform = "AgX"
        view.look = "None"
        report["cycles_view_transform_override"] = "AgX"
    if options.zero_exposure:
        bpy.context.scene.view_settings.exposure = 0.0
        report["cycles_exposure_override_stops"] = 0.0
    elif (not options.apply_max_camera_exposure and not options.use_agx
          and package.get("vray_gi_enabled") is False
          and "available_max_camera_exposure_stops" in report
          and bpy.context.scene.view_settings.view_transform == "Filmic"
          and bpy.context.scene.view_settings.look == "Low Contrast"
          and any(material.name.casefold() == "floor" and
                  material.get("max_material_mapping") == "principled_opaque_pilot"
                  for material in bpy.data.materials)):
        value = round(report["available_max_camera_exposure_stops"] + 0.66, 6)
        bpy.context.scene.view_settings.exposure = value
        report["cycles_floorplan_exposure_stops"] = value
        add_note(report, "approximation", "Floorplan exposure uses the calibrated Max Target EV plus a 0.66-stop "
                 "adjustment for the Filmic Low Contrast floorplan with V-Ray GI off.")
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(options.blend.resolve())):
        raise RuntimeError("Blender failed to save")
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(options.blend.resolve()), load_ui=False):
        raise RuntimeError("Blender failed to reopen the output")
    validate(package, report)
    cap_names = {name.strip().casefold() for name in options.repair_wall_caps.split(",") if name.strip()}
    if not any(note["status"] in {"failure", "missing_critical"} for note in report["notes"]):
        repairs = []
        for obj in bpy.context.scene.objects:
            handle = obj.get("max_source_id")
            if obj.type != "MESH" or handle not in package["nodes"]:
                continue
            node = package["nodes"][handle]
            requested = node["name"].casefold() in cap_names
            wall_mesh = not node["hidden"] and any(
                re.search(r"(?:^|[^a-z])walls?(?:$|[^a-z])", value, re.IGNORECASE)
                for value in (node["name"], node["layer"])
            )
            if not (requested or (not cap_names and wall_mesh)):
                continue
            try:
                repair = repair_wall_cap(obj)
                if repair:
                    repairs.append(repair)
                elif requested:
                    raise ValueError("No overlapping horizontal top cap found")
            except (RuntimeError, ValueError) as error:
                add_note(report, "failure" if requested else "unsupported",
                         f"Wall-cap repair skipped: {error}", handle)
        if cap_names and len(repairs) < len(cap_names):
            add_note(report, "failure", "One or more requested wall caps did not pass repair.")
        if repairs:
            bpy.context.preferences.filepaths.save_version = 0
            bpy.ops.wm.save_as_mainfile(filepath=str(options.blend.resolve()))
            bpy.ops.wm.open_mainfile(filepath=str(options.blend.resolve()), load_ui=False)
            for repair in repairs:
                obj = bpy.context.scene.objects[repair["object"]]
                original = bpy.data.meshes.get(obj.get("max_wall_cap_original_mesh", ""))
                if original is None or len(obj.data.polygons) != len(original.polygons) - repair["removed_faces"] + repair["new_faces"]:
                    add_note(report, "failure", "Saved wall cap or original source mesh is missing.", obj.get("max_source_id"))
            report["wall_cap_repairs"] = repairs
    report["reopened"] = True
    report["status"] = ("failed" if any(note["status"] in {"failure", "missing_critical"} for note in report["notes"])
                        else "passed")
    options.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if report["status"] == "failed":
        print("Conversion validation failed. See the report.")
        return 2
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        raise RuntimeError(f"Conversion returned status {code}")
