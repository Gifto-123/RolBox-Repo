import bpy
import math
import json
from mathutils import Vector

# =====================================================================
# RUN THIS AFTER stickman_duo.py
# It builds the room, and then uses the timeline stored by the duo script to:
#   - cut the camera between wide / close shots (a new angle every 2-3 s)
#   - make the room gloomy on the bad day, and bright again in the time skip
# =====================================================================

# ---------------- SETTINGS ----------------
WALL_STYLE     = "PLASTER"   # "PLASTER" or "BRICK"
FLOOR_STYLE    = "WOOD"      # "WOOD" or "CONCRETE"
LIGHT_SHAFT    = True        # visible diagonal light beam from the window
SIDE_WALLS     = False       # left / right walls (False = only the back wall)
CEILING        = False       # roof (False = open top)
PAINTINGS      = True        # framed paintings on the back wall
HIDE_OLD_ENV   = True        # hide the flat window / beam / floor line from the first script
ANIMATE        = True        # camera cuts + gloomy/bright light (needs the duo script's timeline)

SUN_STRENGTH   = 4.0         # light coming through the window
FILL_POWER     = 600.0       # soft room light from the front (Watts)
WINDOW_FILL    = 300.0       # warm glow around the window (Watts)

# bad-day mood (fractions of the normal values above)
GLOOM_SUN      = 0.12
GLOOM_FILL     = 0.40
GLOOM_GLOW     = 0.20
GLOOM_OUTSIDE  = 0.25

WALL_COLORS    = ("#45474C", "#5A5C62")      # plaster dark / light
BRICK_COLORS   = ("#4C4C50", "#3A3A3E", "#1C1C1E")
WOOD_COLORS    = ("#6B4528", "#4E321C")
CONCRETE_COLORS = ("#505257", "#6A6C72")
TRIM_COLOR     = "#BEBBB4"   # window frame / sill / baseboard
GLOW_COLOR     = "#F0B060"   # what you see outside the window
SUN_COLOR      = (1.0, 0.75, 0.45)

# paintings: height (z) of the TOP row, kept above the labels / meters
PAINTING_TOP_Z = 4.95

# ---------------- ROOM SIZE ----------------
RX        = 3.2        # half width (x from -RX to +RX)
WALL_Y    = 0.6        # front face of the back wall (figures stand at y = 0)
WALL_T    = 0.2
FRONT_Y   = -8.0       # open front of the room (camera is inside)
ROOM_H    = 5.8        # back wall height (tall enough to fill the whole frame)

# window (on the back wall, left of the figures like the reference)
WIN_CX, WIN_W = -1.95, 0.7
WIN_BOTTOM, WIN_H = 1.2, 1.4
FT = 0.05              # frame thickness

# =====================================================================
# HELPERS
# =====================================================================
def hex_rgb(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c)

def rgba(h):
    return (*hex_rgb(h), 1.0)

def get_collection(name):
    coll = bpy.data.collections.get(name)
    if coll is None:
        coll = bpy.data.collections.new(name)
        bpy.context.scene.collection.children.link(coll)
    return coll

def clear_collection(coll):
    for o in list(coll.objects):
        bpy.data.objects.remove(o, do_unlink=True)

def move_to(obj, coll):
    for c in list(obj.users_collection):
        c.objects.unlink(obj)
    coll.objects.link(obj)

def box(name, center, size, mat, coll, no_shadow=False):
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    o = bpy.context.active_object
    o.scale = size
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.name = name
    o.data.materials.clear()
    o.data.materials.append(mat)
    move_to(o, coll)
    if no_shadow:
        try:
            o.visible_shadow = False
        except Exception:
            pass
    return o

def new_mat(name):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    try:
        m.node_tree.animation_data_clear()      # drop keys from earlier runs
    except Exception:
        pass
    m.node_tree.nodes.clear()
    return m, m.node_tree

def make_principled(nt):
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    nt.links.new(b.outputs['BSDF'], out.inputs['Surface'])
    return b

def set_blend(mat):
    for attr, val in (("surface_render_method", 'BLENDED'), ("blend_method", 'BLEND')):
        try:
            setattr(mat, attr, val)
        except Exception:
            pass

# =====================================================================
# MATERIALS
# =====================================================================
def solid_material(name, color_hex, rough=0.5, metal=0.0):
    m, nt = new_mat(name)
    b = make_principled(nt)
    b.inputs['Base Color'].default_value = rgba(color_hex)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    return m

def noise_material(name, c1, c2, rough, scale_big, scale_fine, bump):
    """Plaster / concrete: big soft blotches + fine bumpy grain (world-space, no seams)."""
    m, nt = new_mat(name)
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    big = nt.nodes.new('ShaderNodeTexNoise')
    fine = nt.nodes.new('ShaderNodeTexNoise')
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    bmp = nt.nodes.new('ShaderNodeBump')
    b = make_principled(nt)
    big.inputs['Scale'].default_value = scale_big
    big.inputs['Detail'].default_value = 6.0
    big.inputs['Roughness'].default_value = 0.55
    fine.inputs['Scale'].default_value = scale_fine
    fine.inputs['Detail'].default_value = 10.0
    ramp.color_ramp.elements[0].position = 0.3
    ramp.color_ramp.elements[0].color = rgba(c1)
    ramp.color_ramp.elements[1].position = 0.7
    ramp.color_ramp.elements[1].color = rgba(c2)
    bmp.inputs['Strength'].default_value = bump
    bmp.inputs['Distance'].default_value = 0.02
    b.inputs['Roughness'].default_value = rough
    L = nt.links.new
    L(geo.outputs['Position'], big.inputs['Vector'])
    L(geo.outputs['Position'], fine.inputs['Vector'])
    L(big.outputs['Fac'], ramp.inputs['Fac'])
    L(ramp.outputs['Color'], b.inputs['Base Color'])
    L(fine.outputs['Fac'], bmp.inputs['Height'])
    L(bmp.outputs['Normal'], b.inputs['Normal'])
    return m

def brick_wall_material(name, colors):
    m, nt = new_mat(name)
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    add = nt.nodes.new('ShaderNodeMath')
    comb = nt.nodes.new('ShaderNodeCombineXYZ')
    brick = nt.nodes.new('ShaderNodeTexBrick')
    bmp = nt.nodes.new('ShaderNodeBump')
    b = make_principled(nt)
    add.operation = 'ADD'
    brick.offset = 0.5
    brick.offset_frequency = 2
    brick.inputs['Color1'].default_value = rgba(colors[0])
    brick.inputs['Color2'].default_value = rgba(colors[1])
    brick.inputs['Mortar'].default_value = rgba(colors[2])
    brick.inputs['Scale'].default_value = 1.0
    brick.inputs['Mortar Size'].default_value = 0.012
    brick.inputs['Brick Width'].default_value = 0.24
    brick.inputs['Row Height'].default_value = 0.075
    bmp.inputs['Strength'].default_value = 0.6
    bmp.inputs['Distance'].default_value = 0.01
    b.inputs['Roughness'].default_value = 0.85
    L = nt.links.new
    L(geo.outputs['Position'], sep.inputs['Vector'])
    L(sep.outputs['X'], add.inputs[0])       # x + y works for back AND side walls
    L(sep.outputs['Y'], add.inputs[1])
    L(add.outputs['Value'], comb.inputs['X'])
    L(sep.outputs['Z'], comb.inputs['Y'])
    L(comb.outputs['Vector'], brick.inputs['Vector'])
    L(brick.outputs['Color'], b.inputs['Base Color'])
    L(brick.outputs['Fac'], bmp.inputs['Height'])
    L(bmp.outputs['Normal'], b.inputs['Normal'])
    return m

def wood_floor_material(name, colors):
    m, nt = new_mat(name)
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    comb = nt.nodes.new('ShaderNodeCombineXYZ')
    brick = nt.nodes.new('ShaderNodeTexBrick')
    mapn = nt.nodes.new('ShaderNodeMapping')
    grain = nt.nodes.new('ShaderNodeTexNoise')
    gramp = nt.nodes.new('ShaderNodeValToRGB')
    mix = nt.nodes.new('ShaderNodeMix')
    bmp = nt.nodes.new('ShaderNodeBump')
    b = make_principled(nt)
    brick.offset = 0.3
    brick.offset_frequency = 2
    brick.inputs['Color1'].default_value = rgba(colors[0])
    brick.inputs['Color2'].default_value = rgba(colors[1])
    brick.inputs['Mortar'].default_value = (0.01, 0.006, 0.003, 1.0)
    brick.inputs['Mortar Size'].default_value = 0.004
    brick.inputs['Brick Width'].default_value = 1.2
    brick.inputs['Row Height'].default_value = 0.14
    mapn.inputs['Scale'].default_value = (3.0, 90.0, 3.0)   # long grain along the planks
    grain.inputs['Scale'].default_value = 1.0
    grain.inputs['Detail'].default_value = 5.0
    gramp.color_ramp.elements[0].position = 0.3
    gramp.color_ramp.elements[0].color = (0.55, 0.55, 0.55, 1)
    gramp.color_ramp.elements[1].position = 0.7
    gramp.color_ramp.elements[1].color = (1, 1, 1, 1)
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    mix.inputs[0].default_value = 0.7
    bmp.inputs['Strength'].default_value = 0.15
    bmp.inputs['Distance'].default_value = 0.005
    b.inputs['Roughness'].default_value = 0.4
    L = nt.links.new
    L(geo.outputs['Position'], sep.inputs['Vector'])
    L(sep.outputs['X'], comb.inputs['X'])
    L(sep.outputs['Y'], comb.inputs['Y'])
    L(comb.outputs['Vector'], brick.inputs['Vector'])
    L(geo.outputs['Position'], mapn.inputs['Vector'])
    L(mapn.outputs['Vector'], grain.inputs['Vector'])
    L(grain.outputs['Fac'], gramp.inputs['Fac'])
    L(brick.outputs['Color'], mix.inputs[6])
    L(gramp.outputs['Color'], mix.inputs[7])
    L(mix.outputs[2], b.inputs['Base Color'])
    L(grain.outputs['Fac'], bmp.inputs['Height'])
    L(bmp.outputs['Normal'], b.inputs['Normal'])
    return m

def glass_material(name):
    m, nt = new_mat(name)
    b = make_principled(nt)
    b.inputs['Base Color'].default_value = (0.9, 0.95, 1.0, 1.0)
    b.inputs['Roughness'].default_value = 0.03
    b.inputs['Alpha'].default_value = 0.08
    set_blend(m)
    return m

def emission_material(name, color_hex, strength):
    m, nt = new_mat(name)
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = rgba(color_hex)
    em.inputs['Strength'].default_value = strength
    nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
    return m

def shaft_material(name):
    """Soft light shaft: fades toward the floor and toward its own edges."""
    m, nt = new_mat(name)
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    geo = nt.nodes.new('ShaderNodeNewGeometry')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    mr = nt.nodes.new('ShaderNodeMapRange')
    lw = nt.nodes.new('ShaderNodeLayerWeight')
    inv = nt.nodes.new('ShaderNodeMath')
    mul = nt.nodes.new('ShaderNodeMath')
    tr = nt.nodes.new('ShaderNodeBsdfTransparent')
    em = nt.nodes.new('ShaderNodeEmission')
    mix = nt.nodes.new('ShaderNodeMixShader')
    em.inputs['Color'].default_value = (1.0, 0.72, 0.38, 1.0)
    mr.inputs[1].default_value = 0.0
    mr.inputs[2].default_value = WIN_BOTTOM + WIN_H
    mr.inputs[3].default_value = 0.04
    mr.inputs[4].default_value = 0.22
    inv.operation = 'SUBTRACT'
    inv.inputs[0].default_value = 1.0
    mul.operation = 'MULTIPLY'
    L = nt.links.new
    L(geo.outputs['Position'], sep.inputs['Vector'])
    L(sep.outputs['Z'], mr.inputs[0])
    L(lw.outputs['Facing'], inv.inputs[1])
    L(mr.outputs['Result'], mul.inputs[0])
    L(inv.outputs['Value'], mul.inputs[1])
    L(mul.outputs['Value'], mix.inputs[0])
    L(tr.outputs[0], mix.inputs[1])
    L(em.outputs[0], mix.inputs[2])
    L(mix.outputs[0], out.inputs['Surface'])
    set_blend(m)
    try:
        m.use_backface_culling = False
    except Exception:
        pass
    return m

# =====================================================================
# BUILD
# =====================================================================
if bpy.context.object and bpy.context.object.mode != 'OBJECT':
    bpy.ops.object.mode_set(mode='OBJECT')

scene = bpy.context.scene
coll = get_collection("Room")
clear_collection(coll)

# hide the flat 2D environment from the first script
if HIDE_OLD_ENV:
    for n in ("Window_Frame", "Window_Pane", "Light_Beam", "Floor_Line"):
        o = bpy.data.objects.get(n)
        if o:
            o.hide_render = True
            o.hide_viewport = True

# make the pull-up bar and posts real metal
old_bar = bpy.data.materials.get("Env_Bar")
if old_bar is not None:
    old_bar.node_tree.nodes.clear()
    b = make_principled(old_bar.node_tree)
    b.inputs['Base Color'].default_value = rgba("#9A9AA0")
    b.inputs['Metallic'].default_value = 0.7
    b.inputs['Roughness'].default_value = 0.4

# ---------------- materials ----------------
if WALL_STYLE == "BRICK":
    mat_wall = brick_wall_material("Room_Wall", BRICK_COLORS)
else:
    mat_wall = noise_material("Room_Wall", WALL_COLORS[0], WALL_COLORS[1], 0.85, 1.5, 60.0, 0.25)

if FLOOR_STYLE == "CONCRETE":
    mat_floor = noise_material("Room_Floor", CONCRETE_COLORS[0], CONCRETE_COLORS[1], 0.6, 2.0, 80.0, 0.2)
else:
    mat_floor = wood_floor_material("Room_Floor", WOOD_COLORS)

mat_ceiling = solid_material("Room_Ceiling", "#9A9A9E", 0.9)
mat_trim    = solid_material("Room_Trim", TRIM_COLOR, 0.45)
mat_glass   = glass_material("Room_Glass")
mat_outside = emission_material("Room_Outside", GLOW_COLOR, 1.4)

# ---------------- shell: floor, ceiling, side walls ----------------
depth = (WALL_Y + WALL_T) - FRONT_Y
cy = (FRONT_Y + WALL_Y + WALL_T) / 2
box("Floor", (0, cy, -0.053),      # top sits 3 mm below z=0 to avoid z-fighting
    (2 * RX, depth, 0.1), mat_floor, coll)
if CEILING:
    box("Ceiling", (0, cy, ROOM_H + 0.05), (2 * RX, depth, 0.1), mat_ceiling, coll)
if SIDE_WALLS:
    box("Wall_Left", (-RX - 0.1, cy, ROOM_H / 2), (0.2, depth, ROOM_H), mat_wall, coll)
    box("Wall_Right", (RX + 0.1, cy, ROOM_H / 2), (0.2, depth, ROOM_H), mat_wall, coll)

# ---------------- back wall with a real window opening ----------------
wx0, wx1 = WIN_CX - WIN_W / 2, WIN_CX + WIN_W / 2
wz0, wz1 = WIN_BOTTOM, WIN_BOTTOM + WIN_H
wmid = (wz0 + wz1) / 2
wy = WALL_Y + WALL_T / 2

box("Wall_BackLeft", ((-RX + wx0) / 2, wy, ROOM_H / 2), (wx0 + RX, WALL_T, ROOM_H), mat_wall, coll)
box("Wall_BackRight", ((wx1 + RX) / 2, wy, ROOM_H / 2), (RX - wx1, WALL_T, ROOM_H), mat_wall, coll)
box("Wall_BelowWindow", (WIN_CX, wy, wz0 / 2), (WIN_W, WALL_T, wz0), mat_wall, coll)
box("Wall_AboveWindow", (WIN_CX, wy, (wz1 + ROOM_H) / 2), (WIN_W, WALL_T, ROOM_H - wz1), mat_wall, coll)

# baseboard
box("Baseboard", (0, WALL_Y - 0.02, 0.07), (2 * RX, 0.04, 0.14), mat_trim, coll)

# ---------------- window frame, mullions, sill, glass ----------------
box("Frame_Top", (WIN_CX, wy, wz1 - FT / 2), (WIN_W, 0.1, FT), mat_trim, coll)
box("Frame_Bottom", (WIN_CX, wy, wz0 + FT / 2), (WIN_W, 0.1, FT), mat_trim, coll)
box("Frame_Left", (wx0 + FT / 2, wy, wmid), (FT, 0.1, WIN_H - 2 * FT), mat_trim, coll)
box("Frame_Right", (wx1 - FT / 2, wy, wmid), (FT, 0.1, WIN_H - 2 * FT), mat_trim, coll)
box("Mullion_V", (WIN_CX, wy, wmid), (0.03, 0.08, WIN_H - 2 * FT), mat_trim, coll)
for i in (1, 2):
    box(f"Mullion_H{i}", (WIN_CX, wy, wz0 + WIN_H * i / 3), (WIN_W - 2 * FT, 0.072, 0.03), mat_trim, coll,
        no_shadow=True)      # no bar shadows: they showed as 2 lines on the floor
box("Window_Sill", (WIN_CX, WALL_Y - 0.08, wz0 - 0.017), (WIN_W + 0.16, 0.2, 0.04), mat_trim, coll)
box("Window_Glass", (WIN_CX, wy, wmid), (WIN_W - 2 * FT, 0.004, WIN_H - 2 * FT), mat_glass, coll, no_shadow=True)

# bright view outside (must not block the sun)
box("Outside_View", (WIN_CX + 1.0, WALL_Y + 1.4, 2.0), (7.0, 0.02, 4.5), mat_outside, coll, no_shadow=True)

# ---------------- paintings on the back wall ----------------
def set_ramp(ramp, stops):
    """stops = [(position, hex), ...] sorted by position."""
    els = ramp.color_ramp.elements
    first, last = els[0], els[1]
    first.position = stops[0][0]
    last.position = stops[-1][0]
    for pos, hx in stops[1:-1]:
        e = els.new(pos)
        e.color = rgba(hx)
    first.color = rgba(stops[0][1])
    last.color = rgba(stops[-1][1])

def art_sunset_material(name):
    """Wavy sunset bands: dark hills, orange horizon, pink and purple sky."""
    m, nt = new_mat(name)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    sep = nt.nodes.new('ShaderNodeSeparateXYZ')
    noise = nt.nodes.new('ShaderNodeTexNoise')
    sub = nt.nodes.new('ShaderNodeMath')
    ma = nt.nodes.new('ShaderNodeMath')
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    b = make_principled(nt)
    noise.inputs['Scale'].default_value = 2.5
    noise.inputs['Detail'].default_value = 4.0
    sub.operation = 'SUBTRACT'
    sub.inputs[1].default_value = 0.5
    ma.operation = 'MULTIPLY_ADD'
    ma.inputs[1].default_value = 0.3
    set_ramp(ramp, [(0.00, "#16202B"), (0.26, "#1B2733"), (0.30, "#F2733A"),
                    (0.48, "#F29B4B"), (0.68, "#B8467A"), (1.00, "#2B2060")])
    b.inputs['Roughness'].default_value = 0.75
    L = nt.links.new
    L(tc.outputs['Generated'], sep.inputs['Vector'])
    L(tc.outputs['Generated'], noise.inputs['Vector'])
    L(noise.outputs['Fac'], sub.inputs[0])
    L(sub.outputs['Value'], ma.inputs[0])
    L(sep.outputs['Z'], ma.inputs[2])
    L(ma.outputs['Value'], ramp.inputs['Fac'])
    L(ramp.outputs['Color'], b.inputs['Base Color'])
    return m

def art_rings_material(name):
    """Abstract concentric rings (mid-century style)."""
    m, nt = new_mat(name)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    mp = nt.nodes.new('ShaderNodeMapping')
    wave = nt.nodes.new('ShaderNodeTexWave')
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    b = make_principled(nt)
    mp.inputs['Location'].default_value = (-0.5, 0.0, -0.5)
    wave.wave_type = 'RINGS'
    wave.rings_direction = 'Y'
    wave.inputs['Scale'].default_value = 5.0
    wave.inputs['Distortion'].default_value = 1.2
    wave.inputs['Detail'].default_value = 2.0
    set_ramp(ramp, [(0.0, "#1F4E5A"), (0.33, "#E9DCC3"), (0.66, "#D98E32"), (1.0, "#7A2E2B")])
    b.inputs['Roughness'].default_value = 0.75
    L = nt.links.new
    L(tc.outputs['Generated'], mp.inputs['Vector'])
    L(mp.outputs['Vector'], wave.inputs['Vector'])
    L(wave.outputs['Fac'], ramp.inputs['Fac'])
    L(ramp.outputs['Color'], b.inputs['Base Color'])
    return m

def art_cells_material(name):
    """Geometric cell pattern in earthy colors."""
    m, nt = new_mat(name)
    tc = nt.nodes.new('ShaderNodeTexCoord')
    vor = nt.nodes.new('ShaderNodeTexVoronoi')
    ramp = nt.nodes.new('ShaderNodeValToRGB')
    b = make_principled(nt)
    vor.inputs['Scale'].default_value = 4.0
    ramp.color_ramp.interpolation = 'CONSTANT'
    set_ramp(ramp, [(0.0, "#EFE6D2"), (0.25, "#C8553D"), (0.5, "#2E4A3F"), (0.75, "#E3B04B")])
    b.inputs['Roughness'].default_value = 0.75
    L = nt.links.new
    L(tc.outputs['Generated'], vor.inputs['Vector'])
    L(vor.outputs['Distance'], ramp.inputs['Fac'])
    L(ramp.outputs['Color'], b.inputs['Base Color'])
    return m

def add_painting(name, cx, cz, w, h, frame_mat, canvas_mat, border=0.045):
    yf = WALL_Y - 0.029                      # 4 mm gap: frame no longer touches the wall
    box(name + "_Top",    (cx, yf, cz + h / 2 - border / 2), (w, 0.05, border), frame_mat, coll)
    box(name + "_Bottom", (cx, yf, cz - h / 2 + border / 2), (w, 0.05, border), frame_mat, coll)
    box(name + "_Left",   (cx - w / 2 + border / 2, yf, cz), (border, 0.05, h - 2 * border), frame_mat, coll)
    box(name + "_Right",  (cx + w / 2 - border / 2, yf, cz), (border, 0.05, h - 2 * border), frame_mat, coll)
    box(name + "_Canvas", (cx, WALL_Y - 0.020, cz),
        (w - 2 * border + 0.01, 0.01, h - 2 * border + 0.01), canvas_mat, coll)

if PAINTINGS:
    frame_black = solid_material("Frame_Black", "#17171A", 0.5)
    frame_oak   = solid_material("Frame_Oak", "#8B5A2B", 0.55)
    frame_gold  = solid_material("Frame_Gold", "#B8913A", 0.4, metal=0.6)
    add_painting("Painting_Sunset", 0.0, PAINTING_TOP_Z, 1.5, 0.95, frame_black, art_sunset_material("Art_Sunset"))
    add_painting("Painting_Rings", 2.05, 2.4, 0.55, 0.75, frame_oak, art_rings_material("Art_Rings"))
    add_painting("Painting_Cells", -1.7, PAINTING_TOP_Z, 0.55, 0.55, frame_gold, art_cells_material("Art_Cells"))

# ---------------- lights ----------------
def add_light(name, ltype, energy, color, loc):
    data = bpy.data.lights.new(name, ltype)
    data.energy = energy
    data.color = color
    obj = bpy.data.objects.new(name, data)
    obj.location = loc
    coll.objects.link(obj)
    return obj, data

# direction the sunlight travels (down, toward the camera, to the right)
SUN_DIR = Vector((0.41, -0.30, -0.60)).normalized()

sun, sun_d = add_light("Window_Sun", 'SUN', SUN_STRENGTH, SUN_COLOR, (0, 3, 6))
sun.rotation_mode = 'QUATERNION'
sun.rotation_quaternion = SUN_DIR.to_track_quat('-Z', 'Y')
try:
    sun_d.angle = math.radians(1.0)
except Exception:
    pass

fill, fill_d = add_light("Room_Fill", 'AREA', FILL_POWER, (0.75, 0.82, 1.0), (0, -1.5, 4.2))
fill_d.shape = 'RECTANGLE'
fill_d.size = 3.0
fill_d.size_y = 3.0
fill.rotation_euler = (math.radians(20), 0, 0)      # tilts toward the wall

glow, glow_d = add_light("Window_Glow", 'AREA', WINDOW_FILL, (1.0, 0.72, 0.42), (WIN_CX, WALL_Y - 0.05, wmid))
glow_d.shape = 'RECTANGLE'
glow_d.size = WIN_W
glow_d.size_y = WIN_H
glow.rotation_euler = (math.radians(-90), 0, 0)     # faces into the room

# ---------------- visible light shaft ----------------
shaft = None
if LIGHT_SHAFT:
    corners = [Vector((wx0, WALL_Y + 0.02, wz0)), Vector((wx1, WALL_Y + 0.02, wz0)),
               Vector((wx1, WALL_Y + 0.02, wz1)), Vector((wx0, WALL_Y + 0.02, wz1))]
    floor_pts = [c + SUN_DIR * ((c.z - 0.01) / -SUN_DIR.z) for c in corners]
    verts = [tuple(v) for v in corners + floor_pts]
    faces = [(0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
    me = bpy.data.meshes.new("Shaft_Mesh")
    me.from_pydata(verts, [], faces)
    me.update()
    shaft = bpy.data.objects.new("Light_Shaft", me)
    coll.objects.link(shaft)
    me.materials.append(shaft_material("Room_Shaft"))
    try:
        shaft.visible_shadow = False
    except Exception:
        pass

# ---------------- world (dark; the room is lit by the lights above) ----------------
if scene.world is None:
    scene.world = bpy.data.worlds.new("World")
if scene.world.node_tree is None:
    scene.world.use_nodes = True
wt = scene.world.node_tree
wt.nodes.clear()
bgn = wt.nodes.new('ShaderNodeBackground')
wout = wt.nodes.new('ShaderNodeOutputWorld')
bgn.inputs['Color'].default_value = (0.004, 0.004, 0.005, 1.0)
bgn.inputs['Strength'].default_value = 1.0
wt.links.new(bgn.outputs['Background'], wout.inputs['Surface'])

# ---------------- perspective camera inside the room ----------------
cam = bpy.data.objects.get("Stage_Cam")
if cam is None:
    cam = bpy.data.objects.new("Stage_Cam", bpy.data.cameras.new("Stage_Cam"))
    coll.objects.link(cam)
cd = cam.data
cd.type = 'PERSP'
cd.lens = 35
cd.sensor_fit = 'AUTO'
cd.clip_start = 0.1
cd.clip_end = 100
cam.location = (0, -7.6, 1.6)
cam.rotation_euler = (math.radians(90), 0, 0)
scene.camera = cam

scene.render.resolution_x = 1080
scene.render.resolution_y = 1920
try:
    scene.view_settings.view_transform = 'Standard'   # keeps the figure colors exact
except Exception:
    pass
try:
    scene.eevee.use_raytracing = True                 # Blender 4.2+: nicer bounce light
except Exception:
    pass

# =====================================================================
# ANIMATION: camera cuts + gloomy / bright room (timeline from stickman_duo.py)
# =====================================================================
raw = scene.get("sm_timeline")
if ANIMATE and raw:
    TL = json.loads(raw)
    END = TL["end"]

    # ---- camera: hard cuts (key the old spot one frame before the new one) ----
    try:
        cam.animation_data_clear()
    except Exception:
        pass
    prev = None
    for fr, x, y, z in TL["shots"]:
        if prev is not None:
            cam.location = prev
            cam.keyframe_insert("location", frame=fr - 1)
        cam.location = (x, y, z)
        cam.keyframe_insert("location", frame=fr)
        prev = (x, y, z)
    cam.location = prev
    cam.keyframe_insert("location", frame=END)

    # ---- mood: bright -> gloomy on the bad day -> bright again in the time skip ----
    d0, d1 = TL["dim_start"], TL["dim_end"]
    b0, b1 = TL["bright_start"], TL["bright_end"]

    def key_light(light_data, normal, gloom):
        for fr, val in ((1, normal), (d0, normal), (d1, normal * gloom),
                        (b0, normal * gloom), (b1, normal)):
            light_data.energy = val
            light_data.keyframe_insert("energy", frame=fr)

    key_light(sun_d, SUN_STRENGTH, GLOOM_SUN)
    key_light(fill_d, FILL_POWER, GLOOM_FILL)
    key_light(glow_d, WINDOW_FILL, GLOOM_GLOW)

    # the bright view outside the window dims too
    em_nodes = [n for n in mat_outside.node_tree.nodes if n.type == 'EMISSION']
    if em_nodes:
        strength = em_nodes[0].inputs['Strength']
        for fr, val in ((1, 1.4), (d0, 1.4), (d1, 1.4 * GLOOM_OUTSIDE),
                        (b0, 1.4 * GLOOM_OUTSIDE), (b1, 1.4)):
            strength.default_value = val
            strength.keyframe_insert("default_value", frame=fr)

    # the sun beam is only there when the sun is
    if shaft is not None:
        for fr, hidden in ((1, False), (d1 - 1, False), (d1, True), (b0, True), (b1, False)):
            shaft.hide_render = hidden
            shaft.keyframe_insert("hide_render", frame=fr)
            shaft.hide_viewport = hidden
            shaft.keyframe_insert("hide_viewport", frame=fr)

    scene.frame_set(100)

print("Room built. Press Numpad 0 for camera view, Space to play, Ctrl+F12 to render.")