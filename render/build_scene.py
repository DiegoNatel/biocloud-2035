"""BioCloud hero film: builds the whole scene in Blender (Cycles) and saves render/hero.blend.

Run:  blender -b --factory-startup -P render/build_scene.py
Then: blender -b render/hero.blend -P render/render_frames.py -- <options>

The film is rendered offline to an image sequence and scrubbed on scroll in the browser,
the same technique Terminal Industries uses for its hero. Everything here is procedural:
no downloaded models or textures (Blender's bundled studio HDRI is used for the spoon).

Units: metres. Truck nose points +X, ground is z = 0. Lead truck parks with its origin at x = 0.
"""
import bpy, bmesh, math, random, os
from mathutils import Vector, Matrix, Euler, Quaternion

random.seed(7)
HERE = os.path.dirname(os.path.abspath(__file__))
N_FRAMES = 420
SWITCH = 377            # from this frame on, frames are rendered with a transparent background

# ---------------------------------------------------------------- reset
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.name = 'Hero'
scene.frame_start, scene.frame_end = 0, N_FRAMES - 1
scene.render.fps = 30
scene.render.engine = 'CYCLES'
vl = scene.view_layers[0]

def coll(name, parent=None):
    c = bpy.data.collections.new(name)
    (parent or scene.collection).children.link(c)
    return c

C_ENV = coll('Environment')
C_LEAD = coll('TruckLead')
C_PARK = coll('TruckParked')
C_FX = coll('FX')
C_SPOON = coll('Spoon')

def key(obj, path, frame, value, index=-1):
    """Set obj.path = value and keyframe it."""
    if index >= 0:
        getattr(obj, path)[index] = value
    else:
        setattr(obj, path, value)
    obj.keyframe_insert(path, frame=frame, index=index)

def keys(obj, path, pairs, index=-1):
    for f, v in pairs:
        key(obj, path, f, v, index)

def prop_keys(idblock, name, pairs):
    for f, v in pairs:
        idblock[name] = float(v)
        idblock.keyframe_insert('["%s"]' % name, frame=f)

# ---------------------------------------------------------------- materials
def new_mat(name):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    return m

def principled(name, base, rough=.5, metal=0., coat=0., coat_rough=.03, spec=.5, aniso=0.):
    m = new_mat(name)
    p = m.node_tree.nodes['Principled BSDF']
    p.inputs['Base Color'].default_value = (*base, 1)
    p.inputs['Roughness'].default_value = rough
    p.inputs['Metallic'].default_value = metal
    p.inputs['Coat Weight'].default_value = coat
    p.inputs['Coat Roughness'].default_value = coat_rough
    p.inputs['Specular IOR Level'].default_value = spec
    p.inputs['Anisotropic'].default_value = aniso
    return m

def color_mix(N):
    mix = N.new('ShaderNodeMix'); mix.data_type = 'RGBA'
    ins = [i for i in mix.inputs if i.type == 'RGBA' and i.enabled]
    out = [o for o in mix.outputs if o.type == 'RGBA' and o.enabled][0]
    return mix, ins[0], ins[1], out

def nodes(m):
    return m.node_tree.nodes, m.node_tree.links

def math_node(N, op, a=None, b=None, L=None, clamp=False):
    n = N.new('ShaderNodeMath'); n.operation = op; n.use_clamp = clamp
    for i, v in enumerate((a, b)):
        if v is None: continue
        if isinstance(v, (int, float)): n.inputs[i].default_value = v
        else: L.new(v, n.inputs[i])
    return n.outputs[0]

def map_range(N, L, src, a, b, c, d, smooth=True):
    n = N.new('ShaderNodeMapRange')
    n.interpolation_type = 'SMOOTHSTEP' if smooth else 'LINEAR'
    n.clamp = True
    L.new(src, n.inputs['Value'])
    n.inputs['From Min'].default_value, n.inputs['From Max'].default_value = a, b
    n.inputs['To Min'].default_value, n.inputs['To Max'].default_value = c, d
    return n.outputs['Result']

def attr(N, name, kind):
    a = N.new('ShaderNodeAttribute'); a.attribute_type = kind; a.attribute_name = name
    return a

# --- node group: x-ray mask from the truck's scan progress (custom props on the instancer)
def build_mask_group():
    g = bpy.data.node_groups.new('XRMask', 'ShaderNodeTree')
    for nm in ('Mask', 'Band', 'XR', 'XV'):
        g.interface.new_socket(name=nm, in_out='OUTPUT', socket_type='NodeSocketFloat')
    N, L = g.nodes, g.links
    out = N.new('NodeGroupOutput')
    def prop(nm):
        a, b = attr(N, nm, 'OBJECT'), attr(N, nm, 'INSTANCER')
        return math_node(N, 'MAXIMUM', a.outputs['Fac'], b.outputs['Fac'], L)
    xr, xv = prop('xr'), prop('xv')
    tc = N.new('ShaderNodeTexCoord'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(tc.outputs['Object'], sep.inputs[0])
    scan = map_range(N, L, xr, 0, 1, 9.8, -14.4, smooth=False)
    d = math_node(N, 'SUBTRACT', sep.outputs['X'], scan, L)
    mask = map_range(N, L, d, -.25, .25, 0, 1)
    ad = math_node(N, 'ABSOLUTE', d, None, L)
    bnd = map_range(N, L, ad, 0, .9, 1, 0)
    act = math_node(N, 'MULTIPLY', math_node(N, 'GREATER_THAN', xr, .002, L), math_node(N, 'LESS_THAN', xr, .998, L), L)
    band = math_node(N, 'MULTIPLY', bnd, act, L)
    for nm, s in (('Mask', mask), ('Band', band), ('XR', xr), ('XV', xv)):
        L.new(s, out.inputs[nm])
    return g
MASK = build_mask_group()

def mask_node(m):
    N, L = nodes(m)
    g = N.new('ShaderNodeGroup'); g.node_tree = MASK
    return g

def scene_prop(N, name):
    return attr(N, name, 'VIEW_LAYER').outputs['Fac']

def xray_wrap(m, frost=(.82, .86, .9), keep=.34):
    """Blend a material into the 'digital twin' look: milky, half-transparent, cool rim light,
    with a bright band riding the scan front."""
    N, L = nodes(m)
    out = N['Material Output']
    base = out.inputs['Surface'].links[0].from_socket
    g = mask_node(m)
    tr = N.new('ShaderNodeBsdfTransparent')
    df = N.new('ShaderNodeBsdfPrincipled')
    df.inputs['Base Color'].default_value = (*frost, 1); df.inputs['Roughness'].default_value = .55
    op = map_range(N, L, g.outputs['XV'], 0, 1, keep, .0, smooth=False)
    mx = N.new('ShaderNodeMixShader'); L.new(op, mx.inputs[0]); L.new(tr.outputs[0], mx.inputs[1]); L.new(df.outputs[0], mx.inputs[2])
    lw = N.new('ShaderNodeLayerWeight'); lw.inputs['Blend'].default_value = .12
    rim = math_node(N, 'MULTIPLY', math_node(N, 'POWER', lw.outputs['Facing'], 3., L), map_range(N, L, g.outputs['XV'], 0, 1, .22, .0, smooth=False), L)
    em = N.new('ShaderNodeEmission'); em.inputs['Color'].default_value = (.62, .78, 1., 1); L.new(rim, em.inputs['Strength'])
    ad = N.new('ShaderNodeAddShader'); L.new(mx.outputs[0], ad.inputs[0]); L.new(em.outputs[0], ad.inputs[1])
    mix = N.new('ShaderNodeMixShader'); L.new(g.outputs['Mask'], mix.inputs[0]); L.new(base, mix.inputs[1]); L.new(ad.outputs[0], mix.inputs[2])
    be = N.new('ShaderNodeEmission'); be.inputs['Color'].default_value = (.75, .92, 1., 1)
    L.new(math_node(N, 'MULTIPLY', math_node(N, 'POWER', g.outputs['Band'], 2., L), 1.1, L), be.inputs['Strength'])
    fin = N.new('ShaderNodeAddShader'); L.new(mix.outputs[0], fin.inputs[0]); L.new(be.outputs[0], fin.inputs[1])
    L.new(fin.outputs[0], out.inputs['Surface'])
    return m

def glow_mat(name, color, strength_fn):
    """Emission that is fully transparent where strength is 0 (so hidden lines/dots leave no trace)."""
    m = new_mat(name)
    N, L = nodes(m)
    N.remove(N['Principled BSDF'])
    out = N['Material Output']
    s = strength_fn(m, N, L)
    em = N.new('ShaderNodeEmission'); em.inputs['Color'].default_value = (*color, 1); L.new(s, em.inputs['Strength'])
    tr = N.new('ShaderNodeBsdfTransparent')
    fac = math_node(N, 'MINIMUM', math_node(N, 'MULTIPLY', s, 4., L), 1., L)
    mx = N.new('ShaderNodeMixShader'); L.new(fac, mx.inputs[0]); L.new(tr.outputs[0], mx.inputs[1]); L.new(em.outputs[0], mx.inputs[2])
    L.new(mx.outputs[0], out.inputs['Surface'])
    return m

def bump(m, scale=300., strength=.12, detail=4., coord='Object', dist=.02):
    N, L = nodes(m)
    p = N['Principled BSDF']
    tc = N.new('ShaderNodeTexCoord')
    nz = N.new('ShaderNodeTexNoise'); nz.inputs['Scale'].default_value = scale; nz.inputs['Detail'].default_value = detail
    L.new(tc.outputs[coord], nz.inputs['Vector'])
    b = N.new('ShaderNodeBump'); b.inputs['Strength'].default_value = strength; b.inputs['Distance'].default_value = dist
    L.new(nz.outputs['Fac'], b.inputs['Height'])
    L.new(b.outputs['Normal'], p.inputs['Normal'])
    return m

# truck materials (each wrapped for the x-ray transition)
M_PAINT = principled('Paint', (.80, .81, .80), rough=.28, coat=1., coat_rough=.04)
# instancer can override the paint colour (props 'pr','pg','pb')
def paint_override(m):
    N, L = nodes(m)
    p = N['Principled BSDF']
    r, g_, b = (attr(N, c, 'INSTANCER').outputs['Fac'] for c in ('pr', 'pg', 'pb'))
    has = attr(N, 'hp', 'INSTANCER').outputs['Fac']
    comb = N.new('ShaderNodeCombineColor'); L.new(r, comb.inputs[0]); L.new(g_, comb.inputs[1]); L.new(b, comb.inputs[2])
    mix, A, B, R = color_mix(N)
    L.new(has, mix.inputs['Factor']); A.default_value = p.inputs['Base Color'].default_value
    L.new(comb.outputs[0], B); L.new(R, p.inputs['Base Color'])
paint_override(M_PAINT)
M_TRAIL = principled('TrailerSkin', (.74, .74, .72), rough=.32, metal=.35, coat=.3, coat_rough=.15)
bump(M_TRAIL, scale=40., strength=.03)
M_ALU = principled('Aluminium', (.78, .78, .77), rough=.28, metal=1., aniso=.4)
M_CHROME = principled('Chrome', (.92, .92, .92), rough=.05, metal=1.)
M_DARK = principled('DarkPlastic', (.018, .019, .02), rough=.45)
M_RUBBER = principled('Rubber', (.022, .022, .022), rough=.82, spec=.3)
bump(M_RUBBER, scale=120., strength=.25)
M_GLASS = principled('Glass', (.004, .005, .006), rough=.02, spec=.8)
M_STEEL = principled('Steel', (.08, .08, .085), rough=.5, metal=.6)
def lamp_mat(name, col, base_strength, night_strength):
    m = principled(name, (.9, .9, .9), rough=.05)
    N, L = nodes(m)
    p = N['Principled BSDF']
    p.inputs['Emission Color'].default_value = (*col, 1)
    s = map_range(N, L, scene_prop(N, 'lights'), 0, 1, base_strength, night_strength, smooth=False)
    L.new(s, p.inputs['Emission Strength'])
    return m
M_LAMPW = lamp_mat('LampWhite', (1., .9, .75), .2, 30.)
M_LAMPR = lamp_mat('LampRed', (1., .05, .02), .5, 12.)
M_LAMPA = lamp_mat('LampAmber', (1., .45, .05), .4, 10.)
M_TAPER = principled('TapeRed', (.55, .02, .03), rough=.3)
M_TAPEW = principled('TapeWhite', (.85, .85, .85), rough=.3)
for m in (M_PAINT, M_TRAIL, M_ALU, M_CHROME, M_DARK, M_RUBBER, M_GLASS, M_STEEL, M_LAMPW, M_LAMPR, M_LAMPA, M_TAPER, M_TAPEW):
    xray_wrap(m, keep=.30 if m in (M_TRAIL, M_PAINT) else .16)

# wireframe lines: revealed behind the scan front
def wire_strength(base, band_gain=6.):
    def fn(m, N, L):
        g = mask_node(m)
        s = math_node(N, 'ADD', math_node(N, 'MULTIPLY', g.outputs['Mask'], base, L), math_node(N, 'MULTIPLY', g.outputs['Band'], band_gain, L), L)
        fade = math_node(N, 'SUBTRACT', 1., scene_prop(N, 'wfade'), L)
        return math_node(N, 'MULTIPLY', s, fade, L)
    return fn
M_WIRE = glow_mat('Wire', (.74, .85, 1.), wire_strength(1.25, 4.))
M_WIRE_IN = glow_mat('WireInterior', (.8, .9, 1.), wire_strength(.75, 2.))
# surface dots: bright at the scan front, a sparse random subset stays lit
def dot_strength(m, N, L):
    g = mask_node(m)
    geo = N.new('ShaderNodeNewGeometry')
    keep = math_node(N, 'LESS_THAN', geo.outputs['Random Per Island'], .32, L)
    lvl = math_node(N, 'MULTIPLY', keep, map_range(N, L, g.outputs['XV'], 0, 1, 1.4, 2.6, smooth=False), L)
    s = math_node(N, 'ADD', math_node(N, 'MULTIPLY', g.outputs['Band'], 4.5, L), math_node(N, 'MULTIPLY', g.outputs['Mask'], lvl, L), L)
    return math_node(N, 'MULTIPLY', s, math_node(N, 'SUBTRACT', 1., scene_prop(N, 'wfade'), L), L)
M_DOTS = glow_mat('Dots', (.8, .92, 1.), dot_strength)
# rack LEDs (only visible once the skin goes translucent; they fade when the streams take off)
def led_mat(name, col, k):
    def fn(m, N, L):
        g = mask_node(m)
        geo = N.new('ShaderNodeNewGeometry')
        flick = map_range(N, L, geo.outputs['Random Per Island'], 0, 1, .35, 1.4, smooth=False)
        s = math_node(N, 'MULTIPLY', math_node(N, 'MULTIPLY', g.outputs['Mask'], flick, L), k, L)
        return math_node(N, 'MULTIPLY', s, math_node(N, 'SUBTRACT', 1., scene_prop(N, 'ledfade'), L), L)
    return glow_mat(name, col, fn)
M_LED = [led_mat('LedTeal', (.25, 1., .82), 7.), led_mat('LedBlue', (.45, .7, 1.), 7.), led_mat('LedAmber', (1., .6, .2), 6.)]

# ---------------------------------------------------------------- bmesh helpers
MATS = {}
def mat_index(me, m):
    if m.name not in [x.name for x in me.materials]:
        me.materials.append(m)
    return [x.name for x in me.materials].index(m.name)

class Part:
    """Accumulates geometry for one object with several materials."""
    def __init__(self, name):
        self.name, self.bm, self.mats = name, bmesh.new(), []
    def mi(self, m):
        if m not in self.mats: self.mats.append(m)
        return self.mats.index(m)
    def box(self, x0, x1, y0, y1, z0, z1, m, smooth=True):
        r = bmesh.ops.create_cube(self.bm, size=1.)
        for v in r['verts']:
            v.co = Vector((x0 if v.co.x < 0 else x1, y0 if v.co.y < 0 else y1, z0 if v.co.z < 0 else z1))
        i = self.mi(m)
        for f in {f for v in r['verts'] for f in v.link_faces}:
            f.material_index = i; f.smooth = smooth
        return r['verts']
    def cyl(self, p, axis, r, length, m, seg=24, r2=None):
        res = bmesh.ops.create_cone(self.bm, cap_ends=True, cap_tris=False, segments=seg, radius1=r, radius2=r if r2 is None else r2, depth=length)
        rot = {'X': Matrix.Rotation(math.pi / 2, 4, 'Y'), 'Y': Matrix.Rotation(math.pi / 2, 4, 'X'), 'Z': Matrix.Identity(4)}[axis]
        bmesh.ops.transform(self.bm, matrix=Matrix.Translation(p) @ rot, verts=res['verts'])
        i = self.mi(m)
        for f in {f for v in res['verts'] for f in v.link_faces}:
            f.material_index = i; f.smooth = True
        return res['verts']
    def lathe(self, prof, c, m, seg=48, closed=True):
        """Revolve (r, dy) profile around an axis parallel to Y through c."""
        rings = []
        for k in range(seg):
            a = 2 * math.pi * k / seg
            rings.append([self.bm.verts.new((c.x + r * math.cos(a), c.y + dy, c.z + r * math.sin(a))) for r, dy in prof])
        i = self.mi(m)
        n = len(prof)
        for k in range(seg):
            A, B = rings[k], rings[(k + 1) % seg]
            for j in range(n if closed else n - 1):
                j2 = (j + 1) % n
                f = self.bm.faces.new((A[j], B[j], B[j2], A[j2])); f.material_index = i; f.smooth = True
    def finish(self, coll, bevel=0., seg=2, subsurf=0, smooth_angle=None):
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=1e-5)
        bmesh.ops.recalc_face_normals(self.bm, faces=self.bm.faces)
        me = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(me); self.bm.free()
        for m in self.mats: me.materials.append(m)
        ob = bpy.data.objects.new(self.name, me); coll.objects.link(ob)
        if bevel:
            b = ob.modifiers.new('Bevel', 'BEVEL'); b.width = bevel; b.segments = seg; b.limit_method = 'ANGLE'
            b.angle_limit = math.radians(40); b.harden_normals = True
        if subsurf:
            s = ob.modifiers.new('Subsurf', 'SUBSURF'); s.levels = 1; s.render_levels = subsurf
        return ob

def tubes_from_segments(name, segs, r, m, coll):
    """Thin square tubes along line segments (crisp wireframe lines)."""
    bm = bmesh.new()
    for a, b in segs:
        a, b = Vector(a), Vector(b)
        d = b - a
        if d.length < 1e-4: continue
        q = d.normalized().to_track_quat('Z', 'Y').to_matrix()
        u, v = q.col[0] * r, q.col[1] * r
        ring_a = [bm.verts.new(a + u * sx + v * sy) for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
        ring_b = [bm.verts.new(b + u * sx + v * sy) for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
        for k in range(4):
            bm.faces.new((ring_a[k], ring_a[(k + 1) % 4], ring_b[(k + 1) % 4], ring_b[k]))
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(m)
    ob = bpy.data.objects.new(name, me); coll.objects.link(ob)
    ob.visible_shadow = False
    return ob

OCTA = [Vector(v) for v in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))]
OCTA_F = ((0, 2, 4), (2, 1, 4), (1, 3, 4), (3, 0, 4), (2, 0, 5), (1, 2, 5), (3, 1, 5), (0, 3, 5))
def dots_object(name, pts, r, m, coll, rjit=0.):
    bm = bmesh.new()
    for p in pts:
        rr = r * (1 + random.uniform(-rjit, rjit))
        vs = [bm.verts.new(Vector(p) + o * rr) for o in OCTA]
        for f in OCTA_F: bm.faces.new([vs[i] for i in f])
    me = bpy.data.meshes.new(name); bm.to_mesh(me); bm.free(); me.materials.append(m)
    for p in me.polygons: p.use_smooth = True
    ob = bpy.data.objects.new(name, me); coll.objects.link(ob)
    ob.visible_shadow = False
    return ob

def sample_surface(objs, n, filt=None):
    """Area-weighted random points on the evaluated surfaces of objs (object space == truck space)."""
    tris = []
    for ob in objs:
        me = ob.data
        me.calc_loop_triangles()
        for t in me.loop_triangles:
            a, b, c = (me.vertices[i].co for i in t.vertices)
            cen = (a + b + c) / 3
            if filt and not filt(cen, t.normal): continue
            area = ((b - a).cross(c - a)).length / 2
            if area > 1e-6: tris.append((area, a.copy(), b.copy(), c.copy(), t.normal.copy()))
    tot = sum(t[0] for t in tris)
    acc, cum = 0, []
    for t in tris:
        acc += t[0]; cum.append(acc)
    import bisect
    out = []
    for _ in range(n):
        k = bisect.bisect_left(cum, random.random() * tot)
        _, a, b, c, nrm = tris[min(k, len(tris) - 1)]
        u, v = random.random(), random.random()
        if u + v > 1: u, v = 1 - u, 1 - v
        out.append(a + (b - a) * u + (c - a) * v + nrm * .012)
    return out

# ---------------------------------------------------------------- the truck
TF, TLEN = 3.05, 16.15
TRX = TF - TLEN            # trailer rear x  (-13.1)
TR = .52                   # tyre radius

def rrect(zb, zt, hw, rt, rb, taper=.07):
    """Rounded-rectangle cross-section (y, z) with fixed vertex count; sides lean in toward the top."""
    pts = []
    def arc(cy, cz, r, a0, a1, n):
        for k in range(n):
            a = a0 + (a1 - a0) * k / n
            pts.append((cy + r * math.cos(a), cz + r * math.sin(a)))
    def line(p0, p1, n):
        for k in range(n):
            t = k / n
            pts.append((p0[0] + (p1[0] - p0[0]) * t, p0[1] + (p1[1] - p0[1]) * t))
    line((0, zb), (hw - rb, zb), 3)
    arc(hw - rb, zb + rb, rb, -math.pi / 2, 0, 3)
    line((hw, zb + rb), (hw, zt - rt), 6)
    arc(hw - rt, zt - rt, rt, 0, math.pi / 2, 5)
    line((hw - rt, zt), (-(hw - rt), zt), 8)
    arc(-(hw - rt), zt - rt, rt, math.pi / 2, math.pi, 5)
    line((-hw, zt - rt), (-hw, zb + rb), 6)
    arc(-(hw - rb), zb + rb, rb, math.pi, 1.5 * math.pi, 3)
    line((-(hw - rb), zb), (0, zb), 3)
    h = max(zt - zb, 1e-3)
    return [(y * (1 - taper * max(0, z - zb) / h), z) for y, z in pts]

CAB_SECTIONS = [  # x, z_bottom, z_top, half_width, top_radius, bottom_radius
    (8.74, 1.16, 1.52, .86, .18, .10),
    (8.66, 1.12, 1.70, .97, .24, .10),
    (8.40, 1.12, 1.86, 1.03, .30, .10),
    (7.85, 1.12, 1.96, 1.06, .32, .10),
    (7.10, 1.12, 2.03, 1.10, .32, .10),
    (6.66, 1.02, 2.12, 1.20, .30, .08),
    (6.42, .98, 2.42, 1.23, .27, .08),
    (6.24, .98, 2.66, 1.235, .26, .08),
    (6.06, .98, 2.86, 1.24, .25, .08),
    (5.80, .98, 3.08, 1.245, .24, .08),
    (5.30, .98, 3.19, 1.25, .24, .08),
    (4.85, .98, 3.44, 1.25, .24, .08),
    (4.40, .98, 3.90, 1.25, .22, .08),
    (4.02, .98, 4.05, 1.25, .20, .08),
    (3.80, .98, 4.05, 1.25, .20, .08),
]

def build_cab(part):
    bm = part.bm
    rings = []
    for x, zb, zt, hw, rt, rb in CAB_SECTIONS:
        rings.append([bm.verts.new((x, y, z)) for y, z in rrect(zb, zt, hw, rt, rb)])
    i_paint, i_glass = part.mi(M_PAINT), part.mi(M_GLASS)
    n = len(rings[0])
    for a, b in zip(rings, rings[1:]):
        for j in range(n):
            j2 = (j + 1) % n
            f = bm.faces.new((a[j], a[j2], b[j2], b[j])); f.material_index = i_paint; f.smooth = True
    for ring, sgn in ((rings[0], 1), (rings[-1], -1)):
        c = sum((v.co for v in ring), Vector()) / n
        cv = bm.verts.new(c)
        for j in range(n):
            f = bm.faces.new((ring[j], ring[(j + 1) % n], cv)); f.material_index = i_paint; f.smooth = True
    bm.normal_update()
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    for f in bm.faces:
        c, nm = f.calc_center_median(), f.normal
        ws = 5.98 < c.x < 6.55 and 2.25 < c.z < 3.0 and abs(c.y) < 1.0 and nm.x > .3
        side = 5.32 < c.x < 6.25 and 2.28 < c.z < 2.98 and abs(nm.y) > .7
        sleeper = 4.42 < c.x < 4.86 and 2.5 < c.z < 2.95 and abs(nm.y) > .7
        if ws or side or sleeper: f.material_index = i_glass

def wheel_set(part, x, yc, dual, rim=True):
    """Tyre(s) + polished rim + lug nuts around an axle at (x, ±yc)."""
    tyre = [(.30, -.125), (.33, -.138), (.43, -.142), (.485, -.132), (.512, -.10), (.52, -.05), (.52, .05), (.512, .10), (.485, .132), (.43, .142), (.33, .138), (.30, .125)]
    rimp = [(.0, .118), (.07, .118), (.09, .112), (.125, .1), (.15, .095), (.2, .06), (.255, .055), (.285, .09), (.296, .125), (.296, -.125), (.0, -.125)]
    hub = [(.0, .165), (.045, .16), (.07, .14), (.085, .118)]
    for s in (1, -1):
        offs = (.165, -.165) if dual else (0.,)
        for k, dy in enumerate(offs):
            c = Vector((x, s * (yc + dy), TR))
            sgn = s
            part.lathe([(r, sgn * y) for r, y in tyre], c, M_RUBBER, seg=56)
            if rim and k == 0:
                part.lathe([(r, sgn * y) for r, y in rimp], c, M_ALU, seg=48, closed=False)
                part.lathe([(r, sgn * y) for r, y in hub], c, M_CHROME, seg=32, closed=False)
                for q in range(10):
                    a = 2 * math.pi * q / 10
                    p = c + Vector((.145 * math.cos(a), sgn * .124, .145 * math.sin(a)))
                    part.cyl(p, 'Y', .016, .03, M_CHROME, seg=6)

def build_truck(coll, prefix, separate_wheels):
    objs = {}
    # ---- tractor body
    cab = Part(prefix + 'Cab'); build_cab(cab)
    objs['cab'] = cab.finish(coll, subsurf=2)
    t = Part(prefix + 'Tractor')
    # bumper, grille, lamps
    t.box(8.56, 9.0, -1.2, 1.2, .48, 1.02, M_PAINT)
    t.box(8.6, 9.03, -1.16, 1.16, .44, .58, M_DARK)
    t.box(8.62, 8.8, -.64, .64, 1.08, 1.62, M_CHROME)
    t.box(8.66, 8.81, -.56, .56, 1.13, 1.57, M_DARK)
    for k in range(7):
        z = 1.17 + k * .06
        t.box(8.70, 8.815, -.55, .55, z, z + .018, M_CHROME)
    for s in (1, -1):
        t.box(8.42, 8.72, s * .64 if s > 0 else -1.0, s * 1.0 if s > 0 else -.64, 1.26, 1.48, M_DARK)
        t.box(8.6, 8.74, s * .68 if s > 0 else -.96, s * .96 if s > 0 else -.68, 1.3, 1.44, M_LAMPW)
        t.box(8.9, 9.02, s * .9 if s > 0 else -1.1, s * 1.1 if s > 0 else -.9, .62, .7, M_LAMPA)
    # roof marker lamps and visor
    for k in range(5):
        y = -.5 + k * .25
        t.box(5.77, 5.85, y - .04, y + .04, 3.08, 3.14, M_LAMPA)
    # fenders over the steer axle
    for s in (1, -1):
        n = 16
        bm = t.bm
        ring_in, ring_out = [], []
        for k in range(n + 1):
            a = math.radians(6 + 168 * k / n)
            for lst, r in ((ring_out, .69), (ring_in, .6)):
                lst.append((7.45 + r * math.cos(a), TR + r * math.sin(a)))
        i = t.mi(M_PAINT)
        y0, y1 = s * .62, s * 1.07
        vo0 = [bm.verts.new((x, y0, z)) for x, z in ring_out]
        vo1 = [bm.verts.new((x, y1, z)) for x, z in ring_out]
        vi0 = [bm.verts.new((x, y0, z)) for x, z in ring_in]
        vi1 = [bm.verts.new((x, y1, z)) for x, z in ring_in]
        for k in range(n):
            for quad in ((vo0[k], vo0[k + 1], vo1[k + 1], vo1[k]), (vi0[k], vi1[k], vi1[k + 1], vi0[k + 1]),
                         (vo1[k], vo1[k + 1], vi1[k + 1], vi1[k]), (vo0[k], vi0[k], vi0[k + 1], vo0[k + 1])):
                f = bm.faces.new(quad); f.material_index = i; f.smooth = True
    # cab details: door seams, handles, grab rail, steps, air intake, visor, horns
    def sy(a, b, s):   # y-interval on side s (a < b, both positive)
        return (a, b) if s > 0 else (-b, -a)
    for s in (1, -1):
        t.box(5.27, 5.29, *sy(1.214, 1.226, s), 1.05, 2.98, M_DARK)          # door rear seam
        t.box(5.27, 6.28, *sy(1.214, 1.226, s), 1.04, 1.06, M_DARK)          # door bottom seam
        t.box(5.44, 5.62, *sy(1.222, 1.245, s), 1.9, 1.95, M_CHROME)         # handle
        t.box(5.12, 5.15, *sy(1.222, 1.25, s), 1.35, 2.55, M_CHROME)         # grab rail
        t.box(5.32, 6.2, *sy(1.214, 1.222, s), 2.26, 2.3, M_DARK)            # window sill
        t.box(5.5, 6.22, *sy(1.18, 1.3, s), .56, .6, M_ALU)                  # steps
        t.box(5.5, 6.22, *sy(1.18, 1.3, s), .82, .86, M_ALU)
        t.box(7.05, 7.7, *sy(1.03, 1.075, s), 1.48, 1.78, M_DARK)            # hood air intake
        for k in range(6):
            z = 1.51 + k * .045
            t.box(7.07, 7.68, *sy(1.07, 1.08, s), z, z + .015, M_STEEL)
        t.box(4.2, 5.0, *sy(1.24, 1.252, s), 1.62, 1.64, M_CHROME)           # sleeper trim line
        t.box(4.48, 4.82, *sy(1.205, 1.215, s), 2.5, 2.92, M_DARK)           # sleeper window frame
    t.box(5.92, 6.08, -1.15, 1.15, 3.04, 3.12, M_DARK)                       # sun visor
    for y in (-.35, .35):
        t.cyl(Vector((5.4, y, 3.24)), 'X', .035, .55, M_CHROME, seg=10)      # air horns
    t.box(8.45, 8.6, -.04, .04, 1.84, 1.9, M_CHROME)                         # hood ornament strip
    # mirrors
    for s in (1, -1):
        t.box(6.28, 6.36, s * 1.2 if s > 0 else -1.5, s * 1.5 if s > 0 else -1.2, 2.66, 2.7, M_DARK)
        t.box(6.2, 6.34, s * 1.46 if s > 0 else -1.62, s * 1.62 if s > 0 else -1.46, 2.2, 2.72, M_DARK)
        t.box(6.33, 6.345, s * 1.48 if s > 0 else -1.6, s * 1.6 if s > 0 else -1.48, 2.24, 2.68, M_CHROME)
    # chassis fairings, steps, frame, fifth wheel, deck, mud flaps
    for s in (1, -1):
        t.box(3.95, 6.62, s * 1.08 if s > 0 else -1.24, s * 1.24 if s > 0 else -1.08, .52, 1.0, M_PAINT)
        t.box(5.5, 6.25, s * 1.2 if s > 0 else -1.26, s * 1.26 if s > 0 else -1.2, .62, .7, M_DARK)
        t.box(-0.4, 8.6, s * .36 if s > 0 else -.52, s * .52 if s > 0 else -.36, .8, 1.02, M_STEEL)
        t.box(.5, .54, s * .62 if s > 0 else -1.22, s * 1.22 if s > 0 else -.62, .28, .95, M_RUBBER)
        t.box(3.6, 3.82, s * 1.0 if s > 0 else -1.26, s * 1.26 if s > 0 else -1.0, 1.1, 3.95, M_PAINT)
    t.box(1.65, 2.75, -.72, .72, 1.12, 1.24, M_STEEL)
    t.box(.4, 3.6, -.9, .9, 1.02, 1.06, M_STEEL)
    for s in (1, -1):   # drive axle housings
        for x in (2.6, 1.3):
            t.cyl(Vector((x, 0, TR)), 'Y', .09, 1.7, M_STEEL, seg=12)
    t.cyl(Vector((7.45, 0, TR)), 'Y', .07, 1.9, M_STEEL, seg=12)
    objs['tractor'] = t.finish(coll, bevel=.012, seg=2)

    # ---- trailer
    tr = Part(prefix + 'Trailer')
    tr.box(TRX, TF, -1.295, 1.295, 1.32, 4.08, M_TRAIL)
    x = TRX + .3
    while x < TF - .15:
        for s in (1, -1):
            tr.box(x - .025, x + .025, s * 1.295 if s > 0 else -1.307, s * 1.307 if s > 0 else -1.295, 1.36, 4.04, M_TRAIL)
        x += .6
    for s in (1, -1):
        y0, y1 = (1.29, 1.318) if s > 0 else (-1.318, -1.29)
        tr.box(TRX, TF, y0, y1, 3.98, 4.12, M_ALU)          # top rail
        tr.box(TRX, TF, y0, y1, 1.24, 1.46, M_ALU)          # bottom rail
        xx, k = TRX + .4, 0
        while xx < TF - .4:
            tr.box(xx, xx + .3, (y1 - .001) if s > 0 else (y0 - .004), (y1 + .004) if s > 0 else (y0 + .001), 1.33, 1.38, M_TAPER if k % 2 == 0 else M_TAPEW)
            xx += .6; k += 1
        for xm in (TF - .45, -5.0, TRX + .35):
            tr.box(xm - .05, xm + .05, (y1) if s > 0 else (y0 - .01), (y1 + .01) if s > 0 else y0, 1.4, 1.44, M_LAMPA if xm > TRX + 1 else M_LAMPR)
    tr.box(TF - .06, TF, -1.31, 1.31, 1.24, 4.12, M_ALU)    # front cap
    # rear frame and doors
    RX = TRX
    tr.box(RX - .12, RX + .02, -1.31, -1.14, 1.24, 4.12, M_ALU)
    tr.box(RX - .12, RX + .02, 1.14, 1.31, 1.24, 4.12, M_ALU)
    tr.box(RX - .12, RX + .02, -1.31, 1.31, 3.96, 4.12, M_ALU)
    tr.box(RX - .14, RX + .02, -1.31, 1.31, 1.18, 1.42, M_ALU)
    tr.box(RX - .06, RX, -1.14, -.012, 1.42, 3.96, M_TRAIL)
    tr.box(RX - .06, RX, .012, 1.14, 1.42, 3.96, M_TRAIL)
    for y in (-.86, -.3, .3, .86):
        tr.cyl(Vector((RX - .1, y, 2.69)), 'Z', .018, 2.5, M_CHROME, seg=8)
        tr.box(RX - .13, RX - .07, y - .08, y + .08, 2.0, 2.06, M_STEEL)
    for s in (1, -1):
        for z in (1.75, 2.69, 3.6):
            tr.box(RX - .1, RX - .04, s * 1.16 if s > 0 else -1.26, s * 1.26 if s > 0 else -1.16, z - .06, z + .06, M_STEEL)
        tr.box(RX - .16, RX - .12, s * .8 if s > 0 else -1.08, s * 1.08 if s > 0 else -.8, 1.08, 1.2, M_LAMPR)
    for y in (-.2, 0, .2):
        tr.box(RX - .14, RX - .1, y - .04, y + .04, 4.0, 4.06, M_LAMPR)
    tr.box(RX + .1, RX + .22, -1.2, 1.2, .46, .58, M_STEEL)   # underride guard
    for s in (1, -1):
        tr.box(RX + .12, RX + .2, s * .6 if s > 0 else -.7, s * .7 if s > 0 else -.6, .52, 1.24, M_STEEL)
    # sub-frame, slider, landing gear, mud flaps
    for s in (1, -1):
        tr.box(TRX + .2, TF - .3, s * .42 if s > 0 else -.54, s * .54 if s > 0 else -.42, 1.06, 1.3, M_STEEL)
    tr.box(-12.2, -9.4, -.6, .6, .98, 1.1, M_STEEL)
    for x in (-10.15, -11.4):
        tr.cyl(Vector((x, 0, TR)), 'Y', .08, 1.75, M_STEEL, seg=12)
    for s in (1, -1):
        tr.box(-.5, -.36, s * .64 if s > 0 else -.78, s * .78 if s > 0 else -.64, .24, 1.3, M_STEEL)
        tr.box(-.6, -.26, s * .58 if s > 0 else -.84, s * .84 if s > 0 else -.58, .2, .25, M_STEEL)
        tr.box(-12.08, -12.04, s * .62 if s > 0 else -1.2, s * 1.2 if s > 0 else -.62, .3, .95, M_RUBBER)
    tr.box(-.44, -.42, -.78, .78, .86, .9, M_STEEL)
    objs['trailer'] = tr.finish(coll, bevel=.01, seg=2)

    # ---- wheels
    axles = [(7.45, 1.06, False), (2.6, .92, True), (1.3, .92, True), (-10.15, .92, True), (-11.4, .92, True)]
    objs['wheels'] = []
    if separate_wheels:
        for k, (x, yc, dual) in enumerate(axles):
            w = Part(prefix + 'Axle%d' % k)
            wheel_set(w, 0., yc, dual)
            ob = w.finish(coll)
            for v in ob.data.vertices: v.co.z -= TR
            ob.location = (x, 0, TR)
            objs['wheels'].append(ob)
    else:
        w = Part(prefix + 'Wheels')
        for x, yc, dual in axles: wheel_set(w, x, yc, dual)
        objs['wheels'].append(w.finish(coll))
    for ob in [objs['cab'], objs['tractor'], objs['trailer']] + objs['wheels']:
        ob['xr'] = 0.0  # placeholder so Attribute(OBJECT) resolves; real value comes from the instancer

    # ---- digital-twin layer: wireframe edges, racks, LEDs, surface dots
    segs = []
    def box_edges(x0, x1, y0, y1, z0, z1):
        P = [(x, y, z) for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)]
        idx = [(0, 1), (2, 3), (4, 5), (6, 7), (0, 2), (1, 3), (4, 6), (5, 7), (0, 4), (1, 5), (2, 6), (3, 7)]
        for a, b in idx: segs.append((P[a], P[b]))
    box_edges(TRX - .02, TF + .02, -1.32, 1.32, 1.24, 4.12)
    x = TRX + .3
    while x < TF - .15:
        for s in (1, -1): segs.append(((x, s * 1.315, 1.36), (x, s * 1.315, 4.04)))
        x += 1.2
    for s in (1, -1):
        segs.append(((TRX, s * 1.32, 1.46), (TF, s * 1.32, 1.46)))
        segs.append(((TRX, s * 1.32, 3.98), (TF, s * 1.32, 3.98)))
    # cab: the loft's section rings and a few longitudinal lines
    for xs, zb, zt, hw, rt, rb in [CAB_SECTIONS[i] for i in (1, 5, 8, 11, 14)]:
        ring = rrect(zb, zt, hw * 1.004, rt, rb)
        for j in range(len(ring)):
            y0, z0 = ring[j]; y1, z1 = ring[(j + 1) % len(ring)]
            segs.append(((xs, y0, z0), (xs, y1, z1)))
    for j in (0, 5, 9, 12, 16, 20, 24, 28, 31, 35, 39):
        line = [(xs, *rrect(zb, zt, hw * 1.004, rt, rb)[j]) for xs, zb, zt, hw, rt, rb in CAB_SECTIONS]
        segs += list(zip(line, line[1:]))
    for x, yc, dual in axles:      # wheel circles
        for s in (1, -1):
            yy = s * (yc + (.3 if dual else .14))
            for rr in (.52, .3):
                pts = [(x + rr * math.cos(2 * math.pi * k / 28), yy, TR + rr * math.sin(2 * math.pi * k / 28)) for k in range(29)]
                segs += list(zip(pts, pts[1:]))
    box_edges(8.56, 9.02, -1.2, 1.2, .46, 1.02)
    for s in (1, -1):
        box_edges(3.95, 6.62, *(sorted((s * 1.08, s * 1.24))), .52, 1.0)
    objs['wire'] = tubes_from_segments(prefix + 'Wire', segs, .0042, M_WIRE, coll)

    # interior: storage cabinets of varied size along both walls (Terminal's nested boxes)
    segs = []
    leds = [[], [], []]
    x, s_ = TRX + .3, 1
    while x < TF - .9:
        w = random.choice((.9, 1.2, 1.2, 1.5, 1.8))
        for s in (1, -1):
            h = random.choice((1.6, 2.0, 2.3, 2.45))
            d0, d1 = s * .45, s * random.uniform(1.0, 1.18)
            box_edges(x, x + w, min(d0, d1), max(d0, d1), 1.42, 1.42 + h)
            nsh = random.choice((2, 3, 4))
            for k in range(1, nsh):
                z = 1.42 + h * k / nsh
                segs.append(((x, d0, z), (x + w, d0, z)))
            if random.random() < .5:   # a smaller box nested inside
                box_edges(x + .12, x + w - .12, min(d0, d1) + .08 * s * s, max(d0, d1) - .08, 1.42, 1.42 + h * .55)
            for k in range(int(w / .2)):
                for j in range(nsh):
                    if random.random() < .55:
                        r = random.random()
                        leds[0 if r < .62 else 1 if r < .9 else 2].append((x + .1 + k * .2, d0, 1.5 + h * (j + .5) / nsh))
        x += w + random.uniform(.15, .45)
    objs['interior'] = tubes_from_segments(prefix + 'Racks', segs, .0028, M_WIRE_IN, coll)
    objs['leds'] = [dots_object(prefix + 'Led%d' % i, pts, .012, M_LED[i], coll) for i, pts in enumerate(leds)]
    objs['led_pts'] = leds

    # surface dots (sampled on the solid geometry)
    surf = sample_surface([objs['trailer']], 4200) + sample_surface([objs['cab']], 1400) + sample_surface([objs['tractor']], 900)
    wpts = []
    for x, yc, dual in axles:
        for s in (1, -1):
            for _ in range(160):
                a, rr = random.uniform(0, 2 * math.pi), random.uniform(.25, .54)
                wpts.append(Vector((x + rr * math.cos(a), s * (yc + (.3 if dual else .15) + random.uniform(-.05, .05)), TR + rr * math.sin(a))))
    objs['dots'] = dots_object(prefix + 'Dots', surf + wpts, .011, M_DOTS, coll, rjit=.4)
    # headlights (real light so the lot gets pools of light at dusk)
    hl = []
    for s in (1, -1):
        ld = bpy.data.lights.new(prefix + 'Head%d' % (s > 0), 'SPOT')
        ld.energy = 0; ld.spot_size = math.radians(70); ld.spot_blend = .6; ld.color = (1, .9, .78); ld.shadow_soft_size = .08
        lo = bpy.data.objects.new(ld.name, ld); coll.objects.link(lo)
        lo.location = (8.8, s * .82, 1.37); lo.rotation_euler = (0, math.radians(-85), 0)
        hl.append(ld)
    objs['headlights'] = hl
    return objs

LEAD = build_truck(C_LEAD, 'L_', True)
PARK = build_truck(C_PARK, 'P_', False)
for c in (C_LEAD, C_PARK):
    vl.layer_collection.children[c.name].exclude = True

def instancer(name, c, loc, rotz=0., paint=None):
    e = bpy.data.objects.new(name, None)
    e.instance_type = 'COLLECTION'; e.instance_collection = c
    e.location = loc; e.rotation_euler = (0, 0, rotz)
    e['xr'] = 0.0; e['xv'] = 0.0
    if paint:
        e['hp'] = 1.0; e['pr'], e['pg'], e['pb'] = paint
    else:
        e['hp'] = 0.0; e['pr'] = e['pg'] = e['pb'] = 0.0
    scene.collection.objects.link(e)
    return e

lead = instancer('LeadTruck', C_LEAD, (0, 0, 0))

# ---------------------------------------------------------------- yard environment
def env_part(name):
    return Part(name)

M_ASPH = principled('Asphalt', (.06, .058, .055), rough=.86, spec=.35)
def asphalt(m, a=(.05, .048, .046), b=(.085, .08, .074), scale=.35):
    N, L = nodes(m)
    p = N['Principled BSDF']
    tc = N.new('ShaderNodeTexCoord')
    n1 = N.new('ShaderNodeTexNoise'); n1.inputs['Scale'].default_value = scale; n1.inputs['Detail'].default_value = 6
    L.new(tc.outputs['Object'], n1.inputs['Vector'])
    cr = N.new('ShaderNodeValToRGB'); cr.color_ramp.elements[0].color = (*a, 1); cr.color_ramp.elements[1].color = (*b, 1)
    cr.color_ramp.elements[0].position, cr.color_ramp.elements[1].position = .35, .7
    L.new(n1.outputs['Fac'], cr.inputs['Fac']); L.new(cr.outputs['Color'], p.inputs['Base Color'])
    n2 = N.new('ShaderNodeTexNoise'); n2.inputs['Scale'].default_value = 900; n2.inputs['Detail'].default_value = 2
    L.new(tc.outputs['Object'], n2.inputs['Vector'])
    bm_ = N.new('ShaderNodeBump'); bm_.inputs['Strength'].default_value = .35; bm_.inputs['Distance'].default_value = .004
    L.new(n2.outputs['Fac'], bm_.inputs['Height']); L.new(bm_.outputs['Normal'], p.inputs['Normal'])
    rr = map_range(N, L, n1.outputs['Fac'], .3, .8, .78, .93, smooth=False); L.new(rr, p.inputs['Roughness'])
asphalt(M_ASPH)
M_CONC = principled('Concrete', (.28, .27, .25), rough=.88)
asphalt(M_CONC, (.22, .21, .195), (.33, .315, .29), .5)
M_DIRT = principled('Dirt', (.22, .16, .11), rough=.95)
asphalt(M_DIRT, (.16, .12, .085), (.27, .2, .14), .08)
M_LINE = principled('Paint line', (.72, .7, .64), rough=.6)
M_YLINE = principled('Yellow line', (.75, .55, .08), rough=.6)
M_WALL = principled('Tilt-up wall', (.52, .49, .45), rough=.85)
def panel_joints(m, axis='X', spacing=7.5, width=.012, dark=.35):
    N, L = nodes(m)
    p = N['Principled BSDF']
    tc = N.new('ShaderNodeTexCoord'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(tc.outputs['Object'], sep.inputs[0])
    w = math_node(N, 'FLOORED_MODULO', sep.outputs[axis], spacing, L)
    j = math_node(N, 'LESS_THAN', w, .035, L)
    mix, A, B, R = color_mix(N); L.new(j, mix.inputs['Factor'])
    A.default_value = p.inputs['Base Color'].default_value
    B.default_value = tuple(c * dark for c in p.inputs['Base Color'].default_value[:3]) + (1,)
    L.new(R, p.inputs['Base Color'])
panel_joints(M_WALL)
bump(M_WALL, 60., .08)
M_ROOF = principled('Roof metal', (.2, .19, .18), rough=.5, metal=.6)
M_DOOR = principled('Dock door', (.62, .62, .6), rough=.45, metal=.4)
def ribs(m, axis='Z', freq=25., strength=.6):
    N, L = nodes(m)
    p = N['Principled BSDF']
    tc = N.new('ShaderNodeTexCoord')
    wv = N.new('ShaderNodeTexWave'); wv.wave_type = 'BANDS'; wv.bands_direction = axis
    wv.inputs['Scale'].default_value = freq; wv.inputs['Distortion'].default_value = 0
    L.new(tc.outputs['Object'], wv.inputs['Vector'])
    b = N.new('ShaderNodeBump'); b.inputs['Strength'].default_value = strength; b.inputs['Distance'].default_value = .02
    L.new(wv.outputs['Fac'], b.inputs['Height']); L.new(b.outputs['Normal'], p.inputs['Normal'])
ribs(M_DOOR, 'Z', 18.)
M_SHELTER = principled('Dock shelter', (.02, .02, .02), rough=.9)
M_WINDOW = principled('Office glass', (.02, .025, .03), rough=.05, spec=.9)
M_SHRUB = principled('Shrub', (.05, .09, .03), rough=.8)
bump(M_SHRUB, 12., .9)
M_POLE = principled('Pole', (.25, .25, .25), rough=.5, metal=.7)
M_FENCE = principled('Fence', (.35, .35, .35), rough=.4, metal=.8)
CONT_COLS = [(.34, .09, .06), (.08, .16, .28), (.62, .6, .55), (.45, .35, .2), (.12, .22, .18), (.5, .2, .1), (.7, .68, .63)]
M_CONT = []
for i, c in enumerate(CONT_COLS):
    m = principled('Container%d' % i, c, rough=.6, metal=.3)
    ribs(m, 'X', 9., .5)
    M_CONT.append(m)

def plane(name, x0, x1, y0, y1, z, m, coll=C_ENV):
    p = Part(name)
    v = [p.bm.verts.new(c) for c in ((x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z))]
    f = p.bm.faces.new(v); f.material_index = p.mi(m)
    ob = p.finish(coll)
    return ob

ground = plane('Ground', -900, 900, -900, 900, -.01, M_DIRT)
lot = plane('Lot', -75, 70, -32, -6.2, 0., M_ASPH)
road = plane('Road', -900, 900, -6.2, 6.2, .002, M_ASPH)
apron = plane('Apron', -60, 55, -38, -32, .0, M_CONC)
envp = Part('Markings')
for x in range(-900, 900, 12):
    envp.box(x, x + 3, -.08, .08, .003, .006, M_LINE, smooth=False)
for y in (-6.0, 6.0):
    envp.box(-900, 900, y - .07, y + .07, .003, .006, M_LINE, smooth=False)
for k in range(-6, 6):        # parking stalls in front of the docks
    x = k * 8.5 + 4 + 4.25
    envp.box(x - .07, x + .07, -31, -14, .003, .006, M_YLINE, smooth=False)
for k in range(-8, 4):
    x = k * 4.2
    envp.box(x - .06, x + .06, -12.5, -8.5, .003, .006, M_LINE, smooth=False)
envp.finish(C_ENV)

# warehouse with dock doors facing the yard (+Y)
wh = Part('Warehouse')
WX0, WX1, WY = -58, 52, -38
wh.box(WX0, WX1, WY - 34, WY, 0, 11.5, M_WALL, smooth=False)
wh.box(WX0 - .3, WX1 + .3, WY - 34.3, WY + .3, 11.5, 11.9, M_ROOF, smooth=False)
docks = []
for k in range(-6, 6):
    x = k * 8.5 + 4
    wh.box(x - 1.6, x + 1.6, WY - .02, WY + .03, 1.25, 4.4, M_DOOR, smooth=False)
    wh.box(x - 1.9, x - 1.6, WY, WY + .55, 1.1, 4.7, M_SHELTER)
    wh.box(x + 1.6, x + 1.9, WY, WY + .55, 1.1, 4.7, M_SHELTER)
    wh.box(x - 1.9, x + 1.9, WY, WY + .55, 4.4, 4.75, M_SHELTER)
    wh.box(x - 1.4, x + 1.4, WY, WY + .5, 0, 1.2, M_CONC)      # dock leveller pit
    wh.box(x - .12, x + .12, WY, WY + .25, 5.2, 5.45, M_LAMPA)  # dock lamp housing
    docks.append(x)
for x in (-52, -48, 42, 46):   # office windows at the corners
    wh.box(x, x + 3, WY - .01, WY + .02, 6, 8.5, M_WINDOW, smooth=False)
wh.finish(C_ENV)

# containers stacked west and east of the lot
cont = [Part('Containers%d' % i) for i in range(len(M_CONT))]
cont_boxes = []
def container(x, y, z, rot=False, ci=None):
    ci = random.randrange(len(M_CONT)) if ci is None else ci
    L_, W_, H_ = 12.19, 2.44, 2.59
    if rot:
        b = (x - W_ / 2, x + W_ / 2, y - L_ / 2, y + L_ / 2, z, z + H_)
    else:
        b = (x - L_ / 2, x + L_ / 2, y - W_ / 2, y + W_ / 2, z, z + H_)
    cont[ci].box(*b, M_CONT[ci], smooth=False)
    cont_boxes.append((b, rot))
for row in range(4):
    for col in range(3):
        h = random.choice((1, 2, 2, 3))
        for lv in range(h):
            container(-70 + col * 2.7, -30 + row * 13.0 + random.uniform(-.2, .2), lv * 2.6, rot=True)
for row in range(3):
    for lv in range(random.choice((1, 2))):
        container(60 + row * 2.7, -25, lv * 2.6, rot=True)
for k in range(4):
    for lv in range(random.choice((1, 2, 2))):
        container(-110 + k * 12.6, 14, lv * 2.6)
for i, p in enumerate(cont):
    if p.bm.verts: p.finish(C_ENV, bevel=.03, seg=1)
    else: p.bm.free()

# hedge along the road edge: each bush is a cluster of small leafy clumps (reads as foliage, not a blob)
sh = Part('Shrubs')
i_sh = sh.mi(M_SHRUB)
x = -85.
while x < 80:
    x += random.uniform(1.6, 3.2)
    if -22 < x < 14 and random.random() < .55: continue
    cx, cy = x, 8.7 + random.uniform(-.35, .35)
    rx, ry, rz = random.uniform(.8, 1.5), random.uniform(.6, .9), random.uniform(.55, .95)
    for _ in range(random.randint(26, 44)):
        u = Vector((random.gauss(0, .45), random.gauss(0, .45), abs(random.gauss(.35, .3))))
        p = Vector((cx + u.x * rx, cy + u.y * ry, min(u.z, 1.) * rz * 1.2))
        r = bmesh.ops.create_icosphere(sh.bm, subdivisions=1, radius=random.uniform(.16, .32))
        for v in r['verts']:
            v.co = v.co * (1 + random.uniform(-.25, .25)) + p
        for f in {f for v in r['verts'] for f in v.link_faces}: f.material_index = i_sh; f.smooth = True
sh.finish(C_ENV)
# fence and light poles
fn = Part('Fence')
for x in range(-80, 75, 3):
    fn.cyl(Vector((x, 7.4, 1.0)), 'Z', .03, 2.0, M_FENCE, seg=8)
fn.cyl(Vector((-2.5, 7.4, 1.98)), 'X', .025, 155, M_FENCE, seg=8)
fn.cyl(Vector((-2.5, 7.4, .9)), 'X', .012, 155, M_FENCE, seg=6)
POLES = (-60, -28, 18, 62)
for x in POLES:
    fn.cyl(Vector((x, -6.9, 6.0)), 'Z', .12, 12.0, M_POLE, seg=12)
    fn.box(x - .5, x + .5, -7.15, -6.65, 11.8, 12.05, M_POLE)
    fn.box(x - .45, x + .45, -7.1, -6.7, 11.75, 11.8, M_LAMPW)
fn.finish(C_ENV)

# distant tree line / hills so the horizon is not a perfect line
hl = Part('Horizon')
for k in range(220):
    a = 2 * math.pi * k / 220
    rr = random.uniform(380, 520)
    cx, cy = rr * math.cos(a), rr * math.sin(a)
    r = bmesh.ops.create_icosphere(hl.bm, subdivisions=2, radius=random.uniform(8, 22))
    hz = random.uniform(.18, .42)
    for v in r['verts']:
        v.co = Vector((v.co.x * 2.2, v.co.y * 2.2, v.co.z * hz)) + Vector((cx, cy, -1))
    i = hl.mi(M_SHRUB)
    for f in {f for v in r['verts'] for f in v.link_faces}: f.material_index = i; f.smooth = True
hl.finish(C_ENV)

# parked trucks: five backed into docks, four in the lot (ten in total with the lead truck)
PALETTE = [(.8, .81, .8), (.07, .08, .09), (.55, .05, .05), (.8, .81, .8), (.1, .18, .35), (.8, .81, .8), (.55, .55, .56), (.8, .81, .8), (.3, .32, .34)]
parked = []
# a truck backed into a dock is rotated so the nose points +Y; its rear (local x = TRX) sits at the wall
# docks 5 and 6 (x = -4.5, 4) stay empty: the opening camera move passes through those bays
for i, dx in enumerate((2, 3, 4, 7, 8, 9)):
    x = docks[dx]
    e = instancer('Parked%d' % i, C_PARK, (x, WY + .8 - TRX, 0), rotz=math.pi / 2, paint=PALETTE[i])
    parked.append(e)
for i, (x, y) in enumerate(((-45, -10.3), (30, -10.6), (55, -10.1))):
    e = instancer('ParkedLot%d' % i, C_PARK, (x, y, 0), rotz=math.pi + random.uniform(-.02, .02), paint=PALETTE[6 + i])
    parked.append(e)

# container dot grids (Terminal's point-cloud look on the yard boxes)
cpts = []
for (x0, x1, y0, y1, z0, z1), rot in cont_boxes:
    sp = .26
    faces = []
    if rot:   # long axis along Y; dots on the +X / -X long sides and the top
        faces = [('x', x1 + .02), ('x', x0 - .02)]
    else:
        faces = [('y', y1 + .02), ('y', y0 - .02)]
    for ax, c in faces:
        a0, a1 = (y0, y1) if ax == 'x' else (x0, x1)
        a = a0 + sp / 2
        while a < a1:
            z = z0 + sp / 2
            while z < z1:
                if random.random() < .82:
                    cpts.append((c, a, z) if ax == 'x' else (a, c, z))
                z += sp
            a += sp
    a = (y0 if rot else x0) + sp / 2
    while a < (y1 if rot else x1):
        b = (x0 if rot else y0) + sp / 2
        while b < (x1 if rot else y1):
            if random.random() < .5:
                cpts.append((b, a, z1 + .02) if rot else (a, b, z1 + .02))
            b += sp
        a += sp
def cdot_strength(m, N, L):
    geo = N.new('ShaderNodeNewGeometry'); sep = N.new('ShaderNodeSeparateXYZ'); L.new(geo.outputs['Position'], sep.inputs[0])
    sweep = map_range(N, L, scene_prop(N, 'cdots'), 0, 1, -95, 95, smooth=False)
    d = math_node(N, 'SUBTRACT', sweep, sep.outputs['X'], L)
    on = map_range(N, L, d, 0, 6, 0, 1)
    band = map_range(N, L, math_node(N, 'ABSOLUTE', d, None, L), 0, 5, 3, 0)
    keep = map_range(N, L, geo.outputs['Random Per Island'], 0, 1, .4, 1.3, smooth=False)
    s = math_node(N, 'ADD', math_node(N, 'MULTIPLY', on, keep, L), math_node(N, 'MULTIPLY', band, on, L), L)
    return math_node(N, 'MULTIPLY', s, math_node(N, 'SUBTRACT', 1., scene_prop(N, 'envoff'), L), L)
M_CDOTS = glow_mat('ContainerDots', (.78, .9, 1.), cdot_strength)
cdots = dots_object('ContainerDots', cpts, .03, M_CDOTS, C_ENV)

# ---------------------------------------------------------------- lighting & world
SUN_DIR = Vector((.3, .95, .05)).normalized()       # direction toward the sun: low, north-north-east
sun_d = bpy.data.lights.new('Sun', 'SUN'); sun_d.angle = math.radians(.8); sun_d.color = (1., .66, .4)
sun = bpy.data.objects.new('Sun', sun_d); scene.collection.objects.link(sun)
sun.rotation_euler = SUN_DIR.to_track_quat('Z', 'Y').to_euler()
keys(sun_d, 'energy', [(0, 5.5), (70, 5.0), (110, 2.2), (150, .25), (175, 0.)])
fill_d = bpy.data.lights.new('Moon', 'SUN'); fill_d.angle = math.radians(3); fill_d.color = (.55, .65, 1.)
fill = bpy.data.objects.new('Moon', fill_d); scene.collection.objects.link(fill)
fill.rotation_euler = Vector((-.4, -.5, .75)).normalized().to_track_quat('Z', 'Y').to_euler()
keys(fill_d, 'energy', [(90, 0.), (150, .12), (200, .08), (215, 0.)])
for i, x in enumerate(docks):   # dock lights wash the doors at dusk
    ld = bpy.data.lights.new('Dock%d' % i, 'SPOT'); ld.spot_size = math.radians(110); ld.spot_blend = .8; ld.color = (1., .72, .42)
    ld.shadow_soft_size = .15
    lo = bpy.data.objects.new(ld.name, ld); C_ENV.objects.link(lo)
    lo.location = (x, WY + .4, 5.2); lo.rotation_euler = (math.radians(25), 0, 0)
    keys(ld, 'energy', [(95, 0.), (140, 450.), (196, 450.), (212, 0.)])
for i, x in enumerate(POLES):
    ld = bpy.data.lights.new('Pole%d' % i, 'SPOT'); ld.spot_size = math.radians(120); ld.spot_blend = 1.; ld.color = (1., .82, .6)
    ld.shadow_soft_size = .4
    lo = bpy.data.objects.new(ld.name, ld); C_ENV.objects.link(lo)
    lo.location = (x, -6.9, 11.7)
    lo.rotation_euler = Vector((0, 0, 1)).to_track_quat('Z', 'Y').to_euler()
    keys(ld, 'energy', [(100, 0.), (145, 2600.), (196, 2600.), (212, 0.)])
for ob in (LEAD, PARK):
    for ld in ob['headlights']:
        keys(ld, 'energy', [(96, 0.), (130, 240.), (205, 240.), (214, 0.)])

world = bpy.data.worlds.new('World'); world.use_nodes = True; scene.world = world
WN, WL = world.node_tree.nodes, world.node_tree.links
for n in list(WN): WN.remove(n)
wout = WN.new('ShaderNodeOutputWorld')
sky = WN.new('ShaderNodeTexSky'); sky.sky_type = 'MULTIPLE_SCATTERING'
sky.sun_disc = True; sky.sun_size = math.radians(1.4); sky.sun_intensity = .6
sky.sun_elevation = math.asin(SUN_DIR.z)
sky.sun_rotation = math.atan2(SUN_DIR.x, SUN_DIR.y)   # verified by test render; see render notes
sky.altitude = 40; sky.air_density = 1.4; sky.aerosol_density = 2.2
bg_sky = WN.new('ShaderNodeBackground'); WL.new(sky.outputs['Color'], bg_sky.inputs['Color'])
keys(bg_sky.inputs['Strength'], 'default_value', [(0, .16), (80, .15), (120, .07), (160, .015), (190, .005), (212, 0.)])
hdri = WN.new('ShaderNodeTexEnvironment')
hdri.image = bpy.data.images.load(os.path.join(os.path.dirname(bpy.app.binary_path), '%d.%d' % bpy.app.version[:2], 'datafiles', 'studiolights', 'world', 'studio.exr'))
bg_h = WN.new('ShaderNodeBackground'); WL.new(hdri.outputs['Color'], bg_h.inputs['Color'])
keys(bg_h.inputs['Strength'], 'default_value', [(0, 0.), (352, 0.), (372, .2), (419, .2)])
add = WN.new('ShaderNodeAddShader'); WL.new(bg_sky.outputs[0], add.inputs[0]); WL.new(bg_h.outputs[0], add.inputs[1])
lp = WN.new('ShaderNodeLightPath')
mixw = WN.new('ShaderNodeMixShader')
WL.new(lp.outputs['Is Camera Ray'], mixw.inputs[0]); WL.new(add.outputs[0], mixw.inputs[1]); WL.new(bg_sky.outputs[0], mixw.inputs[2])
WL.new(mixw.outputs[0], wout.inputs['Surface'])

# scene-level animated values (read in shaders through Attribute 'VIEW_LAYER')
prop_keys(scene, 'lights', [(0, 0.), (95, 0.), (130, 1.), (205, 1.), (214, 0.)])
prop_keys(scene, 'cdots', [(0, 0.), (150, 0.), (196, 1.)])
prop_keys(scene, 'envoff', [(0, 0.), (198, 0.), (213, 1.)])
prop_keys(scene, 'wfade', [(0, 0.), (318, 0.), (352, 1.)])
prop_keys(scene, 'ledfade', [(0, 0.), (282, 0.), (300, 1.)])

# ---------------------------------------------------------------- truck animation
# lead truck drives in and stops (frames 0-70), then the scan sweeps nose → tail
keys(lead, 'location', [(0, -9.), (72, 0.)], index=0)
for w in LEAD['wheels']:
    keys(w, 'rotation_euler', [(0, 0.), (72, 9. / TR)], index=1)
prop_keys(lead, 'xr', [(0, 0.), (86, 0.), (142, 1.)])
prop_keys(lead, 'xv', [(0, 0.), (150, 0.), (205, .55), (240, 1.)])
for i, e in enumerate(parked):
    a = 150 + i * 4
    prop_keys(e, 'xr', [(0, 0.), (a, 0.), (a + 32, 1.)])
    prop_keys(e, 'xv', [(0, 0.), (a + 18, 0.), (a + 40, 1.)])
# environment and parked trucks drop out once the lot is dark: the lead trailer floats in a void
hide_frame = 213
for ob in list(C_ENV.objects) + parked:
    ob.hide_render = False; ob.keyframe_insert('hide_render', frame=hide_frame - 1)
    ob.hide_render = True; ob.keyframe_insert('hide_render', frame=hide_frame)
# the lead truck itself leaves once its lines have faded (the spoon owns the frame)
lead.hide_render = False; lead.keyframe_insert('hide_render', frame=354)
lead.hide_render = True; lead.keyframe_insert('hide_render', frame=355)

# ---------------------------------------------------------------- void dust
dust = []
def outside_trailer(p):
    return not (TRX - .6 < p[0] < TF + 6.5 and abs(p[1]) < 1.9 and p[2] < 4.8)
while len(dust) < 9000:
    p = (random.uniform(-60, 40), random.uniform(-40, 40), random.uniform(-6, 26))
    if outside_trailer(p): dust.append(p)
while len(dust) < 11500:   # denser around the trailer
    p = (random.uniform(-18, 6), random.uniform(-5, 5), random.uniform(.5, 6))
    if outside_trailer(p): dust.append(p)
def dust_strength(m, N, L):
    geo = N.new('ShaderNodeNewGeometry')
    r = map_range(N, L, geo.outputs['Random Per Island'], 0, 1, .15, 1.6, smooth=False)
    return math_node(N, 'MULTIPLY', r, scene_prop(N, 'dust'), L)
M_DUST = glow_mat('Dust', (.7, .86, 1.), dust_strength)
dust_ob = dots_object('Dust', dust, .016, M_DUST, C_FX, rjit=.6)
prop_keys(scene, 'dust', [(0, 0.), (120, 0.), (200, .6), (330, .6), (365, 0.)])

# ---------------------------------------------------------------- DNA: rack LEDs stream out and form a double helix
H_C = Vector((-3.6, 0, 2.72))      # helix centre (world; lead truck parked at x = 0)
H_R, H_H, H_T = .46, 2.05, 2.6      # radius, height, turns
def helix_pt(t, ph):
    a = t * H_T * 2 * math.pi + ph
    return Vector((H_R * math.cos(a), H_R * math.sin(a), (t - .5) * H_H))
PH_B = math.pi * .78
helix = bpy.data.objects.new('Helix', None); C_FX.objects.link(helix)
helix.location = H_C
def helix_mat(name, col, k):
    def fn(m, N, L):
        a = attr(N, 'hv', 'OBJECT').outputs['Fac']
        pa = attr(N, 'hv', 'INSTANCER').outputs['Fac']
        par = math_node(N, 'MAXIMUM', a, pa, L)
        geo = N.new('ShaderNodeNewGeometry')
        r = map_range(N, L, geo.outputs['Random Per Island'], 0, 1, .55, 1.25, smooth=False)
        return math_node(N, 'MULTIPLY', math_node(N, 'MULTIPLY', par, r, L), k, L)
    return glow_mat(name, col, fn)
M_HX_BB = helix_mat('HelixBackbone', (.82, .93, 1.), 3.2)
M_HX_DOT = helix_mat('HelixDots', (.7, .95, 1.), 6.)
M_HX_RUNG = [helix_mat('HelixRung%d' % i, c, 1.8) for i, c in enumerate(((1., .45, .3), (.4, .65, 1.), (1., .78, .3), (.6, .5, 1.)))]
bb_segs, dot_pts, rungs = [], [], [[], [], [], []]
NS = 360
for ph in (0, PH_B):
    pts = [helix_pt(k / NS, ph) for k in range(NS + 1)]
    bb_segs += list(zip(pts, pts[1:]))
    for k in range(0, NS + 1, 2):
        dot_pts.append(helix_pt(k / NS, ph) + Vector([random.uniform(-.012, .012) for _ in range(3)]))
NR = int(H_T * 10.5)
for k in range(NR):
    t = (k + .5) / NR
    a, b = helix_pt(t, 0), helix_pt(t, PH_B)
    mid = (a + b) / 2
    bi = (k * 7 + 3) % 4
    rungs[bi].append((a, mid)); rungs[[1, 0, 3, 2][bi]].append((mid, b))
hx_parts = [tubes_from_segments('HelixBackbone', bb_segs, .006, M_HX_BB, C_FX), dots_object('HelixDots', dot_pts, .011, M_HX_DOT, C_FX)]
hx_parts += [tubes_from_segments('HelixRung%d' % i, r, .0045, M_HX_RUNG[i], C_FX) for i, r in enumerate(rungs) if r]
for p in hx_parts:
    p.parent = helix
    p['hv'] = 0.0
    prop_keys(p, 'hv', [(0, 0.), (296, 0.), (330, 1.), (352, 1.), (370, 0.)])
keys(helix, 'rotation_euler', [(280, 0.), (380, 2.4)], index=2)
SPOON_C = Vector((-3.6, 0, 2.05))
keys(helix, 'location', [(344, H_C.copy()), (372, SPOON_C + Vector((0, 0, .03)))])
keys(helix, 'scale', [(344, Vector((1, 1, 1))), (372, Vector((.012, .012, .012)))])

# streams: one object per (colour, delay group); shape keys carry each dot from its LED to the helix
def stream_objects():
    out = []
    led_world = [[Vector(p) for p in pts] for pts in LEAD['led_pts']]  # lead truck parked at the origin
    targets = []
    for k in range(4000):
        t = random.random(); r = random.random()
        if r < .66: e = helix_pt(t, 0 if r < .33 else PH_B)
        else:
            kk = int(t * NR); tk = (kk + .5) / NR
            e = helix_pt(tk, 0).lerp(helix_pt(tk, PH_B), random.random())
        targets.append(e + H_C)
    random.shuffle(targets)
    ti = 0
    for ci, pts in enumerate(led_world):
        random.shuffle(pts)
        groups = [pts[g::4] for g in range(4)]
        for gi, grp in enumerate(groups):
            bm = bmesh.new()
            starts, mids, ends = [], [], []
            for p in grp:
                e = targets[ti % len(targets)]; ti += 1
                mid = p.lerp(e, .5) + Vector((random.uniform(.6, 1.8), -p.y * 1.1 + random.uniform(-.3, .3), (p.z - 2.65) * 1.2 + random.uniform(-.3, .3)))
                vs = [bm.verts.new(p + o * .0085) for o in OCTA]
                for f in OCTA_F: bm.faces.new([vs[i] for i in f])
                starts.append(p); mids.append(mid); ends.append(e)
            me = bpy.data.meshes.new('Stream%d_%d' % (ci, gi)); bm.to_mesh(me); bm.free()
            me.materials.append(M_STREAM[ci])
            ob = bpy.data.objects.new(me.name, me); C_FX.objects.link(ob); ob.visible_shadow = False
            ob.shape_key_add(name='Basis')
            km, ke = ob.shape_key_add(name='Mid'), ob.shape_key_add(name='End')
            for j in range(len(starts)):
                for q in range(6):
                    vi = j * 6 + q
                    off = OCTA[q] * .0085
                    km.data[vi].co = mids[j] + off
                    ke.data[vi].co = ends[j] + off
            a = 282 + gi * 7
            # quadratic-ish path: rise toward the curl point, then settle on the helix
            for kb, pairs in ((km, [(a, 0.), (a + 14, 1.), (a + 30, 0.)]), (ke, [(a, 0.), (a + 14, .25), (a + 30, 1.)])):
                for f, v in pairs:
                    kb.value = v; kb.keyframe_insert('value', frame=f)
            ob['sv'] = 0.0
            prop_keys(ob, 'sv', [(0, 0.), (a - 1, 0.), (a + 2, 1.), (a + 30, 1.), (a + 38, 0.)])
            out.append(ob)
    return out
def stream_mat(name, col):
    def fn(m, N, L):
        return math_node(N, 'MULTIPLY', attr(N, 'sv', 'OBJECT').outputs['Fac'], 7., L)
    return glow_mat(name, col, fn)
M_STREAM = [stream_mat('StreamTeal', (.25, 1., .82)), stream_mat('StreamBlue', (.45, .7, 1.)), stream_mat('StreamAmber', (1., .6, .2))]
streams = stream_objects()

# ---------------------------------------------------------------- the teaspoon (real proportions: 15 cm)
def build_spoon():
    """Parametric teaspoon: oval bowl, narrow neck, flared handle with a gentle S in profile."""
    L_ = .150
    nu, nv = 120, 28
    X0 = -.002                   # bowl tip; bowl centre sits at x = .027 (moved to the origin below)
    def xof(u): return X0 + u * (L_ - X0)
    def half_width(u):           # u: 0 = bowl tip, 1 = handle end
        x = xof(u)
        t = (x - .027) / .029
        bowl = .0165 * math.sqrt(max(0., 1 - t * t)) if x < .056 else 0.
        if x < .045: neck = 0.
        elif x < .066: neck = .0042
        else: neck = .0042 + (.0068 - .0042) * ((x - .066) / (L_ - .066)) ** 1.4
        w = max(bowl, neck)
        if x > L_ - .009:
            e = (x - (L_ - .009)) / .009
            w *= math.sqrt(max(0., 1 - e * e)) ** .7
        return max(w, 1e-5)
    def centre_z(u):
        x = xof(u)
        if x < .05: return 0.
        t = (x - .05) / (L_ - .05)
        return .016 * (3 * t * t - 2 * t * t * t) - .002 * math.sin(t * math.pi * 2) * (1 - t)
    def bowl_depth(u, v):
        x = xof(u)
        if x > .056: return 0.
        t = (x - .027) / .029
        r2 = min(1., t * t + v * v)
        return -.0075 * (1 - r2) ** 1.25
    bm = bmesh.new()
    grid = []
    for i in range(nu + 1):
        u = i / nu
        u = u * u * (3 - 2 * u) * .25 + u * .75     # denser near both ends
        hw = half_width(u)
        row = []
        for j in range(nv + 1):
            v = -1 + 2 * j / nv
            z = centre_z(u) + bowl_depth(u, v)
            row.append(bm.verts.new((xof(u) - .027, v * hw, z)))
        grid.append(row)
    for i in range(nu):
        for j in range(nv):
            bm.faces.new((grid[i][j], grid[i + 1][j], grid[i + 1][j + 1], grid[i][j + 1]))
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-6)
    for f in bm.faces: f.smooth = True
    me = bpy.data.meshes.new('Spoon'); bm.to_mesh(me); bm.free()
    m = principled('SpoonSteel', (.86, .86, .85), rough=.07, metal=1., aniso=.25)
    bump(m, 3000., .01)
    me.materials.append(m)
    ob = bpy.data.objects.new('Spoon', me); C_SPOON.objects.link(ob)
    so = ob.modifiers.new('Thickness', 'SOLIDIFY'); so.thickness = .0016; so.offset = -1.; so.use_even_offset = True; so.use_rim = True
    sb = ob.modifiers.new('Smooth', 'SUBSURF'); sb.levels = 1; sb.render_levels = 2
    return ob, m
spoon, spoon_mat = build_spoon()
# DNA powder: a soft white heap in the bowl
pw = bpy.data.meshes.new('Powder')
bm = bmesh.new()
bmesh.ops.create_uvsphere(bm, u_segments=64, v_segments=32, radius=1.)
for v in bm.verts:
    n = v.co.copy()
    z = max(n.z, 0)
    rad = (n.x * n.x + n.y * n.y) ** .5
    jitter = 1 + .06 * math.sin(n.x * 23 + n.y * 17) + .04 * math.sin(n.y * 31 - n.z * 13)
    v.co = Vector((n.x * .0185 * jitter, n.y * .0122 * jitter, (z * .0085 + min(n.z, 0) * .002) * jitter))
for f in bm.faces: f.smooth = True
bm.to_mesh(pw); bm.free()
powder = bpy.data.objects.new('Powder', pw); C_SPOON.objects.link(powder)
pm = principled('DNA powder', (.97, .97, .955), rough=.95, spec=.15)
pp = pm.node_tree.nodes['Principled BSDF']
pp.inputs['Subsurface Weight'].default_value = .6; pp.inputs['Subsurface Scale'].default_value = .004
bump(pm, 2600., .9, 8.)
pw.materials.append(pm)
powder.parent = spoon
powder.location = (0, 0, -.0045)
dsp = powder.modifiers.new('Grain', 'DISPLACE')
tex = bpy.data.textures.new('grain', 'CLOUDS'); tex.noise_scale = .0018; tex.noise_depth = 2
dsp.texture = tex; dsp.strength = .0011; dsp.texture_coords = 'OBJECT'
sub = powder.modifiers.new('Sub', 'SUBSURF'); sub.levels = 1; sub.render_levels = 2
powder.modifiers.move(1, 0)

spoon_root = bpy.data.objects.new('SpoonRoot', None); C_SPOON.objects.link(spoon_root)
spoon.parent = spoon_root
spoon.rotation_euler = (math.radians(-4), math.radians(-6), 0)
keys(spoon_root, 'location', [(330, SPOON_C + Vector((0, 0, -.9))), (366, SPOON_C)])
keys(spoon_root, 'rotation_euler', [(330, Euler((0, 0, math.radians(-58)))), (419, Euler((0, 0, math.radians(-18))))])
keys(powder, 'scale', [(352, Vector((.001, .001, .001))), (374, Vector((1, 1, 1)))])
for ob in (spoon, powder):
    ob.hide_render = True; ob.keyframe_insert('hide_render', frame=329)
    ob.hide_render = False; ob.keyframe_insert('hide_render', frame=330)
# studio softboxes for the spoon
for nm, loc, size, en in (('KeySoftbox', (-.2, -.45, .55), (.7, .18), 9.), ('RimSoftbox', (.45, .35, .22), (.12, .6), 1.4), ('TopSoftbox', (.05, .1, .7), (.25, .9), 4.)):
    ld = bpy.data.lights.new(nm, 'AREA'); ld.shape = 'RECTANGLE'; ld.size, ld.size_y = size; ld.color = (1, .98, .96)
    lo = bpy.data.objects.new(nm, ld); C_SPOON.objects.link(lo)
    lo.location = SPOON_C + Vector(loc)
    lo.rotation_euler = (-Vector(loc)).to_track_quat('-Z', 'Y').to_euler()
    lo.rotation_euler = Vector(loc).normalized().to_track_quat('Z', 'Y').to_euler()
    keys(ld, 'energy', [(330, 0.), (366, en)])

# ---------------------------------------------------------------- camera
cam_d = bpy.data.cameras.new('Camera'); cam_d.clip_start = .01; cam_d.clip_end = 3000; cam_d.sensor_width = 36
cam = bpy.data.objects.new('Camera', cam_d); scene.collection.objects.link(cam); scene.camera = cam
tgt = bpy.data.objects.new('CamTarget', None); scene.collection.objects.link(tgt)
tc_ = cam.constraints.new('TRACK_TO'); tc_.target = tgt; tc_.track_axis = 'TRACK_NEGATIVE_Z'; tc_.up_axis = 'UP_Y'
SHOTS = [  # frame, camera position, look-at, focal length (mm)
    (0,   (-7.5, -17.5, 1.1), (-7.5, 0, 2.45), 32),
    (34,  (-2.0, -16.0, 1.5), (-3.5, 0, 2.3), 32),
    (70,  (19.0, -6.0, 10.0), (-2.5, 0, 1.8), 30),
    (100, (20.0, 16.0, 12.5), (-3.0, -2.5, 1.2), 30),
    (142, (10.0, 20.0, 13.0), (-4.5, -4.0, 1.4), 30),
    (172, (26.0, 30.0, 30.0), (-6.0, -16.0, 0.0), 28),
    (200, (22.0, 28.0, 34.0), (-8.0, -18.0, 0.0), 28),
    (222, (-8.0, 22.0, 12.0), (-6.0, 0, 2.6), 30),
    (240, (-22.0, 0.4, 2.8),  (0.0, 0, 2.7), 28),
    (262, (-12.4, 0.0, 2.72), (2.0, 0, 2.7), 24),
    (284, (-8.6, 0.0, 2.74),  (2.0, 0, 2.7), 24),
    (330, (-8.0, -.4, 2.82),  H_C + Vector((0, 0, -.05)), 30),
    (352, (-5.4, -.3, 2.45),  SPOON_C + Vector((0, 0, .05)), 45),
    (376, (-3.92, -.3, 2.33), SPOON_C + Vector((.035, -.008, .0)), 95),
    (419, (-3.89, -.33, 2.34), SPOON_C + Vector((.035, -.008, .0)), 95),
]
for f, p, t, lens in SHOTS:
    key(cam, 'location', f, Vector(p)); key(tgt, 'location', f, Vector(t)); key(cam_d, 'lens', f, lens)
cam_d.dof.use_dof = True
cam_d.dof.focus_object = tgt
keys(cam_d.dof, 'aperture_fstop', [(0, 8.), (225, 8.), (245, 22.), (330, 22.), (352, 10.), (376, 14.)])

# ---------------------------------------------------------------- render settings
r = scene.render
r.resolution_x, r.resolution_y, r.resolution_percentage = 1600, 900, 100
r.use_motion_blur = False   # each frame must be sharp: the reader can stop on any of them
cy = scene.cycles
cy.device = 'GPU'; cy.samples = 96; cy.adaptive_threshold = .03; cy.use_denoising = True
try: cy.denoiser = 'OPTIX'
except Exception: pass
cy.max_bounces = 8; cy.diffuse_bounces = 3; cy.glossy_bounces = 4; cy.transmission_bounces = 4; cy.transparent_max_bounces = 64
cy.caustics_reflective = False; cy.caustics_refractive = False
cy.sample_clamp_indirect = 6.
scene.view_settings.view_transform = 'AgX'
try: scene.view_settings.look = 'AgX - Medium High Contrast'
except Exception: pass
scene.view_settings.exposure = 0.

# compositor: soft bloom on the glowing lines and dots
ng = bpy.data.node_groups.new('Comp', 'CompositorNodeTree')
scene.compositing_node_group = ng
ng.interface.new_socket(name='Image', in_out='OUTPUT', socket_type='NodeSocketColor')
rl = ng.nodes.new('CompositorNodeRLayers')
gl = ng.nodes.new('CompositorNodeGlare')
gl.inputs['Type'].default_value = 'Bloom'
gl.inputs['Quality'].default_value = 'High'
gl.inputs['Threshold'].default_value = .85
gl.inputs['Strength'].default_value = .55
gl.inputs['Size'].default_value = .62
go = ng.nodes.new('NodeGroupOutput')
ng.links.new(rl.outputs['Image'], gl.inputs['Image'])
ng.links.new(gl.outputs['Image'], go.inputs['Image'])

prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'OPTIX'
prefs.get_devices()
for d in prefs.devices: d.use = d.type == 'OPTIX'

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(HERE, 'hero.blend'))
print('SAVED', os.path.join(HERE, 'hero.blend'))
