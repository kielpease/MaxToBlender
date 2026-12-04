"""Apply and validate the first AHU motion sample on a converted static fixture."""

import argparse
import json
import math
import sys
from collections import defaultdict
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_scene import POSITION_TOLERANCE_M, source_matrix


def read_samples(path):
    with path.open(encoding="utf-8-sig") as stream:
        tag, version, ticks, fps, start, end, unit = stream.readline().split()
        if (tag, version) != ("AHU_ANIMATION", "1"):
            raise ValueError("Unexpected AHU animation sample format")
        ticks, fps, start, end = map(int, (ticks, fps, start, end))
        unit = float(unit)
        frames = defaultdict(dict)
        orientation_targets = {}
        native_keys = defaultdict(lambda: defaultdict(list))
        for line in stream:
            fields = line.rstrip("\n").split("\t")
            if fields[0] == "COMPLETE":
                if all(len(nodes) == int(fields[1]) for nodes in frames.values()) and frames:
                    return frames, ticks, fps, start, end, orientation_targets, native_keys
                break
            if fields[0] == "ORIENTATION":
                _, blade, target = fields
                if blade in orientation_targets:
                    raise ValueError(f"Duplicate orientation target for {blade}")
                orientation_targets[blade] = target
                continue
            if fields[0] == "EULER_KEY":
                _, handle, axis, tick, degrees, incoming, outgoing = fields
                native_keys[handle][int(axis)].append((int(tick), float(degrees), incoming, outgoing))
                continue
            if fields[0] == "EULER_STATIC":
                _, handle, axis, degrees = fields
                native_keys[handle][int(axis)].append((None, float(degrees), None, None))
                continue
            tag, tick, handle, name, parent, *transforms = fields
            if tag != "SAMPLE" or len(transforms) != 24:
                raise ValueError("Invalid AHU sample record")
            values = list(map(float, transforms))
            frames[int(tick)][handle] = (name, parent, source_matrix(values[:12], unit),
                                        source_matrix(values[12:], unit))
    raise ValueError("AHU sample extraction is incomplete")


def action_curves(obj):
    animation = obj.animation_data
    for layer in animation.action.layers:
        for strip in layer.strips:
            yield from strip.channelbag(animation.action_slot).fcurves


def apply_native_euler(obj, rest, tracks, ticks):
    if set(tracks) != {0, 1, 2}:
        raise ValueError(f"{obj.name} must have three source Euler tracks")
    obj.matrix_basis = rest
    for axis, keys in tracks.items():
        if len(keys) == 1 and keys[0][0] is None:
            obj.rotation_euler[axis] = math.radians(keys[0][1])
            continue
        if len(keys) != 2 or any(key[0] is None for key in keys) or keys[0][0] >= keys[1][0]:
            raise ValueError(f"Unexpected key times on {obj.name}, axis {axis}")
        first, last = keys
        if first[1] != last[1] and (first[3], last[2]) != ("#linear", "#linear"):
            raise ValueError(f"Unsupported interpolation on {obj.name}, axis {axis}")
        for tick, degrees, _, _ in keys:
            obj.rotation_euler[axis] = math.radians(degrees)
            if not obj.keyframe_insert(data_path="rotation_euler", index=axis, frame=tick / ticks,
                                       group="Max Euler XYZ"):
                raise RuntimeError(f"Could not key {obj.name}, axis {axis}")
    obj.animation_data.action.name = f"{obj.name} - Max Euler keys"
    for curve in action_curves(obj):
        keys = tracks[curve.array_index]
        flat = keys[0][1] == keys[1][1]
        curve.extrapolation = "CONSTANT"
        for key in curve.keyframe_points:
            key.interpolation = "BEZIER" if flat else "LINEAR"
            if flat:
                key.handle_left_type = key.handle_right_type = "AUTO_CLAMPED"
        curve.update()


def animate(frames, ticks, objects, orientation_targets, native_keys):
    handles = frames[0]
    summary = {}
    if (orientation_targets.keys() | orientation_targets.values() | native_keys.keys()) - handles.keys():
        raise ValueError("Animation records reference an unsampled controller")
    for handle, (name, parent, rest, _) in handles.items():
        obj = objects[handle]
        actual_parent = obj.parent.get("max_source_id") if obj.parent else "0"
        if obj.get("max_source_name") != name or actual_parent != parent:
            raise ValueError(f"Static fixture hierarchy differs for {name}")
        if obj.animation_data:
            raise ValueError(f"{name} already has animation")
        obj.matrix_parent_inverse = Matrix.Identity(4)
        obj.rotation_mode = "XYZ"
        if handle in orientation_targets:
            target = objects[orientation_targets[handle]]
            if target == obj or target.parent != obj.parent:
                raise ValueError(f"Unexpected orientation target for {name}")
            obj.matrix_basis = rest
            constraint = obj.constraints.new("COPY_ROTATION")
            constraint.name = "Max Orientation Constraint"
            constraint.target = target
            constraint.owner_space = constraint.target_space = "LOCAL"
            constraint.mix_mode = "REPLACE"
            summary[name] = {"source_id": handle, "method": "copy_rotation", "target": target.name}
            continue
        if handle in native_keys:
            tracks = native_keys[handle]
            apply_native_euler(obj, rest, tracks, ticks)
            summary[name] = {
                "source_id": handle, "method": "native_euler_keys",
                "key_frames_by_axis": {axis: [key[0] / ticks for key in tracks[i] if key[0] is not None]
                                       for i, axis in enumerate("XYZ")},
            }
            continue
        previous = None
        previous_rotation = None
        travel = 0.0
        for index, (tick, nodes) in enumerate(sorted(frames.items())):
            if index % 2:
                continue
            _, _, local, _ = nodes[handle]
            position, rotation, scale = local.decompose()
            if previous_rotation is not None:
                delta = previous_rotation.conjugated() @ rotation
                angle = 2 * math.atan2(math.hypot(delta.x, delta.y, delta.z), abs(delta.w))
                if angle >= math.pi / 2:
                    raise ValueError(f"{name} rotates too far between samples")
                travel += angle
            euler = rotation.to_euler("XYZ", previous) if previous is not None else rotation.to_euler("XYZ")
            previous, previous_rotation = euler.copy(), rotation
            obj.location = position
            obj.rotation_euler = euler
            obj.scale = scale
            for path in ("location", "rotation_euler", "scale"):
                if not obj.keyframe_insert(data_path=path, frame=tick / ticks, group="Max sampled motion"):
                    raise RuntimeError(f"Could not key {name}: {path}")
        action = obj.animation_data.action
        action.name = f"{name} - Max sampled motion"
        for curve in action_curves(obj):
            for key in curve.keyframe_points:
                key.interpolation = "LINEAR"
        if travel <= 1e-5:
            raise ValueError(f"The sampled transform for {name} contains no rotation")
        summary[name] = {"source_id": handle, "method": "sampled_euler",
                         "angular_travel_degrees": math.degrees(travel)}
    return summary


def compare(frames, ticks, summary):
    scene = bpy.context.scene
    objects = {obj.get("max_source_id"): obj for obj in scene.objects}
    points = tuple(map(Vector, ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1))))
    for data in summary.values():
        data.update(max_pivot_error_mm=0.0, max_transform_probe_error_mm=0.0,
                    max_between_keys_error_mm=0.0)
    for index, (tick, nodes) in enumerate(sorted(frames.items())):
        frame, remainder = divmod(tick, ticks)
        scene.frame_set(frame, subframe=remainder / ticks)
        for handle, (name, _, _, expected) in nodes.items():
            actual = objects[handle].matrix_world
            errors = [(actual @ point - expected @ point).length * 1000 for point in points]
            data = summary[name]
            data["max_pivot_error_mm"] = max(data["max_pivot_error_mm"], errors[0])
            data["max_transform_probe_error_mm"] = max(data["max_transform_probe_error_mm"], *errors)
            if index % 2:
                data["max_between_keys_error_mm"] = max(data["max_between_keys_error_mm"], *errors)
    return all(data["max_transform_probe_error_mm"] <= POSITION_TOLERANCE_M * 1000
               for data in summary.values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("samples", "output", "report"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args(sys.argv[sys.argv.index("--") + 1:])
    if args.output.exists() or args.report.exists():
        raise FileExistsError("Choose new output and report paths")
    frames, ticks, fps, start, end, orientation_targets, native_keys = read_samples(args.samples)
    scene = bpy.context.scene
    if (scene.frame_start, scene.frame_end, scene.render.fps / scene.render.fps_base) != (start / ticks, end / ticks, fps):
        raise ValueError("Static fixture timing differs from the Max samples")
    objects = {obj.get("max_source_id"): obj for obj in scene.objects}
    summary = animate(frames, ticks, objects, orientation_targets, native_keys)
    scene.frame_set(start // ticks)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.output.resolve()))
    bpy.ops.wm.open_mainfile(filepath=str(args.output.resolve()), load_ui=False)
    objects = {obj.get("max_source_id"): obj for obj in bpy.context.scene.objects}
    for blade, target in orientation_targets.items():
        obj = objects[blade]
        constraint = obj.constraints.get("Max Orientation Constraint")
        if obj.animation_data or constraint is None or constraint.target != objects[target]:
            raise RuntimeError(f"{obj.name} did not retain the native orientation link")
    for handle, tracks in native_keys.items():
        obj = objects[handle]
        curves = list(action_curves(obj))
        by_axis = {curve.array_index: curve for curve in curves if curve.data_path == "rotation_euler"}
        keyed_axes = {axis for axis, keys in tracks.items() if keys[0][0] is not None}
        if len(curves) != len(keyed_axes) or by_axis.keys() != keyed_axes:
            raise RuntimeError(f"{obj.name} did not retain its source channels")
        for axis, keys in tracks.items():
            if axis not in keyed_axes:
                if not math.isclose(obj.rotation_euler[axis], math.radians(keys[0][1]), abs_tol=1e-6):
                    raise RuntimeError(f"{obj.name} did not retain the unkeyed axis {axis}")
                continue
            actual = by_axis[axis].keyframe_points
            if len(actual) != len(keys) or any(
                key.co.x != tick / ticks or not math.isclose(key.co.y, math.radians(degrees), abs_tol=1e-6)
                for key, (tick, degrees, _, _) in zip(actual, keys)
            ):
                raise RuntimeError(f"{obj.name} did not retain its source keys on axis {axis}")
    passed = compare(frames, ticks, summary)
    report = {
        "status": "passed" if passed else "failed",
        "blender_version": bpy.app.version_string,
        "playback_frames": [start / ticks, end / ticks],
        "last_compared_frame": max(frames) / ticks,
        "comparison_samples": len(frames),
        "fps": fps,
        "controllers": summary,
        "limitations": [
            "Controllers marked sampled_euler use sampled local transforms and linear interpolation.",
            "Native Euler mapping covers the fixture's linear, flat, and unkeyed tracks.",
            "General Max tangent and out-of-range controller behavior is outside this fixture's scope.",
            "Native Copy Rotation covers the validated single-target Damper2 setup.",
        ],
    }
    args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    if not passed:
        raise RuntimeError("AHU motion exceeds the comparison tolerance")


if __name__ == "__main__":
    main()
