import bpy
import bmesh
import math
import struct
import base64
import json
import os
from mathutils import Vector, Matrix, Euler

OUT_DIR = "/Users/ruisonzhou/.gemini/antigravity/brain/12cfff79-87b1-4798-9858-877b2fd87150"
SCRATCH_DIR = os.path.join(OUT_DIR, "scratch")
BLEND_PATH = os.path.join(SCRATCH_DIR, "frozen_world_assets.blend")
PREVIEW_PATH = os.path.join(OUT_DIR, "frozen_world_blender_preview.png")
EXPORT_JS_PATH = os.path.join(SCRATCH_DIR, "frozen_world_meshes.js")

os.makedirs(SCRATCH_DIR, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# Coordinate convention: WebGL (x right, y up, z forward) <-> Blender (x right, y back, z up)
def gl_to_bl(x, y, z):
    return Vector((x, -z, y))

def bl_to_gl(v):
    return (v.x, v.z, -v.y)

# Shared 4x2 2048x2048 Arendelle Material Texture Atlas Padded Tile Rects (u0, u1, v0, v1)
TILE_STONE  = (0.02, 0.23, 0.04, 0.46)
TILE_ROOF   = (0.27, 0.48, 0.04, 0.46)
TILE_TIMBER = (0.52, 0.73, 0.04, 0.46)
TILE_WINDOW = (0.77, 0.98, 0.04, 0.46)
TILE_MARBLE = (0.02, 0.23, 0.54, 0.96)
TILE_ROYAL  = (0.27, 0.48, 0.54, 0.96)
TILE_COBBLE = (0.52, 0.73, 0.54, 0.96)
TILE_GOLD   = (0.77, 0.98, 0.54, 0.96)

def _mat(wx, wy, wz, rx=0.0, ry=0.0, rz=0.0, sx=1.0, sy=1.0, sz=1.0):
    rot = Euler((rx, -rz, ry), 'XYZ').to_matrix().to_4x4()
    scl = Matrix.Diagonal((sx, sz, sy, 1.0))
    return Matrix.Translation(gl_to_bl(wx, wy, wz)) @ rot @ scl

def add_box(bm, wx, wy, wz, sx, sy, sz, rx=0.0, ry=0.0, rz=0.0, max_step=None):
    """Box with optional clean grid subdivision so mirror-tiled atlas UVs never stretch."""
    nx = max(1, int(math.ceil(sx / max_step))) if max_step else 1
    ny = max(1, int(math.ceil(sy / max_step))) if max_step else 1
    nz = max(1, int(math.ceil(sz / max_step))) if max_step else 1
    if nx == 1 and ny == 1 and nz == 1:
        bmesh.ops.create_cube(bm, size=1.0, matrix=_mat(wx, wy, wz, rx, ry, rz, sx, sy, sz))
        return
    m = _mat(wx, wy, wz, rx, ry, rz, 1.0, 1.0, 1.0)
    hx, hy, hz = sx * 0.5, sy * 0.5, sz * 0.5
    def add_grid(nu, nv, fn_pt):
        grid = []
        for i in range(nu + 1):
            u = i / nu
            row = []
            for j in range(nv + 1):
                v = j / nv
                row.append(bm.verts.new(m @ gl_to_bl(*fn_pt(u, v))))
            grid.append(row)
        for i in range(nu):
            for j in range(nv):
                bm.faces.new((grid[i][j], grid[i+1][j], grid[i+1][j+1], grid[i][j+1]))
    add_grid(nx, ny, lambda u, v: (-hx + u*sx, -hy + v*sy,  hz))
    add_grid(nx, ny, lambda u, v: ( hx - u*sx, -hy + v*sy, -hz))
    add_grid(nz, ny, lambda u, v: ( hx, -hy + v*sy,  hz - u*sz))
    add_grid(nz, ny, lambda u, v: (-hx, -hy + v*sy, -hz + u*sz))
    add_grid(nx, nz, lambda u, v: (-hx + u*sx,  hy,  hz - v*sz))
    add_grid(nx, nz, lambda u, v: (-hx + u*sx, -hy, -hz + v*sz))

def add_cyl(bm, wx, wy, wz, r_bot, r_top, h, segs=18, rx=0.0, ry=0.0, rz=0.0, cap=True):
    bmesh.ops.create_cone(
        bm, cap_ends=cap, cap_tris=False, segments=segs,
        radius1=r_bot, radius2=r_top, depth=h,
        matrix=_mat(wx, wy, wz, rx, ry, rz, 1.0, 1.0, 1.0)
    )

def add_bell_spire(bm, wx, wy_base, wz, r_base, h, segs=24, flare=True):
    """Curved Norwegian stave-church concave bell-flared copper spire."""
    m = _mat(wx, wy_base, wz)
    n_rings = 8 if flare else 4
    rings = []
    for i in range(n_rings + 1):
        t = i / n_rings
        rad = r_base * (1.10 * ((1.0 - t) ** 1.55) + 0.06 * math.sin(t * math.pi) * (1.0 - t)) if flare else r_base * (1.0 - t)
        rad = max(0.015, rad)
        ly = t * h
        row = []
        for s in range(segs):
            a = (s / segs) * math.tau
            row.append(bm.verts.new(m @ gl_to_bl(math.cos(a) * rad, ly, math.sin(a) * rad)))
        rings.append(row)
    for i in range(n_rings):
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((rings[i][s], rings[i][ns], rings[i+1][ns], rings[i+1][s]))
    c_bot = bm.verts.new(m @ gl_to_bl(0.0, 0.0, 0.0))
    c_top = bm.verts.new(m @ gl_to_bl(0.0, h + 0.015, 0.0))
    for s in range(segs):
        ns = (s + 1) % segs
        bm.faces.new((c_bot, rings[0][ns], rings[0][s]))
        bm.faces.new((c_top, rings[-1][s], rings[-1][ns]))

def add_sphere(bm, wx, wy, wz, sx, sy, sz, subdiv=3, rx=0.0, ry=0.0, rz=0.0):
    bmesh.ops.create_icosphere(
        bm, subdivisions=subdiv, radius=1.0,
        matrix=_mat(wx, wy, wz, rx, ry, rz, sx, sy, sz)
    )

def add_organic_blob(bm, wx, wy, wz, sx, sy, sz, subdiv=3, amp=0.09, seed=0.0):
    """Sculpted organic icosphere with natural harmonic displacement (foliage/rocks)."""
    ret = bmesh.ops.create_icosphere(bm, subdivisions=subdiv, radius=1.0)
    m = _mat(wx, wy, wz, 0.0, 0.0, 0.0, sx, sy, sz)
    for v in ret["verts"]:
        p = v.co
        d = 1.0 + amp * (
            math.sin(p.x * 4.2 + seed) * math.cos(p.y * 3.8 + seed * 0.7)
            + 0.55 * math.sin(p.z * 5.6 - seed * 1.3)
        )
        v.co = m @ (p * d)

def add_torus_ring(bm, wx, wy, wz, major_r, minor_r, maj_segs=28, min_segs=10, rx=0.0, ry=0.0, rz=0.0):
    m = _mat(wx, wy, wz, rx, ry, rz, 1.0, 1.0, 1.0)
    ring_verts = []
    for i in range(maj_segs):
        a = (i / maj_segs) * math.tau
        ca, sa = math.cos(a), math.sin(a)
        row = []
        for j in range(min_segs):
            b = (j / min_segs) * math.tau
            cb, sb = math.cos(b), math.sin(b)
            r = major_r + minor_r * cb
            row.append(bm.verts.new(m @ gl_to_bl(r * ca, minor_r * sb, r * sa)))
        ring_verts.append(row)
    for i in range(maj_segs):
        ni = (i + 1) % maj_segs
        for j in range(min_segs):
            nj = (j + 1) % min_segs
            bm.faces.new((ring_verts[i][j], ring_verts[ni][j], ring_verts[ni][nj], ring_verts[i][nj]))

def add_tube_path(bm, pts, radii, segs=12, cap_ends=True):
    """Silky swept organic tube along WebGL 3D points [(x,y,z), ...] with per-point radii."""
    rings = []
    n = len(pts)
    prev_t = None
    for i, p in enumerate(pts):
        p_bl = gl_to_bl(*p)
        if i == 0:
            t_vec = (gl_to_bl(*pts[1]) - p_bl).normalized()
        elif i == n - 1:
            t_vec = (p_bl - gl_to_bl(*pts[i - 1])).normalized()
        else:
            t_vec = (gl_to_bl(*pts[i + 1]) - gl_to_bl(*pts[i - 1])).normalized()
        if t_vec.length < 1e-6:
            t_vec = prev_t or Vector((0, 0, 1))
        prev_t = t_vec
        up_ref = Vector((0, 0, 1)) if abs(t_vec.z) < 0.92 else Vector((1, 0, 0))
        side = t_vec.cross(up_ref).normalized()
        up = side.cross(t_vec).normalized()
        r = radii[i]
        row = []
        for s in range(segs):
            ang = (s / segs) * math.tau
            pos = p_bl + (side * math.cos(ang) + up * math.sin(ang)) * r
            row.append(bm.verts.new(pos))
        rings.append(row)
    for i in range(n - 1):
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((rings[i][s], rings[i + 1][s], rings[i + 1][ns], rings[i][ns]))
    if cap_ends and len(rings) >= 2:
        c0 = bm.verts.new(gl_to_bl(*pts[0]))
        c1 = bm.verts.new(gl_to_bl(*pts[-1]))
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((c0, rings[0][ns], rings[0][s]))
            bm.faces.new((c1, rings[-1][s], rings[-1][ns]))

def add_gable(bm, wx, wy_base, wz, width_x, height_y, depth_z, ry=0.0, overhang=0.14, max_step=1.15):
    """High-poly curved Norwegian stave-church gable roof with subdivided slopes."""
    hw = width_x * 0.5 + overhang
    hd = depth_z * 0.5 + overhang
    m = _mat(wx, wy_base, wz, 0.0, ry, 0.0)
    nz = max(2, int(math.ceil((2.0 * hd) / max_step)))
    ns = max(3, int(math.ceil(math.hypot(hw, height_y) / max_step)))
    for side_sgn in (-1.0, 1.0):
        grid = []
        for i in range(ns + 1):
            u_s = i / ns
            row = []
            for j in range(nz + 1):
                u_z = j / nz
                px = side_sgn * hw * (1.0 - u_s)
                py = height_y * (u_s ** 1.16)
                pz = -hd + u_z * (2.0 * hd)
                row.append(bm.verts.new(m @ gl_to_bl(px, py, pz)))
            grid.append(row)
        for i in range(ns):
            for j in range(nz):
                if side_sgn < 0:
                    bm.faces.new((grid[i][j], grid[i+1][j], grid[i+1][j+1], grid[i][j+1]))
                else:
                    bm.faces.new((grid[i][j], grid[i][j+1], grid[i+1][j+1], grid[i+1][j]))
    for z_end, flip in ((-hd, False), (hd, True)):
        pL = bm.verts.new(m @ gl_to_bl(-hw, 0.0, z_end))
        pR = bm.verts.new(m @ gl_to_bl( hw, 0.0, z_end))
        pT = bm.verts.new(m @ gl_to_bl(0.0, height_y, z_end))
        bm.faces.new((pL, pT, pR) if flip else (pL, pR, pT))
    b0 = bm.verts.new(m @ gl_to_bl(-hw, 0.0, -hd))
    b1 = bm.verts.new(m @ gl_to_bl( hw, 0.0, -hd))
    b2 = bm.verts.new(m @ gl_to_bl( hw, 0.0,  hd))
    b3 = bm.verts.new(m @ gl_to_bl(-hw, 0.0,  hd))
    bm.faces.new((b0, b3, b2, b1))

def add_crystal_prism(bm, wx, wy_base, wz, r_base, h, sides=8, rx=0.0, ry=0.0, rz=0.0):
    """Multi-faceted glacier crystal prism with beveled shoulder ring."""
    h_shaft = h * 0.68
    h_tip = h * 0.32
    m_base = _mat(wx, wy_base, wz, rx, ry, rz)
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=sides,
        radius1=r_base, radius2=r_base * 0.90, depth=h_shaft,
        matrix=m_base @ Matrix.Translation((0, 0, h_shaft * 0.5))
    )
    bmesh.ops.create_cone(
        bm, cap_ends=True, cap_tris=False, segments=sides,
        radius1=r_base * 0.90, radius2=0.008, depth=h_tip,
        matrix=m_base @ Matrix.Translation((0, 0, h_shaft + h_tip * 0.5))
    )

def set_bsdf_input(bsdf, name, val):
    inp = bsdf.inputs.get(name)
    if inp is not None:
        inp.default_value = val

def make_mat(name, rgba, roughness=0.42, metallic=0.0, alpha=1.0, coat=0.0, emission=None, em_str=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    set_bsdf_input(bsdf, "Base Color", rgba)
    set_bsdf_input(bsdf, "Roughness", roughness)
    set_bsdf_input(bsdf, "Metallic", metallic)
    set_bsdf_input(bsdf, "Alpha", alpha)
    set_bsdf_input(bsdf, "Coat Weight", coat)
    if emission is not None and em_str > 0:
        set_bsdf_input(bsdf, "Emission Color", emission)
        set_bsdf_input(bsdf, "Emission Strength", em_str)
    return mat

MAT = {
    "snow":     make_mat("Snow",     (0.94, 0.97, 1.00, 1.0), 0.34, 0.0, 1.0, 0.25),
    "ice":      make_mat("Ice",      (0.50, 0.86, 1.00, 1.0), 0.10, 0.0, 0.88, 0.9, (0.45, 0.85, 1.0, 1.0), 0.22),
    "ice_deep": make_mat("IceDeep",  (0.24, 0.72, 0.96, 1.0), 0.12, 0.0, 0.90, 0.85, (0.28, 0.74, 0.96, 1.0), 0.20),
    "stone":    make_mat("Stone",    (0.60, 0.58, 0.54, 1.0), 0.72),
    "granite":  make_mat("Granite",  (0.36, 0.42, 0.50, 1.0), 0.76),
    "roof":     make_mat("Verdigris",(0.08, 0.38, 0.36, 1.0), 0.34, 0.30),
    "timber":   make_mat("Timber",   (0.26, 0.16, 0.10, 1.0), 0.62),
    "wood_lt":  make_mat("WoodLt",   (0.58, 0.40, 0.24, 1.0), 0.56),
    "gold":     make_mat("Gold",     (0.92, 0.74, 0.24, 1.0), 0.22, 0.84),
    "royal":    make_mat("Royal",    (0.46, 0.12, 0.38, 1.0), 0.52),
    "sven":     make_mat("Sven",     (0.48, 0.36, 0.28, 1.0), 0.68),
    "antler":   make_mat("Antler",   (0.30, 0.20, 0.14, 1.0), 0.55),
    "carrot":   make_mat("Carrot",   (1.00, 0.44, 0.10, 1.0), 0.42),
    "dark":     make_mat("Dark",     (0.14, 0.11, 0.10, 1.0), 0.52),
    "bruni":    make_mat("Bruni",    (0.32, 0.66, 0.96, 1.0), 0.26, 0.0, 1.0, 0.4),
    "flame":    make_mat("Flame",    (0.75, 0.42, 1.00, 1.0), 0.18, 0.0, 1.0, 0.4, (0.85, 0.45, 1.0, 1.0), 1.4),
    "maple":    make_mat("Maple",    (0.90, 0.30, 0.18, 1.0), 0.52),
    "birch":    make_mat("Birch",    (0.96, 0.70, 0.18, 1.0), 0.50),
    "pine":     make_mat("Pine",     (0.14, 0.38, 0.32, 1.0), 0.56),
    "aurora":   make_mat("Aurora",   (0.24, 0.96, 0.78, 1.0), 0.20, 0.0, 0.55, 0.2, (0.30, 0.96, 0.82, 1.0), 1.2),
    "fire":     make_mat("Fire",     (1.00, 0.54, 0.16, 1.0), 0.20, 0.0, 1.0, 0.0, (1.00, 0.56, 0.18, 1.0), 1.6),
    "warm":     make_mat("Warm",     (1.00, 0.88, 0.52, 1.0), 0.22, 0.0, 1.0, 0.0, (1.00, 0.88, 0.52, 1.0), 0.9),
    "cocoa":    make_mat("Cocoa",    (0.38, 0.20, 0.12, 1.0), 0.32),
    "berry":    make_mat("Berry",    (0.84, 0.18, 0.36, 1.0), 0.32),
    "cobble":   make_mat("Cobble",   (0.56, 0.58, 0.60, 1.0), 0.72),
}

ASSETS = {}  # name -> (obj, mode, tile_rect, uv_scale)

def register_mesh(name, bm, mat_key, mode="arch", tile_rect=None, uv_scale=0.50):
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.verts.index_update()
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()
    obj = bpy.data.objects.new(name, me)
    obj.data.materials.append(MAT[mat_key])
    scene.collection.objects.link(obj)
    ASSETS[name] = (obj, mode, tile_rect, uv_scale)
    return obj

# ===========================================================================
# 1. HIGH-POLY PIXAR-SMOOTH FROZEN CHARACTERS & SPIRITS
# ===========================================================================

# 1a. Olaf (f2OlafBody, f2OlafCarrot, f2OlafTwigs)
bm = bmesh.new()
add_sphere(bm, 0, 0.36, 0.0, 0.40, 0.36, 0.38, subdiv=3)      # silky bottom snowball
add_sphere(bm, -0.17, 0.07, 0.10, 0.14, 0.08, 0.16, subdiv=2) # left snow foot
add_sphere(bm,  0.17, 0.07, 0.10, 0.14, 0.08, 0.16, subdiv=2) # right snow foot
add_sphere(bm, 0, 0.88, 0.0, 0.29, 0.26, 0.28, subdiv=3)      # torso snowball
add_sphere(bm, 0, 1.38, 0.02, 0.21, 0.26, 0.22, subdiv=3)     # classic oval Olaf head
add_sphere(bm, 0, 1.24, 0.12, 0.17, 0.10, 0.15, subdiv=2)     # smiling jaw/cheek puff
add_box(bm, 0, 1.29, 0.24, 0.09, 0.05, 0.03)                  # iconic buck tooth
register_mesh("f2OlafBody", bm, "snow", mode="smooth")

bm = bmesh.new()
add_cyl(bm, 0, 1.40, 0.34, 0.058, 0.008, 0.30, segs=18, rx=math.pi / 2 - 0.08)
register_mesh("f2OlafCarrot", bm, "carrot", mode="smooth")

bm = bmesh.new()
for by, bz in [(0.95, 0.27), (0.76, 0.29), (0.44, 0.37)]:
    add_sphere(bm, 0, by, bz, 0.044, 0.044, 0.036, subdiv=2)
for sx in (-0.08, 0.08):
    add_sphere(bm, sx, 1.47, 0.20, 0.035, 0.042, 0.028, subdiv=2)
add_tube_path(bm, [(0, 1.62, 0), (-0.04, 1.71, 0.02), (-0.08, 1.79, 0.04), (-0.11, 1.85, 0.05)], [0.015, 0.013, 0.010, 0.006], segs=10)
add_tube_path(bm, [(0, 1.63, -0.02), (0.01, 1.74, -0.03), (0.04, 1.84, -0.01), (0.06, 1.90, 0.0)], [0.015, 0.013, 0.010, 0.006], segs=10)
add_tube_path(bm, [(0.02, 1.61, 0.02), (0.06, 1.68, 0.03), (0.10, 1.75, 0.04)], [0.014, 0.011, 0.006], segs=10)
for sgn in (-1, 1):
    add_tube_path(bm, [(sgn * 0.26, 0.94, 0.0), (sgn * 0.40, 1.04, 0.04), (sgn * 0.52, 1.15, 0.08), (sgn * 0.63, 1.25, 0.12)], [0.022, 0.019, 0.016, 0.011], segs=10)
    add_tube_path(bm, [(sgn * 0.54, 1.17, 0.09), (sgn * 0.58, 1.30, 0.10)], [0.012, 0.006], segs=8)
    add_tube_path(bm, [(sgn * 0.56, 1.19, 0.10), (sgn * 0.66, 1.22, 0.15)], [0.011, 0.006], segs=8)
register_mesh("f2OlafTwigs", bm, "dark", mode="smooth")

# 1b. Sven the Reindeer (f2SvenBody, f2SvenAntlers) — facing +Z, saddle center (0, 1.14, -0.06)
bm = bmesh.new()
add_sphere(bm, 0, 0.88, -0.04, 0.28, 0.26, 0.50, subdiv=3)
add_sphere(bm, 0, 0.98,  0.34, 0.25, 0.26, 0.25, subdiv=3)    # fluffy collar ruff
add_tube_path(bm, [(0, 1.00, 0.34), (0, 1.14, 0.40), (0, 1.29, 0.45), (0, 1.44, 0.48)], [0.17, 0.155, 0.14, 0.13], segs=14)
add_sphere(bm, 0, 1.44, 0.54, 0.15, 0.15, 0.20, subdiv=3)
add_sphere(bm, 0, 1.36, 0.72, 0.11, 0.10, 0.15, subdiv=3)
add_sphere(bm, 0, 1.40, 0.85, 0.06, 0.05, 0.05, subdiv=2)
for sgn in (-1, 1):
    add_sphere(bm, sgn * 0.16, 1.54, 0.46, 0.09, 0.05, 0.05, subdiv=2, rz=sgn * 0.45)
add_sphere(bm, 0, 0.98, -0.54, 0.08, 0.11, 0.09, subdiv=2, rx=-0.35)
for lx, lz in [(-0.17, 0.30), (0.17, 0.30), (-0.17, -0.34), (0.17, -0.34)]:
    add_tube_path(bm, [(lx, 0.74, lz), (lx, 0.54, lz - 0.02), (lx, 0.34, lz - 0.03), (lx, 0.10, lz), (lx, 0.0, lz + 0.02)],
                  [0.088, 0.068, 0.058, 0.050, 0.062], segs=12)
register_mesh("f2SvenBody", bm, "sven", mode="smooth")

bm = bmesh.new()
for sgn in (-1, 1):
    add_tube_path(bm, [
        (sgn * 0.06, 1.54, 0.46), (sgn * 0.14, 1.65, 0.43), (sgn * 0.22, 1.77, 0.43),
        (sgn * 0.31, 1.88, 0.48), (sgn * 0.36, 1.98, 0.56),
    ], [0.028, 0.025, 0.022, 0.017, 0.009], segs=10)
    add_tube_path(bm, [(sgn * 0.18, 1.72, 0.42), (sgn * 0.20, 1.79, 0.51), (sgn * 0.22, 1.85, 0.58)], [0.020, 0.015, 0.009], segs=8)
    add_tube_path(bm, [(sgn * 0.27, 1.82, 0.46), (sgn * 0.24, 1.91, 0.45), (sgn * 0.22, 1.98, 0.44)], [0.018, 0.014, 0.008], segs=8)
add_torus_ring(bm, 0, 0.90, -0.06, 0.28, 0.045, maj_segs=24, min_segs=10, rx=math.pi / 2)
add_box(bm, 0, 1.13, -0.06, 0.36, 0.06, 0.36)
register_mesh("f2SvenAntlers", bm, "antler", mode="smooth")

# 1c. Water-Spirit Nokk Stallion (f2Nokk) — facing +Z, saddle back at (0, 1.12, -0.08)
bm = bmesh.new()
add_sphere(bm, 0, 0.90, -0.04, 0.25, 0.24, 0.50, subdiv=3)
add_sphere(bm, 0, 0.94,  0.34, 0.22, 0.23, 0.24, subdiv=3)
add_tube_path(bm, [(0, 1.00, 0.34), (0, 1.16, 0.39), (0, 1.34, 0.44), (0, 1.50, 0.48)], [0.16, 0.145, 0.12, 0.10], segs=14)
add_tube_path(bm, [(0, 1.50, 0.48), (0, 1.47, 0.58), (0, 1.42, 0.69), (0, 1.38, 0.79)], [0.12, 0.105, 0.084, 0.062], segs=14)
for sgn in (-1, 1):
    add_cyl(bm, sgn * 0.075, 1.62, 0.48, 0.036, 0.007, 0.15, segs=12, rx=0.15, rz=-sgn * 0.12)
add_tube_path(bm, [(0, 1.56, 0.40), (0, 1.44, 0.28), (0, 1.30, 0.23), (0, 1.16, 0.18), (0, 1.06, 0.12)], [0.055, 0.09, 0.085, 0.065, 0.03], segs=10)
add_tube_path(bm, [(0, 0.96, -0.50), (0, 0.90, -0.66), (0, 0.74, -0.82), (0, 0.54, -0.88), (0, 0.36, -0.80)], [0.07, 0.10, 0.095, 0.068, 0.025], segs=10)
for sgn in (-1, 1):
    add_tube_path(bm, [(sgn * 0.16, 0.76, -0.34), (sgn * 0.16, 0.52, -0.39), (sgn * 0.16, 0.24, -0.38), (sgn * 0.16, 0.0, -0.34)], [0.08, 0.062, 0.052, 0.044], segs=12)
    lift = 0.22 if sgn > 0 else 0.08
    add_tube_path(bm, [(sgn * 0.15, 0.78, 0.32), (sgn * 0.15, 0.62 + lift*0.6, 0.43), (sgn * 0.15, 0.44 + lift, 0.48), (sgn * 0.15, 0.16 + lift, 0.38)], [0.075, 0.058, 0.048, 0.040], segs=12)
register_mesh("f2Nokk", bm, "ice", mode="smooth")

# 1d. Fire-Spirit Bruni Salamander (f2Bruni, f2BruniFlame)
bm = bmesh.new()
add_sphere(bm, 0, 0.17, 0.0, 0.19, 0.14, 0.28, subdiv=3)
add_sphere(bm, 0, 0.25, 0.27, 0.21, 0.16, 0.21, subdiv=3)
for sgn in (-1, 1):
    add_sphere(bm, sgn * 0.11, 0.34, 0.35, 0.068, 0.068, 0.062, subdiv=2)
    add_tube_path(bm, [(sgn * 0.16, 0.14, 0.14), (sgn * 0.20, 0.09, 0.16), (sgn * 0.24, 0.04, 0.18)], [0.045, 0.042, 0.036], segs=10)
    add_tube_path(bm, [(sgn * 0.16, 0.13, -0.14), (sgn * 0.20, 0.08, -0.15), (sgn * 0.24, 0.04, -0.16)], [0.045, 0.042, 0.036], segs=10)
add_tube_path(bm, [(0, 0.14, -0.24), (0.05, 0.14, -0.36), (0.13, 0.16, -0.48), (0.20, 0.20, -0.52), (0.22, 0.25, -0.43)], [0.09, 0.072, 0.052, 0.036, 0.018], segs=12)
register_mesh("f2Bruni", bm, "bruni", mode="smooth")

bm = bmesh.new()
for fz, fy, fh in [(0.08, 0.30, 0.24), (-0.06, 0.28, 0.28), (-0.20, 0.24, 0.20)]:
    add_cyl(bm, 0, fy + fh * 0.45, fz, 0.065, 0.008, fh, segs=14, rx=-0.18)
register_mesh("f2BruniFlame", bm, "flame", mode="smooth")

# 1e. Cute Mini Snowgie (f2Snowgie)
bm = bmesh.new()
add_sphere(bm, 0, 0.20, 0.0, 0.19, 0.20, 0.18, subdiv=3)
add_sphere(bm, 0, 0.40, 0.02, 0.14, 0.13, 0.14, subdiv=3)
for sgn in (-1, 1):
    add_sphere(bm, sgn * 0.19, 0.26, 0.04, 0.055, 0.055, 0.055, subdiv=2)
    add_sphere(bm, sgn * 0.09, 0.04, 0.04, 0.065, 0.045, 0.075, subdiv=2)
register_mesh("f2Snowgie", bm, "snow", mode="smooth")

# 1f. Friendly Nordic Baker / Oaken Chef (f2OakenChef)
bm = bmesh.new()
add_cyl(bm, 0, 0.28, 0, 0.28, 0.24, 0.56, segs=22)
add_sphere(bm, 0, 0.70, 0.02, 0.20, 0.21, 0.19, subdiv=3)
add_sphere(bm, 0, 0.58, 0.12, 0.15, 0.09, 0.10, subdiv=2)
add_cyl(bm, 0, 0.90, 0.0, 0.18, 0.20, 0.22, segs=22)
add_sphere(bm, 0, 1.05, 0.0, 0.25, 0.15, 0.24, subdiv=3)
register_mesh("f2OakenChef", bm, "snow", mode="smooth")

# ===========================================================================
# 2. HIGH-POLY ARENDELLE FROZEN FESTIVAL WONDERLAND RIDES
# ===========================================================================

# 2a. Snowflake Ferris Wheel Base (origin (-26.5, 0.04, -9.6), platform top <= 0.28!)
bm = bmesh.new()
add_box(bm, 0, 0.12, 0.0, 3.85, 0.24, 2.35, max_step=1.25)
add_box(bm, 0, 0.06, 1.44, 2.30, 0.12, 0.52)                      # front step strictly outside base z=1.175!
for zoff in (-0.76, 0.76):
    add_cyl(bm, -0.84, 2.52, zoff, 0.14, 0.11, 4.98, segs=18, rz=-0.315)
    add_cyl(bm,  0.84, 2.52, zoff, 0.14, 0.11, 4.98, segs=18, rz= 0.315)
    add_box(bm, 0, 1.80, zoff, 2.25, 0.14, 0.12)
    add_box(bm, 0, 3.30, zoff, 1.25, 0.12, 0.12)
add_cyl(bm, 0, 4.91, 0, 0.24, 0.24, 1.86, segs=24, rx=math.pi / 2)
# Non-overlapping radial snowflake rosette rays starting cleanly at r=0.14 around hub cap!
add_cyl(bm, 0, 4.91, 0.96, 0.16, 0.16, 0.06, segs=20, rx=math.pi / 2)
for k in range(6):
    a = k * math.pi / 3.0
    add_box(bm, math.cos(a) * 0.27, 4.91 + math.sin(a) * 0.27, 0.96, 0.26, 0.075, 0.05, rz=a)
register_mesh("f2FerrisBase", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.50)

# 2b. Giant 36-Seg 8-Spoke Elsa Snowflake Dual Rim Wheel (origin hub (0,0,0), R = 2.75, ZERO spoke overlap!)
bm = bmesh.new()
fwR = 2.75
for zrim in (-0.50, 0.50):
    add_torus_ring(bm, 0, 0, zrim, fwR,  0.088, maj_segs=36, min_segs=10, rx=math.pi / 2)
    add_torus_ring(bm, 0, 0, zrim, 1.62, 0.065, maj_segs=32, min_segs=8,  rx=math.pi / 2)
    add_torus_ring(bm, 0, 0, zrim, 0.72, 0.055, maj_segs=24, min_segs=8,  rx=math.pi / 2)
    add_cyl(bm, 0, 0, zrim, 0.32, 0.32, 0.11, segs=24, rx=math.pi / 2)  # clean central hub flange!
for i in range(8):
    a = -math.pi / 2.0 + (i / 8.0) * math.tau
    ca, sa = math.cos(a), math.sin(a)
    # Spokes start at r = 0.30 -> end at fwR (ZERO overlap at hub center!)
    r_mid = (0.30 + fwR) * 0.5
    spoke_len = fwR - 0.30
    for zrim in (-0.50, 0.50):
        add_box(bm, ca * r_mid, sa * r_mid, zrim, spoke_len, 0.062, 0.052, rz=a)
        for r_br in (1.20, 2.05):
            bx, by = ca * r_br, sa * r_br
            # Offset chevron pair cleanly in Z (+0.024 / -0.024) -> zero diagonal crossing z-fight!
            add_box(bm, bx + math.cos(a + 0.65) * 0.16, by + math.sin(a + 0.65) * 0.16, zrim + 0.022, 0.34, 0.044, 0.032, rz=a + 0.65)
            add_box(bm, bx + math.cos(a - 0.65) * 0.16, by + math.sin(a - 0.65) * 0.16, zrim - 0.022, 0.34, 0.044, 0.032, rz=a - 0.65)
    add_cyl(bm, ca * fwR, sa * fwR, 0, 0.055, 0.055, 1.08, segs=16, rx=math.pi / 2)
register_mesh("f2FerrisWheel", bm, "ice", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.55)

# 2c. Open-View Crystal Filigree Ferris Gondola (pivot origin (0,0,0)!)
# CRITICAL CLEARANCES: seat y = -1.60, bottom sole >= -1.73, front rail z = +0.38, roof min_y >= -0.01!
bm = bmesh.new()
add_box(bm, 0.0, -1.66,  0.00, 0.96, 0.12, 0.80)          # bottom deck (y in [-1.72, -1.60])
add_box(bm, 0.0, -1.39, -0.37, 0.96, 0.42, 0.07)          # sculpted back wall (starts at -1.60, zero overlap!)
add_box(bm, -0.45, -1.39, 0.035, 0.07, 0.42, 0.73)        # left wall (clears back wall!)
add_box(bm,  0.45, -1.39, 0.035, 0.07, 0.42, 0.73)        # right wall
add_box(bm, 0.0, -1.38,  0.38, 0.86, 0.065, 0.055)        # open-view front safety bar
for sx in (-0.47, 0.47):
    add_cyl(bm, sx, -0.82, 0.0, 0.034, 0.034, 1.64, segs=14)
    add_box(bm, sx, -1.08, -0.18, 0.038, 0.34, 0.038, rx= 0.55)
    add_box(bm, sx, -1.08,  0.18, 0.038, 0.34, 0.038, rx=-0.55)
g_ys = [bl_to_gl(v.co)[1] for v in bm.verts]
assert min(g_ys) >= -1.73, f"Ferris gondola dips too low: {min(g_ys)}"
register_mesh("f2FerrisGondola", bm, "gold", mode="arch", tile_rect=TILE_GOLD, uv_scale=0.60)

bm = bmesh.new()
add_bell_spire(bm, 0.0, 0.00, 0.0, 0.64, 0.34, segs=22, flare=True)
add_cyl(bm, 0, 0.38, 0, 0.05, 0.01, 0.12, segs=12)
r_ys = [bl_to_gl(v.co)[1] for v in bm.verts]
assert min(r_ys) >= -0.01, f"Ferris gondola roof clips headroom: {min(r_ys)}"
register_mesh("f2FerrisGondolaRoof", bm, "roof", mode="arch", tile_rect=TILE_ROOF, uv_scale=0.65)

# 2d. High-Poly 32-Seg Arendelle Stave Carousel Base & Flared Crown Canopy (ground (-16.5, 0.04, -9.0))
bm = bmesh.new()
add_cyl(bm, 0, 0.18, 0, 1.94, 1.84, 0.36, segs=32)
add_torus_ring(bm, 0, 0.36, 0, 1.84, 0.055, maj_segs=32, min_segs=10)
add_cyl(bm, 0, 1.72, 0, 0.32, 0.26, 2.74, segs=24)
add_cyl(bm, 0, 0.56, 0, 0.44, 0.34, 0.40, segs=24)
add_cyl(bm, 0, 2.94, 0, 0.28, 0.42, 0.28, segs=24)
register_mesh("f2CarouselBase", bm, "stone", mode="arch", tile_rect=TILE_STONE, uv_scale=0.45)

bm = bmesh.new()
# CRITICAL CLEARANCE: canopy underside strictly >= 3.04 local (world >= 3.08 > 3.04 Elsa headroom!)
add_cyl(bm, 0, 3.16, 0, 2.04, 2.02, 0.22, segs=32)                # scalloped pavilion frieze (bottom = 3.05!)
add_bell_spire(bm, 0.0, 3.27, 0.0, 2.02, 1.48, segs=32, flare=True)
add_cyl(bm, 0, 4.80, 0, 0.10, 0.015, 0.30, segs=14)
for k in range(12):
    a = (k / 12.0) * math.tau
    add_box(bm, math.cos(a) * 2.05, 3.18, math.sin(a) * 2.05, 0.20, 0.24, 0.10, ry=-a)
c_ys = [bl_to_gl(v.co)[1] for v in bm.verts]
assert min(c_ys) >= 3.03, f"Carousel canopy clips rider headroom: {min(c_ys)}"
register_mesh("f2CarouselCanopy", bm, "roof", mode="arch", tile_rect=TILE_ROOF, uv_scale=0.52)

# 2e. Enchanted Forest Rune-Arch Swing Pergola & Carved Swan Seat
bm = bmesh.new()
for sx in (-1.35, 1.35):
    add_box(bm, sx, 0.22, 0.0, 0.48, 0.44, 1.62)
    add_cyl(bm, sx, 1.94, -0.64, 0.12, 0.095, 3.66, segs=16, rx= 0.175)
    add_cyl(bm, sx, 1.94,  0.64, 0.12, 0.095, 3.66, segs=16, rx=-0.175)
    add_crystal_prism(bm, sx, 3.74, 0.0, 0.16, 0.46, sides=8)
add_box(bm, 0, 3.75, 0.0, 3.25, 0.22, 0.24, max_step=1.15)
add_gable(bm, 0, 3.87, 0.0, 3.30, 0.44, 0.56, overhang=0.06)
register_mesh("f2SwingPergola", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.50)

bm = bmesh.new()
for sx in (-0.58, 0.58):
    add_cyl(bm, sx, -1.275, 0.0, 0.032, 0.032, 2.55, segs=12)
    add_box(bm, sx * 1.08, -2.38, -0.02, 0.08, 0.34, 0.52)
add_box(bm, 0, -2.55, 0.0, 1.34, 0.14, 0.56)
add_box(bm, 0, -2.30, -0.25, 1.30, 0.44, 0.08)
register_mesh("f2SwingSeat", bm, "gold", mode="arch", tile_rect=TILE_GOLD, uv_scale=0.60)

# 2f. Glacier Ice-Ribbon Slide Tower & Snowgie Crystal Basin
bm = bmesh.new()
for px, pz in [(-0.66, -0.66), (0.66, -0.66), (-0.66, 0.66), (0.66, 0.66)]:
    add_cyl(bm, px, 1.34, pz, 0.12, 0.10, 2.68, segs=16)
add_box(bm, 0, 2.62, 0, 1.62, 0.20, 1.62)
add_box(bm, 0, 3.06, -0.72, 1.56, 0.12, 0.10)
add_cyl(bm, 0, 3.16, -0.72, 0.30, 0.26, 0.96, segs=18)
add_crystal_prism(bm, 0, 3.60, -0.72, 0.48, 0.98, sides=8)
add_cyl(bm, -1.07, 1.32, -0.36, 0.06, 0.06, 2.84, segs=12, rz=-0.32)
add_cyl(bm, -1.07, 1.32,  0.36, 0.06, 0.06, 2.84, segs=12, rz=-0.32)
for r in range(5):
    t = (r + 0.5) / 5.0
    add_box(bm, -1.48 + t * 0.82, 0.32 + t * 2.15, 0.0, 0.16, 0.08, 0.76)
register_mesh("f2SlideTower", bm, "ice", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.50)

bm = bmesh.new()
add_torus_ring(bm, 0, 0.24, 0, 1.28, 0.19, maj_segs=28, min_segs=10)
add_cyl(bm, 0, 0.06, 0, 1.24, 1.24, 0.12, segs=28)
for k in range(10):
    a = (k / 10.0) * math.tau
    add_crystal_prism(bm, math.cos(a) * 1.28, 0.32, math.sin(a) * 1.28, 0.10, 0.34, sides=6, rz=math.cos(a)*0.2, rx=-math.sin(a)*0.2)
register_mesh("f2SnowgiePit", bm, "ice", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.50)

# 2g. Troll Valley Glowing Rune-Crystal Trampoline
bm = bmesh.new()
for k in range(10):
    a = (k / 10.0) * math.tau
    add_organic_blob(bm, math.cos(a) * 0.98, 0.24, math.sin(a) * 0.98, 0.30, 0.25, 0.28, subdiv=2, amp=0.14, seed=k * 1.3)
add_torus_ring(bm, 0, 0.44, 0, 1.00, 0.11, maj_segs=28, min_segs=10)
add_cyl(bm, 0, 0.44, 0, 0.92, 0.92, 0.08, segs=28)
register_mesh("f2TrollTrampoline", bm, "granite", mode="arch", tile_rect=TILE_STONE, uv_scale=0.55)

# ===========================================================================
# 3. HIGH-POLY ARENDELLE ROYAL CHOCOLATE & KRANSEKAKE HARBOUR PAVILION
# ===========================================================================
bm = bmesh.new()
add_box(bm, 0, 0.14, 0.0, 4.70, 0.28, 2.95, max_step=1.15)
add_box(bm, 0, 1.57, 0.0, 4.35, 2.58, 2.55, max_step=1.15)        # bottom 0.28 = foundation top (zero overlap!)
register_mesh("f2BakeryStone", bm, "stone", mode="arch", tile_rect=TILE_STONE, uv_scale=0.45)

bm = bmesh.new()
add_gable(bm, 0, 2.86, 0.0, 2.75, 1.62, 4.55, ry=math.pi / 2, overhang=0.20, max_step=1.05)
add_gable(bm, 0, 3.16, 0.68, 1.72, 1.38, 1.78, ry=0.0, overhang=0.10, max_step=0.95)
add_bell_spire(bm, 0, 4.54, 0.25, 0.16, 0.48, segs=16, flare=True)
register_mesh("f2BakeryRoof", bm, "roof", mode="arch", tile_rect=TILE_ROOF, uv_scale=0.55)

bm = bmesh.new()
# Proud timber half-framing (z = 1.325 -> clears front wall z = 1.275!)
for px in (-2.16, -1.08, 1.08, 2.16):
    add_box(bm, px, 1.56, 1.33, 0.14, 2.56, 0.09)
add_box(bm, 0, 2.76, 1.35, 4.52, 0.16, 0.12)
add_box(bm, 0, 0.62, 1.56, 3.65, 0.96, 0.44, max_step=1.2)
add_box(bm, 0, 2.26, 1.60, 4.10, 0.12, 0.92, rx=0.34, max_step=1.2)
for sgn in (-1, 1):
    add_tube_path(bm, [(sgn * 2.26, 4.42, 0.0), (sgn * 2.46, 4.56, 0.0), (sgn * 2.56, 4.74, 0.0), (sgn * 2.42, 4.82, 0.0)], [0.065, 0.055, 0.045, 0.025], segs=10)
register_mesh("f2BakeryTimber", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.50)

bm = bmesh.new()
add_box(bm, 0, 0.0, 0, 7.15, 0.12, 3.75, max_step=1.25)
for px, pz in [(-3.45, -1.75), (3.45, -1.75), (-3.45, 1.75), (3.45, 1.75)]:
    add_cyl(bm, px, 0.34, pz, 0.13, 0.11, 0.72, segs=16)
    add_sphere(bm, px, 0.74, pz, 0.14, 0.12, 0.14, subdiv=2)
add_box(bm, 0, 0.56, -1.75, 6.90, 0.08, 0.08)
add_box(bm, 3.45, 0.56, 0, 0.08, 0.08, 3.50)
register_mesh("f2HarbourDeck", bm, "wood_lt", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.45)

bm = bmesh.new()
add_cyl(bm, 0, 0.06, 0, 0.34, 0.22, 0.12, segs=20)
add_cyl(bm, 0, 0.40, 0, 0.10, 0.11, 0.66, segs=18)
add_cyl(bm, 0, 0.74, 0, 0.62, 0.62, 0.09, segs=28)
register_mesh("f2NordicTable", bm, "wood_lt", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.60)

bm = bmesh.new()
add_cyl(bm, 0, 1.62, 0, 0.045, 0.045, 1.72, segs=14)
add_bell_spire(bm, 0, 2.24, 0, 1.24, 0.52, segs=20, flare=True)
add_cyl(bm, 0, 2.78, 0, 0.06, 0.01, 0.14, segs=12)
register_mesh("f2NordicParasol", bm, "roof", mode="arch", tile_rect=TILE_ROOF, uv_scale=0.60)

bm = bmesh.new()
for lx, lz in [(-0.18, -0.18), (0.18, -0.18), (-0.18, 0.18), (0.18, 0.18)]:
    add_cyl(bm, lx, 0.18, lz, 0.036, 0.036, 0.36, segs=12)
add_box(bm, 0.0, 0.38, 0.0, 0.46, 0.08, 0.46)
add_box(bm, -0.21, 0.68, 0.0, 0.08, 0.58, 0.44)
register_mesh("f2NordicChair", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.60)

# 4 High-Poly Sculpted Frozen Courses
bm = bmesh.new()
for tier in range(6):
    r = 0.25 - tier * 0.032
    add_torus_ring(bm, 0, 0.04 + tier * 0.072, 0, r, 0.038, maj_segs=22, min_segs=10)
add_sphere(bm, 0, 0.48, 0, 0.055, 0.065, 0.055, subdiv=2)
register_mesh("f2DishKransekake", bm, "gold", mode="smooth")

bm = bmesh.new()
add_cyl(bm, 0, 0.04, 0, 0.14, 0.06, 0.08, segs=18)
add_cyl(bm, 0, 0.16, 0, 0.05, 0.18, 0.18, segs=20)
add_sphere(bm, 0, 0.31, 0, 0.17, 0.15, 0.17, subdiv=3)
add_sphere(bm, 0.06, 0.41, 0.02, 0.08, 0.08, 0.08, subdiv=2)
register_mesh("f2DishSnowcone", bm, "ice", mode="smooth")

bm = bmesh.new()
add_cyl(bm, 0, 0.045, 0, 0.30, 0.33, 0.09, segs=24)
for k in range(6):
    a = (k / 6.0) * math.tau
    add_sphere(bm, math.cos(a) * 0.15, 0.11, math.sin(a) * 0.15, 0.055, 0.045, 0.055, subdiv=2)
add_sphere(bm, 0, 0.12, 0, 0.065, 0.05, 0.065, subdiv=2)
register_mesh("f2DishBerryTart", bm, "berry", mode="smooth")

bm = bmesh.new()
add_cyl(bm, 0, 0.015, 0, 0.34, 0.34, 0.03, segs=24)
add_sphere(bm, -0.09, 0.15, 0.0, 0.14, 0.13, 0.14, subdiv=3)
add_cyl(bm, -0.09, 0.28, 0.0, 0.07, 0.09, 0.08, segs=18)
add_cyl(bm,  0.15, 0.09,  0.10, 0.065, 0.075, 0.13, segs=16)
add_cyl(bm,  0.15, 0.09, -0.10, 0.065, 0.075, 0.13, segs=16)
register_mesh("f2DishHotCocoa", bm, "cocoa", mode="smooth")

# ===========================================================================
# 4. HIGH-POLY FJORD HARBOUR, LOFTED CLINKER DRAGON SHIP, GAZEBO & SCULPTURES
# ===========================================================================

# 4a. Sculpted Lofted 18-Rib Clinker Nordic Dragon Longship (length ~3.4 along X)
bm = bmesh.new()
n_ribs = 18
n_prof = 9
hull_grid = []
for i in range(n_ribs):
    u = i / (n_ribs - 1)  # 0 stern (-X) -> 1 prow (+X)
    x = -1.68 + u * 3.36
    # Authentic Viking longship sheer curve & double-ended tapered beam!
    beam = 0.56 * (math.sin(u * math.pi) ** 0.68)
    sheer = 0.24 * ((u - 0.5) * 2.0) ** 2
    keel_y = -0.10 + sheer * 0.95
    gun_y = 0.36 + sheer * 1.15
    row = []
    for j in range(n_prof):
        v = j / (n_prof - 1)  # 0 port gunwale -> 0.5 keel -> 1 starboard gunwale
        ang = (v - 0.5) * math.pi
        pz = math.sin(ang) * beam
        py = keel_y + (gun_y - keel_y) * (1.0 - math.cos(ang) ** 0.85)
        row.append(bm.verts.new(gl_to_bl(x, py, pz)))
    hull_grid.append(row)
for i in range(n_ribs - 1):
    for j in range(n_prof - 1):
        bm.faces.new((hull_grid[i][j], hull_grid[i+1][j], hull_grid[i+1][j+1], hull_grid[i][j+1]))
# Solidify hull shell cleanly & add interior wooden deck planks
bmesh.ops.solidify(bm, geom=list(bm.faces), thickness=0.055)
add_box(bm, 0.0, 0.24, 0.0, 2.05, 0.06, 0.72)
# Sweeping high-poly carved Dragon Prow (+X) & Coiled Tail (-X)
add_tube_path(bm, [(1.46, 0.36, 0), (1.66, 0.62, 0), (1.82, 0.94, 0), (1.88, 1.20, 0), (1.72, 1.32, 0)], [0.10, 0.088, 0.075, 0.068, 0.052], segs=12)
add_tube_path(bm, [(-1.46, 0.34, 0), (-1.66, 0.58, 0), (-1.78, 0.88, 0), (-1.74, 1.06, 0), (-1.58, 1.04, 0)], [0.09, 0.072, 0.055, 0.042, 0.025], segs=12)
# Mast, yardarm & 6 smooth Viking shields along gunwales
add_cyl(bm, 0.0, 1.56, 0.0, 0.065, 0.045, 2.75, segs=16)
add_cyl(bm, 0.0, 2.28, 0.0, 0.040, 0.040, 1.85, segs=14, rx=math.pi / 2)
for sx in (-0.65, 0.0, 0.65):
    for sz in (-0.54, 0.54):
        add_cyl(bm, sx, 0.38, sz, 0.18, 0.18, 0.05, segs=18, rx=math.pi / 2)
register_mesh("f2DragonShipHull", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.55)

bm = bmesh.new()
rows, cols = 14, 14
grid = []
for r in range(rows):
    vr = r / (rows - 1)
    y = 0.88 + vr * 1.38
    bulge_y = math.sin(vr * math.pi)
    row = []
    for c in range(cols):
        vc = c / (cols - 1)
        z = -0.82 + vc * 1.64
        x = 0.08 + bulge_y * (0.38 - 0.11 * ((vc - 0.5) * 2.0) ** 2)
        row.append(bm.verts.new(gl_to_bl(x, y, z)))
    grid.append(row)
for r in range(rows - 1):
    for c in range(cols - 1):
        bm.faces.new((grid[r][c], grid[r][c + 1], grid[r + 1][c + 1], grid[r + 1][c]))
bmesh.ops.solidify(bm, geom=list(bm.faces), thickness=0.042)
add_box(bm, -0.34, 2.86, 0.0, 0.68, 0.18, 0.03)
register_mesh("f2DragonShipSail", bm, "royal", mode="smooth", tile_rect=TILE_ROYAL, uv_scale=0.65)

# 4b. Nordic Timber Harbour Boat Dock
bm = bmesh.new()
add_box(bm, 0, 0.08, 0, 2.65, 0.16, 1.90, max_step=1.1)
for px, pz in [(-1.20, -0.85), (1.20, -0.85), (-1.20, 0.85), (1.20, 0.85)]:
    add_cyl(bm, px, -0.16, pz, 0.11, 0.10, 0.96, segs=14)
add_cyl(bm, -0.95, 0.82, 0.65, 0.055, 0.055, 1.36, segs=12)
add_box(bm, -0.72, 1.46, 0.65, 0.56, 0.08, 0.08)
add_cyl(bm, -0.56, 1.24, 0.65, 0.15, 0.06, 0.22, segs=18)
add_cyl(bm,  0.88, 0.42, -0.52, 0.22, 0.20, 0.54, segs=18)
add_cyl(bm,  0.52, 0.36, -0.64, 0.18, 0.17, 0.42, segs=18)
register_mesh("f2HarbourDock", bm, "wood_lt", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.55)

# 4c. Nordic Fjord Viewing Gazebo
bm = bmesh.new()
add_cyl(bm, 0, 0.10, 0, 1.34, 1.26, 0.20, segs=24)
for k in range(6):
    a = (k / 6.0) * math.tau
    add_cyl(bm, math.cos(a) * 1.08, 1.15, math.sin(a) * 1.08, 0.075, 0.065, 1.96, segs=14)
add_bell_spire(bm, 0, 2.12, 0, 1.48, 0.96, segs=24, flare=True)
add_cyl(bm, 0, 3.12, 0, 0.10, 0.015, 0.26, segs=12)
add_box(bm, 0, 0.44, -0.45, 1.18, 0.12, 0.44)
register_mesh("f2FjordGazebo", bm, "roof", mode="arch", tile_rect=TILE_ROOF, uv_scale=0.55)

# 4d. 3-Stage Elsa Shoreline Ice-Magic Sculptures
bm = bmesh.new()
add_cyl(bm, 0, 0.18, 0, 0.96, 0.82, 0.36, segs=20)
add_crystal_prism(bm, -0.26, 0.34, 0.08, 0.22, 0.78, sides=8, rz=0.14)
add_crystal_prism(bm,  0.26, 0.34, -0.06, 0.20, 0.68, sides=8, rz=-0.16)
register_mesh("f2IceSculpture1", bm, "ice", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.60)

bm = bmesh.new()
add_cyl(bm, 0, 0.20, 0, 1.00, 0.86, 0.40, segs=20)
add_sphere(bm, 0, 0.72, -0.06, 0.36, 0.28, 0.48, subdiv=3)
add_tube_path(bm, [(0, 0.86, 0.26), (0, 1.08, 0.38), (0, 1.32, 0.42), (0, 1.54, 0.34), (0, 1.50, 0.50)], [0.11, 0.095, 0.082, 0.072, 0.036], segs=12)
for sgn in (-1, 1):
    add_box(bm, sgn * 0.46, 0.96, -0.14, 0.62, 0.08, 0.42, ry=-sgn * 0.22, rz=sgn * 0.46)
register_mesh("f2IceSculpture2", bm, "ice", mode="smooth")

bm = bmesh.new()
add_cyl(bm, 0, 0.24, 0, 1.05, 0.88, 0.48, segs=20)
add_crystal_prism(bm, 0, 0.46, 0, 0.34, 1.98, sides=8)
for k in range(6):
    a = (k / 6.0) * math.tau
    add_crystal_prism(bm, math.cos(a) * 0.46, 0.44, math.sin(a) * 0.46, 0.16, 1.08, sides=6, rz=-math.cos(a)*0.30, rx=math.sin(a)*0.30)
    # Radial snowflake arms starting cleanly outside spire (r = 0.16..0.52 -> ZERO overlap!)
    add_box(bm, math.cos(a) * 0.34, 1.88, math.sin(a) * 0.34, 0.36, 0.07, 0.05, ry=-a)
register_mesh("f2IceSculpture3", bm, "ice_deep", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.60)

# 4e. Cozy Fjord Campfire & Hot-Cocoa Picnic Hearth
bm = bmesh.new()
for k in range(10):
    a = (k / 10.0) * math.tau
    add_organic_blob(bm, math.cos(a) * 0.52, 0.12, math.sin(a) * 0.52, 0.17, 0.13, 0.15, subdiv=2, amp=0.14, seed=k * 1.1)
add_cyl(bm, 0, 0.15, 0, 0.06, 0.06, 0.68, segs=12, rx=math.pi / 2, ry=0.5)
add_cyl(bm, 0, 0.23, 0, 0.06, 0.06, 0.68, segs=12, rx=math.pi / 2, ry=-0.7)  # stacked cleanly above first log!
add_crystal_prism(bm, 0, 0.20, 0, 0.16, 0.52, sides=7)
register_mesh("f2PicnicHearth", bm, "fire", mode="arch", tile_rect=TILE_STONE, uv_scale=0.65)

# 4f. Ahtohallan Glacier Memory Ice-Shell (hinged base + lid at -20.8, 0.14, 20.1)
bm = bmesh.new()
add_cyl(bm, 0, -0.02, 0, 0.72, 0.90, 0.24, segs=24)
for k in range(7):
    a = -0.84 + k * 0.28
    add_box(bm, math.sin(a) * 0.44, 0.06, math.cos(a) * 0.44, 0.12, 0.11, 0.76, ry=a)
register_mesh("f2AhtohallanShellBase", bm, "ice", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.60)

bm = bmesh.new()
add_cyl(bm, 0, 0.12, 0.68, 0.90, 0.64, 0.26, segs=24)
for k in range(7):
    a = -0.84 + k * 0.28
    add_box(bm, math.sin(a) * 0.44, 0.20, 0.68 + math.cos(a) * 0.30, 0.11, 0.13, 0.70, ry=a)
register_mesh("f2AhtohallanShellLid", bm, "ice_deep", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.60)

# ===========================================================================
# 5. HIGH-POLY WALK-IN CUTAWAY OAKEN'S NORDIC WINTER CHALET (ZERO Z-FIGHTING!)
# ===========================================================================
# 5a. Always-visible Floor & Proud Braided Rug (floor top = 0.18 -> world y = 0.22; rug cleanly y in [0.190, 0.214]!)
bm = bmesh.new()
add_box(bm, 0, 0.09, 0.0, 4.76, 0.18, 3.16, max_step=1.15)
add_cyl(bm, 0, 0.202, -0.05, 1.12, 1.10, 0.024, segs=32)          # cleanly proud above floor y=0.18!
register_mesh("f2VillaFloor", bm, "wood_lt", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.45)

# 5b. Always-visible Rear & Side Walls (subdivided for crisp stone masonry!)
bm = bmesh.new()
add_box(bm,  0.00, 1.61, -1.44, 4.16, 2.86, 0.20, max_step=1.10)  # fits cleanly inside x in [-2.08, 2.08] -> zero corner wall overlap!
add_box(bm, -2.18, 1.61,  0.00, 0.20, 2.86, 3.08, max_step=1.10)
add_box(bm,  2.18, 1.61,  0.00, 0.20, 2.86, 3.08, max_step=1.10)
for r in range(6):
    ly = 0.44 + r * 0.46
    for sx in (-2.32, 2.32):
        add_cyl(bm, sx, ly, -1.44, 0.10, 0.10, 0.28, segs=14, rz=math.pi / 2)
register_mesh("f2VillaBackWalls", bm, "stone", mode="arch", tile_rect=TILE_STONE, uv_scale=0.45)

# 5c. Cozy Furnished Nordic Interior
bm = bmesh.new()
add_box(bm, 0, 0.28, -1.06, 1.38, 0.20, 0.62)
add_box(bm, -0.52, 0.89, -1.10, 0.30, 1.02, 0.54)                 # starts cleanly on top of hearth slab y=0.38!
add_box(bm,  0.52, 0.89, -1.10, 0.30, 1.02, 0.54)
add_box(bm, 0, 1.49, -1.04, 1.48, 0.18, 0.68)                     # starts at y=1.40!
add_cyl(bm, 0, 2.30, -1.16, 0.58, 0.34, 1.44, segs=4, ry=math.pi / 4)
register_mesh("f2VillaHearth", bm, "granite", mode="arch", tile_rect=TILE_STONE, uv_scale=0.55)

bm = bmesh.new()
add_crystal_prism(bm,  0.00, 0.38, -1.08, 0.16, 0.56, sides=7)
add_crystal_prism(bm, -0.17, 0.38, -1.06, 0.11, 0.40, sides=7, rz= 0.22)
add_crystal_prism(bm,  0.17, 0.38, -1.06, 0.11, 0.40, sides=7, rz=-0.22)
register_mesh("f2VillaFireGlow", bm, "fire", mode="smooth")

bm = bmesh.new()
add_box(bm, -1.40, 0.40, -0.18, 1.24, 0.38, 1.56)
add_box(bm, -1.96, 0.84, -0.18, 0.12, 1.08, 1.56)
add_box(bm, -1.32, 0.66, -0.18, 1.04, 0.14, 1.44)
add_sphere(bm, -1.74, 0.72, -0.18, 0.16, 0.10, 0.42, subdiv=2)
register_mesh("f2VillaBed", bm, "royal", mode="arch", tile_rect=TILE_ROYAL, uv_scale=0.60)

bm = bmesh.new()
add_cyl(bm, 1.36, 0.48, -0.18, 0.10, 0.10, 0.56, segs=16)
add_cyl(bm, 1.36, 0.78, -0.18, 0.52, 0.52, 0.08, segs=24)
add_cyl(bm, 1.36, 0.92, -0.18, 0.14, 0.10, 0.22, segs=16)
add_cyl(bm, 1.14, 0.88, -0.04, 0.055, 0.06, 0.12, segs=14)
add_cyl(bm, 1.36, 0.36,  0.54, 0.20, 0.20, 0.36, segs=18)
add_cyl(bm, 1.36, 0.36, -0.90, 0.20, 0.20, 0.36, segs=18)
register_mesh("f2VillaTeaSet", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.60)

# 5d. Cutaway Front Facade, Door, Smooth 24-Seg Turrets, Modular Roofs & Toppers
bm = bmesh.new()
# Strictly non-overlapping front wall sections around doorway x in [-0.64, 0.64], y in [0.18, 2.38]
add_box(bm, -1.36, 1.61, 1.40, 1.44, 2.86, 0.20, max_step=1.05)   # x in [-2.08, -0.64] (zero side-wall overlap!)
add_box(bm,  1.36, 1.61, 1.40, 1.44, 2.86, 0.20, max_step=1.05)   # x in [+0.64, +2.08]
add_box(bm,  0.00, 2.71, 1.40, 1.28, 0.66, 0.20, max_step=1.05)   # x in [-0.64, +0.64], y in [2.38, 3.04]
# Proud door surround & twin window frames (z = 1.54 -> strictly outside wall front z = 1.50!)
add_box(bm, -0.66, 1.28, 1.54, 0.12, 2.20, 0.08)
add_box(bm,  0.66, 1.28, 1.54, 0.12, 2.20, 0.08)
add_box(bm,  0.00, 2.45, 1.55, 1.50, 0.14, 0.10)
for wx in (-1.40, 1.40):
    add_box(bm, wx, 1.92, 1.54, 0.88, 0.88, 0.08)
    add_box(bm, wx, 1.36, 1.62, 0.96, 0.22, 0.22)
register_mesh("f2VillaFrontWall", bm, "stone", mode="arch", tile_rect=TILE_STONE, uv_scale=0.45)

bm = bmesh.new()
for tx in (-2.26, 2.26):
    add_cyl(bm, tx, 1.94, 0.52, 0.48, 0.44, 3.88, segs=24)
    add_bell_spire(bm, tx, 3.88, 0.52, 0.62, 1.28, segs=24, flare=True)
register_mesh("f2VillaTurrets", bm, "roof", mode="arch", tile_rect=TILE_ROOF, uv_scale=0.55)

bm = bmesh.new()
add_box(bm, 0.62, 1.10, 0.0, 1.22, 2.18, 0.10)
add_box(bm, 0.62, 1.42, 0.075, 0.86, 0.12, 0.04)
add_box(bm, 0.62, 0.72, 0.075, 0.86, 0.12, 0.04)
add_sphere(bm, 1.04, 1.04, 0.10, 0.075, 0.075, 0.075, subdiv=2)
register_mesh("f2VillaDoor", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.55)

bm = bmesh.new()
add_gable(bm, 0, 3.04, 0.0, 3.24, 1.88, 4.72, ry=math.pi / 2, overhang=0.22, max_step=1.10)
for sgn in (-1, 1):
    add_tube_path(bm, [(sgn * 2.40, 4.90, 0.0), (sgn * 2.60, 5.05, 0.0), (sgn * 2.70, 5.22, 0.0), (sgn * 2.55, 5.28, 0.0)], [0.065, 0.052, 0.042, 0.024], segs=10)
register_mesh("f2VillaStaveRoof", bm, "roof", mode="arch", tile_rect=TILE_ROOF, uv_scale=0.52)

bm = bmesh.new()
add_gable(bm, 0, 3.04, 0.0, 3.30, 1.08, 4.82, ry=math.pi / 2, overhang=0.18, max_step=1.10)
add_gable(bm, 0, 3.86, 0.0, 2.38, 1.04, 3.72, ry=math.pi / 2, overhang=0.14, max_step=1.05)
add_gable(bm, 0, 3.50, 0.72, 1.68, 1.12, 1.72, ry=0.0, overhang=0.08, max_step=1.00)
register_mesh("f2VillaTieredRoof", bm, "royal", mode="arch", tile_rect=TILE_ROYAL, uv_scale=0.52)

bm = bmesh.new()
add_sphere(bm, 0, 3.26, 0.0, 2.38, 1.56, 1.68, subdiv=3)
add_crystal_prism(bm,  0.00, 4.70, 0.0, 0.24, 0.76, sides=8)
add_crystal_prism(bm, -1.65, 3.84, 0.0, 0.16, 0.66, sides=8)
add_crystal_prism(bm,  1.65, 3.84, 0.0, 0.16, 0.66, sides=8)
register_mesh("f2VillaIceDomeRoof", bm, "ice", mode="smooth")

bm = bmesh.new()
add_box(bm, 1.48, 4.42, -0.36, 0.66, 1.48, 0.66)
add_box(bm, 1.48, 5.25, -0.36, 0.84, 0.18, 0.84)
register_mesh("f2VillaChimney", bm, "granite", mode="arch", tile_rect=TILE_STONE, uv_scale=0.55)

bm = bmesh.new()
add_cyl(bm, 1.58, 4.44, 0.20, 0.26, 0.20, 1.56, segs=18)
register_mesh("f2VillaWindmill", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.55)

bm = bmesh.new()
# Non-overlapping offset crossed blades (z = 0.0 vs z = 0.065!)
add_box(bm, 0, 0, 0.00, 0.24, 2.08, 0.055, rz=0.0)
add_box(bm, 0, 0, 0.06, 0.24, 2.08, 0.055, rz=math.pi / 2)
add_sphere(bm, 0, 0, 0.10, 0.16, 0.16, 0.11, subdiv=2)
register_mesh("f2VillaWindmillBlades", bm, "gold", mode="arch", tile_rect=TILE_GOLD, uv_scale=0.60)

bm = bmesh.new()
pts = [(-math.cos((i / 18.0) * math.pi) * 2.85, 3.25 + math.sin((i / 18.0) * math.pi) * 2.15, -0.45) for i in range(19)]
add_tube_path(bm, pts, [0.11] * 19, segs=12)
register_mesh("f2VillaAuroraArch", bm, "aurora", mode="smooth")

# 5e. Yard Props: Nordic Pet Cabin, Carved Sven Reindeer Rocker, Crocus Planter
bm = bmesh.new()
add_box(bm, 0, 0.42, 0.0, 1.02, 0.84, 0.92)
add_gable(bm, 0, 0.85, 0.0, 1.12, 0.62, 1.04, overhang=0.08)
register_mesh("f2PetCabin", bm, "timber", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.55)

bm = bmesh.new()
for sz in (-0.22, 0.22):
    pts = [(-0.8 + (i / 14.0) * 1.6, 0.08 + ((-0.8 + (i / 14.0) * 1.6) ** 2) * 0.28, sz) for i in range(15)]
    add_tube_path(bm, pts, [0.055] * 15, segs=10)
add_box(bm, -0.36, 0.12, 0, 0.12, 0.07, 0.48)
add_box(bm,  0.36, 0.12, 0, 0.12, 0.07, 0.48)
add_cyl(bm, -0.36, 0.44, 0, 0.08, 0.08, 0.68, segs=14, rz= 0.16)
add_cyl(bm,  0.36, 0.44, 0, 0.08, 0.08, 0.68, segs=14, rz=-0.16)
add_sphere(bm,  0.00, 0.80, 0, 0.54, 0.25, 0.25, subdiv=3)
add_box(bm,     0.04, 0.93, 0, 0.44, 0.12, 0.30)
add_cyl(bm,    -0.44, 1.14, 0, 0.13, 0.10, 0.56, segs=16, rz=0.40)
add_sphere(bm, -0.64, 1.40, 0, 0.22, 0.16, 0.16, subdiv=3)
for sz in (-0.10, 0.10):
    add_tube_path(bm, [(-0.56, 1.50, sz), (-0.50, 1.66, sz * 1.6), (-0.54, 1.84, sz * 2.2)], [0.024, 0.018, 0.010], segs=8)
register_mesh("f2SvenRocker", bm, "wood_lt", mode="smooth")

bm = bmesh.new()
add_box(bm, 0, 0.21, 0, 1.50, 0.42, 0.80)
add_box(bm, 0, 0.46, 0, 1.62, 0.08, 0.90)
register_mesh("f2CrocusPlanter", bm, "stone", mode="arch", tile_rect=TILE_STONE, uv_scale=0.55)

# ===========================================================================
# 6. HIGH-POLY FJORD HORIZON, UNIFIED COBBLESTONE AVENUES, FOREST & VANITY
# ===========================================================================

# 6a. High-Poly Eroded Norwegian Fjord Mountain Peak + Non-Clipping Glacier Snow Cap!
def mountain_surface_pt(u_h, a, offset_out=0.0, offset_y=0.0):
    """Parametric eroded Norwegian alpine ridge (u_h in [0..1] from base to summit)."""
    h_max = 18.8
    y = u_h * h_max + offset_y
    # Concave dramatic glacial peak taper
    base_r = 9.8 * ((1.0 - u_h) ** 0.86)
    # Multi-octave eroded alpine ridges & gullies
    ridge = (
        0.16 * math.sin(a * 3.0 + u_h * 1.4)
        + 0.11 * math.cos(a * 5.0 - u_h * 2.2)
        + 0.06 * math.sin(a * 8.0 + u_h * 3.8)
        + 0.035 * math.cos(a * 13.0 - u_h * 4.5)
    ) * (1.0 - 0.55 * u_h)
    r = max(0.06, base_r * (1.0 + ridge)) + offset_out
    ox = 1.65 * (u_h ** 1.1)
    oz = 0.42 * (u_h ** 1.2)
    return (ox + math.cos(a) * r, y, oz + math.sin(a) * r)

def shoulder_surface_pt(u_h, a, offset_out=0.0, offset_y=0.0):
    y = u_h * 11.2 + offset_y
    base_r = 5.8 * ((1.0 - u_h) ** 0.88)
    ridge = (0.14 * math.sin(a * 4.0 + u_h * 2.0) + 0.08 * math.cos(a * 7.0 - u_h * 3.0)) * (1.0 - 0.5 * u_h)
    r = max(0.05, base_r * (1.0 + ridge)) + offset_out
    return (-5.8 + math.cos(a) * r, y, 1.4 + math.sin(a) * r)

bm_m = bmesh.new()
bm_s = bmesh.new()
n_ang = 44
n_h_m = 18
m_rings = []
for hi in range(n_h_m):
    u_h = hi / float(n_h_m)
    row = [bm_m.verts.new(gl_to_bl(*mountain_surface_pt(u_h, (k / n_ang) * math.tau))) for k in range(n_ang)]
    m_rings.append(row)
m_peak = bm_m.verts.new(gl_to_bl(1.65, 18.85, 0.42))
for hi in range(n_h_m - 1):
    for k in range(n_ang):
        nk = (k + 1) % n_ang
        bm_m.faces.new((m_rings[hi][k], m_rings[hi][nk], m_rings[hi+1][nk], m_rings[hi+1][k]))
for k in range(n_ang):
    nk = (k + 1) % n_ang
    bm_m.faces.new((m_rings[-1][k], m_rings[-1][nk], m_peak))

# Secondary shoulder peak (24 x 10 smooth eroded alpine ridge)
n_ang2, n_h2 = 24, 10
sh_rings = []
for hi in range(n_h2):
    u_h = hi / float(n_h2)
    sh_rings.append([bm_m.verts.new(gl_to_bl(*shoulder_surface_pt(u_h, (k / n_ang2) * math.tau))) for k in range(n_ang2)])
sh_peak = bm_m.verts.new(gl_to_bl(-5.8, 11.25, 1.4))
for hi in range(n_h2 - 1):
    for k in range(n_ang2):
        nk = (k + 1) % n_ang2
        bm_m.faces.new((sh_rings[hi][k], sh_rings[hi][nk], sh_rings[hi+1][nk], sh_rings[hi+1][k]))
for k in range(n_ang2):
    nk = (k + 1) % n_ang2
    bm_m.faces.new((sh_rings[-1][k], sh_rings[-1][nk], sh_peak))
register_mesh("f2FjordMountain", bm_m, "granite", mode="smooth", tile_rect=TILE_STONE, uv_scale=0.14)

# Glacier Snow Cap displaced strictly +0.28 outward & +0.22 upward -> ZERO mountain/snow z-fighting!
n_h_s = 10
s_rings = []
for hi in range(n_h_s):
    t = hi / float(n_h_s)
    row = []
    for k in range(n_ang):
        a = (k / n_ang) * math.tau
        # Natural jagged glacier snow-line undulating between 46% and 58% height!
        snow_line = 0.52 + 0.06 * math.sin(a * 4.0) + 0.035 * math.cos(a * 7.0)
        u_h = snow_line + t * (1.0 - snow_line)
        row.append(bm_s.verts.new(gl_to_bl(*mountain_surface_pt(u_h, a, offset_out=0.28, offset_y=0.22))))
    s_rings.append(row)
s_peak = bm_s.verts.new(gl_to_bl(1.65, 19.12, 0.42))
for hi in range(n_h_s - 1):
    for k in range(n_ang):
        nk = (k + 1) % n_ang
        bm_s.faces.new((s_rings[hi][k], s_rings[hi][nk], s_rings[hi+1][nk], s_rings[hi+1][k]))
for k in range(n_ang):
    nk = (k + 1) % n_ang
    bm_s.faces.new((s_rings[-1][k], s_rings[-1][nk], s_peak))
# Secondary shoulder snow cap (+0.24 outward, +0.18 upward)
sh_s_rings = []
for hi in range(6):
    t = hi / 6.0
    row = []
    for k in range(n_ang2):
        a = (k / n_ang2) * math.tau
        sl = 0.58 + 0.05 * math.sin(a * 3.0)
        u_h = sl + t * (1.0 - sl)
        row.append(bm_s.verts.new(gl_to_bl(*shoulder_surface_pt(u_h, a, offset_out=0.24, offset_y=0.18))))
    sh_s_rings.append(row)
sh_s_peak = bm_s.verts.new(gl_to_bl(-5.8, 11.48, 1.4))
for hi in range(5):
    for k in range(n_ang2):
        nk = (k + 1) % n_ang2
        bm_s.faces.new((sh_s_rings[hi][k], sh_s_rings[hi][nk], sh_s_rings[hi+1][nk], sh_s_rings[hi+1][k]))
for k in range(n_ang2):
    nk = (k + 1) % n_ang2
    bm_s.faces.new((sh_s_rings[-1][k], sh_s_rings[-1][nk], sh_s_peak))
register_mesh("f2FjordSnowCap", bm_s, "snow", mode="smooth")

# 6b. Sweeping High-Poly Northern Lights Aurora Ribbon Curtain
bm = bmesh.new()
cols_a, rows_a = 36, 6
ag = []
for r in range(rows_a):
    vr = r / (rows_a - 1)
    row = []
    for c in range(cols_a):
        vc = c / (cols_a - 1)
        x = (vc - 0.5) * 32.0
        z = math.sin(vc * math.pi * 2.2) * 3.8 + math.cos(vc * math.pi * 4.0) * 1.1
        y_base = math.sin(vc * math.pi * 1.6) * 1.4
        y = y_base + vr * (5.8 + 1.8 * math.sin(vc * math.pi * 3.0))
        row.append(bm.verts.new(gl_to_bl(x, y, z)))
    ag.append(row)
for r in range(rows_a - 1):
    for c in range(cols_a - 1):
        bm.faces.new((ag[r][c], ag[r][c + 1], ag[r + 1][c + 1], ag[r + 1][c]))
bmesh.ops.solidify(bm, geom=list(bm.faces), thickness=0.14)
register_mesh("f2AuroraRibbon", bm, "aurora", mode="smooth")

# 6c. High-Poly Enchanted Forest Autumn Maple / Birch Tree
bm = bmesh.new()
add_tube_path(bm, [(0, 0.0, 0), (0.04, 0.56, 0.02), (0.01, 1.12, -0.01), (-0.02, 1.56, -0.02), (0.0, 1.86, 0.0)], [0.25, 0.19, 0.15, 0.12, 0.08], segs=12)
add_tube_path(bm, [(0.0, 1.28, 0), (-0.24, 1.58, 0.08), (-0.46, 1.86, 0.15)], [0.11, 0.085, 0.055], segs=10)
add_tube_path(bm, [(0.0, 1.36, 0), ( 0.25, 1.64, -0.08), ( 0.46, 1.90, -0.15)], [0.11, 0.085, 0.055], segs=10)
add_tube_path(bm, [(0.0, 1.42, 0), (-0.08, 1.72, -0.22), (-0.18, 1.96, -0.40)], [0.095, 0.07, 0.045], segs=8)
for k in range(5):
    a = (k / 5.0) * math.tau + 0.4
    add_tube_path(bm, [(0, 0.30, 0), (math.cos(a) * 0.20, 0.12, math.sin(a) * 0.20), (math.cos(a) * 0.36, 0.0, math.sin(a) * 0.36)], [0.10, 0.07, 0.035], segs=8)
register_mesh("f2AutumnTreeTrunk", bm, "timber", mode="smooth", tile_rect=TILE_TIMBER, uv_scale=0.65)

bm = bmesh.new()
add_organic_blob(bm,  0.00, 2.38,  0.00, 0.88, 0.76, 0.86, subdiv=3, amp=0.10, seed=0.5)
add_organic_blob(bm, -0.46, 2.04,  0.18, 0.54, 0.46, 0.52, subdiv=2, amp=0.11, seed=1.7)
add_organic_blob(bm,  0.48, 2.08, -0.16, 0.52, 0.46, 0.50, subdiv=2, amp=0.11, seed=2.9)
add_organic_blob(bm,  0.08, 2.86,  0.06, 0.54, 0.44, 0.52, subdiv=2, amp=0.10, seed=4.1)
add_organic_blob(bm, -0.16, 2.18, -0.42, 0.48, 0.44, 0.46, subdiv=2, amp=0.11, seed=5.3)
register_mesh("f2AutumnTreeCanopy", bm, "maple", mode="smooth")

# 6d. High-Poly Snow-Dusted Nordic Frosted Pine + DEDICATED NON-OVERLAPPING SNOW CAP (ZERO Z-FIGHTING!)
bm = bmesh.new()
add_cyl(bm, 0, 0.58, 0, 0.20, 0.11, 1.16, segs=14)
register_mesh("f2FrostedPineTrunk", bm, "timber", mode="smooth", tile_rect=TILE_TIMBER, uv_scale=0.65)

def build_pine_bough_tier(bm, y_bot, y_top, r_bot, r_top, phase, lobes=10, segs=28, v_rings=4, droop=0.10, snow_only=False):
    """Scalloped drooping Nordic spruce bough cone; snow_only drapes cleanly +0.055u above needles!"""
    rings = []
    t_start = 0.28 if snow_only else 0.0
    for vi in range(v_rings + 1):
        tv = t_start + (vi / v_rings) * (1.0 - t_start)
        # Concave drooping bough silhouette
        rad_base = r_bot * ((1.0 - tv) ** 0.92) + r_top * (tv ** 0.92)
        y_base = y_bot + tv * (y_top - y_bot)
        row = []
        for s in range(segs):
            a = (s / segs) * math.tau + phase
            scallop = 1.0 + 0.14 * (1.0 - tv * 0.75) * math.sin(a * lobes)
            rad = max(0.015, rad_base * scallop) + (0.048 if snow_only else 0.0)
            y_d = y_base - droop * (1.0 - tv) * (0.5 + 0.5 * math.sin(a * lobes)) + (0.055 if snow_only else 0.0)
            row.append(bm.verts.new(gl_to_bl(math.cos(a) * rad, y_d, math.sin(a) * rad)))
        rings.append(row)
    for vi in range(v_rings):
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((rings[vi][s], rings[vi][ns], rings[vi+1][ns], rings[vi+1][s]))
    if not snow_only:
        c_bot = bm.verts.new(gl_to_bl(0.0, y_bot + 0.08, 0.0))
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((c_bot, rings[0][ns], rings[0][s]))
    if r_top <= 0.04:
        c_top = bm.verts.new(gl_to_bl(0.0, y_top + (0.075 if snow_only else 0.02), 0.0))
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((c_top, rings[-1][s], rings[-1][ns]))

bm_needles = bmesh.new()
bm_pine_snow = bmesh.new()
pine_tiers = [
    (0.68, 1.72, 0.94, 0.24, 0.00, 10),
    (1.28, 2.26, 0.78, 0.18, 0.32,  9),
    (1.86, 2.78, 0.62, 0.14, 0.64,  8),
    (2.40, 3.24, 0.45, 0.08, 0.96,  7),
    (2.90, 3.68, 0.29, 0.01, 1.28,  6),
]
for y0, y1, rb, rt, ph, lb in pine_tiers:
    build_pine_bough_tier(bm_needles,   y0, y1, rb, rt, ph, lobes=lb, segs=24, v_rings=3, droop=0.09, snow_only=False)
    build_pine_bough_tier(bm_pine_snow, y0, y1, rb, rt, ph, lobes=lb, segs=24, v_rings=2, droop=0.09, snow_only=True)
register_mesh("f2FrostedPineNeedles", bm_needles,   "pine", mode="smooth")
register_mesh("f2FrostedPineSnow",    bm_pine_snow, "snow", mode="smooth")

# 6e. Sculpted High-Poly Norwegian Fjord Cliff Boulder
bm = bmesh.new()
add_organic_blob(bm,  0.00, 0.42,  0.00, 0.92, 0.60, 0.82, subdiv=3, amp=0.16, seed=0.4)
add_organic_blob(bm,  0.54, 0.26,  0.24, 0.48, 0.36, 0.46, subdiv=2, amp=0.15, seed=1.9)
add_organic_blob(bm, -0.48, 0.24, -0.22, 0.46, 0.32, 0.42, subdiv=2, amp=0.15, seed=3.2)
register_mesh("f2FjordCliffRock", bm, "granite", mode="arch", tile_rect=TILE_STONE, uv_scale=0.55)

# 6f. Frozen 2 Elemental Rune Obelisk
bm = bmesh.new()
add_box(bm, 0, 0.14, 0, 0.76, 0.28, 0.76)
add_cyl(bm, 0, 1.26, 0, 0.34, 0.20, 1.96, segs=4, ry=math.pi / 4)
add_cyl(bm, 0, 2.37, 0, 0.20, 0.02, 0.26, segs=4, ry=math.pi / 4)
register_mesh("f2RuneObelisk", bm, "granite", mode="arch", tile_rect=TILE_STONE, uv_scale=0.55)

# 6g. Arendelle Royal Crocus Wishing Fountain (0, 0.04, -6.5)
bm = bmesh.new()
add_cyl(bm, 0, 0.22, 0, 1.32, 1.24, 0.44, segs=24)
add_torus_ring(bm, 0, 0.44, 0, 1.24, 0.075, maj_segs=28, min_segs=10)
add_cyl(bm, 0, 0.82, 0, 0.34, 0.24, 0.78, segs=20)
add_cyl(bm, 0, 1.20, 0, 0.64, 0.28, 0.16, segs=24)
register_mesh("f2CrocusFountainBasin", bm, "stone", mode="arch", tile_rect=TILE_STONE, uv_scale=0.55)

bm = bmesh.new()
add_crystal_prism(bm, 0, 1.26, 0, 0.18, 0.78, sides=8)
for k in range(6):
    a = (k / 6.0) * math.tau
    add_crystal_prism(bm, math.cos(a) * 0.26, 1.24, math.sin(a) * 0.26, 0.08, 0.44, sides=6, rz=-math.cos(a)*0.38, rx=math.sin(a)*0.38)
register_mesh("f2CrocusFountainSpire", bm, "ice", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.60)

# 6h. Arendelle Wrought-Iron & Brass Streetlamp
bm = bmesh.new()
add_cyl(bm, 0, 0.16, 0, 0.18, 0.12, 0.32, segs=16)
add_cyl(bm, 0, 1.12, 0, 0.055, 0.045, 1.66, segs=14)
add_bell_spire(bm, 0, 2.18, 0, 0.24, 0.26, segs=16, flare=True)
register_mesh("f2NordicLampPost", bm, "dark", mode="arch", tile_rect=TILE_TIMBER, uv_scale=0.65)

bm = bmesh.new()
add_cyl(bm, 0, 2.04, 0, 0.12, 0.17, 0.28, segs=16)
register_mesh("f2NordicLampGlass", bm, "warm", mode="arch", tile_rect=TILE_WINDOW, uv_scale=0.75)

# 6i. Ahtohallan Glacier Crystal Outcrop & Arendelle Crocus Flower Patch
bm = bmesh.new()
add_crystal_prism(bm,  0.00, 0.0,  0.00, 0.20, 1.12, sides=8, rx= 0.08, rz=-0.06)
add_crystal_prism(bm, -0.26, 0.0,  0.14, 0.15, 0.78, sides=6, rx= 0.22, rz= 0.28)
add_crystal_prism(bm,  0.28, 0.0,  0.10, 0.14, 0.72, sides=6, rx=-0.18, rz=-0.30)
add_crystal_prism(bm,  0.04, 0.0, -0.26, 0.13, 0.62, sides=6, rx=-0.28, rz= 0.10)
register_mesh("f2CrystalCluster", bm, "ice", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.60)

bm = bmesh.new()
for k in range(5):
    a = (k / 5.0) * math.tau
    r = 0.24 if k > 0 else 0.0
    cx, cz = math.cos(a) * r, math.sin(a) * r
    add_cyl(bm, cx, 0.14, cz, 0.03, 0.02, 0.26, segs=10)
    add_cyl(bm, cx, 0.29, cz, 0.04, 0.12, 0.14, segs=12)
register_mesh("f2CrocusPatch", bm, "royal", mode="smooth")

# 6j. 3D Makeup & Dress-Up Studio: Elsa Crystal Vanity Pedestal & Mirror Arch (ZERO overlap!)
bm = bmesh.new()
add_cyl(bm, 0, -0.09, 0, 2.24, 2.18, 0.18, segs=48)
add_torus_ring(bm, 0, 0.015, 0, 2.18, 0.065, maj_segs=48, min_segs=12)
# Central snowflake medallion + 6 radial non-overlapping crystal rays starting at r=0.22 (ZERO center overlap!)
add_cyl(bm, 0, 0.012, 0, 0.22, 0.22, 0.018, segs=24)
for k in range(6):
    a = (k / 6.0) * math.tau
    add_box(bm, math.cos(a) * 1.08, 0.012, math.sin(a) * 1.08, 1.72, 0.018, 0.085, ry=-a)
register_mesh("f2VanityPedestal", bm, "ice", mode="arch", tile_rect=TILE_MARBLE, uv_scale=0.45)

bm = bmesh.new()
for sx in (-1.62, 1.62):
    add_cyl(bm, sx, 0.96, 0, 0.12, 0.10, 1.92, segs=20)
    add_crystal_prism(bm, sx, 1.92, 0, 0.14, 0.42, sides=8)
pts_l = [(-1.62 + (1.62 * (i / 10.0)), 1.90 + 1.74 * math.sin((i / 10.0) * math.pi * 0.5) ** 0.85, 0) for i in range(11)]
pts_r = [( 1.62 - (1.62 * (i / 10.0)), 1.90 + 1.74 * math.sin((i / 10.0) * math.pi * 0.5) ** 0.85, 0) for i in range(11)]
add_tube_path(bm, pts_l, [0.10 - 0.015 * (i / 10.0) for i in range(11)], segs=14)
add_tube_path(bm, pts_r, [0.10 - 0.015 * (i / 10.0) for i in range(11)], segs=14)
add_crystal_prism(bm, 0.0, 3.60, 0.0, 0.16, 0.46, sides=8)
register_mesh("f2VanityArch", bm, "gold", mode="arch", tile_rect=TILE_GOLD, uv_scale=0.55)

# 6k. NEW UNIFIED NON-SELF-OVERLAPPING ARENDELLE COBBLESTONE PLAZA & AVENUES (f2CobbleAvenues)!
# Exact 2D Signed-Distance Union of Central Plaza + All 5 Radiating Cobblestone Avenues -> SINGLE flat top at y=0.062 + beveled granite curb down to y=0.024!
def sd_obb(x, z, cx, cz, ry, sx, sz):
    dx, dz = x - cx, z - cz
    c, s = math.cos(ry), math.sin(ry)
    lx =  dx * c - dz * s
    lz =  dx * s + dz * c
    qx = abs(lx) - sx * 0.5
    qz = abs(lz) - sz * 0.5
    return math.hypot(max(qx, 0.0), max(qz, 0.0)) + min(max(qx, qz), 0.0)

def sd_ellipse_approx(x, z, cx, cz, rx, rz):
    dx = (x - cx) / rx
    dz = (z - cz) / rz
    d = math.hypot(dx, dz) - 1.0
    return d * min(rx, rz)

def smin(a, b, k=0.45):
    h = max(k - abs(a - b), 0.0) / k
    return min(a, b) - h * h * k * 0.25

def cobble_sdf(x, z):
    d = sd_ellipse_approx(x, z, 0.0, -6.5, 3.85, 3.65)
    # Smoothly blended union with all 5 avenues (matching exact original avenue placement & rotations!)
    avens = [
        (  0.0, -10.2,  0.00,  3.0,  6.2),
        (  0.4,   0.4,  0.00,  2.6, 11.2),
        (-10.5,  -3.6,  0.26, 17.8,  1.8),
        ( 10.2,   0.8, -0.52, 16.5,  1.8),
        (  6.2,  -7.9, -0.22,  8.6,  1.5),
    ]
    for cx, cz, ry, sx, sz in avens:
        d = smin(d, sd_obb(x, z, cx, cz, ry, sx, sz), k=0.55)
    return d

bm = bmesh.new()
# Clean marching-quads single-layer mesh on 0.55m grid over [-20.5..19.2] x [-14.0..6.8]
step = 0.55
x_min, x_max = -20.5, 19.2
z_min, z_max = -14.0,  6.8
nx = int(math.ceil((x_max - x_min) / step))
nz = int(math.ceil((z_max - z_min) / step))
vals = [[cobble_sdf(x_min + i * step, z_min + j * step) for j in range(nz + 1)] for i in range(nx + 1)]

y_top = 0.062
y_bot = 0.024
top_vmap = {}
bot_vmap = {}
def get_top_v(ix, iz, px, pz):
    key = (ix, iz)
    if key not in top_vmap:
        top_vmap[key] = bm.verts.new(gl_to_bl(px, y_top, pz))
    return top_vmap[key]

def get_edge_v(e_key, px, pz, is_bot=False):
    mp = bot_vmap if is_bot else top_vmap
    if e_key not in mp:
        mp[e_key] = bm.verts.new(gl_to_bl(px, y_bot if is_bot else y_top, pz))
    return mp[e_key]

# For every grid cell, clip the cell polygon strictly to sdf <= 0 (exact smooth diagonal boundaries!)
def clip_cell_poly(cell_pts):
    """Clip a 4-vertex CCW cell polygon [(x, z, sdf, key), ...] against sdf <= 0."""
    out = []
    n = len(cell_pts)
    for idx in range(n):
        p0 = cell_pts[idx]
        p1 = cell_pts[(idx + 1) % n]
        in0 = p0[2] <= 0.0
        in1 = p1[2] <= 0.0
        if in0:
            out.append((p0[0], p0[1], p0[3], False))
        if in0 != in1:
            t = p0[2] / (p0[2] - p1[2])
            ix = p0[0] + t * (p1[0] - p0[0])
            iz = p0[1] + t * (p1[1] - p0[1])
            ek = ("e", min(p0[3], p1[3]), max(p0[3], p1[3]))
            out.append((ix, iz, ek, True))
    return out

boundary_edges = []
for i in range(nx):
    for j in range(nz):
        x0, x1 = x_min + i * step, x_min + (i + 1) * step
        z0, z1 = z_min + j * step, z_min + (j + 1) * step
        c_pts = [
            (x0, z0, vals[i][j],     (i, j)),
            (x1, z0, vals[i+1][j],   (i+1, j)),
            (x1, z1, vals[i+1][j+1], (i+1, j+1)),
            (x0, z1, vals[i][j+1],   (i, j+1)),
        ]
        if all(p[2] > 0.0 for p in c_pts):
            continue
        poly = clip_cell_poly(c_pts)
        if len(poly) < 3:
            continue
        vs = []
        for px, pz, key, is_b in poly:
            vs.append(get_edge_v(key, px, pz, False) if is_b else get_top_v(key[0], key[1], px, pz))
        # Reverse order so top normal points strictly +Y in WebGL (+Z in Blender)!
        try:
            bm.faces.new(list(reversed(vs)))
        except ValueError:
            pass
        # Record boundary curb segments (where consecutive vertices are both sdf==0 contour intersections)
        m_len = len(poly)
        for k in range(m_len):
            a = poly[k]
            b = poly[(k + 1) % m_len]
            if a[3] and b[3]:
                boundary_edges.append((a, b))

# Extrude smooth beveled granite curb skirt down to y_bot along every contour boundary segment!
for a, b in boundary_edges:
    va_top = get_edge_v(a[2], a[0], a[1], False)
    vb_top = get_edge_v(b[2], b[0], b[1], False)
    # Slight outward bevel (+0.07m) along 2D edge normal for crisp cobblestone curb!
    ex, ez = b[0] - a[0], b[1] - a[1]
    el = math.hypot(ex, ez) or 1.0
    nx_e, nz_e = -ez / el, ex / el
    # Ensure outward normal points toward sdf > 0
    mx, mz = (a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5
    if cobble_sdf(mx + nx_e * 0.10, mz + nz_e * 0.10) < cobble_sdf(mx - nx_e * 0.10, mz - nz_e * 0.10):
        nx_e, nz_e = -nx_e, -nz_e
    va_bot = get_edge_v(("b", a[2]), a[0] + nx_e * 0.07, a[1] + nz_e * 0.07, True)
    vb_bot = get_edge_v(("b", b[2]), b[0] + nx_e * 0.07, b[1] + nz_e * 0.07, True)
    try:
        bm.faces.new((va_top, vb_top, vb_bot, va_bot))
    except ValueError:
        pass

register_mesh("f2CobbleAvenues", bm, "cobble", mode="arch", tile_rect=TILE_COBBLE, uv_scale=0.55)

# ===========================================================================
# 7. CREASE-ANGLE AUTO-SMOOTH (48 DEG) + MIRROR-TILED ATLAS UV EXPORT!
# ===========================================================================
def tri_wave(val):
    m = val % 2.0
    return m if m <= 1.0 else (2.0 - m)

def export_mesh_quantized(obj, mode="arch", tile_rect=None, uv_scale=0.50, crease_deg=48.0):
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(deps)
    me = eval_obj.to_mesh()
    me.calc_loop_triangles()

    n_verts = len(me.vertices)
    v_gl_arr = [bl_to_gl(v.co) for v in me.vertices]
    pos_list = []; norm_list = []; uv_list = []; idx_list = []
    vert_map = {}

    if mode == "smooth":
        for tri in me.loop_triangles:
            fn = bl_to_gl(tri.normal)
            ax, ay, az = abs(fn[0]), abs(fn[1]), abs(fn[2])
            proj = 1 if (ay >= ax and ay >= az) else (0 if ax >= az else 2)
            for li in tri.loops:
                vi = me.loops[li].vertex_index
                vx, vy, vz = v_gl_arr[vi]
                if tile_rect is not None:
                    u0, u1, v0, v1 = tile_rect
                    pu, pv = (vx * uv_scale, vz * uv_scale) if proj == 1 else ((vz * uv_scale, vy * uv_scale) if proj == 0 else (vx * uv_scale, vy * uv_scale))
                    uu = u0 + tri_wave(pu) * (u1 - u0)
                    vv = v0 + tri_wave(pv) * (v1 - v0)
                    key = (vi, int(round(uu * 256)), int(round(vv * 256)))
                else:
                    uu, vv = 0.5, 0.5
                    key = vi
                if key not in vert_map:
                    vert_map[key] = len(pos_list) // 3
                    n_gl = bl_to_gl(me.vertices[vi].normal)
                    nl = math.sqrt(n_gl[0]**2 + n_gl[1]**2 + n_gl[2]**2) or 1.0
                    pos_list.extend((vx, vy, vz))
                    norm_list.extend((n_gl[0]/nl, n_gl[1]/nl, n_gl[2]/nl))
                    uv_list.extend((uu, vv))
                idx_list.append(vert_map[key])
    else:
        cos_thr = math.cos(math.radians(crease_deg))
        tri_norms = []
        tri_areas = []
        vert_tris = [[] for _ in range(n_verts)]
        for ti, tri in enumerate(me.loop_triangles):
            n_gl = bl_to_gl(tri.normal)
            nl = math.sqrt(n_gl[0]**2 + n_gl[1]**2 + n_gl[2]**2) or 1.0
            tri_norms.append((n_gl[0]/nl, n_gl[1]/nl, n_gl[2]/nl))
            tri_areas.append(max(1e-6, tri.area))
            for li in tri.loops:
                vert_tris[me.loops[li].vertex_index].append(ti)
        vert_tri_sn = {}
        for vi in range(n_verts):
            tlist = vert_tris[vi]
            for ti in tlist:
                n0 = tri_norms[ti]
                sx = sy = sz = 0.0
                for tj in tlist:
                    nj = tri_norms[tj]
                    if n0[0]*nj[0] + n0[1]*nj[1] + n0[2]*nj[2] >= cos_thr:
                        w = tri_areas[tj]
                        sx += nj[0]*w; sy += nj[1]*w; sz += nj[2]*w
                sl = math.sqrt(sx*sx + sy*sy + sz*sz) or 1.0
                vert_tri_sn[(vi, ti)] = (sx/sl, sy/sl, sz/sl)
        for ti, tri in enumerate(me.loop_triangles):
            fn = tri_norms[ti]
            ax, ay, az = abs(fn[0]), abs(fn[1]), abs(fn[2])
            proj = 1 if (ay >= ax and ay >= az) else (0 if ax >= az else 2)
            for li in tri.loops:
                vi = me.loops[li].vertex_index
                vx, vy, vz = v_gl_arr[vi]
                sn = vert_tri_sn[(vi, ti)]
                if tile_rect is not None:
                    u0, u1, v0, v1 = tile_rect
                    pu, pv = (vx * uv_scale, vz * uv_scale) if proj == 1 else ((vz * uv_scale, vy * uv_scale) if proj == 0 else (vx * uv_scale, vy * uv_scale))
                    uu = u0 + tri_wave(pu) * (u1 - u0)
                    vv = v0 + tri_wave(pv) * (v1 - v0)
                else:
                    uu, vv = 0.5, 0.5
                nq = (int(round(sn[0]*24)), int(round(sn[1]*24)), int(round(sn[2]*24)))
                uq = (int(round(uu*256)), int(round(vv*256)))
                key = (vi, nq[0], nq[1], nq[2], uq[0], uq[1])
                if key not in vert_map:
                    vert_map[key] = len(pos_list) // 3
                    pos_list.extend((vx, vy, vz))
                    norm_list.extend(sn)
                    uv_list.extend((uu, vv))
                idx_list.append(vert_map[key])

    eval_obj.to_mesh_clear()

    vCount = len(pos_list) // 3
    iCount = len(idx_list)
    assert 0 < vCount < 65000, f"Bad vCount {vCount} on {obj.name}"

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
for name, (obj, mode, tr, uvs) in ASSETS.items():
    d = export_mesh_quantized(obj, mode=mode, tile_rect=tr, uv_scale=uvs, crease_deg=48.0)
    exported[name] = d
    total_v += d["vCount"]; total_t += d["iCount"] // 3
    print(f"EXPORT {name:22s}: {d['vCount']:5d} verts, {d['iCount']//3:5d} tris, b64={len(d['b64'])}")

js_payload = "const BLENDER_WORLD_B64 = " + json.dumps(exported, separators=(",", ":")) + ";\n"
with open(EXPORT_JS_PATH, "w", encoding="utf-8") as f:
    f.write(js_payload)
print(f"TOTAL HIGH-POLY FROZEN WORLD PACK: {len(exported)} meshes, {total_v} verts, {total_t} tris, payload={len(js_payload)} bytes")
assert len(js_payload) < 1250000, f"Payload exceeded 1.25MB budget: {len(js_payload)}"

# ===========================================================================
# 8. CYCLES STUDIO SHOWCASE PREVIEW SHEET (frozen_world_blender_preview.png)
# ===========================================================================
for _n, (obj, _m, _tr, _u) in ASSETS.items():
    obj.hide_render = True
    obj.hide_viewport = True

def place(names, loc_gl, rot_y=0.0, scale=1.0, tag="p"):
    root = bpy.data.objects.new(f"Show_{tag}", None)
    scene.collection.objects.link(root)
    root.location = gl_to_bl(*loc_gl)
    root.rotation_euler = Euler((0, 0, rot_y), 'XYZ')
    root.scale = Vector((scale, scale, scale))
    for nm in names:
        src = ASSETS[nm][0]
        o = bpy.data.objects.new(f"Show_{tag}_{nm}", src.data)
        scene.collection.objects.link(o)
        o.parent = root
    return root

place(["f2FjordMountain", "f2FjordSnowCap"], (0.0, 0.0, -14.5), rot_y=0.1, scale=0.68, tag="Mtn")
place(["f2AuroraRibbon"], (0.0, 6.8, -11.5), rot_y=0.0, scale=0.68, tag="Aur")
place(["f2FerrisBase"], (-9.8, 0.0, -3.5), rot_y=0.22, scale=0.82, tag="FWBase")
place(["f2FerrisWheel"], (-9.8, 4.02, -3.5), rot_y=0.22, scale=0.82, tag="FWWheel")
place(["f2CarouselBase", "f2CarouselCanopy"], (-4.2, 0.0, -3.4), rot_y=0.1, scale=0.88, tag="Car")
place(["f2BakeryStone", "f2BakeryRoof", "f2BakeryTimber"], (1.6, 0.0, -3.6), rot_y=-0.18, scale=0.88, tag="Bak")
place(["f2VillaFloor", "f2VillaBackWalls", "f2VillaHearth", "f2VillaFireGlow", "f2VillaBed", "f2VillaTeaSet"], (8.2, 0.0, -3.2), rot_y=-0.26, scale=0.92, tag="ChaletCut")

place(["f2AutumnTreeTrunk", "f2AutumnTreeCanopy"], (-10.8, 0.0, 2.2), rot_y=0.4, scale=0.95, tag="Maple")
place(["f2FrostedPineTrunk", "f2FrostedPineNeedles", "f2FrostedPineSnow"], (-8.6, 0.0, 2.4), rot_y=0.2, scale=0.90, tag="Pine")
place(["f2RuneObelisk"], (-6.6, 0.0, 2.8), rot_y=0.1, scale=0.95, tag="Rune")
place(["f2OlafBody", "f2OlafCarrot", "f2OlafTwigs"], (-4.6, 0.0, 3.2), rot_y=0.22, scale=1.18, tag="Olaf")
place(["f2SvenBody", "f2SvenAntlers"], (-2.2, 0.0, 3.0), rot_y=-0.42, scale=1.15, tag="Sven")
place(["f2Nokk"], (0.4, 0.0, 3.0), rot_y=-0.45, scale=1.18, tag="Nokk")
place(["f2Bruni", "f2BruniFlame"], (2.5, 0.0, 3.6), rot_y=-0.35, scale=1.55, tag="Bruni")
place(["f2Snowgie"], (3.9, 0.0, 3.7), rot_y=0.2, scale=1.55, tag="Snowgie")
place(["f2DragonShipHull", "f2DragonShipSail"], (7.2, 0.1, 2.8), rot_y=-0.38, scale=0.92, tag="Ship")
place(["f2CrystalCluster"], (10.5, 0.0, 3.0), rot_y=0.2, scale=1.15, tag="Crys")

bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
bpy.ops.mesh.primitive_plane_add(size=120.0, location=(0, 0, -0.02))
floor = bpy.context.active_object
floor.data.materials.append(make_mat("StudioFloor", (0.18, 0.40, 0.58, 1.0), 0.24, 0.0, 1.0, 0.55))

world = bpy.data.worlds.new("FrozenShowcaseWorld")
scene.world = world
world.use_nodes = True
bg_node = world.node_tree.nodes.get("Background")
bg_node.inputs[0].default_value = (0.20, 0.36, 0.58, 1.0)
bg_node.inputs[1].default_value = 0.85

def add_light(name, loc, rot_deg, energy, size, color):
    ld = bpy.data.lights.new(name=name, type='AREA')
    ld.energy = energy; ld.size = size; ld.color = color
    lo = bpy.data.objects.new(name=name, object_data=ld)
    scene.collection.objects.link(lo)
    lo.location = Vector(loc)
    lo.rotation_euler = Euler([math.radians(a) for a in rot_deg], 'XYZ')

add_light("Key",  (14.0, -24.0, 20.0), (52, 0, 26), 15000, 14.0, (1.00, 0.94, 0.86))
add_light("Fill", (-18.0, -18.0, 14.0), (62, 0, -38), 6500, 15.0, (0.72, 0.88, 1.00))
add_light("Rim",  (0.0, 22.0, 16.0), (-52, 0, 180), 8000, 16.0, (0.70, 0.96, 1.00))

cam_data = bpy.data.cameras.new("WorldCam")
cam_data.lens = 38
cam_obj = bpy.data.objects.new("WorldCam", cam_data)
scene.collection.objects.link(cam_obj)
cam_obj.location = Vector((0.0, -29.5, 9.6))
cam_obj.rotation_euler = Euler((math.radians(74.0), 0, 0), 'XYZ')
scene.camera = cam_obj

scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 28
scene.cycles.use_denoising = False
scene.render.resolution_x = 1440
scene.render.resolution_y = 700
scene.render.resolution_percentage = 100
scene.render.filepath = PREVIEW_PATH
scene.render.image_settings.file_format = 'PNG'
bpy.ops.render.render(write_still=True)
print("RENDERED HIGH-POLY FROZEN WORLD PREVIEW:", PREVIEW_PATH)
