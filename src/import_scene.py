"""Import and validate a version 1 MaxToBlender package in Blender."""

import argparse
import importlib
import json
import math
import sys
from pathlib import Path
from urllib.parse import unquote

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Matrix, Vector


POSITION_TOLERANCE_M = 0.0001
UV_TOLERANCE = 0.000001


def vector(fields):
    return tuple(float(value) for value in fields)


def parse_package(path):
    package = {"nodes": {}, "layers": {}, "assets": [], "notes": [], "viewport": None}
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
            elif tag == "VIEWPORT":
                package["viewport"] = {"type": fields[0], "matrix": vector(fields[1:])}
            elif tag == "SHOT_CAMERA":
                package["shot_camera"] = fields[0]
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
                    "splines": [], "profile": {}, "modifiers": [], "submaterials": {},
                    "instance_candidates": [],
                    "triangles": {"vertices": [], "faces": [], "face_ids": [], "smoothing": [], "maps": {}},
                }
                package["nodes"][handle] = node
            elif tag == "NOTE":
                package["notes"].append({"status": fields[0], "message": fields[1],
                                         "source_id": node["source_id"] if node else None})
            elif tag == "MATRIX":
                node["matrix"] = vector(fields)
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
            elif tag == "SUBMAT":
                node["submaterials"][int(fields[0])] = fields[1]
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


def mesh_from_node(node, unit, materials, report):
    mesh = bpy.data.meshes.new(node["name"])
    mesh.from_pydata([scaled(v, unit) for v in node["vertices"]], node["edges"], node["faces"])
    if mesh.validate(verbose=False):
        add_note(report, "failure", "Blender repaired invalid mesh data.", node["source_id"])
    if len(mesh.polygons) != len(node["faces"]):
        raise ValueError("Blender changed source polygon count")
    mesh.update()

    slots = {}
    names = node.get("material")
    for material_id in sorted(set(node["face_ids"])):
        if not names:
            continue
        name = node["submaterials"].get(material_id, names[0])
        key = (name, names[1])
        if key not in materials:
            materials[key] = bpy.data.materials.new(name)
            materials[key]["max_material_class"] = names[1]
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
    candidates = (extension_root / "user_default" / "spline_maker",
                  Path(bpy.utils.user_resource("SCRIPTS")) / "addons" / "spline_maker")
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


def apply_spline_maker_profile(obj, node, unit, profile_api, report):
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
    except (KeyError, TypeError, ValueError, RuntimeError, AttributeError) as error:
        if modifier is not None:
            obj.modifiers.remove(modifier)
        add_note(report, "fallback", f"Spline Profile modifier was not applied: {error}", node["source_id"])
        report["spline_profile_fallbacks"] = report.get("spline_profile_fallbacks", 0) + 1


def same_mesh_data(first, second, unit):
    fields = ("edges", "faces", "face_ids", "smoothing", "maps", "material", "submaterials")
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
        rgb = node.get("shot_color", (255, 255, 255))
        srgb = [min(1, max(0, value / 255)) for value in rgb]
        light.color = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
                       for value in srgb]
        light.energy = max(0, float(props["multiplier"])) * 100
        light.use_nodes = True
        emission = next(node for node in light.node_tree.nodes if node.type == "EMISSION")
        emission.inputs["Strength"].default_value = 1.0 if props.get("on") == "true" else 0.0
        light.use_shadow = props.get("castshadows") == "true"
        add_note(report, "approximation", "Preview energy is 100 W per source multiplier with no photometric calibration. "
                 "Renderer-specific light contributions and linked settings remain source metadata."
                 + ("" if plane else " A point light with a shadow radius approximates the V-Ray sphere."), handle)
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


def build(package, report):
    scene = bpy.context.scene
    clear_startup_scene(scene)
    unit = configure_scene(scene, package["scene"], package["renderer"])
    layers = {name: bpy.data.collections.new(name) for name in package["layers"]}
    for name, (parent, hidden, frozen) in package["layers"].items():
        collection = layers[name]
        (layers.get(parent) or scene.collection).children.link(collection)
        collection["max_layer_name"] = name
        collection["max_layer_hidden"] = hidden
        collection["max_layer_frozen"] = frozen

    matrices, objects, meshes, materials = {}, {}, {}, {}
    profile_api = spline_maker_profile_api()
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
                    data = mesh_from_node(node, unit, materials, report)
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
                visible = node["shot_properties"].get("invisible") != "true"
                obj.visible_camera = visible
                obj.visible_transmission = visible
            obj.hide_render = node["hidden"]
            obj.hide_select = node["frozen"]
            if obj.name != node["name"]:
                add_note(report, "approximation", f"Blender used the object name {obj.name!r}.", handle)
            if node["kind"] == "profile":
                profile = bpy.data.objects.new(f"{node['name']} (source curve)", curve_from_node(node, unit))
                collection.objects.link(profile)
                profile["max_profile_source_id"] = handle
                profile.parent = obj
                profile.hide_render = True
                apply_spline_maker_profile(profile, node, unit, profile_api, report)
            elif node["kind"] == "curve" and any(
                node["profile"].get(key, "false").lower() == "true"
                for key in ("render_renderable", "render_displayRenderMesh")
            ):
                apply_spline_maker_profile(obj, node, unit, profile_api, report)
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
    for handle, obj in objects.items():
        obj.hide_set(package["nodes"][handle]["hidden"])
    for obj in bpy.data.objects:
        if "max_profile_source_id" in obj:
            obj.hide_set(True)


def validate(package, report):
    settings = package["scene"]
    unit = float(settings[0])
    scene = bpy.context.scene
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
            node["hidden"], node["hidden"], node["frozen"]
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
            visible = props.get("invisible") != "true"
            if (obj.visible_camera, obj.visible_transmission) != (visible, visible):
                add_note(report, "failure", "The light ray visibility differs from its source setting.", handle)
            expected_power = max(0, float(props["multiplier"])) * 100
            expected_strength = 1.0 if props.get("on") == "true" else 0.0
            emission = next((node for node in obj.data.node_tree.nodes if node.type == "EMISSION"), None)
            if (not math.isclose(obj.data.energy, expected_power, abs_tol=1e-6) or emission is None
                    or emission.inputs["Strength"].default_value != expected_strength):
                add_note(report, "failure", "Light power or node strength differs from the source mapping.", handle)
            if obj.data.type == "AREA":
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
        if basis_error > 0.00001:
            add_note(report, "failure", f"Transform basis error {basis_error:.9g}.", handle)

        if node["kind"] in {"mesh", "profile"} and obj.type == "MESH":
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
    report["imported_nodes"] = len(objects)
    report["mesh_nodes"] = sum(obj.type == "MESH" for obj in objects.values())
    report["curve_nodes"] = sum(obj.type == "CURVE" for obj in objects.values()) + len(profiles)
    report["camera_nodes"] = sum(obj.type == "CAMERA" for obj in objects.values())
    report["light_nodes"] = sum(obj.type == "LIGHT" for obj in objects.values())
    report["shared_mesh_groups"] = sum(1 for mesh in bpy.data.meshes if mesh.users > 1)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("package", type=Path)
    args.add_argument("blend", type=Path)
    args.add_argument("report", type=Path)
    args.add_argument("--max-exit-code", type=int, default=0)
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
    add_note(report, "unsupported", "This static import captures one frame. Advanced renderer settings are deferred.")
    if any("material" in node for node in package["nodes"].values()):
        add_note(report, "unsupported", "Material placeholders preserve slots and face IDs. Shader appearance is deferred.")
    for asset in package["assets"]:
        if not asset["resolved"] and asset["type"].lower().lstrip("#") != "renderoutput":
            add_note(report, "missing", f"Asset did not resolve in the extraction session: {asset['source']}")
    build(package, report)
    if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(options.blend.resolve())):
        raise RuntimeError("Blender failed to save")
    if "FINISHED" not in bpy.ops.wm.open_mainfile(filepath=str(options.blend.resolve()), load_ui=False):
        raise RuntimeError("Blender failed to reopen the output")
    validate(package, report)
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
