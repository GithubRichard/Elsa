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
BLEND_PATH = os.path.join(SCRATCH_DIR, "frozen2_castle.blend")
PREVIEW_PATH = os.path.join(OUT_DIR, "frozen2_castle_blender_preview.png")
EXPORT_JS_PATH = os.path.join(SCRATCH_DIR, "frozen2_castle_meshes.js")

os.makedirs(SCRATCH_DIR, exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# Coordinate convention: WebGL (x right, y up, z forward) <-> Blender (x right, y back, z up)
def gl_to_bl(x, y, z):
    return Vector((x, -z, y))

def bl_to_gl(v):
    return (v.x, v.z, -v.y)

CASTLE_PIVOT_GL = (0.0, 0.0, -20.0)

# Shared 4x2 2048x2048 Procedural Arendelle Material Texture Atlas Safe Padded Tile Rects (u0, u1, v0, v1)
TILE_STONE  = (0.02, 0.23, 0.04, 0.46)
TILE_ROOF   = (0.27, 0.48, 0.04, 0.46)
TILE_TIMBER = (0.52, 0.73, 0.04, 0.46)
TILE_WINDOW = (0.77, 0.98, 0.04, 0.46)
TILE_MARBLE = (0.02, 0.23, 0.54, 0.96)
TILE_ROYAL  = (0.27, 0.48, 0.54, 0.96)
TILE_COBBLE = (0.52, 0.73, 0.54, 0.96)
TILE_GOLD   = (0.77, 0.98, 0.54, 0.96)

def set_bsdf_input(bsdf, name, val):
    inp = bsdf.inputs.get(name)
    if inp is not None:
        inp.default_value = val

def make_material(name, rgba, roughness=0.45, metallic=0.0, alpha=1.0, coat=0.0, emission=None, emission_strength=0.0):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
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
# 1. High-Poly Neo-Gothic Ice-Spire Citadel BMesh Builders
# ---------------------------------------------------------------------------
def _to_local_mat(wx, wy, wz, rx=0.0, ry=0.0, rz=0.0, sx=1.0, sy=1.0, sz=1.0, pivot_gl=CASTLE_PIVOT_GL):
    lx, ly, lz = wx - pivot_gl[0], wy - pivot_gl[1], wz - pivot_gl[2]
    rot = Euler((rx, -rz, ry), 'XYZ').to_matrix().to_4x4()
    scl = Matrix.Diagonal((sx, sz, sy, 1.0))
    return Matrix.Translation(gl_to_bl(lx, ly, lz)) @ rot @ scl

def add_box(bm, wx, wy, wz, sx, sy, sz, rx=0.0, ry=0.0, rz=0.0, pivot_gl=CASTLE_PIVOT_GL, max_step=1.25):
    nx = max(1, int(math.ceil(sx / max_step))) if max_step else 1
    ny = max(1, int(math.ceil(sy / max_step))) if max_step else 1
    nz = max(1, int(math.ceil(sz / max_step))) if max_step else 1
    m = _to_local_mat(wx, wy, wz, rx, ry, rz, 1.0, 1.0, 1.0, pivot_gl)
    if nx == 1 and ny == 1 and nz == 1:
        bmesh.ops.create_cube(bm, size=1.0, matrix=m @ Matrix.Diagonal((sx, sz, sy, 1.0)))
        return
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

def add_cyl(bm, wx, wy, wz, r_bot, r_top, h, segs=20, rx=0.0, ry=0.0, rz=0.0, pivot_gl=CASTLE_PIVOT_GL, cap=True, v_rings=1):
    m = _to_local_mat(wx, wy, wz, rx, ry, rz, 1.0, 1.0, 1.0, pivot_gl)
    if v_rings <= 1:
        bmesh.ops.create_cone(bm, cap_ends=cap, cap_tris=False, segments=segs, radius1=r_bot, radius2=r_top, depth=h, matrix=m)
        return
    rings = []
    for r_i in range(v_rings + 1):
        t = r_i / v_rings
        rad = r_bot + (r_top - r_bot) * t
        ly = -h * 0.5 + t * h
        row = []
        for s in range(segs):
            a = (s / segs) * math.tau
            row.append(bm.verts.new(m @ gl_to_bl(math.cos(a) * rad, ly, math.sin(a) * rad)))
        rings.append(row)
    for r_i in range(v_rings):
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((rings[r_i][s], rings[r_i][ns], rings[r_i+1][ns], rings[r_i+1][s]))
    if cap:
        if r_bot > 1e-4:
            c_bot = bm.verts.new(m @ gl_to_bl(0.0, -h * 0.5, 0.0))
            for s in range(segs):
                ns = (s + 1) % segs
                bm.faces.new((c_bot, rings[0][ns], rings[0][s]))
        if r_top > 1e-4:
            c_top = bm.verts.new(m @ gl_to_bl(0.0, h * 0.5, 0.0))
            for s in range(segs):
                ns = (s + 1) % segs
                bm.faces.new((c_top, rings[-1][s], rings[-1][ns]))

def add_tube_path(bm, pts_world, radii, segs=8, pivot_gl=CASTLE_PIVOT_GL, cap_ends=True):
    """Smooth swept 3D Gothic tracery scrollwork & rib tendrils along world points."""
    rings = []
    n = len(pts_world)
    prev_t = None
    bl_pts = [gl_to_bl(p[0] - pivot_gl[0], p[1] - pivot_gl[1], p[2] - pivot_gl[2]) for p in pts_world]
    for i, p_bl in enumerate(bl_pts):
        if i == 0:
            t_vec = (bl_pts[1] - p_bl).normalized()
        elif i == n - 1:
            t_vec = (p_bl - bl_pts[i - 1]).normalized()
        else:
            t_vec = (bl_pts[i + 1] - bl_pts[i - 1]).normalized()
        if t_vec.length < 1e-6:
            t_vec = prev_t or Vector((0, 0, 1))
        prev_t = t_vec
        up_ref = Vector((0, 0, 1)) if abs(t_vec.z) < 0.92 else Vector((1, 0, 0))
        side = t_vec.cross(up_ref).normalized()
        up = side.cross(t_vec).normalized()
        r = radii[i]
        rings.append([bm.verts.new(p_bl + (side * math.cos((s/segs)*math.tau) + up * math.sin((s/segs)*math.tau)) * r) for s in range(segs)])
    for i in range(n - 1):
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((rings[i][s], rings[i+1][s], rings[i+1][ns], rings[i][ns]))
    if cap_ends and len(rings) >= 2:
        c0 = bm.verts.new(bl_pts[0]); c1 = bm.verts.new(bl_pts[-1])
        for s in range(segs):
            ns = (s + 1) % segs
            bm.faces.new((c0, rings[0][ns], rings[0][s]))
            bm.faces.new((c1, rings[-1][s], rings[-1][ns]))

def add_gable_roof(bm, wx, wy_base, wz, width_x, height_y, depth_z, ry=0.0, overhang=0.10, pivot_gl=CASTLE_PIVOT_GL, max_step=1.15):
    """Steeply pitched Neo-Gothic glacial-cyan triangular gable roof."""
    hw = width_x * 0.5 + overhang
    hd = depth_z * 0.5 + overhang
    m = _to_local_mat(wx, wy_base, wz, 0.0, ry, 0.0, 1.0, 1.0, 1.0, pivot_gl)
    nz = max(2, int(math.ceil((2.0 * hd) / max_step))) if max_step else 1
    ns = max(3, int(math.ceil(math.hypot(hw, height_y) / max_step))) if max_step else 2
    for side_sgn in (-1.0, 1.0):
        grid = []
        for i in range(ns + 1):
            u_s = i / ns
            row = []
            for j in range(nz + 1):
                u_z = j / nz
                px = side_sgn * hw * (1.0 - u_s)
                py = height_y * (u_s ** 1.12)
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

def add_arch_frame(bm, wx, wy_base, wz, span_w, col_h, arch_h, thick_x, depth_z, segs=18, ry=0.0, pivot_gl=CASTLE_PIVOT_GL, add_cols=True):
    """High-poly Gothic pointed-arch stone archivolt (sharp lancet apex!)."""
    m = _to_local_mat(wx, wy_base, wz, 0.0, ry, 0.0, 1.0, 1.0, 1.0, pivot_gl)
    hw = span_w * 0.5
    if add_cols and col_h > 0.02:
        for sgn in (-1.0, 1.0):
            bmesh.ops.create_cube(bm, size=1.0, matrix=m @ Matrix.Translation(gl_to_bl(sgn * hw, col_h * 0.5, 0.0)) @ Matrix.Diagonal((thick_x, depth_z, col_h, 1.0)))
    half_n = max(4, segs // 2)
    pts = []
    # True sharp Neo-Gothic pointed ogive curve!
    for i in range(half_n + 1):
        t = i / half_n
        pts.append((-hw * ((1.0 - t) ** 1.15), col_h + arch_h * (math.sin(t * math.pi * 0.5) ** 0.78)))
    for i in range(1, half_n + 1):
        t = i / half_n
        pts.append(( hw * (t ** 1.15), col_h + arch_h * (math.cos(t * math.pi * 0.5) ** 0.78)))
    rings = []
    for idx, (ax, ay) in enumerate(pts):
        if idx == 0:
            tx, ty = pts[1][0] - ax, pts[1][1] - ay
        elif idx == len(pts) - 1:
            tx, ty = ax - pts[idx-1][0], ay - pts[idx-1][1]
        else:
            tx, ty = pts[idx+1][0] - pts[idx-1][0], pts[idx+1][1] - pts[idx-1][1]
        tl = math.hypot(tx, ty) or 1.0
        nx, ny = -ty / tl, tx / tl
        ht, hd = thick_x * 0.5, depth_z * 0.5
        c_pts = [
            (ax - nx*ht, ay - ny*ht, -hd),
            (ax + nx*ht, ay + ny*ht, -hd),
            (ax + nx*ht, ay + ny*ht,  hd),
            (ax - nx*ht, ay - ny*ht,  hd),
        ]
        rings.append([bm.verts.new(m @ gl_to_bl(*p)) for p in c_pts])
    for i in range(len(rings) - 1):
        for s in range(4):
            ns = (s + 1) % 4
            bm.faces.new((rings[i][s], rings[i+1][s], rings[i+1][ns], rings[i][ns]))

def add_pointed_arch_niche(bm_stone, bm_dark, bm_win, wx, wy_base, wz, span_w, col_h, arch_h, depth_z=0.16, ry=0.0, glowing=False, pivot_gl=CASTLE_PIVOT_GL):
    """Sculpted Gothic pointed-arch colonnade/lancet opening with strict non-overlapping Z layers."""
    # 1) Recessed back pane (dark shadow vault OR glowing cyan stained glass)
    dx_b = math.sin(ry) * (-0.015); dz_b = math.cos(ry) * (-0.015)
    target_bm = bm_win if glowing else bm_dark
    pane_h = col_h + arch_h * 0.76
    add_box(target_bm, wx + dx_b, wy_base + pane_h * 0.5, wz + dz_b, span_w * 0.88, pane_h, 0.03, ry=ry, pivot_gl=pivot_gl, max_step=None)
    # 2) Slender Gothic Y-tracery vertical mullion strictly proud at +0.025
    dx_m = math.sin(ry) * 0.025; dz_m = math.cos(ry) * 0.025
    add_box(bm_stone, wx + dx_m, wy_base + (col_h + arch_h * 0.65) * 0.5, wz + dz_m, 0.045, col_h + arch_h * 0.65, 0.04, ry=ry, pivot_gl=pivot_gl, max_step=None)
    # 3) Proud Gothic pointed stone archivolt frame at +0.045
    dx_a = math.sin(ry) * 0.045; dz_a = math.cos(ry) * 0.045
    add_arch_frame(bm_stone, wx + dx_a, wy_base, wz + dz_a, span_w, col_h, arch_h, 0.11, depth_z, segs=16, ry=ry, pivot_gl=pivot_gl)

def add_gothic_spire(bm_roof, bm_frost, wx, wy_base, wz, r_base, h_cone, h_needle=0.72, segs=20, lucarnes=0, pivot_gl=CASTLE_PIVOT_GL):
    """Razor-steep Neo-Gothic glacial-cyan spire with snow-frosted eave ring, optional lucarnes & sky-piercing silver-ice needle!"""
    m = _to_local_mat(wx, wy_base, wz, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, pivot_gl)
    n_rings = 7
    rings = []
    for i in range(n_rings + 1):
        t = i / n_rings
        # Dramatic concave flared Gothic needle silhouette matching reference photo!
        rad = r_base * (1.06 * ((1.0 - t) ** 1.32))
        rad = max(0.022, rad)
        ly = t * h_cone
        rings.append([bm_roof.verts.new(m @ gl_to_bl(math.cos((s/segs)*math.tau)*rad, ly, math.sin((s/segs)*math.tau)*rad)) for s in range(segs)])
    for i in range(n_rings):
        for s in range(segs):
            ns = (s + 1) % segs
            bm_roof.faces.new((rings[i][s], rings[i][ns], rings[i+1][ns], rings[i+1][s]))
    c_bot = bm_roof.verts.new(m @ gl_to_bl(0.0, 0.0, 0.0))
    c_top = bm_roof.verts.new(m @ gl_to_bl(0.0, h_cone + 0.02, 0.0))
    for s in range(segs):
        ns = (s + 1) % segs
        bm_roof.faces.new((c_bot, rings[0][ns], rings[0][s]))
        bm_roof.faces.new((c_top, rings[-1][s], rings[-1][ns]))

    # Snow-frosted eave skirt drift ring (+0.03u proud around base of spire, zero z-fighting!)
    add_cyl(bm_frost, wx, wy_base + 0.055, wz, r_base * 1.12, r_base * 1.02, 0.11, segs=segs, pivot_gl=pivot_gl)

    # Optional 4 miniature Gothic lucarne dormer gables around lower spire!
    if lucarnes > 0:
        for k in range(lucarnes):
            ang = (k / float(lucarnes)) * math.tau
            dist = r_base * 0.72
            lx = wx + math.sin(ang) * dist
            lz = wz + math.cos(ang) * dist
            add_gable_roof(bm_roof, lx, wy_base + h_cone * 0.12, lz, r_base * 0.56, r_base * 0.85, r_base * 0.52, ry=ang, overhang=0.04, pivot_gl=pivot_gl, max_step=None)
            add_cyl(bm_frost, lx, wy_base + h_cone * 0.12 + r_base * 0.85 + 0.14, lz, 0.028, 0.005, 0.30, segs=8, pivot_gl=pivot_gl)

    # Sky-piercing silver-ice needle pinnacle + crystalline orb collar!
    if h_needle > 0.05:
        add_cyl(bm_frost, wx, wy_base + h_cone + 0.04, wz, 0.075, 0.055, 0.12, segs=12, pivot_gl=pivot_gl)
        add_cyl(bm_frost, wx, wy_base + h_cone + h_needle * 0.5 + 0.06, wz, 0.052, 0.005, h_needle, segs=12, pivot_gl=pivot_gl)

def add_corbel_tower(bm_stone, bm_dark, bm_roof, bm_frost, bm_win, wx, y_bot, y_top, wz, r_shaft, h_spire, h_needle=0.72, segs=20, lucarnes=0, pivot_gl=CASTLE_PIVOT_GL):
    """Neo-Gothic weathered stone turret with flared corbel machicolations, dark lancet belfry gallery, snow rim & steep icy-cyan spire!"""
    gallery_h = min(0.68, (y_top - y_bot) * 0.24)
    shaft_h = max(0.35, (y_top - y_bot) - gallery_h)
    y_gal_bot = y_bot + shaft_h

    # 1) Main weathered stone tower shaft
    add_cyl(bm_stone, wx, y_bot + shaft_h * 0.5, wz, r_shaft * 1.04, r_shaft * 0.96, shaft_h, segs=segs, v_rings=3, pivot_gl=pivot_gl)
    # 2) Stepped flared corbel collar + machicolation stone brackets
    add_cyl(bm_stone, wx, y_gal_bot - 0.06, wz, r_shaft * 0.96, r_shaft * 1.15, 0.24, segs=segs, pivot_gl=pivot_gl)
    n_corb = 8 if r_shaft < 0.72 else 10
    for k in range(n_corb):
        a = (k / float(n_corb)) * math.tau
        add_box(bm_stone, wx + math.sin(a) * (r_shaft * 1.03), y_gal_bot - 0.18, wz + math.cos(a) * (r_shaft * 1.03), 0.11, 0.20, 0.12, ry=a, pivot_gl=pivot_gl, max_step=None)
    # 3) Recessed dark observation belfry drum + glowing mini-lancet windows (strictly proud!)
    r_gal = r_shaft * 1.08
    add_cyl(bm_dark, wx, y_gal_bot + gallery_h * 0.5, wz, r_gal * 0.94, r_gal * 0.94, gallery_h, segs=segs, pivot_gl=pivot_gl)
    n_win = 6 if r_shaft < 0.72 else 8
    for k in range(n_win):
        a = (k / float(n_win)) * math.tau
        # Narrow stone colonnettes between gallery lancets
        a_col = a + math.pi / float(n_win)
        add_cyl(bm_stone, wx + math.sin(a_col) * (r_gal * 0.98), y_gal_bot + gallery_h * 0.5, wz + math.cos(a_col) * (r_gal * 0.98), 0.055, 0.055, gallery_h, segs=8, pivot_gl=pivot_gl)
        # Proud cyan mini-lancet glass
        add_box(bm_win, wx + math.sin(a) * (r_gal * 0.96), y_gal_bot + gallery_h * 0.48, wz + math.cos(a) * (r_gal * 0.96), r_shaft * 0.28, gallery_h * 0.62, 0.03, ry=a, pivot_gl=pivot_gl, max_step=None)
    # 4) Upper gallery stone cornice + sculpted snow-frost ring
    add_cyl(bm_stone, wx, y_top - 0.06, wz, r_gal * 1.04, r_gal * 1.06, 0.12, segs=segs, pivot_gl=pivot_gl)
    # 5) Steep icy-cyan Neo-Gothic spire + snow skirt + needle pinnacle!
    add_gothic_spire(bm_roof, bm_frost, wx, y_top, wz, r_gal * 1.08, h_spire, h_needle=h_needle, segs=segs, lucarnes=lucarnes, pivot_gl=pivot_gl)

def add_elemental_diamond(bm, wx, wy, wz, rx=0.22, ry=0.46, rz=0.14, ry_rot=0.0, pivot_gl=CASTLE_PIVOT_GL):
    m = _to_local_mat(wx, wy, wz, 0.0, ry_rot, 0.0, 1.0, 1.0, 1.0, pivot_gl)
    top = bm.verts.new(m @ gl_to_bl(0.0,  ry, 0.0))
    bot = bm.verts.new(m @ gl_to_bl(0.0, -ry, 0.0))
    vm = [bm.verts.new(m @ gl_to_bl(rx * math.cos(a),  0.05 * ry, rz * math.sin(a))) for a in [(k/8.0)*math.tau for k in range(8)]]
    vu = [bm.verts.new(m @ gl_to_bl(rx * 0.55 * math.cos(a),  0.52 * ry, rz * 0.55 * math.sin(a))) for a in [(k/8.0)*math.tau for k in range(8)]]
    vd = [bm.verts.new(m @ gl_to_bl(rx * 0.55 * math.cos(a), -0.45 * ry, rz * 0.55 * math.sin(a))) for a in [(k/8.0)*math.tau for k in range(8)]]
    for i in range(8):
        ni = (i + 1) % 8
        bm.faces.new((top, vu[i], vu[ni]))
        bm.faces.new((vu[i], vm[i], vm[ni], vu[ni]))
        bm.faces.new((vm[i], vd[i], vd[ni], vm[ni]))
        bm.faces.new((bot, vd[ni], vd[i]))

# ---------------------------------------------------------------------------
# 2. Studio Preview Materials (Exact Reference Neo-Gothic Ice-Spire Palette!)
# ---------------------------------------------------------------------------
mat_stone   = make_material("NGStone",   (0.42, 0.44, 0.49, 1.0), roughness=0.78)
mat_roof    = make_material("NGIceCyan", (0.28, 0.74, 0.90, 1.0), roughness=0.26, metallic=0.24, coat=0.45)
mat_dark    = make_material("NGSlate",   (0.18, 0.20, 0.25, 1.0), roughness=0.68)
mat_frost   = make_material("NGSnow",    (0.92, 0.96, 1.00, 1.0), roughness=0.30, coat=0.35)
mat_royal   = make_material("NGSapphire",(0.24, 0.54, 0.84, 1.0), roughness=0.45)
mat_floor   = make_material("NGMarble",  (0.76, 0.84, 0.90, 1.0), roughness=0.22, coat=0.50)
mat_window  = make_material("NGPortal",  (0.24, 0.80, 1.00, 1.0), roughness=0.10, coat=0.90, emission=(0.24, 0.82, 1.00, 1.0), emission_strength=1.35)
mat_crystal = make_material("NGCrystal", (0.58, 0.92, 1.00, 1.0), roughness=0.06, alpha=0.88, coat=0.95, emission=(0.45, 0.88, 1.00, 1.0), emission_strength=0.65)

B = {
    "f2HallFloor":        bmesh.new(),
    "f2BaseStone":        bmesh.new(),
    "f2BaseRoof":         bmesh.new(),
    "f2BaseTimber":       bmesh.new(),  # Dark Gothic slate arch vaults & mullions (zero brown timber!)
    "f2BaseGold":         bmesh.new(),  # Sculpted pure-white snow caps on stairs/parapets & silver-ice filigree!
    "f2BaseRoyal":        bmesh.new(),  # Frosted sapphire stair runner & throne accents
    "f2BaseWindows":      bmesh.new(),  # 1F Cathedral lancets & rear Gothic ice rose window
    "f2FrontStone":       bmesh.new(),  # Soaring 5-tier Neo-Gothic towers, portal & 2F balcony
    "f2FrontRoof":        bmesh.new(),  # All 11+ razor-steep glacial-cyan spires & steep 62-deg central gable!
    "f2FrontTimber":      bmesh.new(),  # Dark recessed Gothic arcade arches & tower gallery shadow bands
    "f2FrontGold":        bmesh.new(),  # Snow-frosted cornices, 3D silver-ice scrollwork & sky-piercing spire needles!
    "f2FrontBanners":     bmesh.new(),  # Frost-sapphire Gothic portal accents & pennants
    "f2FrontWindows":     bmesh.new(),  # Monumental glowing ice-cyan grand portal & tower lancet windows!
    "f2ElementalDiamond": bmesh.new(),
}

# ===========================================================================
# GROUP A: ALWAYS-VISIBLE STONE-ARCHED CAUSEWAY, SNOW STAIRCASE & 1F GREAT HALL
# ===========================================================================

# A1. 1F Neo-Gothic Ice-Marble Hall Floor (top = 0.680, strictly non-overlapping inlays!)
add_box(B["f2HallFloor"], 0.0, 0.60, -21.15, 13.70, 0.16, 12.90, max_step=1.4)
# Inlaid silver-frost snowflake compass on hall floor (strictly proud at y = 0.688..0.700 -> ZERO z-fighting!)
for k in range(8):
    a = (k / 8.0) * math.tau
    add_box(B["f2BaseGold"], math.cos(a) * 1.48, 0.692, -19.65 + math.sin(a) * 1.48, 2.10, 0.016, 0.09, ry=-a, max_step=None)
add_cyl(B["f2BaseGold"],  0.0, 0.694, -19.65, 2.55, 2.55, 0.014, segs=32)
add_cyl(B["f2BaseRoyal"], 0.0, 0.703, -19.65, 0.88, 0.88, 0.012, segs=28)

# A2. Stone-Arched Viaduct Cliff Foundation (y = 0.0..0.68) with Left & Right Sculpted Stone Bridge Arches!
add_box(B["f2BaseStone"], 0.0, 0.26, -21.35, 14.30, 0.52, 13.00, max_step=1.6)
# Elevated front terrace apron with sculpted stone bridge arches visible on left & right flanks (matching reference photo!)
add_box(B["f2BaseStone"], -4.55, 0.58, -14.70, 4.90, 0.20, 0.78, max_step=1.4)
add_box(B["f2BaseStone"],  4.55, 0.58, -14.70, 4.90, 0.20, 0.78, max_step=1.4)
for sgn in (-1.0, 1.0):
    # Outer cliff pier + inner stair abutment pier flanking a genuine open stone bridge arch vault!
    add_box(B["f2BaseStone"], sgn * 6.55, 0.30, -14.70, 1.15, 0.60, 0.86, max_step=None)
    add_box(B["f2BaseStone"], sgn * 2.55, 0.30, -14.70, 0.90, 0.60, 0.86, max_step=None)
    add_arch_frame(B["f2BaseStone"], sgn * 4.55, 0.02, -14.34, 2.75, 0.14, 0.44, 0.18, 0.28, segs=18, add_cols=False)
    add_box(B["f2BaseTimber"], sgn * 4.55, 0.26, -14.68, 2.60, 0.50, 0.16, max_step=None)  # deep recessed arch shadow!
    # Snow-drift coping along front viaduct terrace rim!
    add_box(B["f2BaseGold"], sgn * 4.65, 0.70, -14.36, 4.65, 0.06, 0.22, max_step=1.4)

# A3. Monumental 12-Step Snow-Dusted Grand Stone Staircase (z = -10.35..-14.55, y = 0.04 -> 0.68!)
n_steps = 12
for s in range(n_steps):
    t = s / float(n_steps)
    z_step = -10.55 - t * 3.90
    h_step = 0.06 + (s + 1) * (0.62 / n_steps)
    # Stone riser block (f2BaseStone)
    add_box(B["f2BaseStone"], 0.0, h_step * 0.5, z_step, 4.10, h_step, 0.35, max_step=None)
    # Pure-white snow-frosted step tread cleanly proud (+0.018u) above stone riser (ZERO z-fighting!)
    add_box(B["f2BaseGold"],  0.0, h_step + 0.014, z_step + 0.01, 3.92, 0.028, 0.33, max_step=None)
    # Subtle frosty ice-blue center snow-trail shadow on step center
    add_box(B["f2BaseRoyal"], 0.0, h_step + 0.032, z_step + 0.01, 1.56, 0.010, 0.31, max_step=None)

# Sweeping Snow-Capped Stone Causeway Parapet Walls & Entry Piers (flanking grand stairs!)
for sgn in (-1.0, 1.0):
    # Stepped angled stone parapet wall climbing alongside steps (stays strictly above y=0!)
    add_box(B["f2BaseStone"], sgn * 2.26, 0.60, -12.50, 0.44, 0.72, 3.96, rx=0.145, max_step=1.2)
    add_box(B["f2BaseGold"],  sgn * 2.26, 1.00, -12.50, 0.50, 0.08, 4.02, rx=0.145, max_step=1.2)
    # Carved front bridge entry piers (z = -10.65) + mid/upper stone plinths for tulip streetlamps!
    add_box(B["f2BaseStone"], sgn * 2.38, 0.56, -10.65, 0.66, 1.08, 0.66, max_step=None)
    add_box(B["f2BaseGold"],  sgn * 2.38, 1.13, -10.65, 0.74, 0.08, 0.74, max_step=None)
    add_box(B["f2BaseStone"], sgn * 2.38, 0.88, -13.55, 0.56, 1.08, 0.56, max_step=None)
    add_box(B["f2BaseGold"],  sgn * 2.38, 1.45, -13.55, 0.64, 0.08, 0.64, max_step=None)
    # Low curved outer stone causeway wing walls at foot of stairs (matching foreground bridge walls in reference photo!)
    add_box(B["f2BaseStone"], sgn * 3.55, 0.38, -10.80, 1.85, 0.72, 0.54, ry=sgn * -0.18, max_step=None)
    add_box(B["f2BaseGold"],  sgn * 3.55, 0.77, -10.80, 1.92, 0.08, 0.60, ry=sgn * -0.18, max_step=None)

# A4. LOW OUTER SIDE-AISLE GOTHIC WALLS & REAR APSE (KEEPS EXTERIOR SILHOUETTE 100% PYRAMIDAL — ZERO BOXY WAREHOUSE!)
# Outer side aisle walls strictly capped at y = 3.10 so Tier 1-4 central spires tower dramatically above!
for sgn in (-1.0, 1.0):
    wx_side = sgn * 6.95
    add_box(B["f2BaseStone"], wx_side, 1.88, -21.55, 0.38, 2.40, 11.70, max_step=1.4)
    # Low icy-cyan aisle cornice roof (max y = 3.68 -> hidden cleanly behind Tier 1 & Tier 3 spires!)
    add_gable_roof(B["f2BaseRoof"], wx_side - sgn * 0.28, 3.08, -21.55, 1.05, 0.58, 11.80, overhang=0.06, max_step=1.4)
    add_box(B["f2BaseGold"], wx_side + sgn * 0.22, 3.12, -21.55, 0.14, 0.08, 11.75, max_step=1.6)
    # 4 Gothic pointed-arch lancet windows + sculpted stone buttresses along each side aisle
    for wz in (-17.4, -19.8, -22.2, -24.6):
        add_pointed_arch_niche(B["f2BaseStone"], B["f2BaseTimber"], B["f2BaseWindows"],
                               wx_side + sgn * 0.19, 1.02, wz, 0.82, 1.10, 0.62, depth_z=0.14, ry=sgn * math.pi * 0.5, glowing=True)
    for bz in (-16.2, -18.6, -21.0, -23.4, -25.8):
        add_box(B["f2BaseStone"], wx_side + sgn * 0.26, 1.82, bz, 0.34, 2.28, 0.32, max_step=None)
        add_gothic_spire(B["f2BaseRoof"], B["f2BaseGold"], wx_side + sgn * 0.22, 2.96, bz, 0.20, 0.72, h_needle=0.22, segs=12)

# Rear Gothic Apse Wall (z = -27.45) stepped pyramidally (low wings y=3.10, tall central apse x in [-3.4, 3.4] y=5.95 for Rose Window!)
add_box(B["f2BaseStone"], -5.15, 1.88, -27.45, 3.40, 2.40, 0.40, max_step=1.4)
add_box(B["f2BaseStone"],  5.15, 1.88, -27.45, 3.40, 2.40, 0.40, max_step=1.4)
add_box(B["f2BaseStone"],  0.00, 3.30, -27.45, 6.90, 5.24, 0.42, max_step=1.4)
# Rear Gothic Apse Steep Spire Roof & Flanking Rear Turrets (gives majestic depth in 3/4 orbit, ZERO boxy rectangle!)
add_gable_roof(B["f2BaseRoof"], 0.0, 5.92, -27.05, 6.80, 2.20, 1.45, overhang=0.08, max_step=1.2)
for sgn in (-1.0, 1.0):
    add_corbel_tower(B["f2BaseStone"], B["f2BaseTimber"], B["f2BaseRoof"], B["f2BaseGold"], B["f2BaseWindows"],
                     sgn * 4.35, 0.68, 4.35, -26.55, 0.62, 2.55, h_needle=0.65, segs=18)

# Grand Gothic Ice-Crystal Rose Window on Rear Great Hall Apse Wall (0, 4.35, -27.18)
add_cyl(B["f2BaseWindows"], 0.0, 4.35, -27.20, 1.24, 1.24, 0.05, segs=28, rx=math.pi * 0.5)
add_cyl(B["f2BaseStone"],   0.0, 4.35, -27.15, 1.38, 1.26, 0.14, segs=28, rx=math.pi * 0.5)
for k in range(8):
    a = (k / 8.0) * math.tau
    add_box(B["f2BaseGold"], math.cos(a) * 0.62, 4.35 + math.sin(a) * 0.62, -27.14, 1.18, 0.06, 0.05, rz=a, max_step=None)
add_cyl(B["f2BaseGold"], 0.0, 4.35, -27.12, 0.24, 0.24, 0.06, segs=18, rx=math.pi * 0.5)

# A5. Twin Interior 12-Step Sweeping Gothic Staircases (x = +-5.55, y = 0.68 -> 2.95) + Rear Mezzanine + Ice-Gothic Throne!
for sgn in (-1.0, 1.0):
    sx_st = sgn * 5.55
    for i in range(12):
        t = i / 11.0
        sy_st = 0.68 + (i + 1) * (2.27 / 12.0)
        sz_st = -16.75 - t * 6.05
        add_box(B["f2BaseStone"], sx_st, 0.68 + (sy_st - 0.68) * 0.5, sz_st, 1.38, sy_st - 0.68, 0.56, max_step=None)
        add_box(B["f2BaseRoyal"], sx_st, sy_st + 0.012, sz_st, 0.92, 0.024, 0.52, max_step=None)
    # Interior mezzanine side landings & rear bridge (y = 2.95)
    add_box(B["f2BaseStone"], sx_st, 2.86, -24.85, 1.56, 0.18, 3.85, max_step=1.4)
    add_box(B["f2BaseGold"],  sx_st - sgn * 0.72, 3.38, -24.85, 0.08, 0.08, 3.80, max_step=None)
add_box(B["f2BaseStone"], 0.0, 2.86, -26.35, 9.70, 0.18, 1.48, max_step=1.5)
add_box(B["f2BaseGold"],  0.0, 3.38, -25.64, 9.60, 0.08, 0.08, max_step=None)
for bx in (-4.2, -2.8, -1.4, 0.0, 1.4, 2.8, 4.2):
    add_cyl(B["f2BaseGold"], bx, 3.14, -25.64, 0.045, 0.045, 0.44, segs=10)

# Raised 2-Tier Ice-Gothic Royal Throne Dais (y = 1.08, z = -23.35) & Sculpted Frozen Spire Throne!
add_box(B["f2BaseStone"], 0.0, 0.78, -23.35, 3.45, 0.20, 2.55, max_step=1.4)
add_box(B["f2BaseStone"], 0.0, 0.98, -23.35, 2.55, 0.20, 1.95, max_step=1.4)
add_box(B["f2BaseRoyal"], 0.0, 1.094, -23.35, 2.15, 0.022, 1.65, max_step=None)
# Sculpted Neo-Gothic Throne (seat at y = 1.50 matching Elsa seated transform!)
add_box(B["f2BaseStone"], 0.0, 1.29, -23.35, 1.12, 0.42, 0.96, max_step=None)
add_box(B["f2BaseRoyal"], 0.0, 1.52, -23.32, 0.96, 0.08, 0.84, max_step=None)
add_box(B["f2BaseStone"], 0.0, 2.52, -23.78, 1.18, 2.16, 0.18, max_step=None)
add_arch_frame(B["f2BaseGold"], 0.0, 1.55, -23.66, 1.08, 1.45, 0.95, 0.10, 0.14, segs=16)
add_cyl(B["f2BaseGold"],  0.0, 4.18, -23.78, 0.12, 0.01, 0.56, segs=12)
for sgn in (-1.0, 1.0):
    add_box(B["f2BaseStone"], sgn * 0.54, 1.68, -23.34, 0.14, 0.36, 0.88, max_step=None)

# ===========================================================================
# GROUP B: CUTAWAY EXTERIOR — SOARING 5-TIER PYRAMIDAL NEO-GOTHIC ICE-SPIRE CITADEL!
#          Matches media_1796645277960_ea719097.jpg tower-for-tower!
# ===========================================================================

# B1. TIER 1: Flanking 1F Gothic Pointed-Arch Colonnade Loggia Wings (x = +-2.55..+-6.25, y = 0.68..2.76)
for sgn in (-1.0, 1.0):
    # Main recessed Gothic wing wall
    add_box(B["f2FrontStone"], sgn * 4.45, 1.72, -15.48, 3.60, 2.08, 0.56, max_step=1.2)
    # 3 Rhythmically Spaced Dark Recessed Gothic Pointed-Arch Niches (matching reference colonnade wings!)
    for idx_a, ox in enumerate((3.12, 4.32, 5.52)):
        add_pointed_arch_niche(B["f2FrontStone"], B["f2FrontTimber"], B["f2FrontWindows"],
                               sgn * ox, 0.72, -15.16, 0.88, 1.12, 0.66, depth_z=0.18, ry=0.0, glowing=(idx_a == 1))
    # Molded wing cornice + thick snow-white frost parapet drift!
    add_box(B["f2FrontStone"], sgn * 4.45, 2.78, -15.32, 3.74, 0.16, 0.88, max_step=1.2)
    add_box(B["f2FrontGold"],  sgn * 4.45, 2.90, -15.26, 3.82, 0.10, 0.94, max_step=1.2)
    # Low icy-cyan pitched roof behind wing parapet (steeply tucked inward -> zero box!)
    add_gable_roof(B["f2FrontRoof"], sgn * 4.45, 2.86, -15.85, 3.40, 0.95, 1.15, overhang=0.06, max_step=1.1)

    # PAIR 1: Far-Outer Sentinel Spire Turrets (x = +-6.55, z = -15.45 -> spire tip y = 5.75!)
    add_corbel_tower(B["f2FrontStone"], B["f2FrontTimber"], B["f2FrontRoof"], B["f2FrontGold"], B["f2FrontWindows"],
                     sgn * 6.55, 0.68, 2.95, -15.45, 0.66, 2.25, h_needle=0.55, segs=26)

# B2. TIER 2: MONUMENTAL 3-RIBBED GLOWING CYAN GOTHIC GRAND PORTAL + SLIM FILIGREE 2F VIEWING BALCONY!
# 1F Monumental 3-Ribbed Pointed-Arch Grand Portal cleanly filling y = 0.68..2.75 directly beneath 2F balcony!
add_arch_frame(B["f2FrontStone"], 0.0, 0.68, -14.34, 2.96, 1.12, 0.96, 0.22, 0.22, segs=24)
add_arch_frame(B["f2FrontStone"], 0.0, 0.68, -14.50, 2.50, 1.06, 0.84, 0.18, 0.20, segs=22)
add_arch_frame(B["f2FrontStone"], 0.0, 0.68, -14.64, 2.08, 1.00, 0.72, 0.14, 0.18, segs=20)
# Glowing cyan Gothic pointed-arch tympanum & inner sanctuary light above hinged doors (z = -14.74)
add_box(B["f2FrontWindows"], 0.0, 2.08, -14.74, 1.92, 0.72, 0.04, max_step=None)
add_arch_frame(B["f2FrontGold"], 0.0, 1.56, -14.70, 1.65, 0.14, 0.68, 0.055, 0.04, segs=18, add_cols=False)

# INTEGRATED 2ND-FLOOR NEO-GOTHIC VIEWING BALCONY (exact walkable deck y = 2.95, x in [-2.80, 2.80], z in [-15.35, -12.35]!)
add_box(B["f2FrontStone"], 0.0, 2.86, -13.85, 5.55, 0.18, 2.96, max_step=1.4)   # sleek 0.18m deck, top = 2.950!
add_box(B["f2FrontGold"],  0.0, 2.962, -13.85, 2.05, 0.016, 2.05, max_step=None)
for sgn in (-1.0, 1.0):
    add_box(B["f2FrontStone"], sgn * 2.50, 2.50, -13.00, 0.30, 0.50, 1.50, rx=0.22, max_step=None)
    add_box(B["f2FrontStone"], sgn * 1.80, 2.58, -13.25, 0.22, 0.38, 1.32, rx=0.18, max_step=None)
# Open Pierced Gothic Pointed-Arch Balustrade surrounding 2F Viewing Balcony (y = 2.95..3.50)
add_box(B["f2FrontStone"], 0.0, 3.46, -12.40, 5.58, 0.09, 0.13, max_step=1.4)
add_box(B["f2FrontGold"],  0.0, 3.53, -12.40, 5.64, 0.055, 0.17, max_step=1.4)
for bx in (-2.68, -2.14, -1.60, -1.07, -0.53, 0.0, 0.53, 1.07, 1.60, 2.14, 2.68):
    add_cyl(B["f2FrontStone"], bx, 3.20, -12.40, 0.055, 0.048, 0.48, segs=12)
for sgn in (-1.0, 1.0):
    add_box(B["f2FrontStone"], sgn * 2.74, 3.46, -13.85, 0.13, 0.09, 2.90, max_step=1.4)
    add_box(B["f2FrontGold"],  sgn * 2.74, 3.53, -13.85, 0.17, 0.055, 2.96, max_step=1.4)
    for bz in (-12.90, -13.45, -14.00, -14.55, -15.10):
        add_cyl(B["f2FrontStone"], sgn * 2.74, 3.20, bz, 0.055, 0.048, 0.48, segs=12)
    add_box(B["f2FrontStone"], sgn * 2.74, 3.28, -12.40, 0.24, 0.64, 0.24, max_step=None)
    add_cyl(B["f2FrontGold"],  sgn * 2.74, 3.72, -12.40, 0.13, 0.01, 0.24, segs=12)

# SOARING 2F CATHEDRAL PORTAL ARCH + STEEP 66-DEGREE CENTRAL ICE-BLUE GOTHIC GABLE (NO flat roof overhang!)
add_box(B["f2FrontStone"], -1.62, 4.18, -15.52, 1.18, 2.46, 0.56, max_step=1.2)
add_box(B["f2FrontStone"],  1.62, 4.18, -15.52, 1.18, 2.46, 0.56, max_step=1.2)
add_box(B["f2FrontStone"],  0.00, 5.20, -15.52, 2.10, 0.92, 0.56, max_step=1.2)
# Double-ribbed soaring pointed cathedral arch above 2F balcony + sweeping 3D silver-frost scrollwork!
add_arch_frame(B["f2FrontStone"], 0.0, 2.95, -15.18, 2.54, 1.56, 1.38, 0.20, 0.22, segs=22)
add_arch_frame(B["f2FrontStone"], 0.0, 2.95, -15.32, 2.10, 1.48, 1.12, 0.16, 0.18, segs=20)
for sgn in (-1.0, 1.0):
    add_tube_path(B["f2FrontGold"], [
        (sgn * 1.55, 4.25, -15.06),
        (sgn * 1.05, 5.05, -15.08),
        (sgn * 0.48, 5.65, -15.10),
        (0.0,        6.18, -15.12),
    ], [0.075, 0.068, 0.056, 0.040], segs=10)
    add_tube_path(B["f2FrontGold"], [
        (sgn * 1.08, 5.12, -15.08),
        (sgn * 1.56, 5.60, -15.10),
        (sgn * 1.24, 6.04, -15.14),
    ], [0.052, 0.042, 0.024], segs=8)

# Steep Narrow Front-to-Back Central Ice-Blue Neo-Gothic Triangular Gable (x=0, peak y=8.15, clean pyramidal crest!)
add_gable_roof(B["f2FrontRoof"], 0.0, 4.85, -16.95, 3.55, 3.30, 3.45, ry=0.0, overhang=0.08, max_step=1.1)
for sgn in (-1.0, 1.0):
    add_tube_path(B["f2FrontGold"], [
        (sgn * 1.88, 4.86, -15.16),
        (sgn * 0.96, 6.52, -15.16),
        (0.0,        8.18, -15.16),
    ], [0.095, 0.085, 0.075], segs=10)
add_cyl(B["f2FrontGold"], 0.0, 8.58, -15.16, 0.058, 0.006, 0.82, segs=12)
# Glowing sapphire-cyan Gothic diamond rose lancet nested inside central steep gable!
add_elemental_diamond(B["f2FrontWindows"], 0.0, 6.22, -15.12, rx=0.38, ry=0.72, rz=0.06)
add_arch_frame(B["f2FrontStone"], 0.0, 5.45, -15.08, 0.88, 0.62, 0.78, 0.09, 0.10, segs=16)

# PAIR 2: Twin Foreground Gatehouse Needle-Spire Turrets (x = +-2.48, z = -14.32 -> tip y = 8.15!)
for sgn in (-1.0, 1.0):
    add_corbel_tower(B["f2FrontStone"], B["f2FrontTimber"], B["f2FrontRoof"], B["f2FrontGold"], B["f2FrontWindows"],
                     sgn * 2.48, 0.68, 3.95, -14.32, 0.54, 3.25, h_needle=0.95, segs=26)
    add_box(B["f2FrontBanners"], sgn * 3.12, 2.02, -15.05, 0.28, 0.96, 0.04, max_step=None)

# B3. TIER 3: 3 SYMMETRIC PAIRS OF STEPPED CORBELLED NEO-GOTHIC BELFRY WATCHTOWERS (6 SOARING SPIRES!)
# Tucked slender inner keep stone core (width <= 4.9 -> NEVER sticks out as a flat grey box in 3/4 view!)
add_box(B["f2FrontStone"], 0.0, 4.40, -17.65, 4.90, 2.95, 2.45, max_step=1.3)
add_box(B["f2FrontStone"], 0.0, 5.85, -18.00, 3.40, 2.20, 2.15, max_step=1.3)
for sgn in (-1.0, 1.0):
    # Flying Gothic buttress arches connecting mid towers to central keep!
    add_tube_path(B["f2FrontStone"], [
        (sgn * 3.55, 4.45, -17.35),
        (sgn * 2.45, 5.70, -17.70),
        (sgn * 1.25, 6.65, -18.00),
    ], [0.15, 0.13, 0.11], segs=10)

    # PAIR 3: Mid-Outer Corbelled Belfry Towers (x = +-5.05, z = -16.45 -> spire tip y = 8.40!)
    add_corbel_tower(B["f2FrontStone"], B["f2FrontTimber"], B["f2FrontRoof"], B["f2FrontGold"], B["f2FrontWindows"],
                     sgn * 5.05, 0.68, 4.55, -16.45, 0.76, 3.10, h_needle=0.75, segs=26)

    # PAIR 4: Mid-Upper Clustered Watchtowers (x = +-3.62, z = -17.35 -> spire tip y = 9.95!)
    add_corbel_tower(B["f2FrontStone"], B["f2FrontTimber"], B["f2FrontRoof"], B["f2FrontGold"], B["f2FrontWindows"],
                     sgn * 3.62, 0.68, 5.85, -17.35, 0.78, 3.25, h_needle=0.85, segs=26, lucarnes=4)

    # PAIR 5: High Inner Cathedral Flanking Towers (x = +-1.92, z = -17.90 -> spire tip y = 11.45!)
    add_corbel_tower(B["f2FrontStone"], B["f2FrontTimber"], B["f2FrontRoof"], B["f2FrontGold"], B["f2FrontWindows"],
                     sgn * 1.92, 2.95, 7.05, -17.90, 0.70, 3.40, h_needle=1.00, segs=26, lucarnes=4)

# B4. TIER 4: SOARING CENTRAL HIGH-GOTHIC CATHEDRAL KEEP & SKY-PIERCING SILVER-ICE NEEDLE (Peak Y = 14.08m!)
kx, kz = 0.0, -18.05
add_cyl(B["f2FrontStone"], kx, 7.12, kz, 1.24, 1.08, 3.35, segs=32, v_rings=4)
for k in range(8):
    a = (k / 8.0) * math.tau
    a_rib = a + math.pi / 8.0
    add_box(B["f2FrontStone"], kx + math.sin(a_rib) * 1.18, 7.12, kz + math.cos(a_rib) * 1.18, 0.16, 3.30, 0.22, ry=a_rib, max_step=None)
    add_cyl(B["f2FrontGold"],  kx + math.sin(a_rib) * 1.20, 8.95, kz + math.cos(a_rib) * 1.20, 0.09, 0.01, 0.42, segs=10)
    add_box(B["f2FrontWindows"], kx + math.sin(a) * 1.17, 7.25, kz + math.cos(a) * 1.17, 0.34, 1.48, 0.04, ry=a, max_step=None)
    add_arch_frame(B["f2FrontStone"], kx + math.sin(a) * 1.20, 6.50, kz + math.cos(a) * 1.20, 0.44, 1.05, 0.46, 0.07, 0.08, segs=14, ry=a)

add_cyl(B["f2FrontStone"], kx, 8.84, kz, 1.08, 1.22, 0.26, segs=32)
add_cyl(B["f2FrontGold"],  kx, 8.98, kz, 1.24, 1.22, 0.08, segs=32)
add_cyl(B["f2FrontTimber"], kx, 9.52, kz, 0.90, 0.86, 1.06, segs=28)
for k in range(8):
    a = (k / 8.0) * math.tau
    a_col = a + math.pi / 8.0
    add_cyl(B["f2FrontStone"], kx + math.sin(a_col) * 0.91, 9.52, kz + math.cos(a_col) * 0.91, 0.075, 0.07, 1.08, segs=12)
    add_box(B["f2FrontWindows"], kx + math.sin(a) * 0.89, 9.52, kz + math.cos(a) * 0.89, 0.28, 0.72, 0.04, ry=a, max_step=None)
add_cyl(B["f2FrontStone"], kx, 10.08, kz, 0.98, 1.04, 0.14, segs=32)

# Taller, Razor-Slender Faceted Glacial-Cyan Main Keep Spire (10.12..12.67) + Sky-Piercing Needle (12.67..14.08!)
add_gothic_spire(B["f2FrontRoof"], B["f2FrontGold"], kx, 10.12, kz, 1.04, 2.55, h_needle=1.35, segs=28, lucarnes=4)

# ===========================================================================
# GROUP C: HIGH-DETAIL ELEMENTAL SPIRIT DIAMOND
# ===========================================================================
add_elemental_diamond(B["f2ElementalDiamond"], 0.0, 0.0, 0.0, rx=0.22, ry=0.46, rz=0.14, pivot_gl=(0.0, 0.0, 0.0))

# ---------------------------------------------------------------------------
# 3. Convert BMesh Groups to Objects, Assign Atlas Tile UV Specs & Assert Bounds!
# ---------------------------------------------------------------------------
MAT_MAP = {
    "f2HallFloor":        (mat_floor,   TILE_MARBLE, 0.36),
    "f2BaseStone":        (mat_stone,   TILE_STONE,  0.42),
    "f2BaseRoof":         (mat_roof,    TILE_ROOF,   0.52),
    "f2BaseTimber":       (mat_dark,    TILE_STONE,  0.48),
    "f2BaseGold":         (mat_frost,   TILE_MARBLE, 0.50),
    "f2BaseRoyal":        (mat_royal,   TILE_ROYAL,  0.48),
    "f2BaseWindows":      (mat_window,  TILE_WINDOW, 0.72),
    "f2FrontStone":       (mat_stone,   TILE_STONE,  0.42),
    "f2FrontRoof":        (mat_roof,    TILE_ROOF,   0.52),
    "f2FrontTimber":      (mat_dark,    TILE_STONE,  0.48),
    "f2FrontGold":        (mat_frost,   TILE_MARBLE, 0.50),
    "f2FrontBanners":     (mat_royal,   TILE_ROYAL,  0.50),
    "f2FrontWindows":     (mat_window,  TILE_WINDOW, 0.72),
    "f2ElementalDiamond": (mat_crystal, TILE_GOLD,   0.50),
}

OBJS = {}
min_x, max_x = 1e9, -1e9
min_y, max_y = 1e9, -1e9
min_z, max_z = 1e9, -1e9

for name, bm in B.items():
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.normal_update()
    me = bpy.data.meshes.new(name + "Mesh")
    bm.to_mesh(me)
    bm.free()
    me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
    me.update()
    obj = bpy.data.objects.new(name, me)
    scene.collection.objects.link(obj)
    piv = (0.0, 0.0, 0.0) if name == "f2ElementalDiamond" else CASTLE_PIVOT_GL
    obj.location = gl_to_bl(*piv)
    obj.data.materials.append(MAT_MAP[name][0])
    OBJS[name] = (obj, piv)

    if name != "f2ElementalDiamond":
        for v in me.vertices:
            gx, gy, gz = bl_to_gl(v.co)
            wx, wy, wz = gx + piv[0], gy + piv[1], gz + piv[2]
            min_x = min(min_x, wx); max_x = max(max_x, wx)
            min_y = min(min_y, wy); max_y = max(max_y, wy)
            min_z = min(min_z, wz); max_z = max(max_z, wz)

print(f"NEO-GOTHIC CASTLE WORLD BOUNDS: X=[{min_x:.2f}, {max_x:.2f}], Y=[{min_y:.2f}, {max_y:.2f}], Z=[{min_z:.2f}, {max_z:.2f}]")
assert min_x >= -7.65 and max_x <= 7.65, f"Castle X bounds exceeded: [{min_x}, {max_x}]"
assert min_z >= -28.25 and max_z <= -10.20, f"Castle Z bounds exceeded: [{min_z}, {max_z}]"
assert 13.40 <= max_y <= 14.20, f"Central needle peak Y out of [13.40, 14.20]: {max_y}"

# ---------------------------------------------------------------------------
# 4. Crease-Angle Auto-Smooth (48 deg) + Mirror-Tiled Atlas UV Quantized Export!
# ---------------------------------------------------------------------------
def tri_wave(val):
    m = val % 2.0
    return m if m <= 1.0 else (2.0 - m)

def export_arch_creased_uv(obj, tile_rect, uv_scale, crease_deg=48.0):
    deps = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(deps)
    me = eval_obj.to_mesh()
    me.calc_loop_triangles()

    cos_thr = math.cos(math.radians(crease_deg))
    u0, u1, v0, v1 = tile_rect
    du, dv = u1 - u0, v1 - v0

    n_verts = len(me.vertices)
    v_gl_arr = [bl_to_gl(v.co) for v in me.vertices]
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

    pos_list = []; norm_list = []; uv_list = []; idx_list = []
    vert_map = {}

    for ti, tri in enumerate(me.loop_triangles):
        fn = tri_norms[ti]
        ax, ay, az = abs(fn[0]), abs(fn[1]), abs(fn[2])
        proj = 1 if (ay >= ax and ay >= az) else (0 if ax >= az else 2)
        for li in tri.loops:
            vi = me.loops[li].vertex_index
            vx, vy, vz = v_gl_arr[vi]
            sn = vert_tri_sn[(vi, ti)]
            if proj == 1:
                pu, pv = vx * uv_scale, vz * uv_scale
            elif proj == 0:
                pu, pv = vz * uv_scale, vy * uv_scale
            else:
                pu, pv = vx * uv_scale, vy * uv_scale
            uu = u0 + tri_wave(pu) * du
            vv = v0 + tri_wave(pv) * dv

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
for name, (obj, _piv) in OBJS.items():
    _mat, tile_r, uvs = MAT_MAP[name]
    data = export_arch_creased_uv(obj, tile_r, uvs, crease_deg=48.0)
    exported[name] = data
    total_v += data["vCount"]; total_t += data["iCount"] // 3
    print(f"EXPORT {name:18s}: {data['vCount']:5d} verts, {data['iCount']//3:5d} tris, b64={len(data['b64'])} chars")

js_payload = "const BLENDER_CASTLE_B64 = " + json.dumps(exported, separators=(",", ":")) + ";\n"
with open(EXPORT_JS_PATH, "w", encoding="utf-8") as f:
    f.write(js_payload)
print(f"TOTAL NEO-GOTHIC ICE-SPIRE CASTLE: {len(exported)} parts, {total_v} verts, {total_t} tris, payload={len(js_payload)} bytes")
assert len(js_payload) < 1250000, f"Castle payload too large: {len(js_payload)}"

# ---------------------------------------------------------------------------
# 5. Cycles Studio 3-View Preview Sheet (Heroic Front, 3/4 Fjord Vista, 1F Cutaway)
# ---------------------------------------------------------------------------
for _n, (obj, _p) in OBJS.items():
    obj.hide_render = True
    obj.hide_viewport = True

def place_castle_showcase(prefix, loc_bl, rot_z=0.0, scale=1.0, cutaway=False):
    root = bpy.data.objects.new(prefix + "_Root", None)
    scene.collection.objects.link(root)
    root.location = Vector(loc_bl)
    root.rotation_euler = Euler((0, 0, rot_z), 'XYZ')
    root.scale = Vector((scale, scale, scale))
    base_names  = ["f2HallFloor", "f2BaseStone", "f2BaseRoof", "f2BaseTimber", "f2BaseGold", "f2BaseRoyal", "f2BaseWindows"]
    front_names = ["f2FrontStone", "f2FrontRoof", "f2FrontTimber", "f2FrontGold", "f2FrontBanners", "f2FrontWindows"]
    for nm in (base_names if cutaway else (base_names + front_names)):
        src = OBJS[nm][0]
        o = bpy.data.objects.new(f"{prefix}_{nm}", src.data)
        scene.collection.objects.link(o)
        o.parent = root

place_castle_showcase("FrontExt", (-13.5, 0.0, 0.0), rot_z=0.0,               scale=0.68, cutaway=False)
place_castle_showcase("Fjord34",  (  0.0, 0.0, 0.0), rot_z=math.radians(-24), scale=0.72, cutaway=False)
place_castle_showcase("HallCut",  ( 13.8, 0.0, 0.0), rot_z=math.radians( 12), scale=0.68, cutaway=True)

bpy.ops.wm.save_as_mainfile(filepath=BLEND_PATH)
bpy.ops.mesh.primitive_plane_add(size=140.0, location=(0, 2.0, 0.0))
floor = bpy.context.active_object
floor.data.materials.append(make_material("SnowGround", (0.72, 0.84, 0.94, 1.0), roughness=0.32, coat=0.35))

world = bpy.data.worlds.new("WinterGothicSky")
scene.world = world
world.use_nodes = True
bg = world.node_tree.nodes.get("Background")
bg.inputs[0].default_value = (0.14, 0.24, 0.42, 1.0)
bg.inputs[1].default_value = 0.85

def add_area_light(name, loc, rot_deg, energy, size, color):
    ldata = bpy.data.lights.new(name=name, type='AREA')
    ldata.energy = energy; ldata.size = size; ldata.color = color
    lobj = bpy.data.objects.new(name=name, object_data=ldata)
    scene.collection.objects.link(lobj)
    lobj.location = Vector(loc)
    lobj.rotation_euler = Euler([math.radians(a) for a in rot_deg], 'XYZ')

add_area_light("SunKey",  ( 20.0, -32.0, 24.0), (58, 0,  28), 18000, 14.0, (1.00, 0.96, 0.92))
add_area_light("SkyFill", (-24.0, -24.0, 18.0), (66, 0, -40),  8500, 16.0, (0.64, 0.86, 1.00))
add_area_light("RimGlow", (  0.0,  24.0, 22.0), (-54, 0, 180), 10000, 16.0, (0.60, 0.92, 1.00))

cam_data = bpy.data.cameras.new("CastleCam")
cam_data.lens = 40
cam_obj = bpy.data.objects.new("CastleCam", cam_data)
scene.collection.objects.link(cam_obj)
cam_obj.location = Vector((0.0, -44.0, 11.2))
cam_obj.rotation_euler = Euler((math.radians(82.5), 0, 0), 'XYZ')
scene.camera = cam_obj

scene.render.engine = 'CYCLES'
scene.cycles.device = 'CPU'
scene.cycles.samples = 28
scene.cycles.use_denoising = False
scene.render.resolution_x = 1440
scene.render.resolution_y = 660
scene.render.resolution_percentage = 100
scene.render.filepath = PREVIEW_PATH
scene.render.image_settings.file_format = 'PNG'
bpy.ops.render.render(write_still=True)
print("RENDERED NEO-GOTHIC ICE-SPIRE CASTLE PREVIEW:", PREVIEW_PATH)
