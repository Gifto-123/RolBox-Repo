import bpy
import math
import bisect
import json
from mathutils import Vector, Matrix

# =====================================================================
# MOTIVATION vs DISCIPLINE  -  "WHY YOU QUIT ON DAY 12"   (33 s Short)
#
#   BEAT 1  HOOK       (0-3 s)    same start, same reps, both meters full
#   BEAT 2  HOLDING    (3-10 s)   DAY 1 / 5 / 12: BOTH keep going, meters sink slowly
#   BEAT 3  FADING     (10-15 s)  Motivation slows, fails, hangs on ... then drops
#   BEAT 4  UGLY REP   (15-20 s)  Discipline grinds out one rep anyway
#   BEAT 5  TIME SKIP  (20-29 s)  DAY 20 / 45 / 70, quick graph
#   BEAT 6  ENDING     (29-33 s)  "DO IT ANYWAY", Motivation comes back, loop
#
# RUN ORDER:  1) this file   2) stickman_room.py
# Then press Space to play, or Ctrl+F12 to render (1080x1920).
# (Captions / day cards are a frame-change handler: they work in playback
#  and in render. If you save + reopen the .blend, re-run both scripts once.)
#
# UPDATE: text-overlap fix
#   - dim_material: transparent back-face sorting turned off
#   - Big_Plane (band behind the big cards): alpha 0.6 -> 0.94, and the band
#     height now fits the text instead of being oversized
#   - Graph_Panel: alpha 0.82 -> 0.92 so the figures don't show through it
#
# UPDATE 2: FRAMING FIX (characters cut in half, clipped text)
#   The camera is 1080x1920 (portrait) with a 35 mm lens and sensor_fit AUTO.
#   In portrait the 36 mm sensor runs along the HEIGHT, so the picture is only
#   0.289 x distance wide on each side of the centre (0.514 x distance tall).
#   Example: at 5.4 m the frame is only +-1.56 m wide, so a camera shifted to
#   x = 0.8 saw half of the other character.
#   - every shot is now either
#       (a) a CENTRED two-shot far enough back that both characters + both
#           labels + both meters fit, or
#       (b) a CLEAN single-character close-up (the other one is fully out)
#   - captions shrink automatically so the longest line always fits the frame
#   - big cards and graph moved down from the top edge, bottom caption moved up
#     (YouTube Shorts covers the top and bottom of the screen with its own UI)
# =====================================================================

# ---------------- SETTINGS ----------------
LEFT  = ("MOTIVATION", "ORANGE")     # (label, color)  -> left figure
RIGHT = ("DISCIPLINE", "WHITE")      # (label, color)  -> right figure
SPACING     = 0.8
HANG_DROP   = 0.52                   # dead hang (arms straight)
STAND_DROP  = 0.96                   # body drop that puts the feet on the floor
CROUCH      = 0.26                   # extra hip drop when Motivation sits with its phone
FPS         = 30
END_FRAME   = 990

COLL_NAME = "Stickman"
FIGURE_COLORS = {"WHITE": "#F7F7F7", "ORANGE": "#FF7F11"}
GREY_COLOR    = "#6E6E73"            # Motivation after it gives up
OUTLINE_COLOR = "#1A1A1C"
BAR_COLOR     = "#85858A"
OUTLINE       = 0.014

HEAD_R, TORSO_R, LIMB_R, HAND_R = 0.2375, 0.095, 0.050, 0.070

# text above the figures (world space)
LABEL_SIZE, LABEL_Z = 0.18, 4.0
FEEL_SIZE,  FEEL_Z  = 0.09, 3.68
METER_Z, METER_W, METER_H = 3.5, 0.9, 0.06

# on-screen captions live on the camera (so they never move on screen)
# frame at depth 2.0 is 1.156 wide x 2.056 tall, at depth 3.0 it is 1.734 x 3.084
BIG_POS,   BIG_DEPTH   = (0.0, 0.70), 2.0     # big cards: x, y (up), depth (was 0.85: too close to the top edge)
SMALL_POS, SMALL_DEPTH = (0.0, -0.9), 3.0     # bottom line, lifted out of the Shorts bottom UI
SMALL_SIZE = 0.085

# auto-fit: text is shrunk so its longest line never goes wider than this
CHAR_W      = 0.70           # width of one capital letter, in units of the font size (conservative)
BIG_MAX_W   = 0.98           # of the 1.156 frame width at BIG_DEPTH
SMALL_MAX_W = 1.45           # of the 1.734 frame width at SMALL_DEPTH

# band behind the big cards (text-overlap fix)
BAND_ALPHA   = 0.94                  # nearly opaque so the figures don't show through
BAND_PAD     = 0.06
BAND_LINE_K  = 1.15
RULE_Y       = 0.70      # final card height, same as the other cards
RULE_SIZE    = 0.11
GRAPH_ALPHA  = 0.92

# hand targets, as offsets (dx mirrored per side, dy, dz) from the bar grip
HAND_BAR   = (0.0, 0.0, 0.0)
HAND_HANG  = (-0.25, 0.30, -1.65)    # arms hanging at the sides
HAND_PHONE = (-0.32, 0.12, -1.55)    # holding a phone at the belly

# pixel -> world (traced from the reference image, 200 px = 1 unit)
S, CX, GROUND, BX = 200.0, 384.0, 1080.0, 385.0
BAR_Y = -0.32

def P(px, py, y=0.0):
    return Vector(((px - CX) / S, y, (GROUND - py) / S))

# =====================================================================
# TIMELINE (frames @30fps)
# =====================================================================
START       = 1
HOOK_END    = 88
DAY1        = 91
DAY5        = 165
BAD_DAY     = 240          # DAY 12: room starts going gloomy
FADE_START  = 300          # Motivation starts losing it
QUIT_FRAME  = 450          # Motivation finally lets go (15 s)
LAND_FRAME  = 468
GREY_END    = 486
SIT_FRAME   = 498          # crouches, phone appears
SKIP_START  = 605
GRAPH_ON    = 812
GRAPH_DONE  = 852
GRAPH_OFF   = 862
RULE_ON     = 870
LOOKUP      = 930          # Motivation puts the phone away
GRAB        = 964          # Motivation is back on the bar

H = HANG_DROP

def K(frame, drop, hand=HAND_BAR):
    """pull-up key: hips and feet move together, hands stay on the bar."""
    return (frame, drop, drop, hand)

def common_start():
    """Both figures: 3 hook reps, then steady reps through DAY 1, 5 and 12. Identical."""
    keys = [K(1, H), K(12, H)]
    f = 12
    for _ in range(3):
        keys += [K(f + 12, 0.0), K(f + 24, H)]
        f += 24
    f = 90
    keys.append(K(f, H))
    for length in (32, 32, 34, 34, 36, 36):      # each rep a touch slower
        keys += [K(f + length // 2, 0.0), K(f + length, H)]
        f += length
    keys.append(K(FADE_START, H))
    return keys

def motivation_states():
    keys = common_start()
    # slow rep, but still gets there
    keys += [K(320, 0.0), K(344, H)]
    # half rep: can't finish, sinks back
    keys += [K(366, 0.28), K(376, 0.25), K(394, H)]
    # last try: barely moves, then just hangs
    keys += [K(404, H), K(418, 0.40), K(426, 0.38), K(440, H), K(QUIT_FRAME, H)]
    # lets go: falls to the floor, arms drop to its sides
    keys += [(LAND_FRAME, STAND_DROP, STAND_DROP, HAND_HANG), (GREY_END, STAND_DROP, STAND_DROP, HAND_HANG)]
    # sits with its phone and scrolls
    keys += [(SIT_FRAME, STAND_DROP + CROUCH, STAND_DROP, HAND_PHONE)]
    f, sign = SIT_FRAME + 10, 1
    while f < LOOKUP - 6:
        hand = (HAND_PHONE[0], HAND_PHONE[1], HAND_PHONE[2] + 0.025 * sign)
        keys.append((f, STAND_DROP + CROUCH, STAND_DROP, hand))
        sign = -sign
        f += 10
    # comeback: stand up, dip, jump to the bar
    keys += [(LOOKUP, STAND_DROP + CROUCH, STAND_DROP, HAND_PHONE),
             (945, STAND_DROP, STAND_DROP, HAND_HANG),
             (952, STAND_DROP + 0.12, STAND_DROP, HAND_HANG),
             K(GRAB, H), K(END_FRAME, H)]
    return keys

def discipline_states():
    keys = common_start()
    # gets tired too, but keeps finishing every rep
    keys += [K(322, 0.0), K(348, H), K(376, 0.0), K(404, H),
             K(416, H), K(442, 0.0), K(468, H)]
    # the ugly one, with the meter at zero (it slips, then grinds)
    keys += [K(493, 0.34), K(503, 0.40), K(523, 0.16), K(530, 0.22),
             K(553, 0.0), K(564, 0.0), K(597, H), K(SKIP_START, H)]
    # time skip: slow, gradual improvement (frames per rep)
    f = SKIP_START
    for length in (50, 48, 46, 42, 39, 36):
        keys += [K(f + length // 2, 0.0), K(f + length, H)]
        f += length
    # one strong rep for the final card
    keys += [K(RULE_ON, H), K(896, 0.0), K(910, 0.0), K(LOOKUP, H), K(END_FRAME, H)]
    return keys

# feeling meter (same for both: it drains together, nobody "feels like it")
METER_KEYS = [(1, 1.0), (DAY1, 1.0), (DAY5, 0.85), (BAD_DAY, 0.68), (FADE_START, 0.52),
              (345, 0.35), (395, 0.18), (440, 0.0), (GRAB, 0.0), (END_FRAME - 2, 1.0),
              (END_FRAME, 1.0)]

# ---------------------------------------------------------------------
# CAMERA CUTS (frame, x, y, z). Cuts, not moves.
#
# Portrait frame size = (0.578 x distance) wide, (1.028 x distance) tall.
# The two characters sit at x = -0.8 and +0.8 (arms reach +-1.21),
# labels reach +-1.43, meters +-1.28, labels at z 4.0, meters at z 3.5.
#
#   TWO   = centred two-shot, distance >= 6.0  -> both figures, labels, meters fit
#   WIDE  = centred, distance 7.6              -> whole room
#   ON_A  = clean close-up of Motivation  (x -0.8, 3.6 away, z 1.4):
#           frame x -1.84..0.24, z -0.45..3.25 -> Discipline, both labels and both
#           meters are completely out of frame (nothing half-visible)
#   ON_B  = clean close-up of Discipline  (x +0.8): same, mirrored
# ---------------------------------------------------------------------
WIDE = (0.0, -7.6, 1.6)
TWO  = (0.0, -6.0, 2.1)
ON_A = (-0.8, -3.6, 1.4)
ON_B = (0.8, -3.6, 1.4)

SHOTS = [
    (1,        *WIDE),     # hook, wide
    (55,       *TWO),      # closer, both figures
    (91,       *WIDE),     # DAY 1
    (165,      *TWO),      # DAY 5
    (240,      *WIDE),     # DAY 12, room goes gloomy
    (300,      *TWO),      # the meters draining
    (366,      *ON_A),     # Motivation struggling
    (416,      *TWO),      # both, last try
    (442,      *ON_A),     # Motivation drops
    (490,      *ON_B),     # push in on Discipline's ugly rep
    (605,      *WIDE),     # time skip, wide
    (668,      *ON_A),     # Motivation still scrolling
    (718,      *WIDE),
    (760,      *ON_B),     # Discipline, steady
    (812,      *WIDE),     # graph, wide
    (RULE_ON,  *ON_B),     # Discipline's strong rep
    (LOOKUP,   *ON_A),     # Motivation gets up
    (GRAB,     *WIDE),     # same as frame 1, for the loop
]

# big center cards: (frame, text, size)   "" hides the card
BIG = [
    (1,        "WHY YOU QUIT\nON DAY 12", 0.095),
    (89,       "", 0.095),
    (DAY1,     "DAY 1", 0.15),
    (121,      "", 0.15),
    (DAY5,     "DAY 5", 0.15),
    (195,      "", 0.15),
    (BAD_DAY,  "DAY 12", 0.15),
    (275,      "", 0.15),
    (610,      "DAY 20", 0.15),
    (660,      "", 0.15),
    (678,      "DAY 45", 0.15),
    (728,      "", 0.15),
    (746,      "DAY 70", 0.15),
    (800,      "", 0.15),
    (RULE_ON,  "DO IT ANYWAY.", RULE_SIZE),
    (LOOKUP,   "", RULE_SIZE),
]

# bottom story line: (frame, text)
SMALL = [
    (1,    ""),
    (20,   "SAME START.\nSAME REPS."),
    (DAY1,       "BOTH SHOW UP."),
    (DAY5,       "STILL GOING."),
    (BAD_DAY,    "RAIN. TIRED. ZERO MOOD."),
    (FADE_START, "THE FEELING RUNS OUT."),
    (366,        "ONE IS RUNNING\nON FEELING."),
    (QUIT_FRAME, "MOTIVATION QUITS."),
    (LAND_FRAME, "\"I'LL START TOMORROW.\""),
    (490,        "SAME ZERO FEELING.\nDISCIPLINE DOES IT ANYWAY."),
    (SKIP_START, ""),
    (615,        "ONE ROUGH REP\nAT A TIME."),
    (678,        "MOTIVATION:\nSTILL \"STARTING TOMORROW.\""),
    (746,        "NO MOOD NEEDED.\nJUST THE NEXT REP."),
    (GRAPH_ON,   "FEELINGS FADE.\nACTION CLIMBS."),
    (GRAPH_OFF,  ""),
    (LOOKUP,     "WHICH ONE\nARE YOU TODAY?"),
    (975,        ""),
]

# =====================================================================
# HELPERS
# =====================================================================
def hex_rgb(h):
    h = h.lstrip('#')
    c = [int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4)]
    return tuple(((v + 0.055) / 1.055) ** 2.4 if v > 0.04045 else v / 12.92 for v in c)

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

def smooth(obj):
    mesh = obj.data
    try:
        mesh.shade_smooth()
    except Exception:
        for p in mesh.polygons:
            p.use_smooth = True

def flat_material(name, color_hex):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    nt = m.node_tree
    try:
        nt.animation_data_clear()          # drop keys from earlier runs
    except Exception:
        pass
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    em = nt.nodes.new('ShaderNodeEmission')
    em.inputs['Color'].default_value = (*hex_rgb(color_hex), 1.0)
    nt.links.new(em.outputs['Emission'], out.inputs['Surface'])
    return m

def dim_material(name, alpha):
    m = bpy.data.materials.get(name) or bpy.data.materials.new(name)
    if m.node_tree is None:
        m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    b.inputs['Base Color'].default_value = (0.01, 0.01, 0.015, 1.0)
    b.inputs['Alpha'].default_value = alpha
    nt.links.new(b.outputs['BSDF'], out.inputs['Surface'])
    for attr, val in (("surface_render_method", 'BLENDED'), ("blend_method", 'BLEND')):
        try:
            setattr(m, attr, val)
        except Exception:
            pass
    # FIX: stop back-face sorting glitches on the transparent panels
    try:
        m.show_transparent_back = False
    except Exception:
        pass
    return m

def assign(obj, *mats):
    obj.data.materials.clear()
    for m in mats:
        obj.data.materials.append(m)

def cylinder_between(name, a, b, r):
    a, b = Vector(a), Vector(b)
    d = b - a
    bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=r,
                                        depth=d.length, location=(a + b) / 2)
    o = bpy.context.active_object
    o.rotation_mode = 'QUATERNION'
    o.rotation_quaternion = d.to_track_quat('Z', 'Y')
    o.name = name
    return o

def sphere(name, loc, r, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=16,
                                         radius=r, location=loc)
    o = bpy.context.active_object
    o.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o.name = name
    return o

def bind(obj, arm_obj, bone_name):
    """Parent obj to a bone, keeping its current world position."""
    W = obj.matrix_world.copy()
    obj.parent = arm_obj
    obj.parent_type = 'BONE'
    obj.parent_bone = bone_name
    obj.matrix_parent_inverse = Matrix.Identity(4)
    bpy.context.view_layer.update()
    Pm = obj.matrix_world.copy()
    parent_eff = Pm @ W.inverted()
    obj.matrix_parent_inverse = parent_eff.inverted()
    bpy.context.view_layer.update()

def make_text(name, body, size, color_hex, loc, coll, rot=(math.radians(90), 0, 0)):
    curve = bpy.data.curves.new(name, 'FONT')
    curve.body = body
    curve.align_x = 'CENTER'
    curve.align_y = 'CENTER'
    curve.size = size
    obj = bpy.data.objects.new(name, curve)
    obj.location = loc
    obj.rotation_euler = rot
    coll.objects.link(obj)
    curve.materials.append(flat_material(name, color_hex))
    try:
        obj.visible_shadow = False
    except Exception:
        pass
    return obj

def make_quad(name, x0, x1, z0, z1, mat, coll, loc, plane="XZ"):
    """Flat rectangle. 'XZ' faces the camera in the scene, 'XY' is for camera-parented objects."""
    if plane == "XZ":
        verts = [(x0, 0, z0), (x1, 0, z0), (x1, 0, z1), (x0, 0, z1)]
    else:
        verts = [(x0, z0, 0), (x1, z0, 0), (x1, z1, 0), (x0, z1, 0)]
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], [(0, 1, 2, 3)])
    me.update()
    obj = bpy.data.objects.new(name, me)
    obj.location = loc
    coll.objects.link(obj)
    me.materials.append(mat)
    try:
        obj.visible_shadow = False
    except Exception:
        pass
    return obj

def fit_size(text, size, max_w):
    """Shrink a font size so the longest line of `text` is no wider than max_w."""
    longest = max([len(line) for line in text.split("\n")] + [1])
    return min(size, max_w / (longest * CHAR_W))

# =====================================================================
# ONE FIGURE (rig + body parts + IK + animation from a state list)
# =====================================================================
def build_figure(tag, xo, color_hex, coll, mat_outline, states):
    def Q(px, py, y=0.0):
        return P(px, py, y) + Vector((xo, 0.0, 0.0))

    PELVIS      = Q(BX, 716)
    PELVIS_TOP  = Q(BX, 705)
    CHEST       = Q(BX, 622)
    HEAD_BASE   = Q(BX, 604)
    HEAD_CENTER = Q(BX, 557)
    HEAD_TOP    = Q(BX, 557 - HEAD_R * S)

    def side_points(s):      # s = +1 screen right, -1 screen left
        return dict(
            shoulder=Q(BX + 25 * s, 612, 0.0),
            elbow   =Q(BX + 76 * s, 665, BAR_Y * 0.4),
            wrist   =Q(BX + 82 * s, 600, BAR_Y * 0.95),
            hand_end=Q(BX + 82 * s, 566, BAR_Y),
            hip     =Q(BX + 13 * s, 725, 0.0),
            knee    =Q(BX + 21 * s, 790, -0.02),
            ankle   =Q(BX + 24 * s, 858, 0.0),
            toe     =Q(BX + 24 * s, 890, -0.05),
        )

    mat_fill = flat_material("Fill_" + tag, color_hex)

    # ---------------- armature ----------------
    bpy.ops.object.select_all(action='DESELECT')
    bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
    arm_obj = bpy.context.active_object
    arm_obj.name = "Rig_" + tag
    arm = arm_obj.data
    arm.name = "Armature_" + tag
    arm.display_type = 'STICK'
    arm_obj.show_in_front = True
    arm.edit_bones.remove(arm.edit_bones[0])

    def add_bone(name, head, tail, parent=None, connect=False):
        eb = arm.edit_bones.new(name)
        eb.head = Vector(head)
        eb.tail = Vector(tail)
        if parent:
            eb.parent = arm.edit_bones[parent]
            eb.use_connect = connect
        return eb

    add_bone("root",  Q(BX, 1080), Q(BX, 1080) + Vector((0, 0.25, 0)))
    add_bone("hips",  PELVIS, PELVIS_TOP, "root")
    add_bone("spine", PELVIS_TOP, CHEST, "hips", True)
    add_bone("head",  HEAD_BASE, HEAD_TOP, "spine")
    for s, sfx in ((1, ".L"), (-1, ".R")):
        p = side_points(s)
        add_bone("upper_arm" + sfx, p["shoulder"], p["elbow"], "spine")
        add_bone("forearm" + sfx,   p["elbow"],    p["wrist"], "upper_arm" + sfx, True)
        add_bone("hand" + sfx,      p["wrist"],    p["hand_end"], "forearm" + sfx, True)
        add_bone("thigh" + sfx,     p["hip"],      p["knee"],  "hips")
        add_bone("shin" + sfx,      p["knee"],     p["ankle"], "thigh" + sfx, True)
        add_bone("foot" + sfx,      p["ankle"],    p["toe"],   "shin" + sfx, True)
        add_bone("ik_hand" + sfx, p["wrist"], p["wrist"] + Vector((0, -0.08, 0)), "root")
        add_bone("ik_foot" + sfx, p["ankle"], p["ankle"] + Vector((0, -0.08, 0)), "root")
    bpy.ops.object.mode_set(mode='OBJECT')

    # ---------------- body parts ----------------
    parts = []

    def add_part(obj, bone):
        smooth(obj)
        assign(obj, mat_fill, mat_outline)       # slot 0 = fill, slot 1 = outline
        mod = obj.modifiers.new("Outline", 'SOLIDIFY')
        mod.thickness = OUTLINE
        mod.offset = 1.0
        mod.use_flip_normals = True
        mod.use_rim = False
        mod.material_offset = 1
        move_to(obj, coll)
        parts.append((obj, bone))

    RING = (1.12, 1.12, 0.45)
    t = "_" + tag
    add_part(sphere("Head" + t, HEAD_CENTER, HEAD_R), "head")
    add_part(sphere("Pelvis" + t, PELVIS, 0.11, (1.15, 0.9, 0.5)), "hips")
    add_part(cylinder_between("Torso" + t, Q(BX, 686), CHEST, TORSO_R), "spine")
    add_part(sphere("Chest" + t, CHEST, TORSO_R), "spine")
    add_part(sphere("Waist" + t, Q(BX, 686), TORSO_R), "spine")
    for s, sfx in ((1, ".L"), (-1, ".R")):
        p = side_points(s)
        n = sfx + t
        add_part(sphere("Shoulder" + n, p["shoulder"], LIMB_R * 1.1), "upper_arm" + sfx)
        add_part(cylinder_between("UpperArm" + n, p["shoulder"], p["elbow"], LIMB_R), "upper_arm" + sfx)
        add_part(sphere("Elbow" + n, p["elbow"], LIMB_R * 1.1, RING), "forearm" + sfx)
        add_part(cylinder_between("Forearm" + n, p["elbow"], p["wrist"], LIMB_R), "forearm" + sfx)
        add_part(sphere("Wrist" + n, p["wrist"], LIMB_R * 1.1, RING), "hand" + sfx)
        hand_c = (p["wrist"] + p["hand_end"]) / 2
        add_part(sphere("Hand" + n, hand_c, HAND_R, (1.0, 0.9, 1.2)), "hand" + sfx)
        add_part(sphere("Hip" + n, p["hip"], LIMB_R * 1.1), "thigh" + sfx)
        add_part(cylinder_between("Thigh" + n, p["hip"], p["knee"], LIMB_R), "thigh" + sfx)
        add_part(sphere("Knee" + n, p["knee"], LIMB_R * 1.15, RING), "shin" + sfx)
        add_part(cylinder_between("Shin" + n, p["knee"], p["ankle"], LIMB_R), "shin" + sfx)
        add_part(sphere("Ankle" + n, p["ankle"], LIMB_R * 1.1, RING), "foot" + sfx)
        foot_c = (p["ankle"] + p["toe"]) / 2 + Vector((0, -0.02, 0))
        add_part(sphere("Foot" + n, foot_c, 0.07, (1.0, 1.2, 1.0)), "foot" + sfx)

    for obj, bone in parts:
        bind(obj, arm_obj, bone)
    move_to(arm_obj, coll)

    # ---------------- IK (hands hold the bar, feet follow the body) ----------------
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active = arm_obj
    arm_obj.select_set(True)
    bpy.ops.object.mode_set(mode='POSE')
    for sfx in (".L", ".R"):
        for chain_bone, target in (("forearm", "ik_hand"), ("shin", "ik_foot")):
            c = arm_obj.pose.bones[chain_bone + sfx].constraints.new('IK')
            c.target = arm_obj
            c.subtarget = target + sfx
            c.chain_count = 2
    bpy.ops.object.mode_set(mode='OBJECT')

    # ---------------- animation from the state list ----------------
    # state = (frame, hips_drop, feet_drop, hand_offset)
    #  - hips / feet drop: body goes up and down (arms bend by IK)
    #  - hand_offset: moves the hand targets off the bar (let go, hang, hold a phone)
    pbs = arm_obj.pose.bones

    def inv_of(name):
        return pbs[name].bone.matrix_local.to_3x3().inverted()

    inv_hips = inv_of("hips")
    inv_foot = {sfx: inv_of("ik_foot" + sfx) for sfx in (".L", ".R")}
    inv_hand = {sfx: inv_of("ik_hand" + sfx) for sfx in (".L", ".R")}

    for frame, dh, df, hand in states:
        pbs["hips"].location = inv_hips @ Vector((0, 0, -dh))
        pbs["hips"].keyframe_insert("location", frame=frame)
        for sfx, sgn in ((".L", 1), (".R", -1)):
            pf = pbs["ik_foot" + sfx]
            pf.location = inv_foot[sfx] @ Vector((0, 0, -df))
            pf.keyframe_insert("location", frame=frame)
            ph = pbs["ik_hand" + sfx]
            ph.location = inv_hand[sfx] @ Vector((hand[0] * sgn, hand[1], hand[2]))
            ph.keyframe_insert("location", frame=frame)
    return arm_obj

# =====================================================================
# BUILD
# =====================================================================
if bpy.context.object and bpy.context.object.mode != 'OBJECT':
    bpy.ops.object.mode_set(mode='OBJECT')

scene = bpy.context.scene
coll = get_collection(COLL_NAME)
clear_collection(coll)
old = bpy.data.objects.get("Panel_Label")
if old:
    bpy.data.objects.remove(old, do_unlink=True)

mat_outline = flat_material("Stickman_Outline", OUTLINE_COLOR)
mat_outline.use_backface_culling = True

rig_a = build_figure("A", -SPACING, FIGURE_COLORS[LEFT[1]], coll, mat_outline, motivation_states())
rig_b = build_figure("B", +SPACING, FIGURE_COLORS[RIGHT[1]], coll, mat_outline, discipline_states())

# Motivation turns grey when it gives up
em_node = [n for n in bpy.data.materials["Fill_A"].node_tree.nodes if n.type == 'EMISSION'][0]
sock = em_node.inputs['Color']
for fr, hx in ((1, FIGURE_COLORS[LEFT[1]]), (QUIT_FRAME - 5, FIGURE_COLORS[LEFT[1]]),
               (GREY_END, GREY_COLOR), (LOOKUP, GREY_COLOR), (GRAB, FIGURE_COLORS[LEFT[1]])):
    sock.default_value = (*hex_rgb(hx), 1.0)
    sock.keyframe_insert("default_value", frame=fr)

# one wide bar for both
mat_bar = flat_material("Env_Bar", BAR_COLOR)
POST_X = SPACING + 0.7
BAR_Z = (GROUND - 585) / S
POST_TOP = (GROUND - 560) / S

def add_env(obj, mat):
    smooth(obj)
    assign(obj, mat)
    move_to(obj, coll)

for sx, nm in ((-1, "Post_L"), (1, "Post_R")):
    add_env(cylinder_between(nm, (sx * POST_X, BAR_Y, 0), (sx * POST_X, BAR_Y, POST_TOP), 0.03), mat_bar)
add_env(cylinder_between("Bar", (-POST_X, BAR_Y, BAR_Z), (POST_X, BAR_Y, BAR_Z), 0.025), mat_bar)

# ---------------- labels + FEELING meters ----------------
def make_meter(tag, xc, color_hex):
    pad = 0.03
    make_quad("MeterBG_" + tag, 0, METER_W + 2 * pad, -(METER_H + pad), METER_H + pad,
              flat_material("MeterBG", "#101014"), coll, (xc - METER_W / 2 - pad, 0.0, METER_Z))
    fill = make_quad("MeterFill_" + tag, 0, METER_W, -METER_H, METER_H,
                     flat_material("MeterFill_" + tag, color_hex), coll,
                     (xc - METER_W / 2, -0.004, METER_Z))
    fill.scale = (1.0, 1.0, 1.0)
    for fr, lv in METER_KEYS:
        fill.scale[0] = max(lv, 0.001)
        fill.keyframe_insert("scale", index=0, frame=fr)
    make_text("Feel_" + tag, "FEELING", FEEL_SIZE, "#9A9AA2", (xc, 0.0, FEEL_Z), coll)

for (text, color), x, tag in ((LEFT, -SPACING, "A"), (RIGHT, SPACING, "B")):
    make_text("Label_" + text, text, LABEL_SIZE, FIGURE_COLORS[color], (x, 0.0, LABEL_Z), coll)
    make_meter(tag, x, FIGURE_COLORS[color])

# ---------------- Motivation's phone ----------------
bpy.ops.mesh.primitive_cube_add(size=1, location=(-SPACING, -0.24, 0.95))
phone = bpy.context.active_object
phone.name = "Phone"
assign(phone, flat_material("Phone_Glow", "#8EC5FF"))
move_to(phone, coll)
PHONE_SIZE = (0.16, 0.02, 0.28)
for fr, sc in ((1, 0.001), (SIT_FRAME - 1, 0.001), (SIT_FRAME + 6, 1.0),
               (LOOKUP, 1.0), (LOOKUP + 8, 0.001)):
    phone.scale = (PHONE_SIZE[0] * sc, PHONE_SIZE[1] * sc, PHONE_SIZE[2] * sc)
    phone.keyframe_insert("scale", frame=fr)

# ---------------- camera (fallback; stickman_room.py positions + animates it) ----------------
if bpy.data.objects.get("Stage_Cam") is None:
    cd = bpy.data.cameras.new("Stage_Cam")
    cd.lens = 35
    cam = bpy.data.objects.new("Stage_Cam", cd)
    cam.location = (0, -7.6, 1.6)
    cam.rotation_euler = (math.radians(90), 0, 0)
    coll.objects.link(cam)
    scene.camera = cam
stage_cam = bpy.data.objects.get("Stage_Cam")

# =====================================================================
# CAMERA-PARENTED TEXT: big cards, bottom story line, graph
# =====================================================================
def cam_text(name, color_hex, size, x, y, depth, shadow=True):
    """Text (+ black drop shadow) glued to the camera. Returns (main, shadow)."""
    sh = None
    if shadow:
        sh = make_text(name + "_Shadow", "", size, "#000000",
                       (x + 0.006 * depth / 2.0, y - 0.006 * depth / 2.0, -(depth + 0.01)),
                       coll, rot=(0, 0, 0))
        sh.parent = stage_cam
    main = make_text(name, "", size, color_hex, (x, y, -depth), coll, rot=(0, 0, 0))
    main.parent = stage_cam
    return main, sh

big, big_sh = cam_text("Big", "#FFFFFF", 0.115, BIG_POS[0], BIG_POS[1], BIG_DEPTH)
small, small_sh = cam_text("Small", "#FFFFFF", SMALL_SIZE, SMALL_POS[0], SMALL_POS[1], SMALL_DEPTH)

# dark band behind the big cards, so they read over the figures
# (nearly opaque so the figures can't show through the text)
big_plane = make_quad("Big_Plane", -0.5, 0.5, -0.5, 0.5, dim_material("Big_Plane", BAND_ALPHA), coll,
                      (BIG_POS[0], BIG_POS[1], -(BIG_DEPTH + 0.02)), plane="XY")
big_plane.parent = stage_cam
big_plane.scale = (0.001, 0.001, 1.0)

# ---------------- graph: feeling spikes then dies, action climbs ----------------
# frame at depth 3.0 is 3.084 tall (+-1.54): the panel (0.54 tall) stays 0.19 below the top edge
GRAPH_POS = (0.0, 1.08, -3.0)
graph_root = bpy.data.objects.new("Graph_Root", None)
graph_root.location = GRAPH_POS
coll.objects.link(graph_root)
graph_root.parent = stage_cam
for fr, sc in ((1, 0.001), (GRAPH_ON - 1, 0.001), (GRAPH_ON + 8, 1.0),
               (GRAPH_OFF, 1.0), (GRAPH_OFF + 8, 0.001)):
    graph_root.scale = (sc, sc, sc)
    graph_root.keyframe_insert("scale", frame=fr)

gp = make_quad("Graph_Panel", -0.76, 0.76, -0.27, 0.27, dim_material("Graph_Panel", GRAPH_ALPHA), coll,
               (0, 0, -0.004), plane="XY")
gp.parent = graph_root

def make_polyline(name, pts, color_hex, bevel):
    cu = bpy.data.curves.new(name, 'CURVE')
    cu.dimensions = '3D'
    sp = cu.splines.new('POLY')
    sp.points.add(len(pts) - 1)
    for i, (x, y) in enumerate(pts):
        sp.points[i].co = (x, y, 0.0, 1.0)
    cu.bevel_depth = bevel
    cu.bevel_resolution = 2
    cu.bevel_factor_start = 0.0
    cu.bevel_factor_end = 0.0
    cu.keyframe_insert("bevel_factor_end", frame=GRAPH_ON)
    cu.bevel_factor_end = 1.0
    cu.keyframe_insert("bevel_factor_end", frame=GRAPH_DONE)
    cu.materials.append(flat_material(name, color_hex))
    ob = bpy.data.objects.new(name, cu)
    coll.objects.link(ob)
    ob.parent = graph_root
    try:
        ob.visible_shadow = False
    except Exception:
        pass
    return ob

FEEL_PTS = [(-0.65, -0.14), (-0.56, 0.00), (-0.50, 0.17), (-0.43, -0.02), (-0.36, -0.15),
            (-0.22, -0.17), (-0.08, -0.14), (0.06, -0.18), (0.22, -0.15), (0.38, -0.19),
            (0.52, -0.16), (0.65, -0.18)]
ACT_PTS  = [(-0.65, -0.19), (-0.40, -0.12), (-0.15, -0.02), (0.10, 0.05), (0.35, 0.12), (0.65, 0.19)]
make_polyline("Graph_Feeling", FEEL_PTS, FIGURE_COLORS[LEFT[1]], 0.010)
make_polyline("Graph_Action", ACT_PTS, FIGURE_COLORS[RIGHT[1]], 0.010)

for nm, txt, col, sz, pos in (("Graph_T1", "FEELING", FIGURE_COLORS[LEFT[1]], 0.045, (-0.40, 0.225, 0.0)),
                              ("Graph_T2", "ACTION",  FIGURE_COLORS[RIGHT[1]], 0.045, (0.30, 0.225, 0.0)),
                              ("Graph_T3", "DAY 12",  "#9A9AA2", 0.035, (-0.60, -0.245, 0.0)),
                              ("Graph_T4", "DAY 70",  "#9A9AA2", 0.035, (0.60, -0.245, 0.0))):
    t_ob = make_text(nm, txt, sz, col, pos, coll, rot=(0, 0, 0))
    t_ob.parent = graph_root

# ---------------- caption handler ----------------
BIG_FRAMES = [b[0] for b in BIG]
SMALL_FRAMES = [s[0] for s in SMALL]

def stickman_update_text(scn, depsgraph=None):
    f = scn.frame_current
    bo = bpy.data.objects.get("Big")
    bs = bpy.data.objects.get("Big_Shadow")
    bp = bpy.data.objects.get("Big_Plane")
    so = bpy.data.objects.get("Small")
    ss = bpy.data.objects.get("Small_Shadow")

    # the final card can sit at its own height (RULE_Y); the others use BIG_POS
    y = RULE_Y if f >= RULE_ON else BIG_POS[1]
    if bo: bo.location.y = y
    if bs: bs.location.y = y - 0.006
    if bp: bp.location.y = y

    i = max(0, bisect.bisect_right(BIG_FRAMES, f) - 1)
    _, btxt, bsize = BIG[i]
    bsize = fit_size(btxt, bsize, BIG_MAX_W)          # never wider than the frame
    for ob in (bo, bs):
        if ob:
            ob.data.body = btxt
            ob.data.size = bsize
    if bp:
        if btxt:
            lines = btxt.count("\n") + 1
            bp.scale = (1.14, bsize * BAND_LINE_K * lines + BAND_PAD, 1.0)
        else:
            bp.scale = (0.001, 0.001, 1.0)

    j = max(0, bisect.bisect_right(SMALL_FRAMES, f) - 1)
    stxt = SMALL[j][1]
    ssize = fit_size(stxt, SMALL_SIZE, SMALL_MAX_W)   # never wider than the frame
    for ob in (so, ss):
        if ob:
            ob.data.body = stxt
            ob.data.size = ssize

# remove handlers from earlier runs, then register
for hl in (bpy.app.handlers.frame_change_post, bpy.app.handlers.frame_change_pre):
    for fn in list(hl):
        if getattr(fn, "__name__", "") == "stickman_update_text":
            hl.remove(fn)
bpy.app.handlers.frame_change_post.append(stickman_update_text)

# ---------------- timeline for stickman_room.py (camera cuts + gloomy light) ----------------
scene["sm_timeline"] = json.dumps(dict(
    end=END_FRAME,
    shots=[list(s) for s in SHOTS],
    dim_start=BAD_DAY, dim_end=BAD_DAY + 60,
    bright_start=SKIP_START, bright_end=SKIP_START + 25,
))

# ---------------- render + timeline settings ----------------
scene.render.resolution_x = 1080
scene.render.resolution_y = 1920
scene.render.resolution_percentage = 100
scene.render.fps = FPS
scene.frame_start = START
scene.frame_end = END_FRAME
try:
    scene.view_settings.view_transform = 'Standard'
except Exception:
    pass
for engine in ('BLENDER_EEVEE', 'BLENDER_EEVEE_NEXT'):
    try:
        scene.render.engine = engine
        break
    except TypeError:
        continue
try:
    scene.eevee.taa_render_samples = 64
except Exception:
    pass
try:                                    # ready-to-upload MP4
    scene.render.image_settings.file_format = 'FFMPEG'
    scene.render.ffmpeg.format = 'MPEG4'
    scene.render.ffmpeg.codec = 'H264'
    scene.render.filepath = "//motivation_vs_discipline"
except Exception:
    pass

scene.frame_set(BAD_DAY)                # preview: day 12

bpy.ops.object.select_all(action='DESELECT')
rig_a.select_set(True)
bpy.context.view_layer.objects.active = rig_a
print("Built. Duration: %.1f s (%d frames). Now run stickman_room.py, then press Space."
      % (END_FRAME / FPS, END_FRAME))