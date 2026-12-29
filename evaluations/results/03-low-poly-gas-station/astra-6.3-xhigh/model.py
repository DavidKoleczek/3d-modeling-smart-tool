# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.2.*"]
# ///
"""Last fuel stop on a ruined desert highway. Distances in metres, street at -Y."""
import argparse
import json
import math
import struct
import zlib
from collections import defaultdict
from contextlib import contextmanager
from math import cos, sin, pi
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt

HERE = Path(__file__).resolve().parent

# Columns are shared by all schemes. sRGB hex strings, top row first.
PALETTE_ROLES = (
    "Enamel", "Porcelain", "Petrol", "Turquoise", "Safety", "Rubber",
    "Alloy", "Concrete", "Asphalt", "Sand", "Rock", "Foliage", "Leaf tips",
    "Glass", "Reflection", "Lamps", "Gold sign", "Red sign",
)
OPEN_ROAD = {
    "Enamel": "F73530", "Porcelain": "FFFAEE", "Petrol": "09435A",
    "Turquoise": "09BEB6", "Safety": "FFB91F", "Rubber": "172439",
    "Alloy": "9DB6C3", "Concrete": "D5D6CE", "Asphalt": "768699",
    "Sand": "F5BF80", "Rock": "C87551", "Foliage": "139764",
    "Leaf tips": "90D43A", "Glass": "2AB7D4", "Reflection": "92F0F2",
    "Lamps": "FFF5D0", "Gold sign": "FFB514", "Red sign": "FF3025",
}
OPEN_ROAD_EMISSION = {
    "Glass": "105A75", "Reflection": "378A9A", "Lamps": "FFE3A6",
    "Gold sign": "FF9A05", "Red sign": "EE2314",
}
# Keep the old brand swatches as a selectable row. Only the last intact
# pump globe and a few surviving sign tubes still catch light after dusk.
SALVAGE = {
    "Rust": "984628", "Iron": "493432", "Wood": "AB7246", "Pine": "CF9C64",
    "Void": "161B20", "Flax": "B49851", "Dust": "C18E5F", "Mud": "966241",
    "Ochre": "DC8933", "Bone": "D9C89E", "Rag": "CD3827", "Steel": "65594E",
}
PALETTE_ROLES += tuple(SALVAGE)
LAST_STOP = {
    "Enamel": "A53629", "Porcelain": "C8BCA0", "Petrol": "263B3B",
    "Turquoise": "498077", "Safety": "E39B28", "Rubber": "201F23",
    "Alloy": "837D70", "Concrete": "A79A82", "Asphalt": "726861",
    "Sand": "D5AA71", "Rock": "8B5238", "Foliage": "6C6B40",
    "Leaf tips": "AE8A48", "Glass": "325355", "Reflection": "678D85",
    "Lamps": "E8CB89", "Gold sign": "D68A27", "Red sign": "B93B28",
} | SALVAGE
SCHEMES = (("Last Stop", LAST_STOP, {"Lamps": "A84F14", "Red sign": "641107"}),
           ("Open Road", OPEN_ROAD | SALVAGE, OPEN_ROAD_EMISSION))

# The slab bottom is the world datum. Heights above the drive start at GRADE.
LOT_W, LOT_D, GRADE, LOT_RADIUS = 24.84, 14.6, .18, 1.20
ISLAND_X, ISLAND_Y = -2.12, -2.04
ISLAND_W, ISLAND_D, CURB = 10.64, 1.78, .19
PUMP_PITCH = 3.34
PUMP_W, PUMP_D, PUMP_H = 1.06, .70, 2.05
GLOBE_R, HOSE_R = .326, .051
CANOPY_W, CANOPY_D, EAVE_R = 11.92, 5.64, .97
SOFFIT, FASCIA = 4.34, .83
POST_PITCH, POST_W, POST_D = PUMP_PITCH, .43, .58
MART_X, MART_Y = 6.34, 2.64    # facade centre
MART_W, MART_D, MART_H = 10.54, 4.25, 3.76
WALK_W, WALK_FRONT, WALK_H = MART_W + .94, 1.32, .16
WHEEL_STOPS = (2.27, 4.72)
ENTRY_W, GLASS_TOP, SILL = 2.22, 2.56, .56
AWNING_W, AWNING_THROW, AWNING_N = MART_W - .26, 1.06, 18
LETTER_H = 1.12
SIGN_X, SIGN_Y, SIGN_ANGLE = -10.24, -5.97, 14
SIGN_Z, SIGN_R = 7.96, 1.32
BOARD_W, BOARD_H, BOARD_Z = 3.65, 1.74, 5.79
BED_H, BED_LIP = .24, .124
MAST_LEAN, ARROW_FALL = 6.5, 23
RIP_X, TRUSS_END, TRUSS_FALL = 2.92, 5.84, 1.40
BOARD_T, MAST_H, FLAG_L = .081, 3.64, 1.84
CAR_X, CAR_Y, CAR_ANGLE = 8.64, -2.61, 57
CAR_L, CAR_W, CAR_H, WHEELBASE, TIRE_R = 4.96, 2.05, 1.45, 3.01, .39
DRUM_R, DRUM_H = .391, 1.11
BARRIER_L, BARRIER_H = 3.18, .95
WEATHER_SEED, CRACK_SEED = 527, 384
SOS_W, SOS_H, SOS_TURN = 6.19, 2.73, 8.
CISTERN_R, CISTERN_H, STAND_H = .92, 1.58, .57

# Surface paint. The tightest studio view spans 11.91 m at 1152 pixels.
# Dimensions in metres, line widths in texels, contrast relative to base.
TEXELS_PER_M = 90
PAD, NEUTRAL = 7, 64
DETAIL_FILE = "model-detail.png"
MIN_REFLECTANCE = .12
ASPHALT_GRAIN, ASPHALT_CONTRAST, ASPHALT_SEED = .031, .096, 298
ASPHALT_PATCH, PATCH_CONTRAST, PATCH_SEED = .34, .036, 193
TRACK_GAUGE, TRACK_WIDTH, TRACK_TONE = 1.56, .25, .067
FILL_RADIUS, FILL_PITCH, FILL_LINE, FILL_DEPTH = .37, .91, 4, .68
GRATE_SIZE, GRATE_PITCH, GRATE_LINE, GRATE_DEPTH = (1.14, .60), .096, 4, .80
CONTACT_WIDTH, CONTACT_DEPTH = .105, .30
CONCRETE_GRAIN, CONCRETE_TONE, CONCRETE_SEED = .046, .071, 747
SLAB_PITCH, JOINT_LINE, JOINT_DEPTH = 1.53, 3, .44
RAMP_PITCH, RAMP_LINE, RAMP_DEPTH = .113, 4, .37
PEBBLE_PITCH, PEBBLE_RADIUS, PEBBLE_TONE, PEBBLE_SEED = .146, .059, .285, 725
SAND_GRAIN, SAND_TONE, SAND_SEED = .04, .10, 567
ROOF_PITCH, ROOF_LINE, ROOF_DEPTH = 1.11, 4, .34
PANEL_PITCH, PANEL_LINE, PANEL_DEPTH = 2.10, 3, .39
MORTAR_BLOCK, MORTAR_LINE, MORTAR_DEPTH = (.81, .365), 3, .235
BLOCK_TONE, BLOCK_SEED = .044, 412
HEM_INSET, HEM_LINE, HEM_DEPTH = .059, 3, .32
CANVAS_GRAIN, CANVAS_TONE, CANVAS_SEED = .023, .052, 922
EDGE_LINE, EDGE_GLEAM, EDGE_DEPTH = 3, .135, .20
SCREW_RADIUS, SCREW_DEPTH, SCREW_SHINE = .033, .68, .39
TRIM_INSET, TRIM_LINE, TRIM_DEPTH = .064, 3, .43
FLUTE_PITCH, FLUTE_LINE, FLUTE_DEPTH = .095, 3, .20
PINSTRIPE_GAP, PINSTRIPE_LINE, PINSTRIPE_DEPTH = .068, 3, .33
PUMP_INSET, PUMP_LINE, PUMP_DEPTH = .052, 3, .46
LOUVER_PITCH, LOUVER_LINE, LOUVER_DEPTH = .075, 4, .76
HANDLE_RADIUS, HANDLE_GLEAM, HANDLE_SEED = .092, .16, 446
BRUSH_SIZE, BRUSH_TONE, BRUSH_SEED = .035, .08, 709
METER_PITCH, METER_PAD, METER_RISE = .112, (.076,.052), .94

# Keep the fine-grained part names in the editable scene. The palette maps
# several of these construction labels to one shared color role.
roles = []
parts = {}
transform = Matrix.Identity(4)


class Part:
    def __init__(self, name):
        self.name = name
        self.verts, self.polys, self.intents = [], [], []
        self.index = {}
        parts[name] = self

    def vertex(self, p):
        key = tuple(round(v, 6) for v in transform @ Vector(p))
        if key not in self.index:
            self.index[key] = len(self.verts)
            self.verts.append(key)
        return self.index[key]

    def face(self, points, role):
        if not role:
            return
        ids = list(dict.fromkeys(self.vertex(p) for p in points))
        if len(ids) < 3:
            return
        if role not in roles:
            roles.append(role)
        self.polys.append(ids)
        self.intents.append(roles.index(role))

    def finish(self):
        mesh = bpy.data.meshes.new(self.name)
        mesh.from_pydata(self.verts, [], self.polys)
        assert not mesh.validate(), self.name
        attr = mesh.attributes.new("face_role", 'INT', 'FACE')
        attr.data.foreach_set("value", self.intents)
        mesh["face_role_names"] = json.dumps(roles)
        mesh.update()
        obj = bpy.data.objects.new(self.name, mesh)
        bpy.context.collection.objects.link(obj)
        return mesh


@contextmanager
def frame(x=0, y=0, z=0, turn=0, tilt=0, pitch=0):
    """Local construction axes. Positive turn points a facade to the right."""
    global transform
    prev = transform
    transform = prev @ Matrix.Translation((x, y, z)) @ Matrix.Rotation(
        math.radians(turn), 4, 'Z')
    if tilt:
        transform = transform @ Matrix.Rotation(math.radians(tilt), 4, 'Y')
    if pitch:
        transform = transform @ Matrix.Rotation(math.radians(pitch), 4, 'X')
    try:
        yield
    finally:
        transform = prev


def beam(part, start, end, width, role, depth=None, caps=True):
    """Square or rectangular stock between arbitrary endpoints."""
    a,b = Vector(start),Vector(end)
    axis = (b-a).normalized()
    side = axis.cross(Vector((0,1,0)))
    if side.length < .001:
        side = axis.cross(Vector((1,0,0)))
    side.normalize()
    up = axis.cross(side)
    offsets = [side*x+up*y for x,y in rect(width,depth or width)]
    part.face([a+v for v in offsets[::-1]],role if caps else None)
    for i,v in enumerate(offsets):
        u = offsets[i-1]
        part.face([a+u,a+v,b+v,b+u],role)
    part.face([b+v for v in offsets],role if caps else None)


def rect(w, d, r=0, n=1):
    if r == 0:
        return [(-w/2, -d/2), (w/2, -d/2), (w/2, d/2), (-w/2, d/2)]
    r = min(w/2, d/2, r)
    return [(i*(w/2-r)+r*cos((k+j/n)*pi/2),
             l*(d/2-r)+r*sin((k+j/n)*pi/2))
            for k, (i, l) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1)))
            for j in range(n+1)]


def circle(r, n=12, phase=0):
    return [(r*cos(phase+2*pi*i/n), r*sin(phase+2*pi*i/n)) for i in range(n)]


def ccw(p):
    return p if sum(a[0]*b[1]-a[1]*b[0] for a,b in zip(p, p[1:]+p[:1])) > 0 else p[::-1]


def loft(part, levels, cap, base=None, wall=False):
    """Sweep matching outlines. Role in a row covers the band leading to it.
    The wall version sweeps outlines in XZ toward the street (depth = -Y).
    """
    prev = None
    for h, loop, role in levels:
        ring = [(x, -h, y) if wall else (x, y, h) for x, y in loop]
        if prev is None:
            part.face(ring[::-1], base)
        else:
            assert len(prev) == len(ring)
            for i in range(len(ring)):
                part.face((prev[i-1], prev[i], ring[i], ring[i-1]), role)
        prev = ring
    part.face(prev, cap)


def block(part, x, y, z, w, d, h, role, r=0, n=1, bottom=False, cap=True):
    """A slab with base at z."""
    loop = rect(w, d, r, n)
    with frame(x, y, z):
        loft(part, [(0, loop, None), (h, loop, role)], role if cap else None,
             role if bottom else None)


def panel(part, x, y, z, w, h, depth, role, r=0, n=1, front=None, back=False):
    """A vertical plaque centred at (x,z), extending from y out to y-depth."""
    loop = rect(w, h, r, n)
    with frame(x, y, z):
        loft(part, [(0, loop, None), (depth, loop, role)], front or role,
             role if back else None, wall=True)


def relief(part, pts, y, depth, role, back=False, edge=None):
    loop = ccw(pts)
    loft(part, [(-y, loop, None), (depth-y, loop, edge or role)], role,
         (edge or role) if back else None, wall=True)


def tube(part, pts, radius, role, sides=7, ends=False):
    path = [Vector(p) for p in pts]
    dirs = [(b-a).normalized() for a,b in zip(path, path[1:])]
    guide = Vector((0, 1, 0))
    if abs(guide.dot(dirs[0])) > .94:
        guide = Vector((1, 0, 0))
    last = None
    for i, p in enumerate(path):
        tangent = (dirs[max(0, i-1)] + dirs[min(i, len(dirs)-1)]).normalized()
        second = tangent.cross(guide).normalized()
        guide = second.cross(tangent)
        ring = [p + guide*u + second*v for u, v in circle(radius, sides)]
        if last is None:
            part.face(ring[::-1], role if ends else None)
        else:
            for k in range(sides):
                part.face([last[k-1], last[k], ring[k], ring[k-1]], role)
        last = ring
    part.face(last, role if ends else None)


# Block lettering is drawn as solid stand-off channel letters. A pair of
# bridges between inner and outer contours allows clean, open counters.
GLYPHS = {
    'G': ([(2,0),(0,2),(0,8),(2,10),(8,10),(10,8),(10,7),(7,7),
           (7,7.5),(3,7.5),(3,2.5),(7,2.5),(7,4),(5,4),(5,6),
           (10,6),(10,0),(8,0),(7.7,.7),(7,0)],),
    'A': ([(0,0),(2.6,10),(7.4,10),(10,0),(7,0),(6.55,2),(3.45,2),(3,0)],
          [(4,4.3),(4.84,7.8),(5.16,7.8),(6,4.3)]),
    'S': ([(1.8,0),(0,1.8),(0,3.2),(3,3.2),(3,2.4),(7,2.4),(7,3.8),
           (1.8,4.3),(0,5.9),(0,8.3),(1.8,10),(8.2,10),(10,8.3),
           (10,6.9),(7,6.9),(7,7.6),(3,7.6),(3,6.3),(8.2,5.8),
           (10,4.2),(10,1.7),(8.2,0)],),
    'M': ([(0,0),(0,10),(3,10),(5,6),(7,10),(10,10),(10,0),(7.3,0),
           (7.3,5.3),(5.6,2.3),(4.4,2.3),(2.7,5.3),(2.7,0)],),
    'R': ([(0,0),(0,10),(8,10),(10,8.2),(10,5.2),(8.1,3.6),
           (10.4,0),(7,0),(5,3.45),(3,3.45),(3,0)],
          [(3,5.6),(3,7.65),(6.4,7.65),(7,7.15),(7,6.1),(6.4,5.6)]),
    'T': ([(0,7.35),(0,10),(10,10),(10,7.35),(6.5,7.35),
           (6.5,0),(3.5,0),(3.5,7.35)],),
    'I': ([(2,0),(2,10),(8,10),(8,0)],),
    'C': ([(2,0),(0,2),(0,8),(2,10),(8,10),(10,8),(10,6.4),(7,6.4),
           (7,7.5),(3,7.5),(3,2.5),(7,2.5),(7,3.6),(10,3.6),(10,2),(8,0)],),
    'E': ([(0,0),(0,10),(10,10),(10,7.6),(3,7.6),(3,6.2),(9,6.2),
           (9,3.8),(3,3.8),(3,2.4),(10,2.4),(10,0)],)
}


def letters(part, word, y, z, w, h, depth, back=False, gap=.17):
    width = w/(len(word) + (len(word)-1)*gap)
    for i, ch in enumerate(word):
        x = -w/2 + i*width*(1+gap) + width/2
        angle = {"A":-6,"R":8,"T":24}.get(ch,0) if word=="MART" else 0
        if word=="MART" and ch=="T":
            x += .23
        with frame(x,y,z+(.064 if ch=="R" else -.14 if ch=="T" else 0),tilt=angle):
            rings = [[(width*(a/10-.5), h*(v/10-.5)) for a,v in row]
                     for row in GLYPHS[ch]]
            color = "old tube" if ch in ("T","A") and word=="MART" else "letter face"
            if depth:
                for n,row in enumerate(rings):
                    loop = ccw(row)[::1 if n==0 else -1]
                    loft(part, [(0,loop,None),(depth,loop,"letter returns")],None,wall=True)
            if len(rings)==1:
                halves = rings
            else:
                outer,hole = rings
                halves = (outer[1:3]+hole[2:0:-1],outer[2:]+outer[:2]+hole[1::-1]+hole[:1:-1])
            for half in halves:
                outline = ccw(half)
                part.face([(a,-depth,b) for a,b in outline], color)
                if back:
                    part.face([(a,0,b) for a,b in outline[::-1]], "letter returns")


DROP_OUTLINE = [(0,.78),(-.20,.46),(-.44,.11),(-.52,-.15),(-.47,-.38),
                (-.35,-.54),(-.19,-.64),(0,-.67),(.19,-.64),(.35,-.54),
                (.47,-.38),(.52,-.15),(.44,.11),(.20,.46)]


def drop(part, y, size, depth):
    outline = [(a*size,b*size) for a,b in DROP_OUTLINE[::2]]
    relief(part,outline,y,depth,"drop",edge="badge edge")


def winged_badge(part, r, thick, sides, rays, double):
    f = thick/2
    loft(part,[(-f,circle(r,sides),None),(f,circle(r,sides),"badge edge"),
               (f+.03,circle(.84*r,sides),"old tube")],"badge ground","badge ground",True)
    drop(part,-f-.03,.91*r,.14*r)
    if double:
        with frame(turn=180):
            drop(part,-f,.91*r,.1*r)
    for sign in (-1,1):
        for k in range(rays):
            z = (.34 - k*.266)*r
            root,tip = .9*r,r*(1.72+.38*(3-rays)-.213*k)
            h = .19*r
            if sign==1:
                tip = (1.18-.08*k)*r
            relief(part, [(root*sign,z-h),(root*sign,z),
                          (tip*sign,z+.04*r),((tip-.11*r)*sign,z-h+.04*r)],
                   thick*.31, thick*.62, "speed wings" if sign==-1 else "Rust", True)


def dry_sign(part):
    # Hand cut warning nailed over the mast, with a ragged lower edge.
    p = [(-1.90,-.49),(.88,-.50),(1.12,-.44),(1.85,-.42),(1.80,.46),
         (-1.16,.48),(-1.26,.42),(-1.91,.47),(-1.84,.04)]
    relief(part,p,0,.112,"Iron",True)
    strokes = [
        [(0,0),(.5,9),(5,1),(6,10)],
        [(1,0),(0,7),(1,10),(5.5,9),(6,1),(1,0)],
        [(0,0),(0,10),(6,10),None,(0,5),(4.8,5)],
        [(0,10),(0,1.5),(1,0),(5,.5),(6,10)],
        [(6,9.5),(.3,10),(0,0),(6,0),None,(0,5),(5,5)],
        [(0,10),(0,.3),(6,0)]]
    regions = [("Safety panel",p)]
    for i,stroke in enumerate(strokes):
        prev = None
        for pt in stroke:
            if pt is None:
                prev = None
                continue
            cur = Vector((-1.72+i*.512+.257*(i>1)+pt[0]*.061+pt[1]*.004,
                          -.29+.058*pt[1]+.022*(i%2)))
            if prev is not None:
                axis = (cur-prev).normalized()
                n = Vector((-axis.y,axis.x))*.063
                a,b = prev-.049*axis,cur+.043*axis
                regions.append(("Void",[a-n,b-n,b+n,a+n]))
            prev = cur
    # Only the rim needs thickness. Replace the front with the painted face.
    part.polys.pop()
    part.intents.pop()
    paint_face(part,regions,lambda x,z:(x,-.112,z))


def pylon():
    mast = Part("Roadside | tower")
    logo = Part("Roadside | winged drop")
    board = Part("Roadside | GAS and arrow")
    with frame(SIGN_X, SIGN_Y, GRADE, SIGN_ANGLE):
        block(mast,0,0,BED_H-.04,1.14,.82,.34,"concrete",.12)
        block(mast,0,0,.54,.74,.50,1.15,"post shoe",.06)
        with frame(z=1.60,tilt=MAST_LEAN):
            loft(mast, [(0,rect(.51,.38),None),
                        (BOARD_Z-1.6,rect(.43,.37),"post")], None)
            for s in [-1,1]:
                relief(mast, [(.23*s,.12),(.35*s,.12),(.64*s,2.08),(.22*s,1.87)],
                       .095,.19,"fin",True)
            with frame(z=SIGN_Z-1.6):
                winged_badge(logo,SIGN_R,.42,16,3,True)
                tube(logo,[(1.32,0,.19),(1.76,0,.10),(1.85,0,-.39),(1.62,0,-.92)],
                     .034,"rubber hose",4)
            with frame(z=BOARD_Z-1.6):
                a,b = BOARD_W,BOARD_H
                outline = rect(a,b,.27,1)
                loft(board,[(-.28,outline,None),(.28,outline,"sign case"),
                            (.31,rect(a-.26,b-.26,.17),"bright trim")],
                     "reader board","reader board",wall=True)
                letters(board,"GAS",-.31,0,a-.66,b-.68,.12)
                with frame(turn=180):
                    letters(board,"GAS",-.282,0,a-.66,b-.68,0)
            with frame(0,-.29,2.45,tilt=ARROW_FALL-MAST_LEAN):
                arrow = [(-1.63,.20),(.57,.20),(.57,.49),(1.87,0),(.57,-.49),
                         (.57,-.20),(-1.63,-.20),(-1.42,0)]
                relief(board,arrow,.13,.26,"direction arrow",True,"arrow case")
            block(mast,0,-.30,.72,.40,.31,.43,"Steel")
            with frame(0,-.43,.91,tilt=-MAST_LEAN-5):
                dry_sign(board)


def apron():
    lot = Part("Forecourt | apron")
    w, d = LOT_W, LOT_D
    loft(lot, [(0,rect(w-.10,d-.10,LOT_RADIUS,4),None),
               (.045,rect(w,d,LOT_RADIUS,4),"base edge"),
               (GRADE-.04,rect(w,d,LOT_RADIUS,4),"base edge"),
               (GRADE,rect(w-.08,d-.08,LOT_RADIUS,4),"concrete")],
         "drive", "base edge")
    island = Part("Forecourt | fuel island and guards")
    with frame(ISLAND_X,ISLAND_Y,GRADE):
        w, d = ISLAND_W, ISLAND_D
        loft(island, [(0,rect(w,d,.80,3),None),
                      (CURB-.05,rect(w,d,.80,3),"curb"),
                      (CURB,rect(w-.10,d-.10,.75,3),"curb bevel")],"concrete")
        for s in (-1,1):
            for t in (-1,1):
                if s==1 and t==-1:
                    continue
                with frame(s*(w/2-.46),t*.39,CURB,tilt=-17 if s==1 else 0):
                    ring = circle(.119,6)
                    loft(island, [(0,ring,None),(.57,ring,"bollard"),
                                  (.70,ring,"safety band"),(.827,ring,"bollard")],"bollard")


def canopy():
    part = Part("Canopy | stepped fascia and soffit")
    supports = Part("Canopy | trestles")
    ruin = Part("Canopy | collapsed trusses")
    wire = Part("Canopy | severed cables")
    w,d,r = CANOPY_W, CANOPY_D, EAVE_R

    def outline(inset):
        corners = rect(w-2*inset,d-2*inset,r-inset,2)[3:9]
        return [(RIP_X+.48,d/2-inset)]+corners+[(RIP_X,-d/2+inset)]

    with frame(ISLAND_X, ISLAND_Y, GRADE):
        for s in (-1,1):
            with frame(s*POST_PITCH/2,.15):
                a,b = POST_W,POST_D
                loft(supports, [(CURB,rect(a+.30,b+.26),None),
                                (.41,rect(a+.30,b+.26),"post shoe"),
                                (.41,rect(a+.19,b+.15),"bright trim"),
                                (1.08,rect(a+.19,b+.15),"column base"),
                                (1.16,rect(a,b),"bright trim"),
                                (SOFFIT-.83,rect(a,b),"column"),
                                (SOFFIT-.68,rect(a+.12,b+.05),"post shoe"),
                                (SOFFIT-.16,rect(2.37,b+.16),"column"),
                                (SOFFIT,rect(2.37,b+.16),"beam")],None)
        with frame(z=SOFFIT):
            steps = [(0,.27,None),(-.07,.12,"bright trim"),(.12,.03,"lower belt"),
                     (.22,.08,"bright trim"),(FASCIA-.127,.08,"fascia"),
                     (FASCIA-.127,0,"bright trim"),(FASCIA,0,"bright trim"),
                     (FASCIA,.25,"bright trim"),(FASCIA-.084,.27,"roof flashing")]
            for z,offset,role in steps:
                loop = [(x,y,z) for x,y in outline(offset)]
                if role:
                    for k in range(1,len(loop)):
                        part.face([last[k-1],last[k],loop[k],loop[k-1]],role)
                else:
                    base = loop
                last = loop
            # Broken edge folded back between the ribs, open air beyond.
            rip = [(RIP_X+.34,-2.06),(2.61,-1.60),(3.52,-1.42),(3.32,-.84),
                   (3.86,-.52),(3.08,-.31),(3.09,1.07),(3.52,.94),(3.18,1.83)]
            top = loop+[(x,y,FASCIA-.084) for x,y in rip]
            bot = base+[(x,y,0) for x,y in rip]
            roof_message(part,top)
            part.face(bot[::-1],"soffit")
            for k in range(len(loop)-1,len(top)):
                j = (k+1)%len(top)
                part.face([bot[k],bot[j],top[j],top[k]],"Iron" if k%3 else "Rust")
            # Ends of the thin molding exposed by the tear.
            for side in [0,-1]:
                section = [(*outline(offset)[side],z) for z,offset,_ in steps]
                part.face(section[::side*2+1],"oxidized")
            with frame(0,-d/2-.052,FASCIA*.53,tilt=11):
                winged_badge(part,.77,.28,12,2,False)
            # A few curled-back pieces of the original tin roof.
            for x,y,roll,length in [(3.03,-2.27,-19,.68),(2.58,-1.64,39,.76),
                                    (3.25,-.54,-35,.76),(2.91,.16,14,.47)]:
                with frame(x,y,FASCIA-.079,turn=6,tilt=roll):
                    layer = [(0,-.20),(length-.15,-.25),(length,-.11),
                             (length-.22,.08),(length-.05,.26),(0,.20)]
                    loft(ruin,[(0,layer,None),(.052,layer,"Rust")],"Alloy","oxidized")
            # A broken fluorescent housing has pulled a run of conduit
            # away from its anchors over the westernmost dispenser.
            tube(wire,[(-5.46,-.47,0),(-5.13,-.51,-.67),(-4.62,-.56,-.83),
                       (-4.11,-.65,-.71),(-3.59,-.95,-.32),(-3.31,-1.4,-.046)],
                 .031,"rubber hose",4)
            tube(wire,[(-5.46,-.47,0),(-5.25,-.60,-.79),(-4.89,-.67,-1.02),
                       (-4.76,-.68,-1.43)],.029,"Rust",4,True)
            for s in (-1,1):
                for col in (-1,0):
                    with frame(col*PUMP_PITCH,s*1.52):
                        loft(part,[(-.105,rect(1.29,.47),None),(0,rect(1.32,.52),"lamp shell")],
                             None,"old tube")
            # Buckled side of the canopy. Split webs expose the sky.
            x0,x1 = RIP_X,TRUSS_END
            def joint(y,t,upper=0):
                return (x0+(x1-x0)*t,y,.09+.54*upper-TRUSS_FALL*t)
            for y in (-2.31,.03,2.29):
                for row in (0,1):
                    beam(ruin,joint(y,0,row),joint(y,1,row),.16,
                         "oxidized" if row else "Steel",.136)
                for k in range(4):
                    beam(ruin,joint(y,k/4,k%2),joint(y,(k+1)/4,1-k%2),.093,
                         "Rust",caps=False)
                beam(ruin,joint(y,1),joint(y,1,1),.093,"Iron",caps=False)
            for t in (.46,1):
                beam(ruin,joint(-2.44,t,1),joint(2.53,t,1),.117,"oxidized")
            # One bay still has its buckled sheet cladding.
            with frame(x0,1.37,.70,tilt=math.degrees(math.atan2(TRUSS_FALL,x1-x0))):
                block(ruin,1.54,0,0,3.16,2.26,.097,"oxidized",bottom=True)
                for x in (.73,1.82,2.91):
                    block(ruin,x,0,.097,.063,2.26,.058,"Steel")
            with frame(x0,-d/2+.07,.57,tilt=47):
                panel(ruin,1.24,0,-.16,2.53,.51,.13,"fascia wreck",back=True)
                panel(ruin,1.24,.016,.133,2.55,.103,.17,"bright trim",back=True)
            tube(wire,[(.89,-2.55,0),(1.02,-2.51,-.49),(1.41,-2.48,-.97),
                       (1.97,-2.45,-1.11),(2.51,-2.43,-.87),(3.14,-2.34,.018)],
                 .034,"rubber hose",4)
            tube(wire,[(2.60,-1.45,.03),(2.87,-1.47,-.50),(2.85,-1.50,-.95),
                       (2.66,-1.52,-1.61)],.039,"rubber hose",4)
            tube(wire,[(3.38,-1.47,-1.18),(3.56,-1.18,-.47),
                       (4.25,-.19,-.49),(4.49,.01,-.67)],.027,"Iron",4)
            with frame(2.65,-1.52,-1.58,tilt=-32):
                block(ruin,.37,0,-.15,1.25,.41,.15,"lamp shell",bottom=True)
                block(ruin,.37,0,-.21,1.08,.31,.06,"old tube",bottom=True,cap=False)


def roof_message(part,outline):
    # A distress signal scrawled across the standing seams.
    s = [(.96,.87),(.58,1.02),(.13,.93),(.06,.80),(.01,.58),(.15,.46),(.73,.34),
         (.70,.19),(.30,.17),(.016,.26),(.04,.055),(.29,0),(.39,-.084),(.41,.012),
         (.80,.04),(.97,.18),(.94,.47),(.65,.56),(.28,.63),(.32,.76),(.68,.79),
         (.92,.69),(.94,.74),(1.01,.73)]
    o = [(.48,1.01),(.15,.93),(.04,.75),(.03,.28),(.09,.10),(.35,-.01),
         (.57,.018),(.56,-.14),(.61,.001),(.91,.11),(1.,.4),(.965,.8),(.79,.972)]
    hole = [(.58,.82),(.37,.76),(.28,.52),(.30,.23),(.49,.162),(.70,.23),
            (.76,.55),(.69,.77)]
    regions = [("roof",[(a,b) for a,b,_ in outline])]
    angle = math.radians(SOS_TURN)
    for n,points,role in [(-1,s,"distress"),(0,o,"distress"),(0,hole,"roof"),(1,s,"distress")]:
        loop = []
        for a,b in points:
            x = (n*1.19+a-.50+.136*(b-.5))*SOS_W/3.38
            y = (b-.5+.04*(n%2)+.063*n*(a-.45))*SOS_H
            loop.append((x*cos(angle)-y*sin(angle)-1.49,x*sin(angle)+y*cos(angle)))
        regions.append((role,loop))
    paint_face(part,regions,lambda x,y:(x,y,outline[0][2]))


def dispenser(number, x):
    part = Part(f"Island | pump {number}")
    w, d, h = PUMP_W, PUMP_D, PUMP_H
    with frame(x, ISLAND_Y-.105, GRADE+CURB):
        base = rect(w+.15,d+.16,.13)
        sides = rect(w-.10,d-.08,.085)
        top = rect(w,d,.12)
        loft(part, [(0,base,None),(.18,base,"pump foot"),(.23,sides,"bright trim"),
                    (.97,sides,"pump door"),(1.05,top,"bright trim"),
                    (1.16,top,"bezel"),(h-.17,top,"dispenser"),
                    (h,rect(w-.31,d-.13,.11),"dispenser")],"dispenser")
        for s in [0,180]:
            with frame(0,0,(h+1.115)*.5,s):
                f = d/2
                if number==3 and s==0:
                    panel(part,0,-f,0,.861,.59,.02,"cavity")
                    for i in (-1,1):
                        tube(part,[(i*.239,-.38,.19),(.173*i,-.51,-.01),
                                   (.101*i,-.53,-.238),(.156*i,-.58,-.50+.133*i)],
                             .033,"Rust" if i==1 else "rubber hose",3)
                    continue
                loft(part, [(f,rect(.827,.577),None),(f+.056,rect(.827,.577),"meter rim"),
                            (f+.056,rect(.716,.47),"bright trim"),
                            (f+.023,rect(.716,.47),"bezel")],"meter face",wall=True)
                panel(part,0,-f-.023,.048,w-.50,.19,.018,"readout")
            if s==0:
                with frame(z=.62):
                    relief(part, [(-.27,0),(0,-.212),(.27,0),(0,.212)],
                           -(d-.08)/2,.054,"pump badge",edge="bright trim")
        with frame(z=h):
            loft(part, [(0,circle(.145,6),None),(.115,circle(.145,6),"globe seat")],
                 "Rust")
        if number==1:
            with frame(z=h+.092+GLOBE_R):
                lens = circle(GLOBE_R,10)
                loft(part, [(-.154,circle(GLOBE_R*.79,10),None),
                            (-.080,lens,"globe rim"),(.080,lens,"globe rim"),
                            (.154,circle(GLOBE_R*.79,10),"globe rim")],
                     "globe light","old tube",wall=True)
        if number==2:
            with frame(z=h+.26,tilt=14):
                relief(part,[(-.26,-.02),(-.17,.19),(-.15,.04),(-.08,.11),(-.03,.05),
                             (.12,.22),(.10,.04),(.27,.12),(.19,-.12),(-.08,-.18)],
                       .09,.18,"old tube",True,"globe rim")
        with frame(w/2,0):
            tube(part,[(-.02,.1,h-.37),(.164,.1,h-.37)],.095,"bright trim",5,True)
            if number==1:
                tube(part,[(.12,.10,h-.37),(.414,.1,1.58),(.567,.08,1.25),
                           (.543,0,.48),(.406,-.069,.226),(.237,-.13,.19),
                           (.144,-.18,.392),(.158,-.18,.863)],HOSE_R,"rubber hose",5)
                relief(part,[(.132,.79),(.26,.855),(.20,1.124),(.103,1.245),
                             (-.05,1.172),(.066,1.058)],-.102,.156,"fuel gun",True)
                tube(part,[(.177,-.18,.865),(.04,-.18,.89),
                           (.012,-.18,1.039),(.115,-.18,1.095)],.025,"trigger guard",4)
            elif number==2:
                tube(part,[(.12,.1,h-.37),(.421,-.11,1.41),(.565,-.43,.84),
                           (.612,-.82,.211),(.713,-1.12,-.126),(.606,-1.65,-.14),
                           (.22,-1.89,-.14),(-.27,-1.8,-.14),(-.69,-1.57,-.14)],
                     HOSE_R,"rubber hose",5,True)
                beam(part,(-.62,-1.6,-.112),(-1,-1.36,-.112),.14,"fuel gun")
                tube(part,[(-.95,-1.38,-.094),(-1.11,-1.33,-.082),
                           (-1.27,-1.37,-.062)],.045,"nozzle collar",5,True)
                tube(part,[(-.71,-1.57,-.11),(-.82,-1.69,-.11),(-1.01,-1.54,-.11),
                           (-.94,-1.42,-.11)],.024,"trigger guard",4)
            else:
                tube(part,[(.12,.1,h-.37),(.381,.13,1.53),(.522,.14,1.21),
                           (.468,.068,.81)],HOSE_R,"rubber hose",4,True)


def glazing(part,width,height,sill,panes):
    # Recessed glass with a pronounced sill, header and a row of transoms.
    z = sill + height/2
    with frame(z=z):
        loft(part,[(0,rect(width+.25,height+.25),None),
                   (.179,rect(width+.25,height+.25),"window reveal"),
                   (.225,rect(width+.19,height+.19),"window frame"),
                   (.225,rect(width,height),"window frame"),
                   (.048,rect(width,height),"window reveal")],"glass",wall=True)
    for i in range(1,panes):
        x = width*(i/panes-.5)
        panel(part,x,-.048,z,.092,height,.121,"window frame")
    panel(part,0,-.048,sill+height-.421,width,.091,.151,"window frame")
    panel(part,0,0,sill-.105,width+.41,.151,.312,"window sill")


def entry(part):
    w, h = ENTRY_W, GLASS_TOP
    outer = rect(w+.22,h+.066)
    inner = rect(w-.20,h-.17)
    with frame(z=(h+.066)/2):
        loft(part,[(0,outer,None),(.289,outer,"door frame"),
                   (.289,inner,"door frame"),(.063,inner,"entry recess")],
             "door glass",wall=True)
    panel(part,0,-.063,.22,w-.20,.289,.093,"door kick")
    panel(part,0,-.063,1.025,w-.20,.104,.102,"door frame")
    for s in [-1,1]:
        with frame(s*.19,-.063):
            tube(part,[(0,0,.87),(0,-.222,.87),(0,-.222,1.44),(0,0,1.44)],
                 .043,"bright trim",4)
    panel(part,0,-.063,1.112,.148,2.08,.127,"door frame")
    panel(part,0,-.063,h-.43,w-.20,.135,.178,"door frame")
    panel(part,0,-.289,.06,w-.115,.12,.124,"door kick")


def shade(part):
    # Fragments of the original canvas hang on the tension rod. Each torn
    # panel ends at a different height and retains its sewn edge.
    reach = AWNING_THROW
    left,step = -AWNING_W/2, AWNING_W/AWNING_N
    bottom,top = 2.78,3.29
    rag = [.21,.31,.56,.12,0,.16,.26,.18,.38,.18,.07,.28,.63,0,0,.14,.34,.43]
    for i,length in enumerate(rag):
        a,b = left+i*step,left+(i+1)*step
        role = "awning" if i%2==0 else "awning stripe"
        p,q,r,s = (a,0,top),(a,-reach,bottom),(b,-reach,bottom),(b,0,top)
        if not length:
            part.face([p,(a+.22,-.22,top-.11),(b-.15,-.14,top-.07),(b,-.6,3.0),s],role)
            continue
        part.face([p,q,r,s],role)
        tips = [(a,-reach,bottom-length*.7),(a+step*.27,-reach,bottom-length),
                (a+step*.41,-reach,bottom-length*.28),(b,-reach,bottom-length*.84)]
        part.face([q]+tips+[r],role)
    beam(part,(left,-reach+.04,bottom-.04),(-left,-reach+.04,bottom-.04),.077,"Iron")
    for s in (-1,1):
        x = s*(AWNING_W/2-.16)
        beam(part,(x,0,2.22),(x,-reach+.05,bottom-.04),.065,"Rust",caps=False)


def barricade(part,x,y,z,length,angle,width=.29,pale=False):
    with frame(x,y,z,tilt=angle):
        l,t = length*.5,width*.5
        outline = [(-l,-t),(l-.088,-t),(l,-.027),(l-.139,.023),(l-.043,t),
                   (-l+.061,t)]
        relief(part,outline,0,BOARD_T,"board" if pale else "plank",True,"Mud")


def rooftop():
    mast = Part("Market | emergency aerial")
    flag = Part("Market | torn signal flag")
    with frame(MART_W/2-1.60,.95,MART_H-.18):
        block(mast,0,0,0,.62,.62,.24,"Iron")
        with frame(z=.2,tilt=5):
            tube(mast,[(0,0,0),(0,0,MAST_H)],.062,"Steel",6,True)
            for z,w in [(1.61,1.73),(1.87,1.28),(2.13,.82)]:
                beam(mast,(-w/2,0,z),(w/2,0,z),.064,"Iron")
            # Both long streamers grow out of the last intact fold.
            with frame(z=MAST_H-.19,turn=8):
                prev = None
                for a,b,c,h in [(0,0,0,.91),(.23,.17,.08,.88),(.45,-.08,-.06,.88),
                                (.62,-.15,.015,.83)]:
                    pair = [(FLAG_L*a,b,c-h),(FLAG_L*a,b,c)]
                    if prev:
                        flag.face([prev[0],pair[0],pair[1],prev[1]],"Rag")
                    prev = pair
                flag.face([prev[0],(1.63,.12,-.83),(1.35,.01,-.62),
                           (FLAG_L,.22,-.52),(1.29,-.08,-.38),(1.63,.19,-.26),
                           (1.47,.12,-.19),(FLAG_L+.23,.33,.07),prev[1]],"Rag")
        for x,y in [(-2.02,.64),(1.14,.97)]:
            block(mast,x,y,0,.19,.21,.136,"Rust")
            tube(mast,[(.166,0,2.11),(x,y,.077)],.024,"Iron",3)


def cistern():
    """Salvaged banded water tank, on a braced steel platform."""
    part = Part("Market | rooftop cistern")
    r,h,s = CISTERN_R,CISTERN_H,STAND_H
    with frame(-3.60,2.18,MART_H-.18):
        block(part,0,0,s-.12,2.03,2.03,.12,"Steel",bottom=True)
        for turn in (0,90,180,270):
            with frame(turn=turn):
                block(part,-.79,-.79,0,.16,.16,s-.12,"Iron",cap=False)
                beam(part,(-.81,-.79,.03),(.79,-.79,s-.16),.081,"Rust")
        with frame(z=s):
            tank = circle(r,14)
            band = circle(r+.044,14)
            loft(part,[(0,band,None),(.10,band,"Iron"),(.10,tank,"Steel"),
                       (.35,tank,"oxidized"),(.35,band,"Rust"),(.45,band,"Iron"),
                       (.45,tank,"Steel"),(h-.25,tank,"reservoir"),
                       (h-.25,band,"Iron"),(h-.15,band,"Iron"),(h-.15,tank,"Steel"),
                       (h,tank,"oxidized"),(h+.20,circle(.32,14),"Rust")],"Steel")
            block(part,0,0,h+.20,.48,.48,.083,"Iron",.071)
            tube(part,[(-.77,0,.205),(-1.12,0,.205),(-1.23,.08,.12),
                       (-1.23,.08,-.40),(-1.23,.22,-.48),(-1.23,1.96,-.48)],
                 .074,"Rust",6)
            tube(part,[(.83,.04,h-.49),(1.12,.04,h-.49),(1.21,.04,h-.36),
                       (1.21,.04,h+.61)],.069,"Iron",6)
            with frame(1.21,.04,h+.58):
                loft(part,[(0,circle(.17,7),None),(.13,circle(.071,7),"Steel")],
                     "Rust","Iron")


def cooler():
    part = Part("Market | ice chest")
    with frame(MART_W/2-.93,-.825):
        block(part,0,0,0,1.58,.775,.12,"cooler base")
        block(part,0,0,.12,1.68,.86,1.18,"cooler body",.08)
        block(part,0,0,1.30,1.75,.94,.11,"cooler cap",bottom=True)
        panel(part,0,-.43,.57,1.46,.709,.028,"cavity")
        for s in [-1,1]:
            with frame(.72*s,-.46,.57,turn=37 if s==1 else 0):
                panel(part,-.356*s,0,0,.68,.67,.06,"cooler door",back=s==1)
                panel(part,-.59*s,-.06,.03,.093,.225,.07,"bright trim")
        letters(part,"ICE",-.43,1.114,1.14,.275,.055)


def market():
    shell = Part("Market | masonry and parapet")
    windows = Part("Market | windows and entrance")
    boards = Part("Market | nailed shutters")
    sunshade = Part("Market | striped awning")
    roof = Part("Market | roof sign")
    back = Part("Market | service entrance and plant")
    w,d,h = MART_W,MART_D,MART_H
    with frame(MART_X,MART_Y,GRADE):
        block(shell,0,(d+.28-WALK_FRONT)*.5,0,WALK_W,d+.28+WALK_FRONT,
              WALK_H,"pavement",.36,3)
        # Ground access at the entrance and tapered parking stops at the right.
        with frame(y=-WALK_FRONT):
            a,b = 1.25,1.55
            shell.face([(-a,0,WALK_H),(-b,-.85,0),(b,-.85,0),(a,0,WALK_H)],"pavement")
            for s in [-1,1]:
                shell.face([(s*a,0,WALK_H),(s*b,-.85,0),(s*b,0,0)][::s],"pavement")
        for x in WHEEL_STOPS:
            with frame(x,-2.09):
                loft(shell, [(0,rect(1.67,.25,.059),None),
                             (.158,rect(1.51,.18,.051),"wheel stop")],"wheel stop")
    with frame(MART_X,MART_Y,GRADE+WALK_H):
        with frame(0,d/2):
            # Belt courses are part of the wall, with no hidden boxes behind.
            loft(shell, [(0,rect(w,d,.13),None),
                         (.43,rect(w,d,.13),"dado"),
                         (.51,rect(w,d,.13),"dado cap"),
                         (3.21,rect(w,d,.13),"shop wall"),
                         (3.21,rect(w+.32,d+.32,.22),"soffit"),
                         (3.29,rect(w+.42,d+.42,.26),"edge light"),
                         (3.37,rect(w+.42,d+.42,.26),"shop belt"),
                         (3.37,rect(w+.29,d+.29,.204),"shop belt"),
                         (h-.118,rect(w+.29,d+.29,.204),"shop fascia"),
                         (h-.118,rect(w+.52,d+.52,.26),"bright trim"),
                         (h,rect(w+.52,d+.52,.26),"bright trim"),
                         (h,rect(w-.18,d-.18,.11),"roof flashing"),
                         (h-.18,rect(w-.26,d-.26,.11),"roof flashing")],"roof")
        for s in [-1,1]:
            with frame(s*(w+ENTRY_W)/4):
                glazing(windows,(w-ENTRY_W)/2-.73,GLASS_TOP-SILL,SILL,3)
                barricade(boards,0,-.232,1.23,4.14,12*s,.31,True)
                barricade(boards,-.08,-.321,1.60,4.24,-17*s,.34)
                if s==-1:
                    barricade(boards,0,-.414,.87,3.97,-4,.30)
                else:
                    barricade(boards,-.22,-.415,2.01,3.85,-6,.22,True)
            with frame(s*w/2,1.57,turn=s*90):
                glazing(windows,2.29,GLASS_TOP-SILL,SILL,2)
                barricade(boards,0,-.233,1.52,2.90,21*s,.35)
                barricade(boards,0,-.32,1.31,2.97,-14*s,.26,True)
        entry(windows)
        barricade(boards,0,-.304,1.20,2.98,28,.32)
        barricade(boards,.04,-.39,1.39,2.91,-28,.35,True)
        shade(sunshade)
        rooftop()
        cistern()
        cooler()
        # The letters are freestanding. A continuous rail anchors all four.
        block(roof,0,-.043,h,5.81,.312,.123,"sign rail",.044)
        letters(roof,"MART",.09,h+.123+LETTER_H/2,5.40,LETTER_H,.28,True,.15)
        with frame(-2.97,d,0,180):
            panel(back,0,0,1.16,1.54,2.32,.092,"service frame")
            panel(back,0,-.092,1.087,1.30,2.174,.04,"service door")
            panel(back,.42,-.132,1.066,.242,.071,.104,"bright trim")
            barricade(boards,0,-.14,1.47,1.86,-14,.26,True)
            panel(back,0,0,2.57,.79,.181,.21,"lamp shell",.04,1,"light")
        with frame(2.74,d,0,180):
            glazing(back,2.96,.66,1.78,3)
            barricade(boards,0,-.23,2.17,3.30,7,.26)
        for x in [-4.71,4.71]:
            tube(back,[(x,d+.105,0),(x,d+.105,3.255)],.083,"drainpipe",7)
        with frame(w/2-1.57,d-1.41,h-.18):
            loft(back,[(0,rect(1.66,1.02,.06),None),
                       (.115,rect(1.66,1.02,.06),"plant plinth"),
                       (.115,rect(1.82,1.16,.06),"plant case"),
                       (.59,rect(1.82,1.16,.06),"plant case"),
                       (.59,rect(1.91,1.24,.08),"roof flashing"),
                       (.68,rect(1.91,1.24,.08),"roof flashing")],"roof flashing")
            with frame(x=.29):
                loft(back,[(.68,circle(.46),None),(.78,circle(.434),"plant case"),
                           (.78,circle(.37),"roof flashing"),
                           (.704,circle(.37),"bezel")],"plant recess")


def bed(part,w,d,r):
    loft(part, [(0,rect(w,d,r),None),
                (BED_H,rect(w,d,r),"curb"),
                (BED_H,rect(w-2*BED_LIP,d-2*BED_LIP,r-BED_LIP),"curb bevel"),
                (BED_H-.04,rect(w-2*BED_LIP,d-2*BED_LIP,r-BED_LIP),"curb")],"gravel")


def weed(part,x,y,z,size,turn):
    with frame(x,y,z,turn):
        for k,(radius,height) in enumerate([(.48,.56),(.19,.86),(.62,.28),(.54,.45),
                                            (.37,.73),(.14,.91),(.42,.51),(.52,.34)]):
            with frame(turn=k*137.51):
                w = size*.092
                tx = size*radius
                part.face([(tx*.14,-w,0),(tx*.26,w,0),(tx,w,height*size)],
                          ("Flax","leaf light","leaf")[k%3])


def rubble(part,x,y,z,size,turn):
    with frame(x,y,z,turn):
        rim = [(size*a,size*b*.69) for a,b in circle(1,5)]
        loft(part, [(0,rim,None),(.61*size,[(.69*x-.11*size,.70*y) for x,y in rim],
                    "rock" if turn%2 else "Steel")],"Mud" if turn%2 else "concrete")


def snag(part,x,y,z,h,turn):
    # Tapered branches with flat splintered ends.
    with frame(x,y,z,turn):
        def limb(a,b,r,t):
            start,end = Vector(a)*h,Vector(b)*h
            v = (end-start).normalized()
            u = v.cross(Vector((0,1,0))).normalized()
            offsets = [u*i+v.cross(u)*j for i,j in circle(h,4)]
            for i,p in enumerate(offsets):
                q = offsets[i-1]
                part.face([start+q*r,start+p*r,end+p*t,end+q*t],"Iron" if i%2 else "Mud")
            part.face([end+p*t for p in offsets],"Pine")
        limb((0,0,0),(.05,0,.44),.061,.044)
        limb((.05,0,.41),(-.027,.02,.71),.046,.028)
        limb((-.027,.02,.70),(.066,0,1),.029,.005)
        limb((.025,0,.26),(-.22,.01,.45),.034,.019)
        limb((-.215,.01,.44),(-.26,.015,.70),.022,.006)
        limb((-.22,.01,.47),(-.39,-.04,.54),.017,.003)
        limb((.036,0,.52),(.23,-.06,.67),.029,.014)
        limb((.22,-.06,.66),(.31,-.10,.88),.017,.004)
        limb((.227,-.06,.67),(.39,-.04,.693),.013,.004)
        limb((-.016,.02,.68),(-.16,.078,.84),.021,.004)


def drift(part,x,y,rx,ry,h,turn):
    with frame(x,y,0,turn):
        outer = [(rx*dx,ry*dy,0) for dx,dy in
                 [(1,0),(.43,.49),(.08,.96),(-.64,.82),(-1,.37),(-.69,-.27),
                  (-.84,-.65),(-.37,-1),(.23,-.63),(.68,-.57)]]
        peaks = [(.39*rx,.03*ry,h*.58),(-.34*rx,.26*ry,h),(-.42*rx,-.47*ry,h*.73)]
        part.face(peaks,"drift")
        for i,a in enumerate(outer):
            j = (i+1)%len(outer)
            m,n = (0,0,1,1,1,1,2,2,0,0)[i],(0,0,1,1,1,1,2,2,0,0)[j]
            part.face([a,outer[j],peaks[m]],"Dust" if i%3 else "drift")
            if m!=n:
                part.face([peaks[m],outer[j],peaks[n]],"drift")


def planting():
    part = Part("Forecourt | curb gardens")
    debris = Part("Forecourt | sand drifts and debris")
    growth = Part("Forecourt | brush and snags")
    with frame(z=GRADE):
        for x,y,w,d,r in [(SIGN_X,SIGN_Y,3.72,2.04,.795),
                          (-6.55,6.04,10.84,1.91,.76),(9.92,-6.42,4.18,1.35,.62)]:
            with frame(x,y):
                bed(part,w,d,r)
        for x,y,s in [(-11.21,-5.94,.84),(-9.18,-6.23,.69),(-6.1,6.19,.64),
                      (-5.6,6.17,.91),(-1.89,6,.73),(8.54,-6.34,.55),(11.26,-6.56,.90)]:
            weed(growth,x,y,BED_H-.04,s,12)
        snag(growth,-9.78,5.98,BED_H-.04,2.93,24)
        snag(growth,-5.17,6,BED_H-.04,1.84,-22)
        for layout in [(-8.39,-4.73,2.19,1.19,.42,21),(-6.53,-3.01,1.8,1.02,.41,-3),
                       (-.47,-6.12,3.28,1.13,.21,0),(2.99,-1.11,1.96,1.19,.32,-14),
                       (10.1,-5.21,2.01,1.70,.37,2),(11.33,.92,.92,1.37,.54,11),
                       (-2.76,4.62,2.66,1,.33,2),(-10.38,3.29,1.74,2.2,.48,5)]:
            drift(debris,*layout)
        for x,y,s in [(-7.48,-3.16,.89),(-6.9,-3.39,.46),(-7.65,-5.22,.62),
                      (-1.92,-6.70,.34),(2.74,-1.53,1.04),(3.3,-1.52,.65),
                      (10,-5.46,.87),(10.42,-5.46,.61),(11.17,.39,.84),
                      (5.12,1.25,.68),(-9.31,3.17,.76),(-1.82,4.54,.71)]:
            weed(growth,x,y,.03,s,s*170)
        rng = np.random.default_rng(73)
        for x,y in [(-7.27,-3.95),(-2.3,-5.8),(2.69,-3.52),(11.06,-4.8),(-8.55,3.6),
                    (6.02,-5.25),(-9.91,2.17),(3.57,1.51)]:
            for i in range(4):
                rubble(debris,x+rng.uniform(-.73,.73),y+rng.uniform(-.65,.65),0,
                       (.34,.22,.116,.16)[i],int(rng.integers(90)))


        # Snapped boards and scraps of enclosure among the drifts.
        for x,y,length,angle in [(4.91,-.23,1.64,-24),(.89,-3.90,1.32,-8),
                                 (-10.23,1.78,1.12,42),(-10.54,1.02,1.72,58),
                                 (5.12,-.78,.69,9)]:
            with frame(x,y,.053,turn=angle,pitch=90):
                barricade(debris,0,.053,0,length,2,.19,True)


def tire(part,x,y,z,turn,bare=False):
    with frame(x,y,z,turn):
        rim = circle(.215,10)
        rings = [(-.155,rim,None)] if bare else [
            (-.15,circle(TIRE_R,10),None),(.085,circle(TIRE_R,10),"rubber hose"),
            (.137,circle(TIRE_R-.046,10),"rubber hose"),(.137,rim,"rubber hose")]
        loft(part,rings+[(.157,rim,"Rust" if bare else "Alloy"),
                         (.157,circle(.156,10),"Steel"),(.112,circle(.136,10),"Iron")],
             "Rust","rubber hose",True)


def wreck():
    car = Part("Wreck | stripped coupe")
    wheels = Part("Wreck | tires and rims")
    cab = Part("Wreck | open cabin")
    w,l,p,h = CAR_W/2,CAR_L/2,WHEELBASE/2,CAR_H
    with frame(CAR_X,CAR_Y,GRADE,CAR_ANGLE):
        for s in [-1,1]:
            for k in [-1,1]:
                bare = k==1 and s==-1
                tire(wheels,k*p,s*(w-.11),.213 if bare else .371,180 if s>0 else 0,bare)
        with frame(z=.02,tilt=2.8):
            # Continuous folded body panels around empty wheel wells.
            side = [(-l+.1,.23)]
            for x in (-p,p):
                side += [(x-.527,.23),(x-.48,.57),(x-.28,.773),
                         (x+.22,.773),(x+.47,.60),(x+.556,.23)]
            side += [(l-.11,.23),(l,.40),(l,.97),(l-.37,1.01),
                     (1.49,.929),(-.91,.891),(-l,.836),(-l,.42)]
            for s in (-1,1):
                poly = [(x,s*w,z) for x,z in side]
                car.face(poly[::-s],"coachwork" if s==-1 else "oxidized")
                for i in list(range(13))+[13,16,17,18,20]:
                    a,b = side[i],side[(i+1)%len(side)]
                    car.face([(a[0],s*w,a[1]),(a[0],s*(w-.32),a[1]),
                              (b[0],s*(w-.32),b[1]),(b[0],s*w,b[1])][::-s],"Iron")
                with frame(0,s*w,0,180 if s==1 else 0):
                    # The passenger side is scorched down to its primer.
                    panel(car,-.071*s,0,.57,1.87,.618,.026,
                          "oxidized" if s==1 else "coachwork")
                    panel(car,-.31*s,-.026,.76,.225,.046,.041,"Alloy")
                    panel(car,1.90*s,0,.856,.29,.074,.022,"Rust")
                    panel(car,-1.92*s,0,.836,.62,.097,.018,"Rust")
                    beam(car,(-.83,0,.25),(.87,0,.25),.064,"Iron")
            block(car,0,0,.233,CAR_L-.19,CAR_W-.58,.574,"cavity",bottom=True)
            block(car,.26,0,.707,2.73,CAR_W-.16,.174,"Iron")
            block(car,1.99,0,.737,.98,CAR_W,.219,"oxidized")
            block(car,-1.76,0,.58,1.41,CAR_W-.45,.287,"Steel")
            # Popped and creased hood over the exposed dark engine bay.
            for s in [-1,1]:
                a,b,c,d = [(-.88,0,.94),(-.88,s*w,.916),
                           (-l+.039,s*(w-.09),1.028-.103*s),(-l-.01,0,1.24)]
                car.face([a,b,c,d][::s],"coachwork")
                car.face([b,(-.88,s*w,.85),(-l+.039,s*(w-.09),.849),c][::s],"Rust")
                car.face([d,c,(c[0],c[1],c[2]-.079),(d[0],d[1],d[2]-.079)][::s],"Rust")
            with frame(-.785,-w,.85,tilt=-13):
                beam(car,(0,.033,0),(0,-.181,.052),.055,"Steel")
                block(car,0,-.273,.031,.096,.285,.126,"Rust",bottom=True)
            with frame(-l,0,0,-90):
                panel(car,0,.081,.604,CAR_W,.479,.09,"oxidized")
                panel(car,0,-.009,.62,1.84,.309,.032,"grille")
                for x in (-.73,.73):
                    with frame(x,-.041,.625):
                        loft(car,[(0,circle(.157,8),None),(.044,circle(.157,8),"Steel"),
                                  (.044,circle(.121,8),"Alloy")],
                             "cavity" if x>0 else "old tube",wall=True)
                with frame(0,-.085,.29,tilt=8):
                    panel(car,0,.09,0,2.17,.159,.217,"Alloy",back=True)
                    panel(car,-.17,-.127,-.019,.49,.19,.044,"Pine")
            with frame(l,0,0,90):
                panel(car,0,.064,.59,CAR_W,.47,.08,"Iron")
                for s in [-1,1]:
                    panel(car,.61*s,-.016,.71,.57,.166,.05,"Enamel light")
                panel(car,0,-.018,.396,2.10,.14,.147,"Steel")
            # No opaque window box. Air and daylight pass through the car.
            with frame(.246,0,h-.03):
                loft(cab,[(0,rect(1.51,1.77,.089),None),(.066,rect(1.51,1.77,.089),"Rust"),
                          (.133,rect(1.26,1.53,.13),"coachwork")],"oxidized","Iron")
            for s in [-1,1]:
                beam(cab,(-.97,s*.95,.846),(-.431,s*.84,h),.098,"Rust")
                beam(cab,(.44,s*.93,.83),(.44,s*.84,h),.086,"Iron")
                beam(cab,(1.52,s*.91,.88),(.876,s*.79,h),.19,"coachwork",.253)
                with frame(.32,s*.43,.84,tilt=12):
                    block(cab,0,0,0,.19,.63,.37,"Steel",.051)
                    block(cab,0,0,.37,.149,.353,.16,"Iron")
            cab.face([(-.974,-.90,.905),(-.93,-.32,.953),(-.89,-.20,.99),
                      (-.94,.041,.939),(-.83,.12,1.055),(-.88,.31,1.),
                      (-.63,.83,1.264),(-.976,.90,.905)],"glass shard")


def drum(part,x,y,turn,fallen=False):
    with frame(x,y,DRUM_R+.026 if fallen else 0,turn,pitch=90 if fallen else 0):
        r = DRUM_R
        wall,hoop = circle(r,9),circle(r+.026,9)
        loft(part,[(0,hoop,None),(.063,wall,"Iron"),(.32,wall,"oxidized"),
                   (.385,hoop,"Iron"),(.744,hoop,"tank" if fallen else "old tube"),
                   (.81,wall,"Iron"),(DRUM_H-.05,wall,"oxidized"),(DRUM_H,hoop,"Iron")],"oxidized","Iron" if fallen else None)


def blockade():
    part = Part("Forecourt | exclusion zone")
    drums = Part("Forecourt | rusting fuel drums")
    with frame(z=GRADE):
        drum(drums,-8.63,-1.98,8)
        drum(drums,-9.94,-1.56,-48,True)
        drum(drums,4.17,.68,-14)
        drum(drums,3.38,.26,34)
        drum(drums,11.64,-2.08,-21,True)
        with frame(3.31,-4.28,turn=-6):
            l,h = BARRIER_L,BARRIER_H
            # The paint replaces the sloped face of the concrete itself.
            loft(part,[(0,rect(l,.77),None),(.21,rect(l,.77),"cast stone")],None)
            loft(part,[(.56,rect(l,.36),None),(h,rect(l,.29),"cast stone")],
                 "cast stone")
            for side in (0,180):
                with frame(turn=side):
                    part.face([(l/2,-.385,.21),(l/2,.385,.21),
                               (l/2,.18,.56),(l/2,-.18,.56)],"cast stone")
                    part.face([(-l/2,-.385,.21),(-l/2+.29,-.18,.56),
                               (-l/2,-.18,.56)],"cast stone")
                    for i in range(10):
                        a,b = -.50*l+.289*i,-.50*l+.289*(i+1)
                        part.face([(a,-.385,.21),(b,-.385,.21),(b+.29,-.18,.56),
                                   (a+.29,-.18,.56)],"Void" if i%2 else "Safety panel")
                    part.face([(l/2-.29,-.385,.21),(l/2,-.385,.21),
                               (l/2,-.18,.56)],"cast stone")
            with frame(.37,0,h-.1,tilt=10):
                block(part,0,0,-.05,.11,.12,1.60,"Iron",cap=True)
                with frame(0,-.06,1.18,tilt=-45):
                    panel(part,0,0,0,1.09,1.09,.088,"Iron",.043,back=True)
                    part.polys.pop()
                    part.intents.pop()
                    # The diamond's inset face and trefoil share all edges.
                    regions = [("Iron",rect(1.09,1.09,.043)), ("warning",rect(.99,.99,.028)),
                               ("Void",circle(.096,10))]
                    for i in range(3):
                        ang = [2*pi*i/3+pi/4+k*pi/12 for k in range(5)]
                        regions.append(("Void",[(r*cos(t),r*sin(t)) for r,arc in
                                        [(.414,ang),(.141,ang[::-1])] for t in arc]))
                    paint_face(part,regions,lambda x,z:(x,-.088,z))


def paint_face(part, regions, to_world):
    """Cut paint paths into a planar face. Nested paths take the inner color."""
    xy, paths = [], []
    for _, points in regions:
        paths.append(list(range(len(xy), len(xy)+len(points))))
        xy.extend(Vector(p) for p in ccw(points))
    pts, _, triangles, _, _, owners = delaunay_2d_cdt(xy, [], paths, 1, 1e-6)
    for tri, paths_here in zip(triangles, owners):
        part.face([to_world(*pts[i]) for i in tri], regions[max(paths_here)][0])


def stripe_drive(part, outline):
    """Inlay paint in the existing drive plane, sharing edges with the asphalt."""
    regions = [("drive", [(p.x,p.y) for p in outline])]

    # A pair of bays aligned with the wheel stops and clear of the gravel bed.
    stop_a, stop_b = WHEEL_STOPS
    half = (stop_b-stop_a)/2
    for offset in (stop_a-half, stop_a+half, stop_b+half):
        x = min(MART_X + offset, LOT_W/2-.24)
        regions.append(("road paint", [(x-.065,-4.33), (x+.065,-4.33),
                                       (x+.065,.43), (x-.065,.43)]))
    # The two approaches to the pumps run in opposite directions.
    arrow = [(-1.19,-.145),(.28,-.145),(.28,-.48),(1.19,0),
             (.28,.48),(.28,.145),(-1.19,.145)]
    for direction, y in [(1, ISLAND_Y-3.08), (-1, ISLAND_Y+4.26)]:
        regions.append(("road paint", [(ISLAND_X-PUMP_PITCH + direction*u, y+direction*v)
                                       for u,v in arrow]))
    paint_face(part, regions, lambda x,y: (x,y,outline[0].z))


def badge_paint(part, quad):
    """The painted pump logo uses the outline of the sculpted sign."""
    left, bottom, right, top = quad
    center = (left+right)/2
    across, up = right-center, top-center
    diamond = [(-1,0),(0,-1),(1,0),(0,1)]
    regions = [("pump badge", diamond),
               ("badge ground", [(.82*x,.82*y) for x,y in diamond]),
               ("painted drop", [(.62*x,.74*y) for x,y in DROP_OUTLINE[::2]])]
    paint_face(part, regions, lambda x,y: center + x*across + y*up)


def color_pane(part,quad,label):
    # Shattered glass remaining around dark openings. The thin strip of
    # reflected sky follows the top of the broken glazing.
    a,b,_,d = quad
    w,h = (b-a).length,(d-a).length
    right,up = (b-a).normalized(), (d-a).normalized()
    top = h-(.378 if label=="door glass" else .421) if h>1 else h
    def pane(points,finish):
        part.face([a+x*right+z*up for x,z in points],finish)
    if top<h:
        pane([(0,top),(w,top),(w,h),(0,h)],"glass")
    rng = np.random.default_rng(int(100*abs(a.x)+77*a.y+10000))
    n = 11 if w>3 else 8
    edge = [(i*w/n,top*rng.uniform(.54 if i%2 else .81, .79 if i%2 else .98))
            for i in range(n+1)]
    shards = [(i*w/n,top*rng.uniform(.21 if i%2 else 0,.48 if i%2 else .17))
              for i in range(n+1)]
    pane([(0,0),(w,0)]+shards[::-1],label)
    pane(shards+edge[::-1],"cavity")
    pane(edge+[(w,top),(0,top)],"sky reflection")


def color_boundaries(part):
    # Replace only the flat faces which carry more than one color.
    for index in range(len(part.polys)-1, -1, -1):
        label = roles[part.intents[index]]
        if label not in ("drive", "glass", "door glass", "pump badge"):
            continue
        poly = [Vector(part.verts[v]) for v in part.polys.pop(index)]
        part.intents.pop(index)
        if label == "drive":
            stripe_drive(part, poly)
        elif label == "pump badge":
            badge_paint(part, poly)
        else:
            color_pane(part, poly, label)


FINISHES = {
    "Enamel": ("fascia", "awning", "shop fascia", "pump door", "pump sill",
               "globe rim", "fuel gun", "reader board", "fin", "column base",
               "door frame", "cooler cap"),
    "Porcelain": ("bright trim", "shop wall", "awning stripe", "dado cap",
                  "dispenser", "column", "post", "soffit", "cooler door",
                  "window sill", "road paint", "pump badge", "curb bevel"),
    "Petrol": ("post shoe", "beam", "soffit reveal", "fascia inset", "bezel",
               "badge ground", "badge edge", "sign case", "arrow case",
               "letter returns", "sign rail", "pump foot", "meter rim",
               "globe seat", "safety band", "dado", "window frame",
               "window reveal", "entry recess", "service frame", "cooler base",
               "cooler seal", "awning stay", "plant plinth"),
    "Turquoise": ("lower belt", "shop belt", "cooler body", "service door"),
    "Safety": ("bollard", "wheel stop", "painted drop"),
    "Rubber": ("rubber hose", "trigger guard", "holster", "plant recess",
               "meter face"),
    "Alloy": ("plant case", "roof flashing", "nozzle collar", "drainpipe",
              "lamp shell", "door kick"),
    "Concrete": ("concrete", "curb", "pavement", "roof"),
    "Asphalt": ("drive", "base edge"),
    "Sand": ("gravel", "sunlit rock"),
    "Rock": ("rock",),
    "Foliage": ("leaf", "cactus"),
    "Leaf tips": ("leaf light", "cactus tips"),
    "Glass": ("glass", "door glass"),
    "Reflection": ("sky reflection", "readout"),
    "Lamps": ("light", "globe light", "transom", "letter face", "edge light"),
    "Gold sign": ("drop", "direction arrow", "speed wings"),
}
FINISHES.update({k: (k,) for k in SALVAGE})
FINISHES.update({
    "Enamel": FINISHES["Enamel"] + ("fascia wreck","Enamel light"),
    "Rag": ("distress","Rag"),
    "Reflection": FINISHES["Reflection"] + ("glass shard",),
    "Petrol": FINISHES["Petrol"] + ("grille",),
    "Wood": ("plank", "Wood"), "Pine": ("board", "Pine"),
    "Rust": ("Rust", "oxidized"), "Ochre": ("Ochre", "coachwork"),
    "Safety": ("bollard","wheel stop","painted drop","Safety panel","warning"),
    "Concrete": FINISHES["Concrete"] + ("cast stone",),
    "Turquoise": FINISHES["Turquoise"] + ("reservoir",),
    "Steel": ("Steel", "tank"), "Bone": ("Bone", "old tube"),
    "Void": ("Void", "cavity"), "Sand": ("gravel","sunlit rock","drift"),
})
FACE_COLORS = {key:key for key in PALETTE_ROLES}
FACE_COLORS.update({label: role for role, labels in FINISHES.items() for label in labels})
PART_COLORS = {
    "Market | roof sign": {"letter face": "Red sign"},
    "Market | ice chest": {"letter face": "Petrol", "letter returns": "Turquoise",
                           "cooler body": "Porcelain", "cooler cap": "Turquoise",
                           "bright trim": "Petrol"},
    "Forecourt | fuel island and guards": {"curb": "Safety", "curb bevel": "Safety"},
    "Canopy | stepped fascia and soffit": {"roof": "Porcelain"},
}


def palette_image(name, emission=False):
    image = bpy.data.images.new(name, width=len(PALETTE_ROLES), height=len(SCHEMES),
                                alpha=False, float_buffer=False)
    image.colorspace_settings.name = 'sRGB'
    pixels = []
    # Blender's first scanline is the bottom of the image.
    for _, base, glow in reversed(SCHEMES):
        assert set(base) == set(PALETTE_ROLES) and glow.keys() <= base.keys()
        for role in PALETTE_ROLES:
            rgb = glow.get(role, "000000") if emission else base[role]
            pixels.extend(c / 255 for c in bytes.fromhex(rgb))
            pixels.append(1.)
    image.pixels.foreach_set(pixels)
    image.update()
    image.pack()
    return image


def station_material():
    mat = bpy.data.materials.new("Station | palette")
    mat["palette"] = json.dumps({"roles": PALETTE_ROLES,
                                 "schemes": [name for name, _, _ in SCHEMES]})
    nodes = mat.node_tree.nodes
    shader = nodes["Principled BSDF"]
    shader.inputs["Roughness"].default_value = .63
    shader.inputs["Emission Strength"].default_value = 1.0
    for emissive, socket in [(False, "Base Color"), (True, "Emission Color")]:
        tex = nodes.new("ShaderNodeTexImage")
        tex.image = palette_image("Station | " + socket, emissive)
        tex.interpolation = 'Closest'
        tex.extension = 'EXTEND'
        tex.location = (-610, 260 if not emissive else -120)
        mat.node_tree.links.new(tex.outputs["Color"], shader.inputs[socket])
    return mat


def color_station():
    mat = station_material()
    centers = {role: ((i+.5)/len(PALETTE_ROLES), 1-.5/len(SCHEMES))
               for i,role in enumerate(PALETTE_ROLES)}
    for part in parts.values():
        color_boundaries(part)
        mesh = part.finish()
        mesh.materials.append(mat)
        mapping = FACE_COLORS | PART_COLORS.get(part.name, {})
        uv = mesh.uv_layers.new(name="Palette", do_init=False)
        for face, intent in zip(mesh.polygons, part.intents, strict=True):
            coord = centers[mapping[roles[intent]]]
            for corner in face.loop_indices:
                uv.uv[corner].vector = coord


# Detail UVs are derived from the colored mesh. Flat groups keep the palette
# cuts in one island. Vertical sweeps use actual chord lengths, including the
# small facets rounding a corner. A chart's coordinates are always in metres.
class Chart:
    def __init__(self, layer, kind, faces, coords, world):
        self.layer, self.kind, self.faces = layer, kind, faces
        self.coords, self.world = coords, world
        all_uv = np.vstack(coords)
        self.lo, self.hi = all_uv.min(axis=0), all_uv.max(axis=0)
        self.span = self.hi - self.lo
        self.size = tuple(int(math.ceil(v*TEXELS_PER_M))+2*PAD for v in self.span)

    def render(self, atlas, placement):
        left, bottom, swap = placement
        scale = np.array(atlas.shape[::-1])
        for face, uv in zip(self.faces, self.coords, strict=True):
            pixels = (uv-self.lo)*TEXELS_PER_M + PAD
            if swap:
                pixels = pixels[:, ::-1]
            for loop, xy in zip(face.loop_indices, (pixels+(left,bottom))/scale, strict=True):
                self.layer.uv[loop].vector = xy
        # Pixel centres, including gutters. Painting the entire bounding box
        # also covers the padding outside clipped corners and scalloped hems.
        w,h = self.size
        x,y = [(np.arange(n,dtype=np.float32)+.5-PAD)/TEXELS_PER_M
               for n in (w,h)]
        u,v = x[None,:], y[:,None]
        point = self.world(u+self.lo[0], v+self.lo[1])
        a,b = self.span*.5
        value = paint(self.kind, u-a, v-b, a, b, *point)
        if self.kind not in ("drive","gravel","board","plank","grille"):
            value = value * weather(self.kind,u-a,v-b,a,b,*point)
        # Keep highlights within the lightest swatch's linear RGB headroom
        # in every scheme, including charts shared by both awning stripes.
        mesh = self.layer.id_data
        mapping = FACE_COLORS | PART_COLORS.get(mesh.name,{})
        finishes = {mapping[roles[parts[mesh.name].intents[f.index]]] for f in self.faces}
        peak = max(max(bytes.fromhex(base[c])) for _,base,_ in SCHEMES for c in finishes)/255
        linear = ((peak+.055)/1.055)**2.4 if peak>.04045 else peak/12.92
        ceiling = int(127.5/max(linear,.5))
        tile = np.empty((h,w), np.uint8)
        tile[:] = np.clip(np.rint(value*127.5),round(MIN_REFLECTANCE*127.5),ceiling)
        if swap:
            tile = tile.T
        atlas[bottom:bottom+tile.shape[0], left:left+tile.shape[1]] = tile


def flat_chart(layer, kind, group):
    faces, polys = zip(*group)
    normal = Vector(faces[0].normal).normalized()
    along = (Vector((1,0,0)) if abs(normal.z) > .99999 else
             Vector((0,0,1)).cross(normal).normalized())
    if kind in ("board","plank"):
        points = polys[0]
        along = Vector(max(np.roll(points,-1,axis=0)-points,key=np.linalg.norm)).normalized()
    up = normal.cross(along).normalized()
    origin = polys[0][0]
    axes = np.array([along,up])
    uv = [(p-origin) @ axes.T for p in polys]

    def world(s,t):
        return tuple(origin[i]+along[i]*s+up[i]*t for i in range(3))

    return Chart(layer, kind, faces, uv, world)


def wrap_charts(layer, kind, group):
    # Walk each connected ring separately, even for parts with several
    # identical columns. The only seam is where the ring closes.
    edges = {tuple(poly[0]): (f,poly) for f,poly in group}
    assert len(edges)==len(group)
    while edges:
        start = key = next(iter(edges))
        faces, coords, distances, path = [], [], [0.], [start[:2]]
        while key in edges:
            face, poly = edges.pop(key)
            x0 = distances[-1]
            x1 = x0 + np.linalg.norm(poly[1]-poly[0])
            z0,z1 = poly[0,2],poly[2,2]
            faces.append(face)
            coords.append(np.array([(x0,z0),(x1,z0),(x1,z1),(x0,z1)]))
            distances.append(x1)
            path.append(poly[1,:2])
            key = tuple(poly[1])
        assert key == start, kind
        def world(s,t, d=distances, xy=np.array(path)):
            return (*[np.interp(s%d[-1], d, v) for v in xy.T], t)
        yield Chart(layer, kind, faces, coords, world)


def surface_charts(part, layer):
    planes, rings = defaultdict(list), defaultdict(list)
    mesh = bpy.data.meshes[part.name]
    verts = np.array(part.verts)
    for face, intent in zip(mesh.polygons, part.intents, strict=True):
        kind = roles[intent]
        n = face.normal
        poly = verts[list(face.vertices)]
        entry = (face,poly)
        if kind in ("drive","road paint"):
            planes["drive"].append(entry)
        elif kind in ("roof","distress") and part.name.startswith("Canopy"):
            planes["canopy roof"].append(entry)
        elif kind in ("board","plank","grille","Rag","cast stone","drift","Dust"):
            yield flat_chart(layer,"drift" if kind=="Dust" else kind,[entry])
        elif kind in ("old tube","oxidized","tank") and part.name.endswith("drums"):
            yield flat_chart(layer,"weather",[entry])
        elif kind in ("coachwork","oxidized","fascia wreck","Safety panel","tank",
                      "letter face","old tube","direction arrow","speed wings",
                      "Iron","Rust","Steel","bright trim","drop","window frame",
                      "door frame","window sill","pump sill","cavity","glass","door glass",
                      "transom","sky reflection","light","sign case") and face.area>.098:
            yield flat_chart(layer,"weather",[entry])
        elif kind in ("awning","awning stripe"):
            if n.z > .8:
                planes["canvas"].append(entry)
            elif n.y < -.999:
                planes["valance"].append(entry)
        elif kind in ("fascia","bollard"):
            yield flat_chart(layer,kind,[entry])
        elif kind in ("reservoir","shop fascia","shop wall","dado","column",
                      "column base","pump door","curb","plant case","cooler body") and abs(n.z)<.0001:
            rings[kind,poly[0,2]].append(entry)
        elif kind == "pavement" and n.z > .95:
            yield flat_chart(layer, "walk" if n.z>.999 else "ramp", [entry])
        elif kind in ("curb","curb bevel") and part.name.startswith("Forecourt"):
            yield flat_chart(layer,"curb cap",[entry])
        elif kind in ("gravel","roof","concrete","wheel stop") and n.z>.999:
            if kind == "roof":
                kind = "canopy roof" if part.name.startswith("Canopy") else "mart roof"
            yield flat_chart(layer,kind,[entry])
        elif kind == "soffit" and n.z < -.99 and part.name.startswith("Canopy"):
            yield flat_chart(layer,kind,[entry])
        elif kind in ("badge ground","reader board","post","service door",
                      "cooler door","door kick","dispenser","fuel gun","meter face"):
            # Exclude the small painted duplicates of the emblem, beveled
            # shoulders, narrow returns, and the edge of the door kick.
            if kind=="badge ground" and part.name.startswith("Island"):
                continue
            if kind=="fuel gun":
                if abs(n.y)<.99:
                    continue
            elif kind=="post":
                if face.area < .45:
                    continue
            elif abs(n.y)<.95 and not (kind=="dispenser" and abs(n.x)>.99):
                continue
            if kind=="dispenser" and abs(n.z)>.001:
                continue
            yield flat_chart(layer,kind,[entry])
    for kind, group in planes.items():
        yield flat_chart(layer,kind,group)
    for (kind,_), group in rings.items():
        yield from wrap_charts(layer,kind,group)


def pack(charts):
    """Try power-of-two sheets by area, placing large islands first.
    Track maximal empty rectangles so a strip can span several short tiles.
    """
    sizes = [c.size for c in charts] + [(NEUTRAL,NEUTRAL)]
    area = sum(w*h for w,h in sizes)
    longest = max(map(max,sizes))
    power = math.ceil(math.log2(area))
    for p in range(power,power+3):
        for j in range(p//2, 0, -1):
            width,height = 2**(p-j), 2**j
            if width<longest or height<max(map(min,sizes)):
                continue
            for priority in (max, lambda wh: math.prod(wh), sum):
                free = [(0,0,width,height)]
                layout = {}
                for i in sorted(range(len(sizes)), key=lambda k: priority(sizes[k]), reverse=True):
                    w,h = sizes[i]
                    options = [(min(r-x-a,t-y-b), max(r-x-a,t-y-b), x,y,a,b,turn)
                               for x,y,r,t in free
                               for a,b,turn in [(w,h,False),(h,w,True)]
                               if a<=r-x and b<=t-y]
                    if not options:
                        break
                    _,_,x,y,a,b,turn = min(options)
                    layout[i] = (x,y,turn)
                    slices = []
                    for l,d,r,t in free:
                        if x>=r or x+a<=l or y>=t or y+b<=d:
                            slices.append((l,d,r,t))
                        else:
                            if l<x: slices.append((l,d,x,t))
                            if d<y: slices.append((l,d,r,y))
                            if r>x+a: slices.append((x+a,d,r,t))
                            if t>y+b: slices.append((l,y+b,r,t))
                    free = [(l,d,r,t) for l,d,r,t in sorted(set(slices))
                            if not any(k<=l and m<=d and s>=r and q>=t and
                                       (l,d,r,t)!=(k,m,s,q) for k,m,s,q in slices)]
                else:
                    print(f"Detail: {len(charts)} charts, {width} x {height}, "
                          f"{area/(width*height):.1%} incl. padding")
                    return width,height,layout
    raise RuntimeError("Detail islands did not fit")


def write_grayscale(path, atlas):
    def chunk(name,data):
        return (struct.pack(">I",len(data))+name+data+
                struct.pack(">I",zlib.crc32(name+data)))

    h,w = atlas.shape
    # UV origin is at bottom left. Filter type 0 for every row.
    rows = b"".join(b"\0"+row.tobytes() for row in atlas[::-1])
    path.write_bytes(b"\x89PNG\r\n\x1a\n" +
                     chunk(b"IHDR",struct.pack(">2I5B",w,h,8,0,0,0,0))+
                     chunk(b"IDAT",zlib.compress(rows,9))+chunk(b"IEND",b""))


def detail_station():
    charts, layers = [], []
    for part in parts.values():
        mesh = bpy.data.meshes[part.name]
        layer = mesh.uv_layers.new(name="Surface", do_init=False)
        layers.append(layer)
        charts.extend(surface_charts(part, layer))
        mesh.uv_layers.active_index = 0
        mesh.uv_layers[0].active_render = True
        mesh.materials[0]["detail"] = DETAIL_FILE
    width,height,layout = pack(charts)
    atlas = np.full((height,width),128,dtype=np.uint8)
    nx,ny,_ = layout[len(charts)]
    for layer in layers:
        neutral = ((nx+NEUTRAL/2)/width, (ny+NEUTRAL/2)/height)
        layer.uv.foreach_set("vector", np.tile(np.float32(neutral),len(layer.uv)))
    for i,chart in enumerate(charts):
        chart.render(atlas,layout[i])
    write_grayscale(HERE/DETAIL_FILE,atlas)


# Signed distances and smooth masks, evaluated in the surface's own frame.
def clip(t):
    return np.clip(t,0.,1.)


def solid(d):
    return clip(.5-d*TEXELS_PER_M)


def line(d, width):
    return clip((width+1)*.5-abs(d)*TEXELS_PER_M)


def repeat(x, pitch):
    return (x+pitch*.5)%pitch-pitch*.5


def box(x,y,a,b,r=0.):
    dx,dy = abs(x)-a+r, abs(y)-b+r
    return np.minimum(np.maximum(dx,dy),0)+np.hypot(np.maximum(dx,0),np.maximum(dy,0))-r


def contact(d):
    return CONTACT_DEPTH*clip(1.-abs(d)/CONTACT_WIDTH)**2


def seam(d, width, depth):
    return depth*(.38*line(d-width/TEXELS_PER_M,width)-line(d,width))


def screws(x,y):
    radius = np.hypot(x,y)
    return (-SCREW_DEPTH*solid(radius-SCREW_RADIUS) +
            (SCREW_DEPTH+SCREW_SHINE)*solid(np.hypot(x,y-.006)-.60*SCREW_RADIUS))


def noise(x,y,z,scale,seed):
    """Smooth value noise in station space, continuous over chart borders."""
    lattice = np.random.default_rng(seed).uniform(-1,1,(64,64,64)).astype(np.float32)
    def cell(q):
        a = np.asarray(q,dtype=np.float32)/scale
        index = np.floor(a).astype(np.int32)
        t = a-index.astype(np.float32)
        return index,t*t*(3-2*t)
    i,u = cell(x)
    j,v = cell(y)
    k,w = cell(z)
    def slice_at(l):
        def row(m):
            return lattice[i%64,m%64,l%64]*(1-u)+lattice[(i+1)%64,m%64,l%64]*u
        return row(j)*(1-v)+row(j+1)*v
    return slice_at(k)*(1-w)+slice_at(k+1)*w


def bed_outlines():
    beds = parts["Forecourt | curb gardens"]
    for ids, intent in zip(beds.polys,beds.intents):
        if roles[intent]=="gravel":
            p = np.array([beds.verts[i][:2] for i in ids])
            hi, lo = p.max(axis=0),p.min(axis=0)
            yield (*((hi+lo)/2), *((hi-lo)/2+BED_LIP), hi[1]-p[0,1]+BED_LIP)


def pavement_contact(x,y):
    # Use the same outlines as the garden beds, curbs, ramp and wheel stops.
    d = abs(box(x-ISLAND_X,y-ISLAND_Y,ISLAND_W/2,ISLAND_D/2,.80))
    for cx,cy,a,b,r in bed_outlines():
        d = np.minimum(d, abs(box(x-cx,y-cy,a,b,r)))
    s, t = x-MART_X, y-MART_Y
    front = t+WALK_FRONT
    walk = box(s,t-(MART_D+.28-WALK_FRONT)/2,WALK_W/2,(MART_D+.28+WALK_FRONT)/2,.36)
    ramp = np.maximum(abs(s)-1.25+.30*front/.85, abs(front+.425)-.425)
    d = np.minimum(d,abs(np.minimum(walk,ramp)))
    for pos in WHEEL_STOPS:
        d = np.minimum(d,abs(box(s-pos,t+2.09,.835,.125,.059)))
    return contact(d)


def fill_lids(x,y):
    # Set flush with the asphalt. Twin keyways, raised grip ribs and a
    # recessed circular locking ring distinguish the three tank covers.
    r = np.hypot(x,y)
    f = FILL_RADIUS
    annulus = line(r-.84*f,FILL_LINE)
    tread = line(repeat(x+y,.13),FILL_LINE)*solid(r-.59*f)
    holes = solid(box(x,abs(y)-.65*f,.064,.026,.012))
    bolts = solid(np.hypot(abs(x)-.59*f,abs(y)-.38*f)-SCREW_RADIUS)
    return FILL_DEPTH*(-.36*solid(r-f) - line(r-f,FILL_LINE) +
                       .84*annulus + .44*tread - .89*holes + .80*bolts)


def drain(x,y):
    a,b = np.array(GRATE_SIZE)*.5
    d = box(x,y,a,b,.048)
    slots = line(repeat(x,GRATE_PITCH),GRATE_LINE)*solid(d+.076)
    return GRATE_DEPTH*(.12*solid(d)-line(d,GRATE_LINE)-
                        slots*(1-line(y,GRATE_LINE)))


def asphalt(x,y,z):
    grain = noise(x,y,z,ASPHALT_GRAIN,ASPHALT_SEED)
    patches = noise(x,y,z,ASPHALT_PATCH,PATCH_SEED)
    finish = 1.+ASPHALT_CONTRAST*grain+PATCH_CONTRAST*patches
    finish -= pavement_contact(x,y)
    # Faint old tire marks remain visible beneath oil and dust.
    for lane,sign in [(ISLAND_Y-3.08,-1),(ISLAND_Y+4.26,1)]:
        bend = .014*sign*np.maximum(abs(x-ISLAND_X)-3,0)**2
        track = abs(y-lane-bend)-TRACK_GAUGE/2
        fade = clip((10-abs(x-ISLAND_X))/4)
        finish -= TRACK_TONE*clip(1-(track/TRACK_WIDTH)**2)**2*fade
    # Limit costly small patterns to the region of each fitting.
    for i in (-1,0,1):
        dx,dy = x-3.85-i*FILL_PITCH, y-(ISLAND_Y-3.47)
        use = (abs(dx)<FILL_RADIUS+.08)&(abs(dy)<FILL_RADIUS+.08)
        finish[use] += fill_lids(dx[use],dy[use])
    for cx,cy in [(MART_X-2.50,MART_Y-WALK_FRONT-.57),(-8.81,4.44)]:
        dx,dy = x-cx,y-cy
        use = (abs(dx)<GRATE_SIZE[0]*.6)&(abs(dy)<GRATE_SIZE[1]*.6)
        finish[use] += drain(dx[use],dy[use])
    # Displaced fracture lines and their chipped shoulders continue across
    # the worn paint. Work in short strips to limit temporary arrays.
    for i in range(0,len(finish),160):
        sl = slice(i,i+160)
        finish[sl] *= road_decay(x[sl],y[sl],patches[sl],grain[sl])
    return finish


def road_decay(x,y,patches,grit):
    coarse = noise(x,y,0,.88,201)
    crush = noise(x,y,0,.076,358)
    s = x+.217*patches+.072*crush+.026*grit
    t = y+.272*noise(x,y,0,.29,384)+.081*crush+.03*grit
    # Distance to the nearest edge between irregularly spaced cell centres.
    pitch = 2.93
    ix,iy = np.floor(s/pitch).astype(int),np.floor(t/pitch).astype(int)
    cells = np.random.default_rng(CRACK_SEED).uniform(.06,.94,(32,32,2)).astype(np.float32)
    first,second = 100.,100.
    for u in range(-1,2):
        for v in range(-1,2):
            cx,cy = ix+u,iy+v
            dx,dy = cells[cx%32,cy%32].transpose(2,0,1)
            dist = np.hypot(s-pitch*(cx+dx),t-pitch*(cy+dy))
            second = np.minimum(second,np.maximum(first,dist))
            first = np.minimum(first,dist)
    d = (second-first)*.59
    width = .038+.047*coarse+.019*crush
    value = 1+.31*coarse+.17*patches+.23*crush
    value *= 1.-clip(1.+coarse*1.94)*(.73*solid(d-width)+.21*solid(d-2*width-.016))
    value -= .21*clip(1.-d/.18)
    value += .23*line(d-width-.046,2)*clip(.5+crush)
    value -= .38*clip((crush+patches-.45)*5)
    for cx,cy,rx,ry in [(-2.22,-3.61,1.12,.47),(6.72,-4.23,.93,.60),
                        (1.1,-2.99,.46,.60),(-9.45,-1.94,1.44,.68),(-.39,2.53,.76,.38),
                        (4.02,.36,.72,.48)]:
        oil = ((x-cx)/rx)**2+((y-cy)/ry)**2+.84*patches+.55*crush
        value *= 1-.49*solid(oil-.93)-.26*clip(1.-oil/2.)
    # Scrub out the old arrows and parking stripes.
    extent = (y<.44)&(y>-4.35)&(x>7.26)
    stripe = extent & ((abs(repeat(x-MART_X-WHEEL_STOPS[0]-1.225,2.45))<.10)|(abs(x-LOT_W/2+.24)<.10))
    arrow = (abs(x-ISLAND_X+PUMP_PITCH)<1.20) & ((abs(y-ISLAND_Y+3.08)<.49) |
                                                (abs(y-ISLAND_Y-4.26)<.49))
    value *= 1-.70*(stripe|arrow)*clip((crush+grit+.28*patches-.02)*2.)
    return value


def gravel(x,y,z,a,b,u,v):
    tone = 1+noise(x,y,z,SAND_GRAIN,SAND_SEED)*SAND_TONE
    # Two staggered beds of faceted, washed aggregate.
    rng = np.random.default_rng(PEBBLE_SEED)
    for count,pitch in enumerate((PEBBLE_PITCH,PEBBLE_PITCH*.67)):
        table = rng.uniform(-1,1,(128,128,5)).astype(np.float32)
        i,j = np.floor(x/pitch).astype(int),np.floor(y/pitch).astype(int)
        dx,dy,size,angle,tint = table[i%128,j%128].transpose(2,0,1)
        s = x-(i+.5+.16*dx)*pitch
        t = y-(j+.5+.16*dy)*pitch
        radius = PEBBLE_RADIUS*(.75+.24*size)*(.63 if count else 1)
        p,q = s+.31*angle*t,t-.31*angle*s
        d = np.maximum.reduce([abs(p),abs(q)*1.30,(abs(p)+abs(q))*.83])-radius
        tone += PEBBLE_TONE*solid(d)*(tint+.29*np.sign(q-.5*p))
    r = min(a,b,.69)
    return tone-contact(box(u,v,a,b,r))


def hardscape(kind,u,v,a,b,x,y,z):
    finish = 1.+CONCRETE_TONE*noise(x,y,z,CONCRETE_GRAIN,CONCRETE_SEED)
    if kind=="ramp":
        dots = np.hypot(repeat(u,RAMP_PITCH),repeat(v,RAMP_PITCH))
        return finish+seam(dots,RAMP_LINE,RAMP_DEPTH)*solid(box(u,v,1.185,.20))
    if kind=="wheel stop":
        return finish+screws(abs(u)-.56,v)-EDGE_DEPTH*line(abs(v)-b,EDGE_LINE)
    if kind in ("curb","curb cap"):
        # Saw cuts continue up the sides and across the beveled lips.
        if abs(y.mean()-ISLAND_Y)<ISLAND_D/2+.03:
            d = repeat(x-ISLAND_X+PUMP_PITCH/4,PUMP_PITCH/2)
        else:
            cx,cy,half,_,_ = min(bed_outlines(),key=lambda p:
                                 (x.mean()-p[0])**2+(y.mean()-p[1])**2)
            pitch = 2*half/round(2*half/SLAB_PITCH)
            d = repeat(x-cx+half,pitch)
            d = np.where(abs(x-cx)>half-pitch*.5, pitch, d)
        return finish+seam(d,JOINT_LINE,JOINT_DEPTH)-contact(z-GRADE)*.60
    if kind=="walk":
        s,t = x-MART_X,y-MART_Y
        wall = box(s,t-MART_D/2,MART_W/2,MART_D/2,.13)
        gap = repeat(s+SLAB_PITCH/2,SLAB_PITCH)
        side = repeat(t,SLAB_PITCH)
        d = np.where((t>=0)&(t<=MART_D),side,gap)
        d = np.where(abs(s)>=MART_W/2, np.minimum(abs(d),np.minimum(abs(t),abs(t-MART_D))), d)
        finish -= contact(wall)
        finish -= contact(box(s-MART_W/2+.93,t+.825,.79,.3875,.055))
    else:  # Fuel island
        d = repeat(u+PUMP_PITCH/4,PUMP_PITCH/2)
        for i in (-1,0,1):
            finish -= contact(box(u-i*PUMP_PITCH,v+.105,(PUMP_W+.15)/2,(PUMP_D+.16)/2,.13))
        finish -= contact(box(abs(u)-POST_PITCH/2,v-.15,(POST_W+.30)/2,(POST_D+.26)/2,.10))
        finish -= contact(np.hypot(abs(u)-ISLAND_W/2+.46,abs(v)-.39)-.119)
    return finish+seam(d,JOINT_LINE,JOINT_DEPTH)


def roof_paint(kind,u,v,a,b,x,y,z):
    canopy = kind=="canopy roof"
    if kind=="soffit":
        dx = repeat(u+PUMP_PITCH/2,PUMP_PITCH)
        dy = repeat(v+PUMP_PITCH/4,PUMP_PITCH/2)
        lamps = box(repeat(u,PUMP_PITCH),abs(v)-1.52,.675,.27,.066)
        return (1-contact(lamps) + seam(dx,PANEL_LINE,PANEL_DEPTH) +
                seam(dy,PANEL_LINE,PANEL_DEPTH))
    # Folded standing seams under the canopy coping. The shop uses wider
    # sheets of roof membrane, with staggered laps and a plant plinth.
    pitch = ROOF_PITCH if canopy else ROOF_PITCH*1.75
    dx = repeat(u+pitch/2,pitch)
    trim = box(u,v,a,b,EAVE_R-.27 if canopy else .11)
    value = 1-contact(trim)
    if canopy:
        rib = ROOF_LINE/TEXELS_PER_M
        value += (seam(dx,ROOF_LINE,ROOF_DEPTH) -
                  .40*ROOF_DEPTH*line(dx-1.8*rib,ROOF_LINE))
        value += screws(abs(dx)-.074,abs(v)-b+.126)
    else:
        dy = repeat(v+pitch*.5*np.floor(u/pitch+.5),pitch)
        value += (seam(dx,ROOF_LINE,ROOF_DEPTH)+
                  seam(dy,ROOF_LINE,ROOF_DEPTH))*.60
        value -= contact(box(x-MART_X-MART_W/2+1.57,y-MART_Y-MART_D+1.41,.83,.51,.06))
        value += noise(x,y,z,CONCRETE_GRAIN,CONCRETE_SEED)*CONCRETE_TONE
    return value


def fascia(kind,u,v,a,b,x,y):
    canopy = kind=="fascia"
    sx = x-(ISLAND_X if canopy else MART_X)
    sy = y-(ISLAND_Y if canopy else MART_Y+MART_D/2)
    width,depth = (CANOPY_W,CANOPY_D) if canopy else (MART_W,MART_D)
    front = abs(sx)/width < abs(sy)/depth
    distance = np.where(front,sx,sy)
    joint = repeat(distance+PANEL_PITCH/2,PANEL_PITCH)
    border = b-abs(v)
    result = (1.-contact(border)*.61+EDGE_GLEAM*line(border-.048,EDGE_LINE)
              +seam(joint,PANEL_LINE,PANEL_DEPTH))
    result += screws(joint-.067,border-.081)
    if canopy:
        result -= np.where(front,contact(np.hypot(sx,v)-.77),0.)
    return result


def masonry(kind,u,v,a,b):
    # Even course counts meet at the last corner. One random tone per block.
    bw,bh = MORTAR_BLOCK
    cols = round(2*a/bw)
    rows = round(2*b/bh)
    s,t = (u+a)*cols/(2*a),(v+b)*rows/(2*b)
    row = np.floor(t).astype(int)
    s = s+.5*(row%2)
    dx = repeat(s,1.)*(2*a/cols)
    dy = repeat(t,1.)*(2*b/rows)
    rng = np.random.default_rng(BLOCK_SEED)
    variation = rng.uniform(0,1,(rows,cols))[row%rows,np.floor(s).astype(int)%cols]
    value = 1.-BLOCK_TONE*variation
    if kind=="dado":
        return value-contact(v+b)+seam(dx,MORTAR_LINE,MORTAR_DEPTH*1.6)
    return (value - contact(b-v)*.75 -
            MORTAR_DEPTH*np.maximum(line(dx,MORTAR_LINE),line(dy,MORTAR_LINE))
            +.34*MORTAR_DEPTH*line(dy-.029,MORTAR_LINE))


def fabric(kind,u,v,a,b,x,y,z):
    w = AWNING_W/AWNING_N
    dx = repeat(x-MART_X,w)
    grain = noise(x,y,z,CANVAS_GRAIN,CANVAS_SEED)
    result = 1+CANVAS_TONE*grain+seam(dx,HEM_LINE,HEM_DEPTH)
    # The rolled binding follows the actual cut of each scallop.
    if kind=="valance":
        drape = np.interp(abs(dx)/w,[0,.18,.5],[.145,.238,.284])
        d = v-b+drape
    else:
        d = v+b
        result -= contact(v-b)
    return (result+seam(d-HEM_INSET,HEM_LINE,HEM_DEPTH) -
            .35*HEM_DEPTH*clip(1-abs(dx)/HEM_INSET)**2)


def louvers(x,y,a,rows):
    # Each slot has a narrow rolled lip, with the opening beneath.
    high = (rows-1)*LOUVER_PITCH/2
    dy = repeat(y-high,LOUVER_PITCH)
    mask = solid(box(x,y,a,high+LOUVER_PITCH*.5,.027))
    return LOUVER_DEPTH*mask*(.27*line(dy+.030,LOUVER_LINE*.65)-
                              line(dy-.004,LOUVER_LINE))


def pressed(u,v,a,b,inset=TRIM_INSET,r=.047):
    return seam(box(u,v,a-inset,b-inset,r),TRIM_LINE,TRIM_DEPTH)


def cabinets(kind,u,v,a,b,x,y,z):
    if kind=="plant case":
        s,t = x-MART_X-MART_W/2+1.57,y-MART_Y-MART_D+1.41
        long = abs(s)/.91<abs(t)/.58
        q = np.where(long,s,t)
        extent = np.where(long,.91,.58)
        return (1.-contact(abs(v)-b)*.6+louvers(q,v,extent-.167,4)
                +screws(abs(q)-extent+.114,abs(v)-b+.093))
    if kind=="cooler body":
        dx,dy = x-MART_X-MART_W/2+.93,y-MART_Y+.825
        return (1.-contact(abs(v)-b)+np.where(abs(dx)>.80,
                pressed(dy,v,.37,.58)+louvers(dy,v+.265,.219,4) +
                screws(abs(dy)-.218,v-.401),0))
    if kind=="cooler door":
        outer = u*np.sign(x-MART_X-MART_W/2+.93)
        hinges = box(outer-.24,abs(v)-.16,.046,.041,.012)
        return (1+pressed(u,v,a,b,.079)-TRIM_DEPTH*solid(hinges)
                -contact(box(outer+.189,v-.03,.046,.112))*.87)
    if kind=="door kick":
        grain = noise(x,y,z*4,BRUSH_SIZE,BRUSH_SEED)
        return 1+BRUSH_TONE*grain+screws(abs(u)-a+.071,v)
    if kind=="service door":
        plate = box(u-.42,v+.021,.098,.181,.024)
        return (1+pressed(u,v,a,b,.092)+louvers(u,v+.626,.396,5)
                +seam(plate,TRIM_LINE,TRIM_DEPTH)-TRIM_DEPTH*solid(plate)*.42
                +screws(u-.42,abs(v+.021)-.120))
    raise ValueError(kind)


def hardware(kind,u,v,a,b,x,y,z):
    if kind=="reader board":
        return (1+pressed(u,v,a,b,.063,.132) +
                screws(abs(u)-a+.130,abs(v)-b+.125)
                -contact(box(u,v,a,b,.17)))
    if kind=="badge ground":
        r = np.hypot(u,v)
        theta = np.arctan2(v,u)
        holes = r*np.sin(4*(theta-pi/8))*.25
        return (1-contact(r-a)+seam(r-.89*a,PINSTRIPE_LINE,PINSTRIPE_DEPTH*1.6)
                +screws(holes,r-.79*a))
    if kind=="post":
        return (1-contact(abs(v)-b)+seam(abs(u)-.081,FLUTE_LINE,FLUTE_DEPTH)
                +screws(u,abs(v)-b+.169))
    if kind in ("column","column base"):
        cross = repeat(x-ISLAND_X-POST_PITCH/2,POST_PITCH)
        along = y-ISLAND_Y-.15
        wide = kind=="column base"
        frontal = abs(cross)/(POST_W+.19*wide)<abs(along)/(POST_D+.15*wide)
        s = np.where(frontal,cross,along)
        tone = 1.-contact(abs(v)-b)
        if wide:
            return (tone+pressed(s,v,.227,.296,.041,.022)
                    +screws(s,abs(v)-b+.136))
        return tone+seam(abs(s)-FLUTE_PITCH,FLUTE_LINE,FLUTE_DEPTH)
    if kind=="bollard":
        return 1-contact(v+b)-EDGE_DEPTH*line(v-b+.062,EDGE_LINE)
    if kind=="fuel gun":
        grain = noise(x,y,z,HANDLE_RADIUS*.4,HANDLE_SEED)
        return (1.+HANDLE_GLEAM*(1.+grain)*clip(1.-abs(v+.061)/HANDLE_RADIUS)
                +screws(u+.020,v-.115))
    if kind=="meter face":
        # Five tactile keys in the dark bezel below the untouched readout.
        key = box(repeat(u,METER_PITCH),v+.123,METER_PAD[0]/2,METER_PAD[1]/2,.012)
        return 1.+METER_RISE*(solid(key)-.62*line(key-.010,2))*solid(abs(u)-2.5*METER_PITCH)
    # Each pump uses its own construction axes, including the back face.
    across = repeat(x-ISLAND_X,PUMP_PITCH)
    along = y-ISLAND_Y+.105
    if kind=="pump door":
        # Door lock and pairs of speed lines framing the applied diamond.
        d = z-GRADE-CURB-.66
        face = abs(along)>.305
        pin = abs(d)-PINSTRIPE_GAP
        hood = seam(box(across,v,.399-PUMP_INSET,b-PUMP_INSET,.035),PUMP_LINE,PUMP_DEPTH)
        motif = -PINSTRIPE_DEPTH*line(pin,PINSTRIPE_LINE)*solid(abs(across)-.333)
        side = (louvers(along,v-.108,.146,3)+
                screws(abs(along)-.156,v+.196))
        return (1-contact(abs(v)-b)*.7+np.where(face,
                hood+motif+screws(across,v-.194),side))
    if kind=="dispenser":
        if a < PUMP_D*.5:
            return (1+pressed(u,v,a,b,.042,.028)+louvers(u,v+.145,.123,3)
                    +screws(u,v-.194))
        return 1-contact(box(u,v-.0875,.4125,.2885,.064))
    raise ValueError(kind)


def weather(kind,u,v,a,b,x,y,z):
    # Pitted paint, patches of exposed undercoat and vertical runoff.
    broad = noise(x,y,z,.63,WEATHER_SEED)
    chip = noise(x,y,z,.116,WEATHER_SEED+1)
    dust = noise(x,y,z,.033,WEATHER_SEED+2)
    scales = .48*broad+.61*chip+.44*dust
    runoff = noise(x,y,z*.087,.087,WEATHER_SEED+3)
    top = clip(1.-(b-v)*1.7)
    stain = clip((runoff+.28*broad+top*.58-.39)*2.76)
    decay = .98+.20*broad+.11*chip+.17*dust
    decay -= .28*stain+.17*top*stain
    decay -= .56*clip((-scales-.35)*11)
    decay += .22*clip((scales-.44)*10)
    if kind in ("shop wall","dado","column","post","cooler body","dispenser","pump door"):
        decay *= 1-.48*clip(.84+chip*.36-(v+b)/.44)
    if kind in ("canopy roof","mart roof","soffit","walk","concrete","curb cap","cast stone"):
        decay = .55*decay+.41-.31*clip((broad+.39*chip-.37)*4)
    if kind in ("weather","shop wall"):
        decay = .83*decay+.14
    if kind=="reservoir":
        decay -= .50*clip((runoff+.55*chip-.27)*6)*clip(1.3-(b-v)*1.7)
    if kind=="drift":
        decay = 1+.12*broad+.09*dust+.09*chip+.046*np.cos(43*y+7*x+3*broad)
    return decay


def board_grain(u,v,a,b,x,y,z):
    # Rotate into the actual plank plane to keep the grain and nail heads
    # aligned even on raking boards. Use its long perimeter edge as datum.
    grain = noise(u*.083,v,0,.028,409)
    checks = noise(u*.19,v,0,.049,172)
    age = noise(x,y,z,.09,274)
    value = .98+.32*grain+.19*checks+.14*age
    value -= .40*clip((-grain-.28*checks-.27)*5)
    value -= .24*line(abs(v)-b+.019,3)
    return value+screws(abs(u)-a+.26,v)


def paint(kind,u,v,a,b,x,y,z):
    if kind in ("plank","board"):
        return board_grain(u,v,a,b,x,y,z)
    if kind=="reservoir":
        return 1-contact(abs(v)-b)+seam(repeat(u,.83),4,.53)+screws(repeat(u,.83)+.072,abs(v)-b+.12)
    if kind=="grille":
        return 1-.78*line(repeat(v,.069),4)
    if kind in ("weather","Rag","cast stone","drift"):
        return 1.
    if kind=="drive":
        return asphalt(x,y,z)
    if kind=="gravel":
        return gravel(x,y,z,a,b,u,v)
    if kind in ("ramp","wheel stop","curb","curb cap","walk","concrete"):
        return hardscape(kind,u,v,a,b,x,y,z)
    if kind in ("canopy roof","mart roof","soffit"):
        return roof_paint(kind,u,v,a,b,x,y,z)
    if kind in ("fascia","shop fascia"):
        return fascia(kind,u,v,a,b,x,y)
    if kind in ("shop wall","dado"):
        return masonry(kind,u,v,a,b)
    if kind in ("canvas","valance"):
        return fabric(kind,u,v,a,b,x,y,z)
    if kind in ("plant case","cooler body","cooler door","door kick","service door"):
        return cabinets(kind,u,v,a,b,x,y,z)
    return hardware(kind,u,v,a,b,x,y,z)


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = 'METRIC'
    bpy.context.scene.view_settings.view_transform = 'Standard'
    bpy.context.scene.view_settings.look = 'None'
    apron()
    canopy()
    for i in range(3):
        dispenser(i+1, ISLAND_X+(i-1)*PUMP_PITCH)
    pylon()
    market()
    planting()
    wreck()
    blockade()
    color_station()
    detail_station()


def export_station(path):
    bpy.ops.export_scene.gltf(
        filepath=str(path), export_format='GLB', export_yup=True,
        export_materials='EXPORT', export_texcoords=True, export_normals=True,
        export_animations=False, export_cameras=False, export_lights=False,
        export_extras=True, export_attributes=False)

    # Blender exports Closest with mipmaps. Force plain NEAREST at every
    # scale, to keep even a distant swatch isolated from adjacent colors.
    glb = path.read_bytes()
    json_size, kind = struct.unpack_from("<I4s", glb, 12)
    assert kind == b"JSON"
    doc = json.loads(glb[20:20+json_size])
    for sampler in doc["samplers"]:
        sampler.update(minFilter=9728, magFilter=9728, wrapS=33071, wrapT=33071)
    # Construction labels belong to the editable scene's face attribute only.
    for mesh in doc["meshes"]:
        extras = mesh.get("extras", {})
        extras.pop("face_role_names", None)
        if not extras:
            mesh.pop("extras", None)
    chunk = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    chunk += b" " * (-len(chunk) % 4)
    binary = glb[20+json_size:]
    header = struct.pack("<4sIII4s", b"glTF", 2, 20+len(chunk)+len(binary), len(chunk), kind)
    path.write_bytes(header + chunk + binary)


def preview_material(objects):
    """Use the exported sidecar convention in Blender without baking the
    multiplication into the GLB, changing the palette, or tinting emission.
    """
    station = [o for o in objects if o.type=='MESH']
    mat = station[0].data.materials[0].copy()
    mat.name = "Station | surface preview"
    tree = mat.node_tree
    socket = tree.nodes["Principled BSDF"].inputs["Base Color"]
    palette = socket.links[0].from_socket
    uv = tree.nodes.new("ShaderNodeUVMap")
    uv.uv_map = station[0].data.uv_layers[1].name
    uv.location = (-1150,580)
    tex = tree.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(HERE/mat["detail"]))
    tex.image.colorspace_settings.name = 'Non-Color'
    tex.image.pack()
    tex.location = (-920,580)
    tree.links.new(uv.outputs["UV"],tex.inputs["Vector"])
    scale = tree.nodes.new("ShaderNodeVectorMath")
    scale.operation = 'SCALE'
    scale.inputs["Scale"].default_value = 2.
    scale.location = (-560,580)
    tree.links.new(tex.outputs["Color"],scale.inputs[0])
    mix = tree.nodes.new("ShaderNodeVectorMath")
    mix.operation = 'MULTIPLY'
    mix.location = (-292,330)
    tree.links.new(palette,mix.inputs[0])
    tree.links.new(scale.outputs[0],mix.inputs[1])
    tree.links.new(mix.outputs[0],socket)
    for obj in station:
        obj.data.materials[0] = mat


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--blend",type=Path,help="Also save the editable Blender scene")
    args = parser.parse_args()
    build()
    export_station(HERE / 'model.glb')
    if args.blend:
        preview_material(bpy.context.scene.objects)
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))



