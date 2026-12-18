"""블렌더 안에서 도는 CutPick 마스코트 시안 렌더(도식과 같은 클레이 재질·조명).

    blender -b --factory-startup -P mascot_scene.py -- <시안 A|B|C> <front|34> <출력.png> [샘플 수]

시안(서비스 정체성 '고르고 자르기'에서 출발한 독창 캐릭터, 유명 캐릭터·레퍼런스 계정 캐릭터를 닮지 않게):
A 싹둑이(고른 캐릭터): 노란 달걀 몸, 머리 위로 벌린 은색 가위 날 두 개, 발은 미색 가위 손잡이 고리
B 컷이: 잘라 낸 필름 한 칸. 테라코타 틀, 양옆 구멍 줄, 미색 창 안에 얼굴
C 픽이: 둥근 재생 삼각형 몸, 앞에 고른 구간 표시(미색 괄호) 두 개를 든 손
결과는 투명 배경 RGBA PNG(바탕은 mascot.py가 깐다).
"""

import math
import sys

import bpy
from mathutils import Vector

TERRA, PEACH, CREAM, INK = "#D9825B", "#EBC1A8", "#F4F1EA", "#1C1F24"
# 고른 싹둑이 색(사용자 결정 2026-12-18): 로고 노랑 몸, 은색 날, 미색 발, 분홍 볼. 주황·파랑·보라는 쓰지 않는다
YELLOW, SILVER, BLUSH = "#F2C14E", "#E6E8EC", "#F2A29A"


def hex_rgb(h: str) -> tuple[float, float, float, float]:
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return (*[c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb], 1.0)


MATS: dict = {}


def clay(color: str, rough: float = 0.8, bump: float = 0.035):
    """blender_scene.clay와 같은 재질(무광 + 잔 노이즈 범프)."""
    key = (color, rough)
    if key in MATS:
        return MATS[key]
    mat = bpy.data.materials.new(color)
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
    MATS[key] = mat
    return mat


def finish(obj, color: str, subdiv: int = 2, rough: float = 0.8):
    obj.data.materials.append(clay(color, rough))
    if subdiv:
        m = obj.modifiers.new("s", "SUBSURF")
        m.levels = m.render_levels = subdiv
    for p in obj.data.polygons:
        p.use_smooth = True
    return obj


def blob(loc, scale, color, rot=(0, 0, 0), rough=0.8):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=48, ring_count=24, location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = scale
    return finish(o, color, 1, rough)


def rbox(loc, dims, color, bevel=0.08, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = [d / 2 for d in dims]
    bpy.ops.object.transform_apply(scale=True)
    b = o.modifiers.new("b", "BEVEL")
    b.width, b.segments = bevel, 6
    return finish(o, color, 1)


def ring(loc, major, minor, color, rot=(math.pi / 2, 0, 0)):
    bpy.ops.mesh.primitive_torus_add(location=loc, rotation=rot, major_radius=major, minor_radius=minor,
                                     major_segments=48, minor_segments=16)
    return finish(bpy.context.object, color, 1)


def face(cx, y, cz, gap=0.3, size=0.1, cheeks=True, cheek_color=PEACH, smile=True):
    """눈 두 개(먹색 + 작은 빛점), 볼, 짧은 웃는 입. y는 얼굴 면(앞이 -y)."""
    for s in (-1, 1):
        blob((cx + s * gap, y, cz), (size * 0.8, size * 0.45, size), INK, rough=0.35)
        blob((cx + s * gap - 0.03, y - size * 0.42, cz + size * 0.35), (0.028, 0.02, 0.028), "#FFFFFF", rough=0.3)
        if cheeks:
            blob((cx + s * (gap + 0.17), y + 0.02, cz - size * 1.3), (0.11, 0.04, 0.07), cheek_color)
    if smile:
        bpy.ops.mesh.primitive_torus_add(location=(cx, y + 0.01, cz - size * 0.9), rotation=(math.pi / 2, 0, 0),
                                         major_radius=0.09, minor_radius=0.022, major_segments=32, minor_segments=10)
        m = bpy.context.object
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.select_all(action="DESELECT")
        bpy.ops.object.mode_set(mode="OBJECT")
        for v in m.data.vertices:  # 위쪽 반을 지워 웃는 입(아래 반원)
            v.select = v.co.y > -0.01
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.mesh.delete(type="VERT")
        bpy.ops.object.mode_set(mode="OBJECT")
        finish(m, INK, 1, 0.4)


def concept_a():
    """싹둑이: 달걀 몸 + 머리 위 벌린 가위 날 + 손잡이 고리 발."""
    blob((0, 0, 1.3), (0.95, 0.82, 1.08), YELLOW)
    for s in (-1, 1):  # 가위 날: 머리 위 나사에서 X자로 엇갈려 벌어진다(아래 반은 머리 속)
        a = math.radians(24 * s)
        bpy.ops.mesh.primitive_cube_add()
        o = bpy.context.object
        for v in o.data.vertices:  # 폭 0.3, 두께 0.09, 위로 갈수록 좁아지는 날. 나사 아래로 0.45 내려가 머리에 박힌다
            v.co.x *= 0.15 * (0.25 if v.co.z > 0 else 1.0)
            v.co.y *= 0.045
            v.co.z = v.co.z * 0.75 + 0.3
        o.location = (0, 0.02 + 0.06 * s, 2.5)
        o.rotation_euler = (0, a, 0)
        bv = o.modifiers.new("b", "BEVEL")
        bv.width, bv.segments = 0.035, 4
        finish(o, SILVER, 1, 0.5)
    blob((0, -0.06, 2.5), (0.11, 0.07, 0.11), INK, rough=0.4)  # 가위 나사(날이 엇갈리는 곳)
    for s in (-1, 1):
        ring((s * 0.42, -0.05, 0.3), 0.26, 0.085, CREAM)  # 발 = 손잡이 고리
        blob((s * 0.98, -0.02, 1.2), (0.2, 0.18, 0.3), YELLOW, rot=(0, math.radians(-20 * s), 0))  # 팔
    face(0, -0.81, 1.45, gap=0.3, size=0.1, cheek_color=BLUSH)


def concept_b():
    """컷이: 잘라 낸 필름 한 칸. 테라코타 틀, 양옆 구멍 줄, 미색 창 속 얼굴."""
    rbox((0, 0, 1.4), (1.55, 0.5, 2.0), TERRA, bevel=0.22)
    rbox((0, -0.23, 1.45), (0.95, 0.1, 1.25), CREAM, bevel=0.12)
    for s in (-1, 1):
        for i in range(5):
            rbox((s * 0.62, -0.24, 0.72 + i * 0.36), (0.15, 0.08, 0.2), CREAM, bevel=0.05)
        blob((s * 0.35, 0, 0.32), (0.2, 0.22, 0.2), TERRA)  # 발
        blob((s * 0.95, -0.05, 1.3), (0.17, 0.16, 0.28), PEACH, rot=(0, math.radians(-25 * s), 0))  # 팔
    face(0, -0.3, 1.55, gap=0.24, size=0.1, cheek_color=TERRA)


def concept_c():
    """픽이: 둥근 재생 삼각형 몸, 앞에 고른 구간 괄호를 든 손."""
    bpy.ops.mesh.primitive_cylinder_add(vertices=3, radius=1.2, depth=0.7, location=(0.12, 0, 1.45),
                                        rotation=(math.pi / 2, 0, 0))
    o = bpy.context.object
    o.rotation_euler.y = math.radians(-90)  # 꼭짓점이 오른쪽(재생 방향)
    bpy.ops.object.transform_apply(rotation=True)
    b = o.modifiers.new("b", "BEVEL")
    b.width, b.segments = 0.38, 10
    finish(o, TERRA, 2)
    for s in (-1, 1):
        blob((0.1 + s * 0.38, 0, 0.32), (0.2, 0.22, 0.2), PEACH)  # 발
    # 자기 몸을 감싼 고른 구간 괄호 [ ▶ ]를 양손에 든다
    for x, inward, hand in ((-0.95, 1, -0.68), (1.4, -1, 1.12)):
        rbox((x, -0.12, 1.45), (0.11, 0.11, 1.15), CREAM, bevel=0.045)
        for dz in (-0.52, 0.52):
            rbox((x + inward * 0.12, -0.12, 1.45 + dz), (0.3, 0.11, 0.11), CREAM, bevel=0.045)
        blob((hand, -0.14, 1.3), (0.17, 0.15, 0.15), PEACH)  # 손
    face(-0.15, -0.37, 1.62, gap=0.26, size=0.1)


def stage(view: str, target_x: float = 0.0):
    lk = bpy.data.lights.new("key", "AREA")
    lk.energy, lk.size = 1500, 12.0
    k = bpy.data.objects.new("key", lk)
    k.location = (-4, -7, 9)
    k.rotation_euler = (math.radians(45), 0, math.radians(-35))
    bpy.context.scene.collection.objects.link(k)
    lr = bpy.data.lights.new("rim", "AREA")
    lr.energy, lr.size = 500, 4.0
    r = bpy.data.objects.new("rim", lr)
    r.location = (4, 5, 5)
    r.rotation_euler = (math.radians(-50), 0, math.radians(140))
    bpy.context.scene.collection.objects.link(r)
    w = bpy.data.worlds.new("w")
    w.use_nodes = True
    w.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    bpy.context.scene.world = w
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
    bpy.context.object.is_shadow_catcher = True
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    cam.data.lens = 85
    turn = math.radians(0 if view == "front" else 35)
    dist, target = 11.0, Vector((target_x, 0, 1.6))
    cam.location = (target_x + dist * math.sin(turn), -dist * math.cos(turn), 2.5)
    cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
    bpy.context.scene.collection.objects.link(cam)
    bpy.context.scene.camera = cam


def main() -> None:
    args = sys.argv[sys.argv.index("--") + 1:]
    concept, view, out = args[0], args[1], args[2]
    samples = int(args[3]) if len(args) > 3 else 64
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    prefs.compute_device_type = "CUDA"
    prefs.refresh_devices()
    for d in prefs.devices:
        d.use = d.type == "CUDA"
    sc.cycles.device = "GPU" if any(d.type == "CUDA" for d in prefs.devices) else "CPU"
    sc.cycles.samples = samples
    sc.cycles.use_denoising = True
    sc.render.film_transparent = True
    sc.view_settings.view_transform = "Standard"
    sc.render.resolution_x, sc.render.resolution_y = 1080, 1350
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    {"A": concept_a, "B": concept_b, "C": concept_c}[concept]()
    stage(view, 0.22 if concept == "C" else 0.0)
    sc.render.filepath = out
    bpy.ops.render.render(write_still=True)


main()
