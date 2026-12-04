"""Run in background Blender with the converted wall fixture open."""

import bpy
from mathutils.bvhtree import BVHTree


def surface(obj):
    evaluated = obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
    mesh = evaluated.to_mesh()
    try:
        mesh.calc_loop_triangles()
        vertices = [evaluated.matrix_world @ vertex.co for vertex in mesh.vertices]
        triangles = [tuple(face.vertices) for face in mesh.loop_triangles]
        if not triangles:
            raise RuntimeError(f"{obj.name} produced no evaluated surface")
        return vertices, triangles
    finally:
        evaluated.to_mesh_clear()


def sampled_deviation(source, destination):
    vertices, triangles = source
    tree = BVHTree.FromPolygons(*destination, all_triangles=True)
    maximum = 0.0
    steps = 16
    for triangle in triangles:
        a, b, c = (vertices[index] for index in triangle)
        for i in range(steps + 1):
            for j in range(steps + 1 - i):
                point = a + (b - a) * (i / steps) + (c - a) * (j / steps)
                maximum = max(maximum, tree.find_nearest(point)[3])
    return maximum


reference = bpy.data.objects["Wall_Rectangular_Bend"]
curve = bpy.data.objects["Wall_Rectangular_Bend (source curve)"]
if reference.hide_get() or not curve.hide_get() or not curve.hide_render:
    raise RuntimeError("Expected the evaluated Max mesh to be the visible wall")
curve.hide_set(False)
bpy.context.view_layer.update()
reference_surface = surface(reference)
live_surface = surface(curve)
error_mm = 1000 * max(sampled_deviation(reference_surface, live_surface),
                      sampled_deviation(live_surface, reference_surface))
print(f"Maximum sampled bidirectional surface deviation: {error_mm:.6f} mm")

modifier = next(mod for mod in curve.modifiers if mod.type == "NODES")
for name in ("Width", "Height"):
    socket = modifier.node_group.interface.items_tree[name]
    field = getattr(modifier.properties.inputs, socket.identifier)
    before = surface(curve)
    field.value *= 1.25
    curve.update_tag()
    bpy.context.view_layer.update()
    if surface(curve) == before:
        raise RuntimeError(f"Editing {name} did not update the live geometry")

before = surface(curve)
curve.data.splines[0].bezier_points[-1].co.y += 0.25
curve.data.update_tag()
bpy.context.view_layer.update()
if surface(curve) == before:
    raise RuntimeError("Editing the path did not update the live geometry")
print("Width, height, and path edits updated the evaluated surface")
if error_mm > 0.1:
    raise RuntimeError("The sampled surface deviation exceeds 0.1 mm")
