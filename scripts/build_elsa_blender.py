import bpy
import bmesh
import math
import struct
import base64
import json
import os
from mathutils import Vector, Matrix, Euler
from mathutils.bvhtree import BVHTree

OUT_DIR = "/Users/ruisonzhou/.gemini/antigravity/brain/12cfff79-87b1-4798-9858-877b2fd87150"
SCRATCH_DIR = os.path.join(OUT_DIR, "scratch")
BLEND_PATH = os.path.join(SCRATCH_DIR, "elsa_protagonist.blend")
PREVIEW_PATH = os.path.join(OUT_DIR, "elsa_blender_preview.png")
EXPORT_JS_PATH = os.path.join(SCRATCH_DIR, "elsa_webgl_meshes.js")

os.makedirs(SCRATCH_DIR, exist_ok=True)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# Coordinate convention: WebGL (x_gl right, y_gl up, z_gl forward) <-> Blender (x_bl right, y_bl back, z_bl up)
# Rigid rotation det = +1: preserves outward triangle winding & normals!
def gl_to_bl(x, y, z):
    return Vector((x, -z, y))

def bl_to_gl(v):
    return (v.x, v.z, -v.y)

def smooth_mesh_obj(obj):
    me = obj.data
    if hasattr(me, "polygons"):
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        me.update()

def set_bsdf_input(bsdf, name, val):
    inp = bsdf.inputs.get(name)
    if inp is not None:
        inp.default_value = val

def make_material(name, rgba, roughness=0.35, metallic=0.0, alpha=1.0, coat=0.0, emission=None, emission_strength=0.0, tex_image=None):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    if tex_image is not None:
        tex_node = nt.nodes.new("ShaderNodeTexImage")
        tex_node.image = tex_image
        nt.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])
    else:
        set_bsdf_input(bsdf, "Base Color", rgba)
    set_bsdf_input(bsdf, "Roughness", roughness)
    set_bsdf_input(bsdf, "Metallic", metallic)
    set_bsdf_input(bsdf, "Alpha", alpha)
    set_bsdf_input(bsdf, "Coat Weight", coat)
    if emission is not None and emission_strength > 0:
        set_bsdf_input(bsdf, "Emission Color", emission)
        set_bsdf_input(bsdf, "Emission Strength", emission_strength)
    return mat

# ---------------------------------------------------------------------------
# 1. Generate 512x512 Cute Pixar-Disney Frozen Elsa Face Texture (Matching Target Reference:
#    Big Bright Cerulean Eyes, Fanned Lashes, Rosy Button Nose, Open White-Teeth Smile, Scalp Guard!)
# ---------------------------------------------------------------------------
def build_elsa_face_image():
    W, H = 512, 512
    img = bpy.data.images.new("ElsaFaceTex", width=W, height=H, alpha=True)
    buf = [0.0] * (W * H * 4)

    def blend_px(px, py, r, g, b, a):
        if px < 0 or px >= W or py < 0 or py >= H or a <= 0.0:
            return
        idx = ((H - 1 - py) * W + px) * 4
        oa = 1.0 - a
        buf[idx]     = buf[idx]     * oa + r * a
        buf[idx + 1] = buf[idx + 1] * oa + g * a
        buf[idx + 2] = buf[idx + 2] * oa + b * a
        buf[idx + 3] = 1.0

    # Warm creamy Pixar peach-porcelain skin + feathered champagne-platinum scalp guard outside face/ears!
    for py in range(H):
        dy = (py - 258.0) / 256.0
        row_off = (H - 1 - py) * W * 4
        for px in range(W):
            dx = (px - 256.0) / 256.0
            d = min(1.0, math.sqrt(dx * dx + dy * dy))
            r = 1.000 * (1.0 - d) + 0.945 * d
            g = 0.942 * (1.0 - d) + 0.775 * d
            b = 0.914 * (1.0 - d) + 0.710 * d
            # Double-insurance feathered champagne-blonde scalp fill on back/top of skull
            scalp_w = 0.0
            if px < 112:
                scalp_w = max(scalp_w, min(1.0, (112 - px) / 24.0))
            elif px > 400:
                scalp_w = max(scalp_w, min(1.0, (px - 400) / 24.0))
            if py < 116:
                scalp_w = max(scalp_w, min(1.0, (116 - py) / 24.0))
            if scalp_w > 0.0:
                r = r * (1.0 - scalp_w) + 0.98 * scalp_w
                g = g * (1.0 - scalp_w) + 0.94 * scalp_w
                b = b * (1.0 - scalp_w) + 0.82 * scalp_w
            i = row_off + px * 4
            buf[i] = r; buf[i+1] = g; buf[i+2] = b; buf[i+3] = 1.0

    def fill_ellipse(cx, cy, rx, ry, r, g, b, a=1.0, soft=0.0, rot=0.0):
        cr, sr = math.cos(rot), math.sin(rot)
        rad = max(rx, ry) + 2
        x0 = max(0, int(cx - rad)); x1 = min(W - 1, int(cx + rad))
        y0 = max(0, int(cy - rad)); y1 = min(H - 1, int(cy + rad))
        for py in range(y0, y1 + 1):
            dy = py - cy
            for px in range(x0, x1 + 1):
                dx = px - cx
                lx = (dx * cr + dy * sr) / rx
                ly = (-dx * sr + dy * cr) / ry
                d = math.sqrt(lx * lx + ly * ly)
                if d <= 1.0:
                    if soft > 0.0:
                        aa = a * max(0.0, 1.0 - d ** (1.0 / max(0.15, soft)))
                    else:
                        aa = a * min(1.0, max(0.0, (1.0 - d) * 8.0))
                    blend_px(px, py, r, g, b, aa)

    def draw_quad_curve(p0, p1, p2, r, g, b, a, tx, ty, taper_end=False, steps=54):
        for s in range(steps + 1):
            t = s / steps
            mt = 1.0 - t
            qx = mt*mt*p0[0] + 2*mt*t*p1[0] + t*t*p2[0]
            qy = mt*mt*p0[1] + 2*mt*t*p1[1] + t*t*p2[1]
            sc = (1.0 - 0.72 * (t ** 1.5)) if taper_end else 1.0
            fill_ellipse(qx, qy, max(0.7, tx * sc), max(0.7, ty * sc), r, g, b, a, 0.0)

    # Rosy inner ear tint at u=0.25 & u=0.75 (tucked cute Pixar ears!)
    for ear_x in (128, 384):
        fill_ellipse(ear_x, 268, 16, 26, 0.96, 0.62, 0.64, 0.36, 0.65)

    # Soft airbrushed Pixar rosy cheek blush & dainty short-midface rosy button nose (ZERO dark freckle dots!)
    for cx in (196, 316):
        fill_ellipse(cx, 296, 24, 30, 0.98, 0.54, 0.62, 0.34, 0.76)
    fill_ellipse(256, 294, 9.5, 8.0, 0.96, 0.58, 0.60, 0.32, 0.68)
    fill_ellipse(256, 302, 7.2, 3.8, 0.88, 0.56, 0.56, 0.20, 0.62)
    fill_ellipse(256, 291, 4.8, 5.4, 1.00, 0.98, 0.97, 0.52, 0.52)

    # Soft rose-orchid upper eyelid shimmer tucked snugly above lash line (NO floating purple bar!)
    for side, ex in enumerate((225, 287)):
        sgn = -1 if side == 0 else 1
        fill_ellipse(ex + sgn * 1, 214, 19, 13, 0.82, 0.48, 0.78, 0.32, 0.74, rot=sgn * -0.12)

    # Closer, Rounded-D Wide-Open Pixar Eyes (2:1 u:v compensated, exact reference openness!)
    for side, ex in enumerate((225, 287)):
        sgn = -1 if side == 0 else 1
        x0 = ex - 22; x1 = ex + 22
        y0 = 202; y1 = 290
        ix_c = ex - sgn * 1.2
        iy_c = 248.0
        for py in range(y0, y1 + 1):
            for px in range(x0, x1 + 1):
                u = ((px - ex) * sgn) / 19.0
                if u < -1.0 or u > 1.0:
                    continue
                tilt_y = -1.6 * u
                arch = max(0.0, 1.0 - u * u)
                y_top = 248.0 + tilt_y - 42.0 * (arch ** 0.68)
                y_bot = 249.0 + tilt_y + 35.5 * (arch ** 0.80)
                if py < y_top or py > y_bot:
                    continue
                edge_a = min(1.0, (py - y_top) * 0.85, (y_bot - py) * 0.85)
                lid_sh = max(0.0, 1.0 - (py - y_top) / 13.0)
                sr = 1.0 - 0.14 * lid_sh; sg = 1.0 - 0.11 * lid_sh; sb = 1.0 - 0.04 * lid_sh
                ix = (px - ix_c) / 12.6
                iy = (py - iy_c) / 27.0
                idist = math.sqrt(ix * ix + iy * iy)
                r, g, b = sr, sg, sb
                if idist < 1.0:
                    if idist > 0.85:
                        r, g, b = 0.02, 0.13, 0.33
                    elif idist < 0.49:
                        r, g, b = 0.02, 0.03, 0.08
                    else:
                        t_v = max(0.0, min(1.0, (iy + 0.85) / 1.7))
                        ang = math.atan2(iy, ix)
                        ray = 0.5 + 0.5 * math.sin(ang * 18.0)
                        r = 0.04 + 0.18 * (t_v ** 1.1) + 0.07 * ray * t_v
                        g = 0.36 + 0.44 * (t_v ** 0.9) + 0.07 * ray * t_v
                        b = 0.82 + 0.18 * t_v
                blend_px(px, py, r, g, b, edge_a)

        # Crisp Pixar catchlights
        fill_ellipse(ix_c - 4.0, 236, 3.8, 8.2, 1.0, 1.0, 1.0, 0.99)
        fill_ellipse(ix_c + 4.8, 261, 1.8, 3.8, 1.0, 1.0, 1.0, 0.88)

        # Smooth tapered winged upper lash silhouette (tapers to thin at inner corner — ZERO dark inner triangle!)
        for s in range(60):
            t = s / 59.0
            u = -1.0 + 2.0 * t
            arch = max(0.0, 1.0 - u * u)
            lx = ex + sgn * u * 19.2
            ly = 248.0 - 1.6 * u - 42.0 * (arch ** 0.68)
            thick = 0.8 + 3.4 * (t ** 1.25)
            fill_ellipse(lx, ly - thick * 0.35, thick * 0.72, thick * 1.15, 0.10, 0.04, 0.11, 0.98, 0.0)
        for k in range(18):
            ft = -0.05 + (k / 17.0) * 1.05
            arch_k = max(0.0, 1.0 - min(0.98, ft * ft))
            bx = ex + sgn * ft * 19.2
            by = 248.0 - 1.6 * ft - 42.0 * (arch_k ** 0.68)
            t_out = max(0.0, (ft + 0.05) / 1.05)
            llen = 3.0 + 5.8 * (t_out ** 1.2)
            out_dx = sgn * (0.65 + 0.55 * t_out) * llen * 0.72
            out_dy = -(0.70 - 0.35 * t_out) * llen * 0.68
            draw_quad_curve((bx, by), (bx + out_dx * 0.55, by + out_dy * 0.45), (bx + out_dx, by + out_dy),
                            0.10, 0.04, 0.11, 0.92, 0.8, 1.2, taper_end=True, steps=14)

    # Soft Wide Natural Light Golden-Taupe Eyebrows (#a68064)
    draw_quad_curve((244, 198), (221, 189), (201, 203), 0.65, 0.50, 0.39, 0.88, 3.0, 4.2, taper_end=True)
    draw_quad_curve((244, 197), (232, 193), (220, 192), 0.65, 0.50, 0.39, 0.84, 2.6, 3.6, taper_end=False)
    draw_quad_curve((268, 198), (291, 189), (311, 203), 0.65, 0.50, 0.39, 0.88, 3.0, 4.2, taper_end=True)
    draw_quad_curve((268, 197), (280, 193), (292, 192), 0.65, 0.50, 0.39, 0.84, 2.6, 3.6, taper_end=False)

    # Compact Playfully-Upturned U-Shaped White-Teeth Disney Smile (x=238..274, higher at py=323..347!)
    draw_quad_curve((238, 325), (256, 330), (274, 322), 0.87, 0.29, 0.47, 0.94, 3.0, 4.0)
    draw_quad_curve((239, 326), (256, 350), (273, 323), 0.92, 0.40, 0.56, 0.95, 3.6, 5.2)
    for py in range(321, 349):
        for px in range(238, 275):
            u = (px - 256.0) / 18.0
            if abs(u) > 1.0:
                continue
            tilt_m = -1.5 * u
            y_top = 323.5 + tilt_m + 5.5 * (1.0 - u * u)
            y_bot = 324.5 + tilt_m + 21.5 * ((1.0 - u * u) ** 0.82)
            if y_top <= py <= y_bot:
                edge_a = min(1.0, (py - y_top) * 0.9, (y_bot - py) * 0.9)
                tooth_bot = y_top + (y_bot - y_top) * 0.82
                if py <= tooth_bot and abs(u) < 0.90:
                    sh = 1.0 - 0.10 * (u * u)
                    blend_px(px, py, sh, sh * 0.99, sh, edge_a)
                else:
                    blend_px(px, py, 0.36, 0.09, 0.20, edge_a)
    draw_quad_curve((237, 324), (256, 330), (275, 321), 0.58, 0.14, 0.31, 0.88, 1.1, 1.4)
    fill_ellipse(255, 348, 5.0, 2.2, 1.0, 0.96, 0.98, 0.80)

    img.pixels.foreach_set(buf)
    img.pack()
    return img

# ---------------------------------------------------------------------------
# 2. Smooth Mesh & High-Res Bezier Hair Builders
# ---------------------------------------------------------------------------
def create_obj_from_bmesh(name, bm, mat=None, subsurf=0, pivot_gl=(0, 0, 0), face_uv=False):
    me = bpy.data.meshes.new(name + "Mesh")
    bm.normal_update()
    bm.to_mesh(me)
    bm.free()

    obj = bpy.data.objects.new(name, me)
    scene.collection.objects.link(obj)
    obj.location = gl_to_bl(*pivot_gl)

    if subsurf > 0:
        mod = obj.modifiers.new(name="Subsurf", type='SUBSURF')
        mod.levels = subsurf
        mod.render_levels = subsurf
        deps = bpy.context.evaluated_depsgraph_get()
        eval_obj = obj.evaluated_get(deps)
        new_me = bpy.data.meshes.new_from_object(eval_obj)
        obj.modifiers.remove(mod)
        old_me = obj.data
        obj.data = new_me
        bpy.data.meshes.remove(old_me)
        me = new_me

    smooth_mesh_obj(obj)

    uv_layer = me.uv_layers.new(name="UVMap")
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            v_gl = bl_to_gl(me.vertices[vi].co)
            if face_uv:
                # Front-calibrated uniform angular UV relative to virtual center (0, 0, -0.04)
                dx, dy, dz = v_gl[0], v_gl[1], v_gl[2] + 0.04
                r = math.sqrt(dx*dx + dy*dy + dz*dz) or 1.0
                nx, ny, nz = dx / r, dy / r, dz / r
                u = 0.5 + math.atan2(nx, nz) / (2.0 * math.pi)
                v_gl_coord = math.acos(max(-1.0, min(1.0, ny))) / math.pi
                uv_layer.data[li].uv = (u, 1.0 - v_gl_coord)
            else:
                u = 0.5 + math.atan2(v_gl[0], v_gl[2]) / (2.0 * math.pi)
                uv_layer.data[li].uv = (u, max(0.0, min(1.0, v_gl[1] * 0.5 + 0.5)))

    if mat is not None:
        obj.data.materials.append(mat)
    return obj

def make_curve_tube_bm(points_gl, radii, res_u=20, ring_segs=10, flatten_z=1.0, cap_ends=True, round_caps=False):
    def catmull(p0, p1, p2, p3, t):
        t2 = t * t; t3 = t2 * t
        return 0.5 * ((2*p1) + (-p0 + p2)*t + (2*p0 - 5*p1 + 4*p2 - p3)*t2 + (-p0 + 3*p1 - 3*p2 + p3)*t3)

    n = len(points_gl)
    pts = []; rads = []
    vecs = [Vector(p) for p in points_gl]
    for i in range(n - 1):
        p0 = vecs[max(0, i - 1)]; p1 = vecs[i]
        p2 = vecs[i + 1]; p3 = vecs[min(n - 1, i + 2)]
        r1 = radii[i]; r2 = radii[i + 1]
        steps = max(3, res_u // max(1, n - 1))
        for s in range(steps):
            t = s / steps
            pts.append(catmull(p0, p1, p2, p3, t))
            rads.append(r1 * (1.0 - t) + r2 * t)
    pts.append(vecs[-1]); rads.append(radii[-1])

    if round_caps and len(pts) >= 2:
        t0 = (pts[1] - pts[0]).normalized()
        r0 = rads[0]
        pts = [pts[0] - t0 * (r0 * 0.85), pts[0] - t0 * (r0 * 0.45)] + pts
        rads = [r0 * 0.18, r0 * 0.72] + rads

    bm = bmesh.new()
    rings = []
    for i, p in enumerate(pts):
        if i == 0:
            tan = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            tan = (pts[-1] - pts[-2]).normalized()
        else:
            tan = (pts[i + 1] - pts[i - 1]).normalized()
        if tan.length < 1e-6:
            tan = Vector((0, -1, 0))
        ref = Vector((0, 0, 1)) if abs(tan.dot(Vector((0, 0, 1)))) < 0.92 else Vector((1, 0, 0))
        side = tan.cross(ref).normalized()
        up = side.cross(tan).normalized()
        rad = rads[i]
        ring = []
        for k in range(ring_segs):
            a = (k / ring_segs) * math.tau
            off = side * (math.cos(a) * rad) + up * (math.sin(a) * rad * flatten_z)
            ring.append(bm.verts.new(gl_to_bl(*(p + off))))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))

    if cap_ends and len(rings) >= 2:
        c0 = bm.verts.new(gl_to_bl(*pts[0]))
        c1 = bm.verts.new(gl_to_bl(*pts[-1]))
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            bm.faces.new((c0, rings[0][kn], rings[0][k]))
            bm.faces.new((c1, rings[-1][k], rings[-1][kn]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm

def make_hair_ribbon_bm(points_gl, widths, thicknesses, res_u=26, ring_segs=14):
    """Broad, silky elliptical-crescent sculpted Disney hair ribbon aligned tangentially to the skull."""
    def catmull(p0, p1, p2, p3, t):
        t2 = t * t; t3 = t2 * t
        return 0.5 * ((2*p1) + (-p0 + p2)*t + (2*p0 - 5*p1 + 4*p2 - p3)*t2 + (-p0 + 3*p1 - 3*p2 + p3)*t3)

    n = len(points_gl)
    pts = []; ws = []; ts = []
    vecs = [Vector(p) for p in points_gl]
    for i in range(n - 1):
        p0 = vecs[max(0, i - 1)]; p1 = vecs[i]
        p2 = vecs[i + 1]; p3 = vecs[min(n - 1, i + 2)]
        w1, w2 = widths[i], widths[i + 1]
        t1, t2 = thicknesses[i], thicknesses[i + 1]
        steps = max(4, res_u // max(1, n - 1))
        for s in range(steps):
            f = s / steps
            pts.append(catmull(p0, p1, p2, p3, f))
            ws.append(w1 * (1.0 - f) + w2 * f)
            ts.append(t1 * (1.0 - f) + t2 * f)
    pts.append(vecs[-1]); ws.append(widths[-1]); ts.append(thicknesses[-1])

    bm = bmesh.new()
    rings = []
    skull_center = Vector((0.0, 0.02, -0.02))
    prev_side = None
    for i, p in enumerate(pts):
        if i == 0:
            tan = (pts[1] - pts[0]).normalized()
        elif i == len(pts) - 1:
            tan = (pts[-1] - pts[-2]).normalized()
        else:
            tan = (pts[i + 1] - pts[i - 1]).normalized()
        if tan.length < 1e-6:
            tan = Vector((0, -1, 0))
        out = (p - skull_center)
        if out.length < 1e-4:
            out = Vector((0, 1, 0))
        else:
            out.normalize()
        side = tan.cross(out)
        if side.length < 1e-4:
            side = tan.cross(Vector((0, 0, 1)) if abs(tan.z) < 0.9 else Vector((1, 0, 0)))
        side.normalize()
        if prev_side is not None and side.dot(prev_side) < 0:
            side = -side
        prev_side = side
        up = side.cross(tan).normalized()
        if up.dot(out) < 0:
            up = -up
        hw = ws[i] * 0.5
        ht = ts[i] * 0.5
        ring = []
        for k in range(ring_segs):
            a = (k / ring_segs) * math.tau
            ca, sa = math.cos(a), math.sin(a)
            crest = 0.14 * ht * (max(0.0, sa) ** 2)
            off = side * (ca * hw) + up * (sa * ht + crest)
            ring.append(bm.verts.new(gl_to_bl(*(p + off))))
        rings.append(ring)

    for i in range(len(rings) - 1):
        r0, r1 = rings[i], rings[i + 1]
        for k in range(ring_segs):
            kn = (k + 1) % ring_segs
            bm.faces.new((r0[k], r0[kn], r1[kn], r1[k]))

    c0 = bm.verts.new(gl_to_bl(*pts[0]))
    c1 = bm.verts.new(gl_to_bl(*pts[-1]))
    for k in range(ring_segs):
        kn = (k + 1) % ring_segs
        bm.faces.new((c0, rings[0][kn], rings[0][k]))
        bm.faces.new((c1, rings[-1][k], rings[-1][kn]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm

def merge_bmeshes(bm_list):
    out = bmesh.new()
    for src in bm_list:
        src.verts.index_update()
        vmap = {}
        for v in src.verts:
            vmap[v] = out.verts.new(v.co)
        out.verts.ensure_lookup_table()
        for f in src.faces:
            try:
                out.faces.new([vmap[v] for v in f.verts])
            except ValueError:
                pass
        src.free()
    bmesh.ops.recalc_face_normals(out, faces=out.faces)
    return out

def make_snowflake_bm(center_gl, radius, thickness=0.012, rot_euler_gl=(0, 0, 0)):
    bm = bmesh.new()
    rot_m = Euler(rot_euler_gl, 'XYZ').to_matrix().to_4x4()
    ctr = Vector(center_gl)
    for k in range(3):
        ang = k * math.pi / 3.0
        ca, sa = math.cos(ang), math.sin(ang)
        w = radius * 0.16; L = radius; t = thickness * 0.5
        local_pts = [
            Vector(( ca*L,  sa*L, 0)), Vector((-ca*L, -sa*L, 0)),
            Vector((-sa*w,  ca*w,  t)), Vector(( sa*w, -ca*w,  t)),
            Vector((-sa*w,  ca*w, -t)), Vector(( sa*w, -ca*w, -t)),
        ]
        vs = [bm.verts.new(gl_to_bl(*(ctr + (rot_m @ p)))) for p in local_pts]
        for tri in [(0,2,3),(0,3,5),(0,5,4),(0,4,2),(1,3,2),(1,5,3),(1,4,5),(1,2,4)]:
            try:
                bm.faces.new((vs[tri[0]], vs[tri[1]], vs[tri[2]]))
            except ValueError:
                pass
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return bm

# ---------------------------------------------------------------------------
# 3. Disney Frozen Studio Materials
# ---------------------------------------------------------------------------
face_img    = build_elsa_face_image()
mat_face    = make_material("ElsaFace",      (1.00, 0.92, 0.89, 1.0), roughness=0.45, tex_image=face_img)
mat_skin    = make_material("ElsaSkin",      (0.99, 0.88, 0.84, 1.0), roughness=0.44)
mat_hair    = make_material("ElsaPlatinum",  (1.00, 0.97, 0.88, 1.0), roughness=0.42, coat=0.08)
mat_corset  = make_material("ElsaCorset",    (0.08, 0.62, 0.90, 1.0), roughness=0.14, metallic=0.22, coat=0.85, emission=(0.08, 0.55, 0.90, 1.0), emission_strength=0.15)
mat_sheer   = make_material("ElsaSheer",     (0.74, 0.93, 1.00, 1.0), roughness=0.22, alpha=0.92, coat=0.35)
mat_skirt   = make_material("ElsaGown",      (0.12, 0.70, 0.94, 1.0), roughness=0.18, metallic=0.12, coat=0.68)
mat_cape    = make_material("ElsaCape",      (0.54, 0.88, 1.00, 1.0), roughness=0.14, alpha=0.48, coat=0.70, emission=(0.35, 0.82, 1.0, 1.0), emission_strength=0.22)
mat_crystal = make_material("ElsaCrystal",   (0.72, 0.95, 1.00, 1.0), roughness=0.06, metallic=0.18, alpha=0.92, coat=0.95, emission=(0.48, 0.90, 1.0, 1.0), emission_strength=0.38)

PARTS = {}
HEAD_Y = 1.82

# --- 4A. elsaHead: Smooth Monotonic Baby-Oval U-Chin Face (ZERO Cheek Bulge, ZERO Lumpy Shadows, Tucked Cute Ears!) ---
def build_elsa_head():
    # Exact monotonic smooth baby-oval profile rings: (y_front, y_back, rxf, rxb, rzf, rzb)
    # Cheeks (0.189) stay strictly <= Eye plane (0.192) -> ZERO outward chipmunk bulge! Rounded U-chin (0.064)!
    ctrl_loops = [
        ( 0.240,  0.240, 0.000, 0.000, 0.000, 0.000),  # Compact top cranium pole
        ( 0.220,  0.220, 0.095, 0.095, 0.098, 0.105),
        ( 0.180,  0.180, 0.152, 0.140, 0.155, 0.148),
        ( 0.135,  0.135, 0.184, 0.152, 0.188, 0.158),  # Full rounded forehead (NOT pinched!)
        ( 0.075,  0.075, 0.190, 0.154, 0.196, 0.160),  # Smooth vertical temple
        ( 0.012,  0.012, 0.192, 0.154, 0.198, 0.158),  # Eye band — clean max width 0.192
        (-0.042, -0.032, 0.189, 0.148, 0.197, 0.150),  # Upper cheek <= 0.192 (ZERO cheek bulge!)
        (-0.095, -0.075, 0.176, 0.134, 0.193, 0.134),  # Smooth gentle lower-cheek oval
        (-0.138, -0.112, 0.150, 0.106, 0.185, 0.104),  # Soft full baby-jaw at smile level
        (-0.172, -0.138, 0.112, 0.075, 0.173, 0.075),  # Smooth U-jaw curve
        (-0.194, -0.154, 0.064, 0.056, 0.156, 0.056),  # Soft wide rounded Pixar U-chin!
        (-0.200, -0.158, 0.024, 0.050, 0.112, 0.050),  # Smooth rounded chin bottom tucked back
        (-0.174, -0.164, 0.048, 0.050, 0.048, 0.050),  # Seamless neck socket
        (-0.170, -0.170, 0.000, 0.000, 0.000, 0.000),  # Bottom pole inside neck
    ]

    def interp_loop(t_idx):
        n = len(ctrl_loops) - 1
        i = min(n - 1, max(0, int(t_idx)))
        f = t_idx - i
        p0 = ctrl_loops[max(0, i - 1)]
        p1 = ctrl_loops[i]
        p2 = ctrl_loops[min(n, i + 1)]
        p3 = ctrl_loops[min(n, i + 2)]
        f2 = f * f; f3 = f2 * f
        res = []
        for c in range(6):
            v = 0.5 * ((2*p1[c]) + (-p0[c] + p2[c])*f + (2*p0[c] - 5*p1[c] + 4*p2[c] - p3[c])*f2 + (-p0[c] + 3*p1[c] - 3*p2[c] + p3[c])*f3)
            res.append(max(0.0, v) if c >= 2 else v)
        return tuple(res)

    rings_data = [ctrl_loops[0]]
    for s in range(1, 31):
        rings_data.append(interp_loop((s / 31.0) * (len(ctrl_loops) - 1)))
    rings_data.append(ctrl_loops[-1])

    bm = bmesh.new()
    u_segs = 48
    grid = []
    for r_idx, (yf, yb, rxf, rxb, rzf, rzb) in enumerate(rings_data):
        row = []
        is_pole = (r_idx == 0 or r_idx == len(rings_data) - 1)
        if is_pole:
            v_p = bm.verts.new(gl_to_bl(0.0, yf, 0.0))
            grid.append([v_p] * u_segs)
            continue
        for iu in range(u_segs):
            theta = (iu / u_segs) * math.tau
            st, ct = math.sin(theta), math.cos(theta)  # ct > 0 front (+Z), ct < 0 back (-Z)
            t_fb = 0.5 * (1.0 + ct)
            y = yb + (yf - yb) * (t_fb ** 0.85)
            rx = rxb + (rxf - rxb) * (max(0.0, ct) ** 0.72) if ct >= 0.0 else rxb
            if ct >= 0.0:
                exp_z = 0.96 if (-0.18 < y < 0.12) else 1.00
                z = (ct ** exp_z) * rzf
            else:
                z = ct * rzb
            x = st * rx

            # Ultra-clean silky smooth Pixar facial surface (NO orbital craters, NO cheek puffs -> ZERO dark shadows!)
            # Only a delicate smooth +0.012 upturned Pixar button-nose tip at (0, -0.048)
            if ct > 0.45 and abs(x) < 0.052 and -0.088 < y < 0.010:
                n_tip = math.exp(-(x / 0.024)**2) * math.exp(-((y + 0.048) / 0.022)**2)
                z += 0.012 * n_tip
                y += 0.002 * n_tip

            row.append(bm.verts.new(gl_to_bl(x, y, z)))
        grid.append(row)

    for r in range(len(grid) - 1):
        for iu in range(u_segs):
            iun = (iu + 1) % u_segs
            v00, v01 = grid[r][iu], grid[r][iun]
            v11, v10 = grid[r + 1][iun], grid[r + 1][iu]
            if r == 0:
                bm.faces.new((v00, v10, v11))
            elif r == len(grid) - 2:
                bm.faces.new((v00, v10, v01))
            else:
                bm.faces.new((v00, v10, v11, v01))

    # Merge 2 Cute Tucked Rounded Pixar Ears hugging the head snugly at (+-0.188, -0.024, -0.006)!
    bms_head = [bm]
    for sgn in (-1.0, 1.0):
        bm_ear = bmesh.new()
        bmesh.ops.create_icosphere(bm_ear, subdivisions=2, radius=1.0)
        rot_e = Euler((0.0, sgn * -0.14, sgn * -0.08), 'XYZ').to_matrix().to_4x4()
        for v in bm_ear.verts:
            p = Vector((v.co.x * 0.022, v.co.y * 0.042, v.co.z * 0.028))
            if p.z > 0.004 and abs(p.y) < 0.028:
                hollow = math.exp(-(p.y / 0.020)**2) * math.exp(-((p.z - 0.009) / 0.014)**2)
                p.z -= 0.007 * hollow
            p = rot_e @ p + Vector((sgn * 0.188, -0.024, -0.006))
            v.co = gl_to_bl(p.x, p.y, p.z)
        bmesh.ops.recalc_face_normals(bm_ear, faces=bm_ear.faces)
        bms_head.append(bm_ear)

    bm_final = merge_bmeshes(bms_head)
    return create_obj_from_bmesh("elsaHead", bm_final, mat_face, subsurf=0, pivot_gl=(0, HEAD_Y, 0), face_uv=True)

PARTS["elsaHead"] = (build_elsa_head(), (0, HEAD_Y, 0))

# --- 4B. elsaHairCrown: Blender 5.3 Voxel-Remeshed Unified Fluffy Pixar Hair Cloud + 3 Crisp Feathered Curl Tips! ---
def build_elsa_hair_crown():
    cloud_bms = []

    # Part A: Solid Watertight 360° Base Hair Volume enclosing compact elsaHead cranium (ZERO bald rays!)
    bm_shell = bmesh.new()
    u_s, v_s = 48, 28
    grid = []
    for iv in range(v_s + 1):
        phi = (iv / v_s) * math.pi * 0.86
        sp, cp = math.sin(phi), math.cos(phi)
        row = []
        for iu in range(u_s):
            theta = (iu / u_s) * math.tau
            st, ct = math.sin(theta), math.cos(theta)
            nx, ny, nz = sp * st, cp, sp * ct
            az = math.atan2(nx, nz)
            el = math.asin(max(-1.0, min(1.0, ny)))

            rx = 0.228
            ry = 0.298 if ny >= 0 else 0.225
            rz = 0.220 if nz >= 0 else 0.244
            x = nx * rx
            y = ny * ry + 0.018
            z = nz * rz - 0.014

            az_abs = abs(az)
            # Wide, soft arched forehead hairline framing the full rounded baby-oval forehead cleanly!
            el_hair = 0.54 - 0.10 * ((az_abs / 1.28) ** 2)
            w_az = max(0.0, min(1.0, (1.28 - az_abs) / 0.18))
            w_el = max(0.0, min(1.0, (el_hair - el) / 0.15))
            face_w = w_az * w_el

            # Cute tucked ear pockets & sleek lower-cheek tuck
            ear_az = max(0.0, min(1.0, 1.0 - abs(az_abs - 1.48) / 0.26))
            ear_el = max(0.0, min(1.0, 1.0 - abs(el + 0.15) / 0.28))
            ear_w = ear_az * ear_el

            if face_w > 0.0:
                sc = 1.0 - 0.45 * face_w
                x *= sc; z = z * sc + 0.01 * face_w
                y = y * (1.0 - 0.12 * face_w)
            elif ear_w > 0.0:
                sc_e = 1.0 - 0.28 * ear_w
                x *= sc_e; z -= 0.032 * ear_w

            if el < -0.08 and az_abs < 2.25:
                t_low = min(1.0, (-0.08 - el) / 0.55) * max(0.0, 1.0 - max(0.0, az_abs - 1.55) / 0.70)
                x *= (1.0 - 0.22 * t_low)
                z -= 0.018 * t_low

            if iv >= v_s - 2:
                t_nape = (iv - (v_s - 3)) / 3.0
                if nz < 0.15:
                    x *= (1.0 - 0.55 * t_nape)
                    z = z * (1.0 - 0.65 * t_nape) - 0.02 * t_nape
                    y = y * (1.0 - 0.20 * t_nape) - 0.02 * t_nape

            row.append(bm_shell.verts.new(gl_to_bl(x, y, z)))
        grid.append(row)

    for iv in range(v_s):
        for iu in range(u_s):
            iun = (iu + 1) % u_s
            if iv == 0:
                bm_shell.faces.new((grid[0][iu], grid[1][iu], grid[1][iun]))
            else:
                bm_shell.faces.new((grid[iv][iu], grid[iv+1][iu], grid[iv+1][iun], grid[iv][iun]))
    c_nape = bm_shell.verts.new(gl_to_bl(0.0, -0.175, -0.020))
    for iu in range(u_s):
        iun = (iu + 1) % u_s
        bm_shell.faces.new((c_nape, grid[v_s][iun], grid[v_s][iu]))
    bmesh.ops.remove_doubles(bm_shell, verts=bm_shell.verts, dist=0.001)
    bmesh.ops.recalc_face_normals(bm_shell, faces=bm_shell.faces)
    cloud_bms.append(bm_shell)

    # Part B: 8 Broad Swept Crown & Side Volumes (ALL roots buried inside bm_shell z<=0.14 -> ZERO floating bean!)
    # These will be VOXEL-REMESHED & SMOOTHED together into ONE unified soft Pixar hair cloud (ZERO sausage tubes!)
    cloud_waves = [
        # (1) Right-side swept body volume
        ([(-0.02, 0.175, 0.130), (0.095, 0.215, 0.185), (0.200, 0.145, 0.110), (0.215, 0.015, -0.055), (0.120, -0.165, -0.160)],
         [0.085, 0.115, 0.115, 0.105, 0.085], [0.050, 0.058, 0.058, 0.052, 0.046]),
        # (2) Right-side upper fluffy volume
        ([(-0.04, 0.195, 0.130), (0.070, 0.285, 0.150), (0.192, 0.220, 0.062), (0.212, 0.085, -0.130), (0.110, -0.165, -0.170)],
         [0.095, 0.125, 0.125, 0.115, 0.090], [0.052, 0.062, 0.060, 0.055, 0.048]),
        # (3) Hero center-top fluffy swept pompadour crest
        ([(-0.04, 0.185, 0.130), (0.000, 0.305, 0.125), (0.032, 0.326, -0.005), (0.042, 0.265, -0.155), (0.042, 0.105, -0.240), (0.050, -0.150, -0.210)],
         [0.105, 0.148, 0.162, 0.152, 0.135, 0.110], [0.054, 0.068, 0.072, 0.066, 0.058, 0.050]),
        # (4) Left-of-part fluffy crown blend
        ([(-0.05, 0.180, 0.130), (-0.110, 0.265, 0.112), (-0.112, 0.285, -0.020), (-0.072, 0.215, -0.182), (-0.015, 0.040, -0.245), (0.040, -0.160, -0.210)],
         [0.095, 0.125, 0.132, 0.125, 0.118, 0.098], [0.050, 0.058, 0.062, 0.058, 0.054, 0.048]),
        # (5) Left-side temple swept wave (frames left forehead smoothly, root buried inside!)
        ([(-0.03, 0.170, 0.130), (-0.145, 0.195, 0.155), (-0.220, 0.120, 0.070), (-0.225, 0.025, -0.060), (-0.170, -0.095, -0.185), (0.040, -0.170, -0.200)],
         [0.080, 0.105, 0.105, 0.095, 0.092, 0.084], [0.046, 0.054, 0.054, 0.048, 0.048, 0.044]),
        # (6) Left-side mid-crown wave
        ([(-0.09, 0.220, 0.120), (-0.190, 0.228, 0.035), (-0.228, 0.130, -0.095), (-0.170, -0.035, -0.215), (0.030, -0.165, -0.210)],
         [0.090, 0.118, 0.120, 0.112, 0.094], [0.048, 0.058, 0.058, 0.054, 0.048]),
        # (7) Left-side behind-ear wrap (starts at z=0.04 deeply behind temple -> ZERO floating peanut!)
        ([(-0.165, 0.105, 0.040), (-0.205, 0.015, -0.065), (-0.185, -0.095, -0.155), (-0.090, -0.165, -0.200), (0.060, -0.175, -0.180)],
         [0.070, 0.082, 0.085, 0.085, 0.078], [0.040, 0.046, 0.048, 0.046, 0.042]),
        # (8) Right-back French-twist cushion
        ([(0.060, 0.275, 0.050), (0.175, 0.215, -0.060), (0.212, 0.085, -0.165), (0.155, -0.085, -0.200), (0.090, -0.170, -0.170)],
         [0.105, 0.122, 0.122, 0.112, 0.092], [0.054, 0.060, 0.060, 0.054, 0.048]),
    ]
    for pts, ws, ts in cloud_waves:
        cloud_bms.append(make_hair_ribbon_bm(pts, ws, ts, res_u=22, ring_segs=12))

    # Fuse base shell + 8 swept volumes via Blender 5.3 VOXEL REMESH + SMOOTH + DECIMATE -> 1 seamless Pixar cloud!
    bm_raw = merge_bmeshes(cloud_bms)
    tmp_me = bpy.data.meshes.new("TmpHairCloudMesh")
    bm_raw.to_mesh(tmp_me)
    bm_raw.free()
    tmp_obj = bpy.data.objects.new("TmpHairCloud", tmp_me)
    scene.collection.objects.link(tmp_obj)

    m_rem = tmp_obj.modifiers.new("Remesh", 'REMESH')
    m_rem.mode = 'VOXEL'
    m_rem.voxel_size = 0.012
    m_sm = tmp_obj.modifiers.new("Smooth", 'SMOOTH')
    m_sm.factor = 0.58
    m_sm.iterations = 6
    m_dec = tmp_obj.modifiers.new("Decimate", 'DECIMATE')
    m_dec.ratio = 0.36

    deps = bpy.context.evaluated_depsgraph_get()
    eval_tmp = tmp_obj.evaluated_get(deps)
    baked_me = bpy.data.meshes.new_from_object(eval_tmp)
    bm_cloud = bmesh.new()
    bm_cloud.from_mesh(baked_me)
    bpy.data.objects.remove(tmp_obj, do_unlink=True)
    bpy.data.meshes.remove(tmp_me)
    bpy.data.meshes.remove(baked_me)

    # Part C: Merge 3 Delicate High-Res Crisp Feathered Curl Accents (roots deeply buried inside unified cloud!)
    accent_curls = [
        # (A) Dainty Center-Right Forehead S-Curl Bang (exact reference forehead curl!)
        ([(-0.018, 0.165, 0.135), (0.010, 0.178, 0.205), (0.044, 0.148, 0.214), (0.040, 0.114, 0.206), (0.024, 0.098, 0.198)],
         [0.036, 0.034, 0.028, 0.018, 0.004], [0.028, 0.024, 0.020, 0.013, 0.004]),
        # (B) Right-Side Lower Upturned Wing Flick (+X above right ear)
        ([(0.165, 0.125, 0.095), (0.218, 0.068, 0.052), (0.242, 0.062, 0.032), (0.252, 0.088, 0.018)],
         [0.055, 0.042, 0.024, 0.005], [0.036, 0.026, 0.016, 0.004]),
        # (C) Right-Side Upper Upturned Wing Flick (+X)
        ([(0.155, 0.205, 0.075), (0.215, 0.155, 0.048), (0.240, 0.148, 0.032), (0.250, 0.176, 0.020)],
         [0.058, 0.044, 0.025, 0.005], [0.036, 0.026, 0.016, 0.004]),
    ]
    final_bms = [bm_cloud]
    for pts, ws, ts in accent_curls:
        final_bms.append(make_hair_ribbon_bm(pts, ws, ts, res_u=24, ring_segs=12))

    bm_all = merge_bmeshes(final_bms)
    return create_obj_from_bmesh("elsaHairCrown", bm_all, mat_hair, subsurf=0, pivot_gl=(0, HEAD_Y, 0))

PARTS["elsaHairCrown"] = (build_elsa_hair_crown(), (0, HEAD_Y, 0))

# --- 4C. elsaBraid & elsaBraidFlakes: Plump Lush Over-the-Left-Shoulder (+X) 3-Strand Dutch Braid! ---
def build_elsa_braid():
    spine_ctrl = [
        Vector((0.100, -0.155, -0.155)),
        Vector((0.185, -0.235, -0.035)),
        Vector((0.205, -0.340,  0.105)),
        Vector((0.185, -0.500,  0.185)),
        Vector((0.160, -0.680,  0.198)),
        Vector((0.142, -0.860,  0.190)),
    ]

    def sample_spine(t):
        n = len(spine_ctrl) - 1
        u = max(0.0, min(n - 1e-4, t * n))
        i = int(u); f = u - i
        p0 = spine_ctrl[max(0, i - 1)]; p1 = spine_ctrl[i]
        p2 = spine_ctrl[min(n, i + 1)]; p3 = spine_ctrl[min(n, i + 2)]
        f2 = f * f; f3 = f2 * f
        return 0.5 * ((2*p1) + (-p0 + p2)*f + (2*p0 - 5*p1 + 4*p2 - p3)*f2 + (-p0 + 3*p1 - 3*p2 + p3)*f3)

    bms = []
    N_SAMPLES = 28
    for strand in range(3):
        phase = strand * (math.tau / 3.0)
        pts = []; rads = []
        for s in range(N_SAMPLES):
            t = s / (N_SAMPLES - 1)
            c = sample_spine(t)
            tan = (sample_spine(min(1.0, t + 0.02)) - sample_spine(max(0.0, t - 0.02))).normalized()
            ref = Vector((0, 0, 1)) if abs(tan.dot(Vector((0, 0, 1)))) < 0.9 else Vector((1, 0, 0))
            right = tan.cross(ref).normalized()
            fwd = right.cross(tan).normalized()
            amp = 0.042 * (1.0 - 0.28 * t)
            ang = t * 6.2 * math.pi + phase
            pts.append(c + right * (math.sin(ang) * amp * 1.22) + fwd * (math.sin(2.0 * ang) * amp * 0.45))
            rads.append(0.056 * (1.0 - 0.28 * t))
        bms.append(make_curve_tube_bm(pts, rads, res_u=28, ring_segs=8, flatten_z=0.88))

    bms.append(make_curve_tube_bm([(0.142, -0.85, 0.19), (0.144, -0.93, 0.20), (0.136, -1.01, 0.19), (0.152, -1.06, 0.17)],
                                  [0.040, 0.050, 0.032, 0.009], res_u=10, ring_segs=8))
    bm_braid = merge_bmeshes(bms)
    obj_braid = create_obj_from_bmesh("elsaBraid", bm_braid, mat_hair, subsurf=0, pivot_gl=(0, HEAD_Y, 0))

    fbms = []
    for t_pin, sc in [(0.42, 0.036), (0.58, 0.034), (0.74, 0.032), (0.88, 0.030)]:
        p = sample_spine(t_pin)
        fbms.append(make_snowflake_bm((p.x + 0.012, p.y, p.z + 0.056), sc, 0.008, (0.08, 0.18, 0.2)))
    tie_c = sample_spine(0.98)
    bm_tie = bmesh.new()
    bmesh.ops.create_icosphere(bm_tie, subdivisions=2, radius=0.046,
                               matrix=Matrix.Translation(gl_to_bl(tie_c.x, tie_c.y, tie_c.z)) @ Matrix.Diagonal((1.0, 1.0, 0.55, 1.0)))
    fbms.append(bm_tie)
    bm_flakes = merge_bmeshes(fbms)
    obj_flakes = create_obj_from_bmesh("elsaBraidFlakes", bm_flakes, mat_crystal, subsurf=0, pivot_gl=(0, HEAD_Y, 0))
    return obj_braid, obj_flakes

PARTS["elsaBraid"], PARTS["elsaBraidFlakes"] = (lambda r: ((r[0], (0, HEAD_Y, 0)), (r[1], (0, HEAD_Y, 0))))(build_elsa_braid())

# --- 4D. elsaClips (Movie-Accurate "Let It Go" Snowflake Hairpins) & Snug elsaTiara ---
def build_elsa_clips():
    bms = [
        make_snowflake_bm(( 0.168, 0.182, 0.172), 0.042, 0.010, (-0.18,  0.52,  0.15)),
        make_snowflake_bm(( 0.035, 0.295, 0.175), 0.036, 0.009, (-0.42,  0.12, -0.10)),
        make_snowflake_bm((-0.145, 0.215, 0.158), 0.032, 0.009, (-0.25, -0.45,  0.18)),
    ]
    bm_all = merge_bmeshes(bms)
    return create_obj_from_bmesh("elsaClips", bm_all, mat_crystal, subsurf=0, pivot_gl=(0, HEAD_Y, 0))

PARTS["elsaClips"] = (build_elsa_clips(), (0, HEAD_Y, 0))

def build_elsa_tiara():
    bms = []
    # Snug crystal coronet band nestled directly INTO the fluffy platinum pompadour (ZERO floating air gap!)
    band_pts = []; band_rads = []
    for i in range(11):
        a = -1.05 + (i / 10.0) * 2.10
        band_pts.append((math.sin(a) * 0.172, 0.292 + math.cos(a) * 0.020, 0.035 + math.cos(a) * 0.145))
        band_rads.append(0.011 + 0.005 * math.cos(a))
    bms.append(make_curve_tube_bm(band_pts, band_rads, res_u=16, ring_segs=8))

    prong_specs = [
        ( 0.000, 0.308, 0.178, 0.019, 0.132, 0.00),
        (-0.056, 0.303, 0.166, 0.014, 0.092, 0.22),
        ( 0.056, 0.303, 0.166, 0.014, 0.092,-0.22),
        (-0.108, 0.292, 0.138, 0.012, 0.062, 0.40),
        ( 0.108, 0.292, 0.138, 0.012, 0.062,-0.40),
    ]
    for px, py, pz, pr, ph, tilt in prong_specs:
        bm_p = bmesh.new()
        bmesh.ops.create_cone(bm_p, cap_ends=True, cap_tris=False, segments=5, radius1=pr, radius2=0.0025, depth=ph)
        m = Matrix.Translation(gl_to_bl(px, py + ph * 0.45, pz)) @ Euler((-0.14, tilt, 0), 'XYZ').to_matrix().to_4x4()
        bmesh.ops.transform(bm_p, matrix=m, verts=bm_p.verts)
        bms.append(bm_p)
    bms.append(make_snowflake_bm((0, 0.358, 0.188), 0.032, 0.009, (-0.12, 0, 0)))
    bm_all = merge_bmeshes(bms)
    return create_obj_from_bmesh("elsaTiara", bm_all, mat_crystal, subsurf=0, pivot_gl=(0, HEAD_Y, 0))

PARTS["elsaTiara"] = (build_elsa_tiara(), (0, HEAD_Y, 0))

# --- 4E. elsaCorset, elsaSheerYoke & Graceful Tapered elsaNeck ---
def build_elsa_torso():
    bm_c = bmesh.new()
    rings_spec = [
        (0.89, 0.184, 0.150, -0.058,  0.00, 0.00),
        (0.95, 0.160, 0.130, -0.034,  0.00, 0.00),
        (1.04, 0.138, 0.116, -0.012,  0.00, 0.00),
        (1.13, 0.152, 0.124,  0.000,  0.00, 0.012),
        (1.23, 0.178, 0.138,  0.000,  0.00, 0.032),
        (1.32, 0.194, 0.144, -0.028, -0.02, 0.038),
        (1.38, 0.186, 0.135, -0.062, -0.04, 0.018),
    ]
    segs = 28
    grid = []
    for y0, rx, rz, fdip, bdip, bb in rings_spec:
        row = []
        for k in range(segs):
            a = (k / segs) * math.tau
            sa, ca = math.sin(a), math.cos(a)
            x = sa * rx; z = ca * rz; y = y0
            front_c = max(0.0, ca) ** 2.4 * math.exp(-(sa / 0.42)**2)
            y += fdip * front_c
            if ca < 0:
                y += bdip * ((-ca) ** 1.5)
            if bb > 0 and ca > 0.2:
                b_l = math.exp(-((sa + 0.42) / 0.34)**2)
                b_r = math.exp(-((sa - 0.42) / 0.34)**2)
                z += bb * (b_l + b_r) * (ca ** 1.2)
            z += 0.004 * math.cos(a * 8.0) * max(0.0, ca)
            row.append(bm_c.verts.new(gl_to_bl(x, y, z)))
        grid.append(row)
    for r in range(len(grid) - 1):
        for k in range(segs):
            kn = (k + 1) % segs
            bm_c.faces.new((grid[r][k], grid[r][kn], grid[r+1][kn], grid[r+1][k]))
    c_bot = bm_c.verts.new(gl_to_bl(0, 0.89, 0))
    c_top = bm_c.verts.new(gl_to_bl(0, 1.35, 0))
    for k in range(segs):
        kn = (k + 1) % segs
        bm_c.faces.new((c_bot, grid[0][kn], grid[0][k]))
        bm_c.faces.new((c_top, grid[-1][k], grid[-1][kn]))
    bmesh.ops.recalc_face_normals(bm_c, faces=bm_c.faces)
    obj_corset = create_obj_from_bmesh("elsaCorset", bm_c, mat_corset, subsurf=0, pivot_gl=(0, 0, 0))

    bm_y = bmesh.new()
    yoke_rings = [
        (1.31, 0.184, 0.136),
        (1.37, 0.204, 0.128),
        (1.42, 0.222, 0.114),
        (1.46, 0.192, 0.098),
        (1.50, 0.088, 0.080),
    ]
    ygrid = []
    for y0, rx, rz in yoke_rings:
        row = []
        for k in range(segs):
            a = (k / segs) * math.tau
            row.append(bm_y.verts.new(gl_to_bl(math.sin(a) * rx, y0, math.cos(a) * rz)))
        ygrid.append(row)
    for r in range(len(ygrid) - 1):
        for k in range(segs):
            kn = (k + 1) % segs
            bm_y.faces.new((ygrid[r][k], ygrid[r][kn], ygrid[r+1][kn], ygrid[r+1][k]))
    bmesh.ops.recalc_face_normals(bm_y, faces=bm_y.faces)
    obj_yoke = create_obj_from_bmesh("elsaSheerYoke", bm_y, mat_sheer, subsurf=0, pivot_gl=(0, 0, 0))

    # Graceful Slender Tapered Disney Neck (balanced youthful proportion, seats deeply into jaw socket!)
    bm_nk = make_curve_tube_bm([(0, 1.45, -0.005), (0, 1.51, -0.005), (0, 1.59, -0.004), (0, 1.68, -0.004)],
                               [0.082, 0.056, 0.052, 0.050], res_u=12, ring_segs=16)
    obj_neck = create_obj_from_bmesh("elsaNeck", bm_nk, mat_skin, subsurf=0, pivot_gl=(0, 0, 0))
    return obj_corset, obj_yoke, obj_neck

PARTS["elsaCorset"], PARTS["elsaSheerYoke"], PARTS["elsaNeck"] = (lambda r: (
    (r[0], (0, 0, 0)), (r[1], (0, 0, 0)), (r[2], (0, 0, 0))
))(build_elsa_torso())

# --- 4F. elsaSkirt ---
def build_elsa_skirt():
    bm = bmesh.new()
    segs = 36
    levels = [
        ( 0.02, 0.156, 0.130, 0.000), (-0.06, 0.204, 0.166, 0.005),
        (-0.16, 0.238, 0.194, 0.010), (-0.30, 0.268, 0.226, 0.015),
        (-0.46, 0.304, 0.266, 0.020), (-0.62, 0.346, 0.310, 0.025),
        (-0.76, 0.386, 0.354, 0.030), (-0.86, 0.420, 0.390, 0.034),
    ]
    grid = []
    for ly, rx, rz, pleat_amp in levels:
        t_dn = max(0.0, (-ly) / 0.86)
        row = []
        for k in range(segs):
            a = (k / segs) * math.tau
            sa, ca = math.sin(a), math.cos(a)
            pleat = pleat_amp * (math.sin(a * 10.0) * 0.65 + math.cos(a * 6.0 + 0.5) * 0.35)
            slit_pull = 0.0
            if ca > 0.55 and 0.15 < sa < 0.58 and t_dn > 0.42:
                slit_pull = -0.055 * ((t_dn - 0.42) / 0.58) * math.exp(-((sa - 0.35) / 0.14)**2)
            x = sa * (rx + pleat + slit_pull * 0.5)
            z = ca * (rz + pleat + slit_pull) - (0.075 * (t_dn ** 1.6) if ca < 0 else 0.0)
            y = ly - slit_pull * 0.85
            row.append(bm.verts.new(gl_to_bl(x, y, z)))
        grid.append(row)
    for r in range(len(grid) - 1):
        for k in range(segs):
            kn = (k + 1) % segs
            bm.faces.new((grid[r][k], grid[r][kn], grid[r+1][kn], grid[r+1][k]))
    ct = bm.verts.new(gl_to_bl(0, 0.02, 0))
    for k in range(segs):
        kn = (k + 1) % segs
        bm.faces.new((ct, grid[0][kn], grid[0][k]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return create_obj_from_bmesh("elsaSkirt", bm, mat_skirt, subsurf=0, pivot_gl=(0, 0.94, 0))

PARTS["elsaSkirt"] = (build_elsa_skirt(), (0, 0.94, 0))

# --- 4G. elsaCape & elsaCapeFlakes ---
def build_elsa_cape():
    bm = bmesh.new()
    nu, nv = 16, 14
    top_grid = []; bot_grid = []
    thick = 0.009
    for iv in range(nv + 1):
        tv = iv / nv
        half_w = 0.175 + 0.315 * (tv ** 0.82)
        y = -1.26 * tv
        z_center = -0.02 - 0.45 * (tv ** 1.25) - 0.05 * math.sin(tv * math.pi)
        trow = []; brow = []
        for iu in range(nu + 1):
            tu = (iu / nu) * 2.0 - 1.0
            x = tu * half_w
            wave = 0.028 * math.sin(tu * math.pi * 2.5) * (tv ** 0.9)
            wrap_z = 0.065 * (1.0 - tu * tu) * (1.0 - tv * 0.4)
            scallop_y = 0.048 * (1.0 - tu * tu) * (tv ** 2.0)
            z = z_center - wrap_z + wave
            trow.append(bm.verts.new(gl_to_bl(x, y - scallop_y, z + thick * 0.5)))
            brow.append(bm.verts.new(gl_to_bl(x, y - scallop_y, z - thick * 0.5)))
        top_grid.append(trow); bot_grid.append(brow)
    for iv in range(nv):
        for iu in range(nu):
            bm.faces.new((top_grid[iv][iu], top_grid[iv+1][iu], top_grid[iv+1][iu+1], top_grid[iv][iu+1]))
            bm.faces.new((bot_grid[iv][iu], bot_grid[iv][iu+1], bot_grid[iv+1][iu+1], bot_grid[iv+1][iu]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    obj_cape = create_obj_from_bmesh("elsaCape", bm, mat_cape, subsurf=0, pivot_gl=(0, 1.38, -0.11))

    fbms = []
    for fx, fy, fz, fr in [
        ( 0.00, -1.04, -0.43, 0.118), (-0.22, -0.86, -0.35, 0.084), ( 0.22, -0.86, -0.35, 0.084),
        (-0.14, -0.56, -0.23, 0.066), ( 0.14, -0.56, -0.23, 0.066),
    ]:
        fbms.append(make_snowflake_bm((fx, fy, fz), fr, 0.012, (0.32, 0, 0)))
    bm_cf = merge_bmeshes(fbms)
    obj_cf = create_obj_from_bmesh("elsaCapeFlakes", bm_cf, mat_crystal, subsurf=0, pivot_gl=(0, 1.38, -0.11))
    return obj_cape, obj_cf

PARTS["elsaCape"], PARTS["elsaCapeFlakes"] = (lambda r: ((r[0], (0, 1.38, -0.11)), (r[1], (0, 1.38, -0.11))))(build_elsa_cape())

# --- 4H. elsaSleeve & elsaHand ---
def build_elsa_arm():
    sl_pts = [(0.0, 0.0, 0.0), (0.022, -0.13, -0.008), (0.032, -0.27, 0.002), (0.028, -0.41, 0.016)]
    bm_sl = make_curve_tube_bm(sl_pts, [0.056, 0.048, 0.041, 0.033], res_u=14, ring_segs=10, round_caps=True)
    obj_sl = create_obj_from_bmesh("elsaSleeve", bm_sl, mat_sheer, subsurf=0, pivot_gl=(0.195, 1.42, 0))

    hbms = []
    bm_palm = bmesh.new()
    bmesh.ops.create_icosphere(bm_palm, subdivisions=2, radius=1.0,
                               matrix=Matrix.Translation(gl_to_bl(0.028, -0.452, 0.020)) @ Matrix.Diagonal((0.032, 0.023, 0.046, 1.0)))
    hbms.append(bm_palm)
    hbms.append(make_curve_tube_bm([(0.028, -0.472, 0.022), (0.024, -0.522, 0.030)], [0.024, 0.011], res_u=6, ring_segs=6, flatten_z=0.65))
    hbms.append(make_curve_tube_bm([(0.006, -0.452, 0.028), (-0.008, -0.486, 0.042)], [0.013, 0.007], res_u=5, ring_segs=5))
    bm_h = merge_bmeshes(hbms)
    obj_h = create_obj_from_bmesh("elsaHand", bm_h, mat_skin, subsurf=0, pivot_gl=(0.195, 1.42, 0))
    return obj_sl, obj_h

PARTS["elsaSleeve"], PARTS["elsaHand"] = (lambda r: ((r[0], (0.195, 1.42, 0)), (r[1], (0.195, 1.42, 0))))(build_elsa_arm())

# --- 4I. elsaThigh, elsaCalf, elsaShoe ---
def build_elsa_leg():
    bm_th = make_curve_tube_bm([(0, 0.02, 0), (0, -0.14, 0.005), (0, -0.28, 0.005), (0, -0.42, 0)],
                               [0.086, 0.076, 0.064, 0.054], res_u=12, ring_segs=10, round_caps=True)
    obj_th = create_obj_from_bmesh("elsaThigh", bm_th, mat_skin, subsurf=0, pivot_gl=(0.105, 0.88, 0))

    bm_cf = make_curve_tube_bm([(0, 0.01, 0), (0, -0.11, -0.010), (0, -0.25, -0.005), (0, -0.36, 0)],
                               [0.054, 0.058, 0.044, 0.035], res_u=12, ring_segs=10, round_caps=True)
    obj_cf = create_obj_from_bmesh("elsaCalf", bm_cf, mat_skin, subsurf=0, pivot_gl=(0.105, 0.46, 0))

    sbms = []
    sbms.append(make_curve_tube_bm([(0, -0.39, -0.02), (0, -0.425, 0.045), (0, -0.435, 0.125), (0, -0.438, 0.165)],
                                   [0.045, 0.044, 0.031, 0.010], res_u=10, ring_segs=8, flatten_z=0.68))
    sbms.append(make_curve_tube_bm([(0, -0.395, -0.025), (0, -0.460, -0.030)], [0.021, 0.014], res_u=4, ring_segs=6))
    sbms.append(make_snowflake_bm((0, -0.402, 0.095), 0.022, 0.008, (0.45, 0, 0)))
    bm_sh = merge_bmeshes(sbms)
    obj_sh = create_obj_from_bmesh("elsaShoe", bm_sh, mat_crystal, subsurf=0, pivot_gl=(0.105, 0.46, 0))
    return obj_th, obj_cf, obj_sh

PARTS["elsaThigh"], PARTS["elsaCalf"], PARTS["elsaShoe"] = (lambda r: (
    (r[0], (0.105, 0.88, 0)), (r[1], (0.105, 0.46, 0)), (r[2], (0.105, 0.46, 0)),
))(build_elsa_leg())

# ---------------------------------------------------------------------------
# 4J. Automated 360° BVHTree Scalp Coverage Assertion (ZERO bald rays on top, sides, or back!)
# ---------------------------------------------------------------------------
def verify_360_scalp_coverage():
    deps = bpy.context.evaluated_depsgraph_get()
    head_obj = PARTS["elsaHead"][0]
    hair_obj = PARTS["elsaHairCrown"][0]
    bvh_head = BVHTree.FromObject(head_obj, deps)
    bvh_hair = BVHTree.FromObject(hair_obj, deps)
    target_gl = Vector((0.0, 0.04, 0.0))
    bald_rays = []
    checked = 0
    for az_deg in range(-180, 180, 5):
        for el_deg in range(-15, 91, 5):
            # Skip front face & ear regions; test entire top (el > 35°) and back/behind-ears (|az| > 100°)
            if not (abs(az_deg) > 100 or el_deg > 35):
                continue
            az = math.radians(az_deg)
            el = math.radians(el_deg)
            dir_out_gl = Vector((math.cos(el) * math.sin(az), math.sin(el), math.cos(el) * math.cos(az)))
            orig_gl = target_gl + dir_out_gl * 1.0
            orig_bl = gl_to_bl(*orig_gl)
            ray_dir_bl = gl_to_bl(*(-dir_out_gl)).normalized()
            checked += 1
            hit_h, _, _, dist_h = bvh_head.ray_cast(orig_bl, ray_dir_bl, 1.5)
            hit_c, _, _, dist_c = bvh_hair.ray_cast(orig_bl, ray_dir_bl, 1.5)
            if hit_h is not None:
                if hit_c is None or dist_c > dist_h + 1e-4:
                    bald_rays.append((az_deg, el_deg, round(dist_h, 4), round(dist_c, 4) if dist_c is not None else None))
    print(f"BVH 360° SCALP COVERAGE CHECK: checked={checked} rays, bald_rays={len(bald_rays)}")
    if bald_rays:
        print("FIRST BALD RAYS (az_deg, el_deg, head_dist, hair_dist):", bald_rays[:12])
        raise RuntimeError(f"360° scalp coverage failed with {len(bald_rays)} exposed scalp rays!")

verify_360_scalp_coverage()

# ---------------------------------------------------------------------------
# 5. Export Compact Quantized Base64 WebGL Meshes (elsa_webgl_meshes.js)
# ---------------------------------------------------------------------------
def export_mesh_quantized(obj):
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(deps)
    me = eval_obj.to_mesh()
    me.calc_loop_triangles()

    uv_layer = me.uv_layers.active.data if me.uv_layers.active else None
    pos_list = []; norm_list = []; uv_list = []; idx_list = []
    vert_map = {}

    for tri in me.loop_triangles:
        tri_indices = []
        for li in tri.loops:
            loop = me.loops[li]
            vi = loop.vertex_index
            v_gl = bl_to_gl(me.vertices[vi].co)
            n_gl = bl_to_gl(me.vertices[vi].normal)
            nl = math.sqrt(n_gl[0]**2 + n_gl[1]**2 + n_gl[2]**2) or 1.0
            n_gl = (n_gl[0]/nl, n_gl[1]/nl, n_gl[2]/nl)
            if uv_layer is not None:
                uv_bl = uv_layer[li].uv
                u_gl = max(0.0, min(1.0, uv_bl.x))
                v_gl_uv = max(0.0, min(1.0, 1.0 - uv_bl.y))
            else:
                u_gl, v_gl_uv = 0.5, 0.5

            key = (vi, int(round(u_gl * 4096)), int(round(v_gl_uv * 4096)))
            if key not in vert_map:
                new_i = len(pos_list) // 3
                vert_map[key] = new_i
                pos_list.extend(v_gl); norm_list.extend(n_gl); uv_list.extend((u_gl, v_gl_uv))
            tri_indices.append(vert_map[key])
        idx_list.extend(tri_indices)
    eval_obj.to_mesh_clear()

    vCount = len(pos_list) // 3
    iCount = len(idx_list)
    assert 0 < vCount < 65535, f"Bad vCount {vCount} on {obj.name}"

    xs = pos_list[0::3]; ys = pos_list[1::3]; zs = pos_list[2::3]
    mn = [min(xs), min(ys), min(zs)]
    sp = [max(1e-5, max(xs) - mn[0]), max(1e-5, max(ys) - mn[1]), max(1e-5, max(zs) - mn[2])]

    buf = bytearray()
    for i in range(vCount):
        qx = int(round(max(0.0, min(1.0, (pos_list[i*3]   - mn[0]) / sp[0])) * 65535))
        qy = int(round(max(0.0, min(1.0, (pos_list[i*3+1] - mn[1]) / sp[1])) * 65535))
        qz = int(round(max(0.0, min(1.0, (pos_list[i*3+2] - mn[2]) / sp[2])) * 65535))
        buf.extend(struct.pack("<HHH", qx, qy, qz))
    for i in range(vCount):
        nx = int(round(max(-1.0, min(1.0, norm_list[i*3]))   * 127))
        ny = int(round(max(-1.0, min(1.0, norm_list[i*3+1])) * 127))
        nz = int(round(max(-1.0, min(1.0, norm_list[i*3+2])) * 127))
        buf.extend(struct.pack("<bbb", nx, ny, nz))
    for i in range(vCount):
        qu = int(round(max(0.0, min(1.0, uv_list[i*2]))   * 65535))
        qv = int(round(max(0.0, min(1.0, uv_list[i*2+1])) * 65535))
        buf.extend(struct.pack("<HH", qu, qv))
    for idx in idx_list:
        buf.extend(struct.pack("<H", idx))

    return {
        "min": [round(x, 5) for x in mn],
        "span": [round(x, 5) for x in sp],
        "vCount": vCount,
        "iCount": iCount,
        "b64": base64.b64encode(bytes(buf)).decode("ascii"),
    }

exported = {}
total_v = 0; total_t = 0
for name, (obj, _piv) in PARTS.items():
    data = export_mesh_quantized(obj)
    exported[name] = data
    total_v += data["vCount"]; total_t += data["iCount"] // 3
    print(f"EXPORT {name:16s}: {data['vCount']:4d} verts, {data['iCount']//3:4d} tris, b64={len(data['b64'])} chars")

js_payload = "const BLENDER_ELSA_B64 = " + json.dumps(exported, separators=(",", ":")) + ";\n"
with open(EXPORT_JS_PATH, "w", encoding="utf-8") as f:
    f.write(js_payload)
print(f"TOTAL BLENDER ELSA MESHES: {len(exported)} parts, {total_v} verts, {total_t} tris, payload={len(js_payload)} bytes")

# ---------------------------------------------------------------------------
# 6. Assemble Complete Posed Elsa 3-View Turnaround (With Straight-On 0° Face Close-Up!) & Render!
# ---------------------------------------------------------------------------
def build_assembled_elsa(prefix, loc_bl, rot_z=0.0, scale=1.0, with_tiara=False):
    root = bpy.data.objects.new(prefix + "_Root", None)
    scene.collection.objects.link(root)
    root.location = Vector(loc_bl)
    root.rotation_euler = Euler((0, 0, rot_z), 'XYZ')
    root.scale = Vector((scale, scale, scale))

    def dup(part_name, local_gl, rot_gl=(0, 0, 0), scl_gl=(1, 1, 1)):
        src_obj = PARTS[part_name][0]
        o = bpy.data.objects.new(f"{prefix}_{part_name}", src_obj.data)
        scene.collection.objects.link(o)
        o.parent = root
        o.location = gl_to_bl(*local_gl)
        o.rotation_euler = Euler((rot_gl[0], -rot_gl[2], rot_gl[1]), 'XYZ')
        o.scale = Vector((scl_gl[0], scl_gl[2], scl_gl[1]))
        return o

    dup("elsaHead",        (0, HEAD_Y, 0))
    dup("elsaHairCrown",   (0, HEAD_Y, 0))
    dup("elsaBraid",       (0, HEAD_Y, 0))
    dup("elsaBraidFlakes", (0, HEAD_Y, 0))
    dup("elsaClips",       (0, HEAD_Y, 0))
    if with_tiara:
        dup("elsaTiara",   (0, HEAD_Y, 0))
    dup("elsaCorset",      (0, 0, 0))
    dup("elsaSheerYoke",   (0, 0, 0))
    dup("elsaNeck",        (0, 0, 0))
    dup("elsaSkirt",       (0, 0.94, 0))
    dup("elsaCape",        (0, 1.38, -0.11), rot_gl=(0.10, 0, 0))
    dup("elsaCapeFlakes",  (0, 1.38, -0.11), rot_gl=(0.10, 0, 0))
    dup("elsaSleeve", ( 0.195, 1.42, 0), rot_gl=(-0.18, 0,  0.20), scl_gl=( 1, 1, 1))
    dup("elsaHand",   ( 0.195, 1.42, 0), rot_gl=(-0.18, 0,  0.20), scl_gl=( 1, 1, 1))
    dup("elsaSleeve", (-0.195, 1.42, 0), rot_gl=(-0.14, 0, -0.20), scl_gl=(-1, 1, 1))
    dup("elsaHand",   (-0.195, 1.42, 0), rot_gl=(-0.14, 0, -0.20), scl_gl=(-1, 1, 1))
    for sx in (-0.105, 0.105):
        dup("elsaThigh", (sx, 0.88, 0))
        dup("elsaCalf",  (sx, 0.46, 0))
        dup("elsaShoe",  (sx, 0.46, 0))
    return root

for _n, (obj, _p) in PARTS.items():
    obj.hide_render = True
    obj.hide_viewport = True

# 4-View Turnaround Sheet: Full-Body 3/4 | Left Side Profile (-90°) | Back-Right 3/4 (+135°) | Front Close-Up (+6°)!
build_assembled_elsa("Full34",   (-2.05,  0.00,  0.00), rot_z=math.radians(-18), scale=0.95, with_tiara=False)
build_assembled_elsa("ProfL90",  (-0.68, -0.35, -2.02), rot_z=math.radians(-90), scale=1.92, with_tiara=False)
build_assembled_elsa("Back135",  ( 0.62, -0.35, -2.02), rot_z=math.radians(135), scale=1.92, with_tiara=False)
build_assembled_elsa("Front0",   ( 1.98, -0.45, -2.42), rot_z=math.radians(  6), scale=2.14, with_tiara=False)

bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
print("SAVED .blend:", BLEND_PATH)

bpy.ops.mesh.primitive_plane_add(size=24.0, location=(0, 1.0, 0.0))
floor = bpy.context.active_object
floor.data.materials.append(make_material("StudioIce", (0.14, 0.30, 0.56, 1.0), roughness=0.24, coat=0.5))

world = bpy.data.worlds.new("FrozenStudioWorld")
scene.world = world
world.use_nodes = True
bg_node = world.node_tree.nodes.get("Background")
bg_node.inputs[0].default_value = (0.10, 0.24, 0.48, 1.0)
bg_node.inputs[1].default_value = 0.72

def add_area_light(name, loc, rot_deg, energy, size, color):
    ldata = bpy.data.lights.new(name=name, type='AREA')
    ldata.energy = energy; ldata.size = size; ldata.color = color
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    scene.collection.objects.link(lobj)
    lobj.location = Vector(loc)
    lobj.rotation_euler = Euler([math.radians(a) for a in rot_deg], 'XYZ')

add_area_light("KeyLight",  ( 2.4, -5.4, 3.2), (66, 0,  24), 480, 3.4, (1.0, 0.98, 0.96))
add_area_light("FillLight", (-3.4, -4.6, 2.0), (76, 0, -38), 300, 4.0, (0.88, 0.92, 1.0))
add_area_light("RimLight",  ( 0.0,  3.8, 3.6), (-52, 0, 180), 440, 3.4, (0.58, 0.92, 1.0))

cam_data = bpy.data.cameras.new("StudioCam")
cam_data.lens = 58
cam_obj = bpy.data.objects.new("StudioCam", cam_data)
scene.collection.objects.link(cam_obj)
cam_obj.location = Vector((0.02, -9.80, 1.28))
cam_obj.rotation_euler = Euler((math.radians(89.5), 0, 0), 'XYZ')
scene.camera = cam_obj

scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 36
scene.cycles.use_denoising = False
scene.render.resolution_x = 1440
scene.render.resolution_y = 640
scene.render.resolution_percentage = 100
scene.render.filepath = PREVIEW_PATH
scene.render.image_settings.file_format = 'PNG'

bpy.ops.render.render(write_still=True)
print("RENDERED BLENDER PREVIEW:", PREVIEW_PATH)
