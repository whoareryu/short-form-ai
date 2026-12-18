"""블렌더 안에서 도는 클레이 도식 렌더(`blender -b --factory-startup -P blender_scene.py -- spec.json`).

저장소 모듈을 import하지 않는다(블렌더 자체 파이썬). spec.json(`scene.blender_spec`가 쓴다)대로
- 공(ball)·블록(block)·원판(disc)을 그 시각에 튀어나오게(크기 0 → 1.12 → 1),
- 막대(link)를 a에서 b로 자라게, 데이터 공(packet)을 경로를 따라 움직이게 놓고
- 그림자 받이 바닥(shadow catcher)과 투명 배경으로 RGBA PNG를 프레임마다 쓴다(배경색은 합성 때 칠한다).
- 노드마다 프레임별 화면 좌표(px)와 크기(0~1)를 `anchors.json`에 쓴다(라벨 칩을 붙일 때 쓴다, 한 world→screen 함수).
GPU는 Cycles CUDA(WSL에서는 OptiX가 초기화되지 않는다), 낮은 샘플 + 디노이즈.
"""

import json
import math
import sys
import time
from pathlib import Path

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector


def hex_rgb(h: str) -> tuple[float, float, float, float]:
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb]
    return (*lin, 1.0)


def setup_gpu(scene) -> str:
    prefs = bpy.context.preferences.addons["cycles"].preferences
    chosen = "NONE"
    for kind in ("CUDA", "OPTIX"):
        try:
            prefs.compute_device_type = kind
        except TypeError:
            continue
        prefs.refresh_devices()
        if any(d.type == kind for d in prefs.devices):
            chosen = kind
            break
    for d in prefs.devices:
        d.use = d.type == chosen
    scene.cycles.device = "GPU" if chosen != "NONE" else "CPU"
    return chosen


def clay(name: str, color: str, rough: float = 0.82, bump: float = 0.04):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = hex_rgb(color)
    bsdf.inputs["Roughness"].default_value = rough
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 38.0
    noise.inputs["Detail"].default_value = 6.0
    bmp = nt.nodes.new("ShaderNodeBump")
    bmp.inputs["Strength"].default_value = bump
    nt.links.new(noise.outputs["Fac"], bmp.inputs["Height"])
    nt.links.new(bmp.outputs["Normal"], bsdf.inputs["Normal"])
    return mat


def pop_keys(obj, t: float, fps: int, scale: float = 1.0, gone: float | None = None) -> None:
    """t초에 0에서 튀어나와 1.12를 지나 1로. gone이 있으면 그때 0으로 줄어든다."""
    def key(sec, s):
        obj.scale = (s * scale,) * 3
        obj.keyframe_insert("scale", frame=max(0, round(sec * fps)))
    key(max(t - 0.01, 0), 0.0)
    key(t + 0.22, 1.12)
    key(t + 0.36, 1.0)
    if gone is not None:
        key(gone, 1.0)
        key(gone + 0.2, 0.0)


def add_node(n: dict, fps: int):
    shape, size = n.get("shape", "ball"), float(n.get("size", 0.5))
    loc = Vector(n["pos"])
    if shape == "block":
        w, h, d = n.get("dims", [1.6, 0.9, 0.7])
        bpy.ops.mesh.primitive_cube_add(size=1, location=loc)
        obj = bpy.context.object
        obj.data.transform(__import__("mathutils").Matrix.Diagonal((w, d, h, 1)))
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width, mod.segments = min(w, h, d) * 0.22, 5
        scale = 1.0
    elif shape == "disc":
        bpy.ops.mesh.primitive_cylinder_add(radius=size, depth=size * 0.5, location=loc, vertices=64,
                                            rotation=(math.pi / 2, 0, 0))
        obj = bpy.context.object
        mod = obj.modifiers.new("bevel", "BEVEL")
        mod.width, mod.segments = size * 0.18, 5
        scale = 1.0
    else:
        bpy.ops.mesh.primitive_uv_sphere_add(radius=size, location=loc, segments=48, ring_count=24)
        obj = bpy.context.object
        bpy.ops.object.shade_smooth()
        scale = 1.0
    if shape != "ball":
        bpy.ops.object.shade_smooth()
        obj.data.shade_smooth() if hasattr(obj.data, "shade_smooth") else None
    obj.name = f"node-{n['id']}"
    obj.data.materials.append(clay(f"m-{n['id']}", n.get("color", "#F4F1EA")))
    pop_keys(obj, float(n.get("t", 0)), fps, scale, n.get("gone"))
    if n.get("ring"):  # 강조 고리(레퍼런스의 주황 고리처럼): 노드 둘레 얇은 원환
        bpy.ops.mesh.primitive_torus_add(location=loc, major_radius=size * 1.35, minor_radius=size * 0.07,
                                         rotation=(math.pi / 2, 0, 0))
        ring = bpy.context.object
        bpy.ops.object.shade_smooth()
        ring.data.materials.append(clay(f"r-{n['id']}", n["ring"]["color"], 0.6, 0.0))
        pop_keys(ring, float(n["ring"]["t"]), fps)
    return obj


def add_link(link: dict, pos: dict, fps: int) -> None:
    a, b = Vector(pos[link["a"]]), Vector(pos[link["b"]])
    vec = b - a
    r = float(link.get("radius", 0.07))
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=1.0, vertices=24, location=(0, 0, 0))
    obj = bpy.context.object
    bpy.ops.object.shade_smooth()
    obj.data.transform(__import__("mathutils").Matrix.Translation((0, 0, 0.5)))  # 밑면이 원점(a)에
    obj.location = a
    obj.rotation_mode = "QUATERNION"
    obj.rotation_quaternion = Vector((0, 0, 1)).rotation_difference(vec.normalized())
    obj.data.materials.append(clay(f"l-{link['a']}-{link['b']}", link.get("color", "#F4F1EA")))
    t, dur = float(link.get("t", 0)), float(link.get("dur", 0.45))
    obj.scale = (1, 1, 0.0)
    obj.keyframe_insert("scale", frame=max(0, round(t * fps)))
    obj.scale = (1, 1, vec.length)
    obj.keyframe_insert("scale", frame=round((t + dur) * fps))
    for joint in link.get("joints", []):  # 막대 위 작은 마디 공(레퍼런스의 한 세대 표시)
        p = a + vec * float(joint)
        bpy.ops.mesh.primitive_uv_sphere_add(radius=r * 1.9, location=p, segments=24, ring_count=12)
        j = bpy.context.object
        bpy.ops.object.shade_smooth()
        j.data.materials.append(obj.data.materials[0])
        pop_keys(j, t + dur * float(joint), fps)


def add_packet(p: dict, pos: dict, fps: int) -> None:
    pts = [Vector(pos[i]) for i in p["path"]]
    bpy.ops.mesh.primitive_uv_sphere_add(radius=float(p.get("size", 0.16)), segments=32, ring_count=16)
    obj = bpy.context.object
    bpy.ops.object.shade_smooth()
    obj.data.materials.append(clay("pk", p.get("color", "#E4A04A"), 0.55))
    t0, t1 = float(p["t0"]), float(p["t1"])
    lens = [(pts[k + 1] - pts[k]).length for k in range(len(pts) - 1)]
    total = sum(lens) or 1.0
    obj.scale = (0, 0, 0)
    obj.location = pts[0]
    obj.keyframe_insert("scale", frame=max(0, round(t0 * fps) - 1))
    obj.keyframe_insert("location", frame=max(0, round(t0 * fps) - 1))
    obj.scale = (1, 1, 1)
    acc = 0.0
    for k, pt in enumerate(pts):
        if k:
            acc += lens[k - 1]
        obj.location = pt
        f = round((t0 + (t1 - t0) * acc / total) * fps)
        obj.keyframe_insert("location", frame=f)
        obj.keyframe_insert("scale", frame=f)
    obj.scale = (0, 0, 0)
    obj.keyframe_insert("scale", frame=round(t1 * fps) + 4)


def camera(spec: dict, fps: int):
    cam_data = bpy.data.cameras.new("cam")
    cam = bpy.data.objects.new("cam", cam_data)
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam
    target = bpy.data.objects.new("target", None)
    bpy.context.scene.collection.objects.link(target)
    con = cam.constraints.new("TRACK_TO")
    con.target, con.track_axis, con.up_axis = target, "TRACK_NEGATIVE_Z", "UP_Y"
    for k in spec["camera"]:
        f = round(float(k["t"]) * fps)
        cam.location = k["loc"]
        cam.keyframe_insert("location", frame=f)
        target.location = k["look"]
        target.keyframe_insert("location", frame=f)
        cam_data.lens = float(k.get("lens", 50))
        cam_data.keyframe_insert("lens", frame=f)
    return cam


def lights(spec: dict) -> None:
    key = bpy.data.lights.new("key", "AREA")
    key.energy, key.size = float(spec.get("key_energy", 2600)), 9.0
    obj = bpy.data.objects.new("key", key)
    obj.location = (-6, -9, 11)
    obj.rotation_euler = (math.radians(50), 0, math.radians(-32))
    bpy.context.scene.collection.objects.link(obj)
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (1, 1, 1, 1)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = float(spec.get("fill", 0.55))
    bpy.context.scene.world = world


def floor(spec: dict) -> None:
    """그림자만 받는 판(도식 뒤 벽). 투명 배경 위에 그림자만 남는다."""
    y = float(spec.get("wall_y", 0.9))
    bpy.ops.mesh.primitive_plane_add(size=200, location=(0, y, 0), rotation=(math.pi / 2, 0, 0))
    bpy.context.object.is_shadow_catcher = True


def main() -> None:
    spec = json.loads(Path(sys.argv[sys.argv.index("--") + 1]).read_text(encoding="utf-8"))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    fps = int(spec.get("fps", 30))
    sc.render.engine = "CYCLES"
    device = setup_gpu(sc)
    sc.cycles.samples = int(spec.get("samples", 16))
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.cycles.denoising_use_gpu = True  # CPU 디노이즈는 1080×1920 한 장에 7초, GPU는 1초 안팎
    sc.cycles.max_bounces = 4
    sc.render.film_transparent = True
    sc.render.use_persistent_data = True
    sc.view_settings.view_transform = "Standard"
    sc.render.resolution_x, sc.render.resolution_y = spec["size"]
    sc.render.fps = fps
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    frames = int(spec["frames"])
    sc.frame_start, sc.frame_end = 0, frames - 1
    pos = {n["id"]: n["pos"] for n in spec["nodes"]}
    objs = {n["id"]: add_node(n, fps) for n in spec["nodes"]}
    for link in spec.get("links", []):
        add_link(link, pos, fps)
    for p in spec.get("packets", []):
        add_packet(p, pos, fps)
    cam = camera(spec, fps)
    lights(spec)
    floor(spec)
    out = Path(spec["out"])
    out.mkdir(parents=True, exist_ok=True)
    anchors = {nid: [] for nid in objs}
    W, H = spec["size"]
    only = spec.get("only_frames")
    times = []
    for f in range(frames):
        sc.frame_set(f)
        for nid, obj in objs.items():
            top = obj.matrix_world.translation + Vector((0, 0, 0))
            v = world_to_camera_view(sc, cam, top)
            anchors[nid].append([round(v.x * W, 1), round((1 - v.y) * H, 1), round(obj.scale[0], 3)])
        if only is not None and f not in only:
            continue
        sc.render.filepath = str(out / f"{f:05d}.png")
        t = time.time()
        bpy.ops.render.render(write_still=True)
        times.append(time.time() - t)
    (out / "anchors.json").write_text(json.dumps({"fps": fps, "frames": frames, "nodes": anchors}), encoding="utf-8")
    (out / "render.json").write_text(json.dumps({"device": device, "frames_rendered": len(times),
                                                 "seconds_per_frame": round(sum(times) / max(len(times), 1), 3),
                                                 "first_frame_seconds": round(times[0], 3) if times else None}),
                                     encoding="utf-8")
    print("CUTPICK_RENDER", device, len(times), sum(times))


main()
