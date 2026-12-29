# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.2.*"]
# ///
"""Low poly gas station, long abandoned: a car wreck has buckled one column and brought the canopy
down on it, the shop is smashed and boarded up, and the tall roadside sign leans.

Blender axes, in meters: X right, -Y front (the road side), Z up. The origin is at the
bottom center of the lot. Every face carries its role, an index into ROLES, in the mesh's
"role" face attribute. color_model turns the roles into UVs on a palette texture with a column
for each role and a row for each scheme in SCHEMES. detail_model then unwraps the parts on a
second UV set and paints their seams, joints, and shading into model-detail.png, from the
geometry, with a painter for each part in PAINTERS.

Damage works on top of the parts as they were built new. A piece is moved by its part's pose, and
a whole part by its warps, while each vertex keeps its place from before in the "rest" attribute,
which is what the painters see. Rust, brick, and dust are cut into the faces they cover, which
take the new role and keep the old one in the "base" attribute.

    uv run --script model.py [--blend scene.blend]
"""

import argparse
import math
import random
import struct
import zlib
from functools import lru_cache
from pathlib import Path

import bpy  # first: it provides bmesh and mathutils
import bmesh  # isort: skip
import numpy as np
from mathutils.bvhtree import BVHTree
from mathutils import Matrix, Vector
from mathutils.geometry import tessellate_polygon

# ---------------------------------------------------------------- face roles
ROLES = [
    "asphalt",  # lot surface
    "concrete",  # curbs, walkway, islands, forecourt pad
    "marking",  # painted parking lines
    "wall",  # shop walls
    "trim",  # frames, lips, plinths, posts, soffit
    "accent",  # main brand color: fascia, sign cabinets, pump caps
    "accent_alt",  # second brand color: stripes, column cladding, awning
    "panel",  # light faces of signs and pumps
    "accent_deep",  # third brand color: letters, logo, vending machine
    "glass",  # windows and doors
    "screen",  # price board background
    "display",  # lit pump screens, vending window and keypad
    "glow",  # canopy lights, price digits, vending light box
    "roof",  # recessed roof decks
    "metal",  # AC units, handles, nozzles, guards
    "dark",  # hoses, fan wells, pump plinths, bins
    "soil",
    "foliage",
    "rust",  # bare corroded steel: patches, beams, ribs, wheel hubs
    "wood",  # boards over the openings, dead branches
    "brick",  # wall showing where the siding is gone
    "void",  # black inside of smashed windows, holes, and machines
    "sand",  # drifts and blown dust
    "canvas",  # sandbags
    "fire",  # flames and embers in the barrel
]

# ---------------------------------------------------------------- palette
# sRGB, as a fully lit face shows them. Schemes are the palette's rows from the top: add a new
# scheme at the end, and keep the order of ROLES, since both are where the UVs land.
SCHEMES = {
    "day": {
        "asphalt": "667182",
        "concrete": "D5D8D6",
        "marking": "FFFFFF",
        "wall": "FFF4DA",
        "trim": "FAFBFC",
        "accent": "E8302A",
        "accent_alt": "FFC20E",
        "panel": "FFFFFF",
        "accent_deep": "17509E",
        "glass": "78D6FA",
        "screen": "14294D",
        "display": "9BE8FF",
        "glow": "FFF4C4",
        "roof": "C3CED8",
        "metal": "A9B7C4",
        "dark": "2C3340",
        "soil": "8A5A38",
        "foliage": "4FB83D",
        "rust": "A85B2C",
        "wood": "B58A5A",
        "brick": "B4583F",
        "void": "1C1A1C",
        "sand": "D9BE8A",
        "canvas": "C0AC7C",
        "fire": "FFB03A",
    },
    # Sun bleached paint, dust, and rust, with the power long gone.
    "wasteland": {
        "asphalt": "67615A",
        "concrete": "A89E8C",
        "marking": "C4BAA2",
        "wall": "BFAE8A",
        "trim": "AAA294",
        "accent": "9C3F2D",
        "accent_alt": "C2923A",
        "panel": "CFC5AC",
        "accent_deep": "456070",
        "glass": "7C9C99",
        "screen": "24292B",
        "display": "3A4A4B",
        "glow": "A39B80",
        "roof": "857E72",
        "metal": "86847E",
        "dark": "2E2C29",
        "soil": "6E5238",
        "foliage": "968A48",
        "rust": "8A4722",
        "wood": "8F6E49",
        "brick": "8C4A36",
        "void": "15120F",
        "sand": "B09C78",
        "canvas": "A3926A",
        "fire": "FFA02E",
    },
}
# What glows in each scheme; every other role is black in the emission palette.
EMISSION = {
    "day": {"display": "3FA8D8", "glow": "FFE79A", "fire": "FF8A1E"},
    "wasteland": {"fire": "FF8A1E"},
}
DEFAULT_SCHEME = "wasteland"
SWATCH = 4  # pixels along a swatch's side

# ---------------------------------------------------------------- dimensions
LOT_W, LOT_D, LOT_H, LOT_CHAMFER = 22.0, 17.0, 0.20, 0.8

CANOPY_X, CANOPY_Y = 2.2, -3.6  # center of the canopy and of the island row
CANOPY_W, CANOPY_D, CANOPY_CORNER = 12.8, 6.2, 0.35
CANOPY_Z, CANOPY_H = 4.6, 0.95  # underside height, fascia height
CANOPY_PARAPET, CANOPY_ROOF_DROP = 0.22, 0.25
CANOPY_LIGHT = (1.5, 0.7, 0.05)
PAD_MARGIN, PAD_H = 0.4, 0.03
COLUMN_W, COLUMN_CLAD_H, COLUMN_HEAD_W = 0.46, 1.15, 0.95

ISLAND_SPACING = 6.6
ISLAND_L, ISLAND_D, ISLAND_H = 5.5, 1.3, 0.18
PUMP_OFFSET = 1.38  # pump center from the island's column
PUMP_W, PUMP_D, PUMP_H = 0.92, 0.56, 2.0
HOSE_R, HOSE_SIDES = 0.034, 4

SHOP_X, SHOP_FRONT_Y = -4.3, 2.7
SHOP_W, SHOP_D, SHOP_WALL_H = 10.0, 5.0, 3.1
SHOP_FASCIA_H, SHOP_FASCIA_OUT = 0.75, 0.16
WALK_H, WALK_FRONT, WALK_SIDE, WALK_BACK = 0.15, 1.45, 0.7, 0.35
RECESS = 0.14  # how far openings sit back into the wall
SILL = 0.04  # door threshold
SHOP_SIGN_W, SHOP_SIGN_H = 4.2, 1.35
AWNING_W, AWNING_SLICES = 8.4, 14
AWNING_TOP, AWNING_LOW, AWNING_OUT, AWNING_VALANCE = 2.95, 2.62, 1.05, 0.2

SIGN_X, SIGN_Y = -8.4, -7.05
SIGN_POST_W, SIGN_POST_X = 0.32, 1.1
BOARD_W, BOARD_H, BOARD_Z = 3.0, 2.3, 4.7  # price board, Z of its bottom edge
HEADER_W, HEADER_H, HEADER_GAP = 3.7, 1.55, 0.16
DISC_R, DISC_SIDES, DISC_SINK = 1.15, 16, 0.22
SIGN_DEPTH = 0.5
PRICES = ("3. 9", " .79", "4.  ")  # a space is a digit that fell off
PRICES_BACK = (" .49", "3. 9", "    ")
BED_W, BED_D, BED_H = 4.6, 1.9, 0.28

PARK_LINES_X, PARK_Y, PARK_LEN = (1.9, 4.4, 6.9, 9.4), 5.6, 4.6

SHOP_BASE_Z = LOT_H + WALK_H

# ---------------------------------------------------------------- damage
# The canopy is folded across x = CREASE, in its own coordinates, and falls away to the right.
CREASE, SAG, SAG_FRONT = 0.8, 0.28, 0.10  # sag in meters a meter, and how much more at the front
CANOPY_HOLE = (-1.25, -0.95, 1.35, 0.95)  # center x, y, and radii of the hole in the roof
FASCIA_GAP = (-4.0, -2.4)  # x of the fascia panel that came loose
COLUMN_KNEE, COLUMN_PUSH = 1.95, 0.42  # height the right column buckles at, and how far back
# Chunks gone from the curb around the lot: side, then where along it they start and end.
CURB_BITES = (("front", -4.6, -3.0), ("front", 7.2, 8.9), ("right", -0.6, 1.3), ("left", -1.2, 0.4))
CURB_BITE_Z = 0.07
# Potholes in the asphalt: center x, y, and radii.
POTHOLES = ((-5.6, -4.5, 0.85, 0.6), (3.5, 1.5, 0.95, 0.6), (9.85, -5.2, 0.5, 0.85), (-9.5, -3.0, 0.6, 0.5))
POTHOLE_DEPTH = 0.09
# Dust lying flat on the asphalt and the pad: center x, y, and radii.
DUST_LOT = ((-8.9, -0.3, 1.5, 1.0), (7.6, 1.6, 2.3, 0.8), (-2.6, 0.55, 1.7, 0.5), (0.3, -7.65, 1.5, 0.4))
DUST_PAD = ((-3.5, -5.9, 0.9, 0.8),)
# Drifts: center x, y, radii, height.
DRIFTS = (
    (-10.05, 5.2, 0.85, 2.0, 0.62), (8.9, -2.9, 0.75, 1.9, 0.30), (1.25, 2.2, 0.7, 1.1, 0.50), (6.3, 7.75, 2.2, 0.55, 0.30),
    (-1.5, -4.55, 1.8, 0.5, 0.26), (-6.9, 1.2, 1.5, 0.45, 0.34),
)  # fmt: skip
SIGN_LEAN, SIGN_LEAN_BACK, HEADER_TILT, DISC_TILT = 5.5, 2.0, 4.0, -14.0  # degrees
DISC_BITE = {15: 1.06, 0: 0.66, 1: 0.88, 2: 0.56, 3: 1.02}  # radius left at these corners of the disc
SHOP_SIGN_DROP = 6.0  # degrees the name panel hangs by
AWNING_GONE = (3, 9, 10, 11)  # stripes torn away, some by the name panel
PARAPET_NOTCH = ((-4.35, 0.0), (-3.85, 0.28), (-3.35, 0.20), (-2.85, 0.0))  # x, and how deep
SHOP_ROOF_HOLE = (-1.7, -0.9, 0.95, 0.7)
BOARD_T = 0.045  # thickness of the boards nailed over openings

CAR_X, CAR_Y, CAR_YAW = 5.45, -6.15, -7.0  # nose against the right column
CAR_W, CAR_L, CAR_WAIST, CAR_ROOF = 1.72, 4.2, 0.84, 1.40
CAR_WHEEL_Y, CAR_WHEEL_R = 1.27, 0.31
TIRE_R, TIRE_W = 0.33, 0.21
TIRES = ((-9.7, 0.75, 0), (-9.66, 0.8, 1), (7.35, -7.2, 0))  # x, y, place in the stack
SANDBAGS_AT, SANDBAG = (-7.2, 0.1), (0.60, 0.38, 0.23)
BARREL_AT, BARREL_R, BARREL_H = (-5.3, 0.35), 0.29, 0.88
# Broken pieces: center x, y, z, spread, count, largest size, role.
RUBBLE = (
    (1.0, -4.6, 0.23, 1.1, 7, 0.42, "concrete"), (1.2, -4.3, 0.23, 1.3, 3, 0.30, "roof"),
    (-3.8, -8.0, 0.2, 0.7, 2, 0.28, "concrete"), (8.0, -8.0, 0.2, 0.7, 2, 0.28, "concrete"),
    (10.4, 0.4, 0.2, 0.5, 2, 0.26, "concrete"), (-7.7, 1.6, 0.35, 0.8, 4, 0.24, "brick"),
    (5.6, -2.9, 0.41, 0.4, 1, 0.24, "concrete"),
)  # fmt: skip
# Tufts of dry grass in the joints and corners: x, y, z, height.
WEEDS = (
    (-4.7, -2.0, 0.2, 0.42), (-4.65, -5.2, 0.2, 0.34), (3.4, -7.25, 0.2, 0.36),
    (9.1, -6.4, 0.2, 0.44), (-10.4, -4.2, 0.2, 0.46), (-10.5, 1.0, 0.2, 0.40),
    (-5.2, 1.15, 0.2, 0.36), (-1.4, 1.15, 0.2, 0.40), (1.5, 4.6, 0.2, 0.50),
    (9.3, 7.9, 0.2, 0.50), (10.5, 5.2, 0.2, 0.40), (9.5, 3.5, 0.2, 0.36),
    (1.65, -3.0, 0.23, 0.34), (-5.0, -4.0, 0.14, 0.34),
    (4.1, 1.8, 0.14, 0.32), (-2.9, 2.6, 0.35, 0.34), (-9.1, 2.55, 0.35, 0.44), (-4.0, 8.2, 0.2, 0.46),
)  # fmt: skip

# ---------------------------------------------------------------- surface detail
# Painted into a grayscale texture on the second UV set; a renderer multiplies the base color by
# twice it. A strength is the share of the color a mark takes away at full cover, or adds for the
# marks that lighten. Marks are sized in meters and lines in texels.
DETAIL_FILE = "model-detail.png"
DETAIL_SIZE = (4096, 2048)
TEXELS = 66.0  # per meter, on every face with detail
ISLAND_PAD = 4  # texels painted past an island's faces
UNFOLD = 62.0  # degrees: faces meeting at less than this stay in one island
TINY = 0.004  # square meters: islands smaller than this are left neutral
SLACK = 0.003  # meters: bent faces laid flat side by side may overlap this much

# Soft shading where parts meet, from rays cast at the model.
CONTACT_REACH, CONTACT_DARK, CONTACT_RAYS = 0.45, 0.50, 24
# Light along outer edges, by role. Near white roles have none, since they would only clip.
EDGE_WIDTH = 3.0
EDGE_LIGHT = {"accent": 0.45, "accent_alt": 0.30, "accent_deep": 0.9, "metal": 0.45, "dark": 1.4, "concrete": 0.10}
# Seams between panels, and the outlines of doors and covers.
SEAM_WIDTH, SEAM_DARK = 3.2, 0.42
# Joints in concrete slabs and curbs.
JOINT_WIDTH, JOINT_DARK = 3.4, 0.34
# Paver seams in the asphalt.
PAVING_WIDTH, PAVING_DARK, PAVING_STEP = 3.4, 0.22, 4.1
# Laps of the shop's siding.
SIDING_WIDTH, SIDING_DARK, SIDING_STEP = 3.2, 0.20, 0.27
# Welted seams of the flat roofs, and their drains.
ROOF_SEAM_WIDTH, ROOF_SEAM_DARK, ROOF_DRAIN_R = 3.4, 0.24, 0.17
# Vent louvers.
LOUVER_WIDTH, LOUVER_DARK, LOUVER_STEP = 3.0, 0.50, 0.09
# Bolts and screws: round dots.
BOLT_R, BOLT_DARK = 0.032, 0.50
# Fuel tank covers in the asphalt, and the drain grate by the road.
COVERS = ((-7.4, -3.6), (-7.4, -2.4), (-7.4, -1.2))
COVER_R, COVER_DARK, COVER_LIGHT = 0.34, 0.55, 0.85
GRATE = (CANOPY_X, -7.68, 1.6, 0.42)  # center x, center y, width, depth
# Texture of the ground: broad tone and fine grain, as (size in meters, strength, seed).
ASPHALT_TONE, ASPHALT_GRAIN = (1.7, 0.10, 11), (0.055, 0.17, 12)
CONCRETE_TONE, CONCRETE_GRAIN = (1.1, 0.035, 21), (0.055, 0.06, 22)
SLAB_TONE = (0.07, 23)  # how far one slab differs from the next, seed
ROOF_TONE = (1.4, 0.10, 31)
SOIL_GRAIN, LEAF_GRAIN = (0.09, 0.55, 41), (0.13, 0.40, 42)
LEAF_SHADE = 0.30  # shrubs darken this much toward the ground
# Tire tracks along the pumps, and scuffs where bumpers and shoes knock, as (size in meters,
# strength, seed).
TRACK_DARK, TRACK_WIDTH = 0.18, 0.34
SCUFF = (0.07, 0.35, 51)
# Sky caught in the glass: slanted bands, and glass darkening toward the sill.
GLASS_BAND, GLASS_FADE = 0.18, 0.40

# Years of weather on everything, as (size in meters, strength, seed): bleaching, blotches of
# grime, speckle, and streaks running down upright faces, which are narrow and this many times
# longer. Dirt climbs this far up from the ground.
BLEACH, GRIME, SPECKLE = (2.4, 0.16, 61), (0.75, 0.34, 62), (0.045, 0.10, 63)
STREAK, STREAK_LENGTH = (0.13, 0.36, 64), 11.0
DIRT_REACH, DIRT_DARK = 0.75, 0.40
RUST_BLOOM, RUST_GRAIN = (0.22, 0.42, 65), (0.045, 0.38, 66)
BRICK_W, BRICK_H, MORTAR_LIGHT = 0.24, 0.085, 0.45
WOOD_GRAIN, WOOD_GRAIN_LENGTH = (0.022, 0.40, 67), 16.0
SAND_RIPPLE, SAND_RIPPLE_DARK = 0.17, 0.09
# Paint worn off the parking lines, and off edges, by this noise.
WEAR = (0.16, 0.62, 68)
# Cracks: starts as (x, y, degrees, length in meters), and a seed for each surface.
CRACK_WIDTH, CRACK_DARK = 3.6, 0.72
CRACKS_LOT = (
    72,
    (
        (-10.6, -4.4, 10, 5.0), (-6.4, -4.7, 100, 5.0), (-5.0, -4.2, 20, 1.5), (-8.0, 1.1, -100, 4.0), (-4.7, -8.1, 80, 1.6),
        (3.0, 1.9, 150, 3.0), (4.2, 1.3, -10, 5.0), (3.6, 2.0, 80, 5.0), (10.6, 0.4, 170, 3.5), (9.7, -4.4, 95, 5.0),
        (9.6, -6.0, -70, 2.0), (7.9, 8.1, -110, 4.0), (8.0, -8.1, 110, 1.4), (1.6, -8.1, 60, 1.2),
    ),
)  # fmt: skip
CRACKS_PAD = (
    75,
    ((1.0, -4.6, 160, 3.4), (1.2, -4.8, -70, 2.2), (1.4, -4.3, 60, 3.6), (5.3, -4.4, -150, 2.4), (6.3, -4.6, -20, 3.0),
     (5.6, -2.8, 70, 2.4), (-4.4, -6.0, 40, 3.0)),
)  # fmt: skip
CRACKS_WALK = (77, ((-7.8, 1.3, 80, 1.4), (-3.6, 1.3, 60, 1.5), (-9.8, 3.8, 20, 0.8), (0.9, 4.4, 100, 3.0), (-6.0, 1.3, 120, 1.0)))
# On the shop's walls, as (along the wall, height).
CRACKS_WALL = (79, ((-4.9, 0.4, 70, 1.8), (1.2, 2.9, -100, 1.6), (4.6, 0.5, 100, 1.6), (0.4, 3.0, -80, 1.8), (-2.2, 3.0, -60, 1.5)))
OIL = ((-1.9, -5.3, 0.55), (3.9, -5.5, 0.40), (6.5, -1.9, 0.70), (5.7, 5.6, 0.60), (3.1, 6.2, 0.35))  # x, y, radius
OIL_DARK = 0.55
SOOT_DARK = 0.68  # over the nose of the burnt out car
# Spray paint: words with their letter height, where they are centered, and the brush's width.
HELP = ("HELP", 1.85, 3.22, 0.0, 0.27)  # on the canopy's roof, read from the front
KEEP_OUT = ("KEEP OUT", 0.50, 3.45, 0.46, 0.085)  # on the canopy's front fascia
NO_GAS = ("NO GAS", 0.72, -0.32, 1.35, 0.11)  # on the shop's back wall
SPRAY_LIGHT, SPRAY_DARK = 0.95, 0.88


# ---------------------------------------------------------------- mesh building
# FRONT turns a facade drawn in x (right), y (up), z (out toward the viewer) into a
# face that looks at -Y, the front of the model.
FRONT = Matrix(((1, 0, 0, 0), (0, 0, -1, 0), (0, 1, 0, 0), (0, 0, 0, 1)))


def at(x=0.0, y=0.0, z=0.0):
    return Matrix.Translation((x, y, z))


def turn(degrees, axis="Z"):
    return Matrix.Rotation(math.radians(degrees), 4, axis)


def rect(w, d, c=0.0, cx=0.0, cy=0.0):
    """Counterclockwise rectangle, with corners cut by c."""
    x, y = w / 2, d / 2
    if c <= 0:
        pts = [(-x, -y), (x, -y), (x, y), (-x, y)]
    else:
        pts = [
            (-x + c, -y), (x - c, -y), (x, -y + c), (x, y - c),
            (x - c, y), (-x + c, y), (-x, y - c), (-x, -y + c),
        ]  # fmt: skip
    return [(px + cx, py + cy) for px, py in pts]


def ngon(r, sides, phase=0.5):
    return [
        (r * math.cos(2 * math.pi * (i + phase) / sides), r * math.sin(2 * math.pi * (i + phase) / sides))
        for i in range(sides)
    ]


def about(point, degrees, axis="Z"):
    """Turn around an axis through a point."""
    return Matrix.Translation(point) @ turn(degrees, axis) @ Matrix.Translation(-Vector(point))


def blob(rng, cx, cy, rx, ry, sides=6):
    """Irregular convex outline: uneven steps around an ellipse, leaning a little."""
    start = rng.uniform(0, 1)
    angles = [2 * math.pi * (i + start + rng.uniform(-0.42, 0.42)) / sides for i in range(sides)]
    slant = rng.uniform(-0.3, 0.3)
    return [(cx + rx * math.cos(a), cy + ry * math.sin(a + slant)) for a in angles]


KINDS = {}  # the part each mesh is one of, which picks its painter


class Part:
    """One named mesh object. Points go through self.m, so pieces are drawn in place, and then
    through self.pose, which moves a piece from where it was built to where it ended up."""

    def __init__(self, name, origin=(0, 0, 0), kind=None):
        self.name, self.origin = name, origin
        KINDS[name] = kind or name
        self.bm = bmesh.new()
        self.role = self.bm.faces.layers.int.new("role")
        self.base = self.bm.faces.layers.int.new("base")
        self.sliced = self.bm.faces.layers.int.new("sliced")  # faces that something was cut into
        self.rest = self.bm.verts.layers.float_vector.new("rest")
        self.m = Matrix.Identity(4)
        self.pose = Matrix.Identity(4)
        self.slices, self.warps = [], []  # where the part bends, and how: point to point, once it is built

    def place(self, matrix):
        self.m = matrix
        return self

    def posed(self, matrix):
        self.pose = matrix
        return self

    def face(self, pts, role):
        verts = []
        for p in pts:
            q = self.m @ Vector(p)
            verts.append(self.bm.verts.new(self.pose @ q))
            verts[-1][self.rest] = q
        f = self.bm.faces.new(verts)
        f[self.role] = f[self.base] = ROLES.index(role)
        return f

    def weld(self):
        bmesh.ops.remove_doubles(self.bm, verts=self.bm.verts, dist=1e-5)
        self.bm.normal_update()

    def split(self, faces, point, normal):
        """Cut faces along a plane: all of the faces that makes."""
        geom = {*faces, *(e for f in faces for e in f.edges), *(v for f in faces for v in f.verts)}
        cut = bmesh.ops.bisect_plane(self.bm, geom=list(geom), dist=1e-5, plane_co=point, plane_no=normal)
        return [g for g in cut["geom"] if isinstance(g, bmesh.types.BMFace)]

    def slice(self, x, where=lambda center: True):
        """Cut across the finished part at x, before its warps, through the faces whose middles pass
        where, so that it can bend there."""
        self.slices.append((x, where))

    def cut(self, outline, z=0.0, only=None):
        """Cut a convex outline into the faces on the facade's plane at z: the faces inside it."""
        self.weld()
        m = self.pose @ self.m
        n = (m.to_3x3() @ Vector((0, 0, 1))).normalized()
        pts = [m @ Vector((x, y, z)) for x, y in outline]
        faces = [
            f
            for f in self.bm.faces
            if f.normal.dot(n) > 0.9995
            and abs((f.calc_center_median() - pts[0]).dot(n)) < 2e-3
            and (not only or ROLES[f[self.role]] in only)
        ]
        # Only those the outline reaches, so the cuts do not run on across the rest.
        back = m.inverted()

        def reached(f):
            spots = [back @ v.co for v in f.verts]
            return all(
                min(s[k] for s in spots) < max(p[k] for p in outline) and max(s[k] for s in spots) > min(p[k] for p in outline)
                for k in (0, 1)
            )

        faces = [f for f in faces if reached(f)]
        for f in faces:
            f[self.sliced] = 1
        for a, b in zip(pts, pts[1:] + pts[:1], strict=True):
            out = (b - a).cross(n).normalized()
            faces = [f for f in self.split(faces, a, out) if (f.calc_center_median() - a).dot(out) < 0]
        return faces

    def patch(self, outline, role, z=0.0, only=None):
        """Give what lies inside an outline another role, keeping its first as its base."""
        for f in self.cut(outline, z, only):
            f[self.role] = ROLES.index(role)

    def hole(self, outline, z=0.0, only=None):
        bmesh.ops.delete(self.bm, geom=self.cut(outline, z, only), context="FACES")

    def pit(self, outline, depth, side, floor=None, z=0.0, shrink=1.0, only=None):
        """Hole with walls down to a floor, or open below."""
        self.hole(outline, z, only)
        cx, cy = (sum(p[k] for p in outline) / len(outline) for k in (0, 1))
        low = [(cx + (x - cx) * shrink, cy + (y - cy) * shrink) for x, y in outline]
        for i in range(len(outline)):
            j = (i + 1) % len(outline)
            self.face([(*outline[i], z), (*outline[j], z), (*low[j], z - depth), (*low[i], z - depth)], side)
        if floor:
            self.face([(x, y, z - depth) for x, y in low], floor)
        return low

    def beam(self, a, b, r, role, end=None, sides=4, caps=True):
        """Straight bar between two points, or a spike when its end radius is 0."""
        a, b = Vector(a), Vector(b)
        t = (b - a).normalized()
        u = t.cross((0, 0, 1) if abs(t.z) < 0.9 else (1, 0, 0)).normalized()
        v = t.cross(u)
        end = r if end is None else end
        first = [a + u * x + v * y for x, y in ngon(r, sides)]
        last = [b + u * x + v * y for x, y in ngon(end, sides)] if end else None
        for i in range(sides):
            j = (i + 1) % sides
            self.face([first[i], first[j], last[j], last[i]] if last else [first[i], first[j], b], role)
        if caps:
            self.face(first[::-1], role)
            if last:
                self.face(last, role)

    def board(self, cx, cy, length, width, angle, z=0.0, role="wood"):
        """Plank nailed flat on the facade."""
        c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        pts = [(cx + c * x - s * y, cy + s * x + c * y) for x, y in rect(length, width)]
        self.shape([pts], z, z + BOARD_T, role)

    def loft(self, rings, roles, bottom=None, top=None):
        """Rings of (outline, z) joined in order; roles names each band's role. Outline points can
        bring a height of their own."""
        rings = [[p if len(p) == 3 else (*p, z) for p in outline] for outline, z in rings]
        if isinstance(roles, str):
            roles = [roles] * (len(rings) - 1)
        for a, b, role in zip(rings, rings[1:], roles, strict=False):
            n = len(a)
            for i in range(n):
                j = (i + 1) % n
                self.face([a[i], a[j], b[j], b[i]], role)
        if bottom:
            self.face(rings[0][::-1], bottom)
        if top:
            self.face(rings[-1], top)

    def box(self, w, d, z0, z1, role, c=0.0, bevel=0.0, top=None, bottom=None, cx=0.0, cy=0.0):
        """Upright box on z0, with cut corners c and a beveled top edge. Open below by default."""
        rings = [(rect(w, d, c, cx, cy), z0), (rect(w, d, c, cx, cy), z1 - bevel)]
        if bevel:
            rings.append((rect(w - 2 * bevel, d - 2 * bevel, c * 0.8, cx, cy), z1))
        self.loft(rings, role, bottom=bottom, top=top or role)

    def shape(self, loops, z0, z1, role, side=None):
        """Flat shape raised from z0 to z1: an outer counterclockwise loop, then clockwise holes."""
        for loop in loops:
            n = len(loop)
            for i in range(n):
                (ax, ay), (bx, by) = loop[i], loop[(i + 1) % n]
                self.face([(ax, ay, z0), (bx, by, z0), (bx, by, z1), (ax, ay, z1)], side or role)
        if len(loops) == 1:
            self.face([(x, y, z1) for x, y in loops[0]], role)
            return
        flat = [p for loop in loops for p in loop]
        for tri in tessellate_polygon([[Vector((x, y, 0)) for x, y in loop] for loop in loops]):
            a, b, c = (flat[i] for i in tri)
            area = (b[0] - a[0]) * (c[1] - a[1]) - (c[0] - a[0]) * (b[1] - a[1])
            if abs(area) < 1e-9:
                continue
            self.face([(x, y, z1) for x, y in ((a, b, c) if area > 0 else (a, c, b))], role)

    def bar(self, x0, x1, y0, y1, z0, z1, role, back=False):
        self.shape([[(x0, y0), (x1, y0), (x1, y1), (x0, y1)]], z0, z1, role)
        if back:
            self.face([(x0, y1, z0), (x1, y1, z0), (x1, y0, z0), (x0, y0, z0)], role)

    def wall(self, w, h, openings, role="wall", plinth=0.0, depth=RECESS):
        """Facade from x -w/2..w/2, y 0..h, with openings (x0, x1, y0, y1, role) set back into it."""
        xs = sorted({-w / 2, w / 2, *(v for o in openings for v in o[:2])})
        ys = sorted({0.0, h, *([plinth] if plinth else []), *(v for o in openings for v in o[2:4])})

        def cell(i, j):
            if not (0 <= i < len(xs) - 1 and 0 <= j < len(ys) - 1):
                return None
            cx, cy = (xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2
            return next((o for o in openings if o[0] < cx < o[1] and o[2] < cy < o[3]), None)

        for i in range(len(xs) - 1):
            for j in range(len(ys) - 1):
                x0, x1, y0, y1 = xs[i], xs[i + 1], ys[j], ys[j + 1]
                o = cell(i, j)
                z = -depth if o else 0.0
                base = "trim" if y1 <= plinth + 1e-6 else role
                f = self.face([(x0, y0, z), (x1, y0, z), (x1, y1, z), (x0, y1, z)], o[4] if o else base)
                f[self.sliced] = 1
                if not o:
                    continue
                if not cell(i - 1, j):
                    self.face([(x0, y0, 0), (x0, y0, z), (x0, y1, z), (x0, y1, 0)], "trim")
                if not cell(i + 1, j):
                    self.face([(x1, y0, z), (x1, y0, 0), (x1, y1, 0), (x1, y1, z)], "trim")
                if not cell(i, j - 1):
                    self.face([(x0, y0, 0), (x1, y0, 0), (x1, y0, z), (x0, y0, z)], "trim")
                if not cell(i, j + 1):
                    self.face([(x0, y1, z), (x1, y1, z), (x1, y1, 0), (x0, y1, 0)], "trim")

    def tube(self, path, r, sides, role, cap=False):
        """Tube along a path that stays in the local XZ plane, closed at its far end by a cap."""
        pts = [Vector(p) for p in path]
        u = Vector((0, 1, 0))
        rings = []
        for i, p in enumerate(pts):
            t = (pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]).normalized()
            v = t.cross(u)
            rings.append([p + u * x + v * y for x, y in ngon(r, sides)])
        for a, b in zip(rings, rings[1:], strict=False):
            for i in range(sides):
                j = (i + 1) % sides
                self.face([a[i], a[j], b[j], b[i]], role)
        if cap:
            self.face(rings[-1], role)

    def mesh(self):
        self.weld()
        # Join the pieces that cutting left lying flat together, but for where a role changes.
        joints = [e for e in self.bm.edges if all(f[self.sliced] for f in e.link_faces)]
        for f in self.bm.faces:
            f.material_index = f[self.role] * len(ROLES) + f[self.base]
        bmesh.ops.dissolve_limit(
            self.bm, angle_limit=math.radians(0.3), verts=self.bm.verts, edges=joints, delimit={"MATERIAL"}
        )
        for f in self.bm.faces:
            f.material_index = 0
        for x, where in self.slices:
            self.split([f for f in self.bm.faces if where(f.calc_center_bounds())], (x, 0, 0), (1, 0, 0))
        for warp in self.warps:
            for v in self.bm.verts:
                v.co = warp(v.co)
        self.bm.normal_update()
        bent = [
            f
            for f in self.bm.faces
            if len(f.verts) > 3 and any(abs((v.co - f.verts[0].co).dot(f.normal)) > 5e-4 for v in f.verts)
        ]
        bmesh.ops.triangulate(self.bm, faces=bent)
        mesh = bpy.data.meshes.new(self.name)
        self.bm.to_mesh(mesh)
        self.bm.free()
        return mesh

    def finish(self):
        return add_object(self.name, self.mesh(), self.origin)


def add_object(name, mesh, origin):
    obj = bpy.data.objects.new(name, mesh)
    obj.location = origin
    bpy.context.scene.collection.objects.link(obj)
    return obj


# ---------------------------------------------------------------- lettering
LETTER_W, STROKE, CUT = 0.78, 0.23, 0.13


def letter_loops(ch):
    """Blocky letter one unit tall: an outer loop, then its hole."""
    w, s, c = LETTER_W, STROKE, CUT
    if ch == "G":
        return [[(c, 0), (w - c, 0), (w, c), (w, 0.55), (0.43 * w, 0.55), (0.43 * w, 0.37), (w - s, 0.37),
                 (w - s, s), (s, s), (s, 1 - s), (w, 1 - s), (w, 1), (c, 1), (0, 1 - c), (0, c)]]  # fmt: skip
    if ch == "S":
        return [[(0, 0), (w - c, 0), (w, c), (w, 0.61 - c), (w - c, 0.61), (s, 0.61), (s, 1 - s), (w, 1 - s),
                 (w, 1), (c, 1), (0, 1 - c), (0, 0.39 + c), (c, 0.39), (w - s, 0.39), (w - s, s), (0, s)]]  # fmt: skip
    if ch == "A":
        return [
            [(0, 0), (s, 0), (s, 0.27), (w - s, 0.27), (w - s, 0), (w, 0), (w, 0.8), (w - 0.2, 1), (0.2, 1), (0, 0.8)],
            [(s, 0.47), (s, 1 - s), (w - s, 1 - s), (w - s, 0.47)],
        ]
    if ch == "H":
        return [[(0, 0), (s, 0), (s, 0.39), (w - s, 0.39), (w - s, 0), (w, 0), (w, 1), (w - s, 1),
                 (w - s, 0.61), (s, 0.61), (s, 1), (0, 1)]]  # fmt: skip
    if ch == "O":
        return [rect(w, 1, c, w / 2, 0.5), [(s, s), (s, 1 - s), (w - s, 1 - s), (w - s, s)]]
    if ch == "P":
        return [
            [(0, 0), (s, 0), (s, 0.35), (w - c, 0.35), (w, 0.35 + c), (w, 1 - c), (w - c, 1), (0, 1)],
            [(s, 0.56), (s, 1 - s), (w - s, 1 - s), (w - s, 0.56)],
        ]
    raise ValueError(ch)


def text(part, word, height, cy, z, thick, role="accent_deep", slipped=None):
    """Word centered on x = 0 and y = cy of the current facade. A space leaves a letter out, and
    slipped gives letters, by their place, a turn in degrees and a drop in meters."""
    pitch = LETTER_W + 0.2
    x0 = -(pitch * len(word) - 0.2) / 2
    for i, ch in enumerate(word):
        if ch == " ":
            continue
        degrees, drop = (slipped or {}).get(i, (0, 0))
        c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
        mid = (x0 + i * pitch + LETTER_W / 2) * height
        loops = [
            [
                (mid + (c * (x - LETTER_W / 2) - s * (y - 0.5)) * height, cy - drop + (s * (x - LETTER_W / 2) + c * (y - 0.5)) * height)
                for x, y in loop
            ]
            for loop in letter_loops(ch)
        ]  # fmt: skip
        part.shape(loops, z, z + thick, role)


DIGIT_W, DIGIT_STROKE = 0.62, 0.2


def digit_loops(ch):
    """Blocky digit one unit tall, for the prices in PRICES."""
    w, s = DIGIT_W, DIGIT_STROKE
    if ch == "0":
        return [rect(w, 1, 0, w / 2, 0.5), [(s, s), (s, 1 - s), (w - s, 1 - s), (w - s, s)]]
    if ch == "3":
        return [[(0, 0), (w, 0), (w, 1), (0, 1), (0, 1 - s), (w - s, 1 - s), (w - s, 0.6), (0.14, 0.6),
                 (0.14, 0.4), (w - s, 0.4), (w - s, s), (0, s)]]  # fmt: skip
    if ch == "4":
        return [[(w - s, 0), (w, 0), (w, 1), (w - s, 1), (w - s, 0.55), (s, 0.55), (s, 1), (0, 1),
                 (0, 0.35), (w - s, 0.35)]]  # fmt: skip
    if ch == "7":
        return [[(w - s, 0), (w, 0), (w, 1), (0, 1), (0, 1 - s), (w - s, 1 - s)]]
    if ch == "9":
        return [
            [(0, 0), (w, 0), (w, 1), (0, 1), (0, 0.38), (w - s, 0.38), (w - s, s), (0, s)],
            [(s, 0.57), (s, 1 - s), (w - s, 1 - s), (w - s, 0.57)],
        ]
    raise ValueError(ch)


def digits(part, price, height, x, cy, z, thick):
    """Price in blocky digits, starting at x. A space is a digit that fell off."""
    for ch in price:
        if ch == " ":
            x += (DIGIT_W + 0.15) * height
            continue
        loops = [rect(DIGIT_STROKE, DIGIT_STROKE, 0, 0.1, 0.1)] if ch == "." else digit_loops(ch)
        placed = [[(x + px * height, cy + (py - 0.5) * height) for px, py in loop] for loop in loops]
        part.shape(placed, z, z + thick, "glow")
        x += ((DIGIT_STROKE if ch == "." else DIGIT_W) + 0.15) * height


def drop_loop(r, cx=0.0, cy=0.0):
    """Fuel drop: a round bottom running up to a point."""
    pts = [(r * math.cos(math.radians(a)), r * math.sin(math.radians(a))) for a in range(-210, 31, 30)]
    return [(cx + x, cy + y) for x, y in [*pts, (0, 2.05 * r)]]


# ---------------------------------------------------------------- parts
def curb_ring(inset, c, z, slump):
    """Outline around the lot, with points for each chunk gone from the curb: there it drops to
    CURB_BITE_Z and falls back by slump."""
    pts = [(x, y, z) for x, y in rect(LOT_W - 2 * inset, LOT_D - 2 * inset, c)]
    x, y = LOT_W / 2 - inset, LOT_D / 2 - inset
    after = {"front": 0, "right": 2, "back": 4, "left": 6}  # the outline's corner each side starts from
    for side, start, end in sorted(CURB_BITES, key=lambda b: (-after[b[0]], -b[1] if b[0] != "left" else b[1])):
        low = min(z, CURB_BITE_Z)
        third = (end - start) * 0.3
        spots = [(start, 0, z), (start + third * 0.6, slump, low), (end - third, slump * 0.8, low), (end, 0, z)]
        if side == "front":
            found = [(u, -y + s, h) for u, s, h in spots]
        elif side == "right":
            found = [(x - s, u, h) for u, s, h in spots]
        else:
            found = [(-x + s, u, h) for u, s, h in reversed(spots)]
        i = after[side] + 1
        pts[i:i] = found
    return pts, z


def build_lot():
    rng = random.Random(3)
    p = Part("Lot")
    c = LOT_CHAMFER
    whole = [(q[0], q[1]) for q in curb_ring(0.3, c - 0.12, LOT_H, 0)[0]]
    p.loft(
        [curb_ring(0, c, 0, 0.05), curb_ring(0, c, LOT_H - 0.05, 0.12), curb_ring(0.05, c, LOT_H, 0.19), (whole, LOT_H)],
        "concrete", bottom="concrete", top="asphalt",
    )  # fmt: skip
    for x, y, rx, ry in DUST_LOT:
        p.patch(blob(rng, x, y, rx, ry, 7), "sand", LOT_H, only=("asphalt",))
    for x, y, rx, ry in POTHOLES:
        p.pit(blob(rng, x, y, rx, ry, 7), POTHOLE_DEPTH, "dark", "soil", z=LOT_H, shrink=0.78, only=("asphalt",))
    # Forecourt pad under the canopy, with two slabs heaved up.
    p.place(at(CANOPY_X, CANOPY_Y))
    pad_w, pad_d = CANOPY_W + 2 * PAD_MARGIN, CANOPY_D + 2 * PAD_MARGIN
    p.box(pad_w, pad_d, LOT_H, LOT_H + PAD_H, "concrete", c=0.4)
    p.place(Matrix.Identity(4))
    for x, y, rx, ry in DUST_PAD:
        p.patch(blob(rng, x, y, rx, ry, 7), "sand", LOT_H + PAD_H, only=("concrete",))
    slab_w, slab_d = pad_w / 8, pad_d / 4
    for i, j, tilt, axis in ((-3, -2, 6.0, "Y"), (3, 1, -5.0, "X")):
        x, y = CANOPY_X + (i + 0.5) * slab_w, CANOPY_Y + (j + 0.5) * slab_d
        p.posed(about((x, y, LOT_H + 0.06), tilt, axis))
        p.box(slab_w - 0.04, slab_d - 0.04, LOT_H - 0.08, LOT_H + 0.07, "concrete", cx=x, cy=y)
    p.posed(Matrix.Identity(4))
    for x in PARK_LINES_X:
        p.box(0.14, PARK_LEN, LOT_H, LOT_H + 0.015, "marking", cx=x, cy=PARK_Y)
    p.finish()

    # Wheel stops: one knocked out of line, one in two pieces.
    p = Part("WheelStops")
    y = PARK_Y + PARK_LEN / 2 - 0.45
    bays = [(a + b) / 2 for a, b in zip(PARK_LINES_X, PARK_LINES_X[1:], strict=False)]
    for x, off, w, moved in (
        (bays[0], 0, 1.7, at(0.1, -0.35) @ about((bays[0], y, 0), 17)),
        (bays[1], 0, 1.7, at()),
        (bays[2], -0.45, 0.8, at()),
        (bays[2], 0.4, 0.75, at(0.12, -0.1) @ about((bays[2] + 0.4, y, LOT_H), -24)),
    ):
        p.place(at(x, y)).posed(moved)
        p.box(w, 0.24, LOT_H, LOT_H + 0.16, "concrete", bevel=0.05, cx=off)
    p.finish()


def canopy_drop(x, y):
    """How far the broken canopy hangs down, in its own coordinates."""
    return SAG * max(x - CREASE, 0) * (1 - SAG_FRONT * y / (CANOPY_D / 2))


def sagged(p):
    """The canopy's warp: folded down past the crease, with the parapet crumpled in the fold."""
    crumple = 0.10 if abs(p.x - CREASE) < 1e-3 and p.z > CANOPY_H - 0.01 else 0
    return Vector((p.x, p.y, p.z - canopy_drop(p.x, p.y) - crumple))


def build_canopy():
    rng = random.Random(5)
    p = Part("Canopy", (CANOPY_X, CANOPY_Y, CANOPY_Z))
    w, d, c, h = CANOPY_W, CANOPY_D, CANOPY_CORNER, CANOPY_H

    def ring(inset, z):
        return rect(w - 2 * inset, d - 2 * inset, max(c - inset * 0.6, 0.1)), z

    inner = CANOPY_PARAPET
    p.loft(
        [ring(0.25, 0.06), ring(0.25, 0), ring(0.06, 0), ring(0, 0.08), ring(0, 0.2), ring(0, h - 0.12),
         ring(0.06, h), ring(inner, h), ring(inner, h - CANOPY_ROOF_DROP)],
        ["trim", "trim", "accent_alt", "accent_alt", "accent", "trim", "trim", "trim"],
        bottom="trim", top="roof",
    )  # fmt: skip
    lw, ld, lh = CANOPY_LIGHT
    for ix in (-1.5, -0.5, 0.5, 1.5):
        for iy in (-1, 1):
            x, y = ix * w / 4.4, iy * d * 0.27
            if (ix, iy) in ((-0.5, -1), (1.5, 1)):
                continue  # one went with the roof, one fell
            swings = (ix, iy) == (-1.5, -1)
            p.posed(about((x - lw / 2, y, 0.06), 24, "Y") if swings else at())
            p.loft(
                [(rect(lw - 0.08, ld - 0.08, 0, x, y), 0.06 - lh), (rect(lw, ld, 0, x, y), 0.06)],
                "trim", bottom="glow", top="trim" if swings else None,
            )  # fmt: skip
    p.posed(at())

    # Hole through the roof and the soffit, with bare beams across it.
    hx, hy, hrx, hry = CANOPY_HOLE
    deck = h - CANOPY_ROOF_DROP
    low = p.pit(blob(rng, hx, hy, hrx, hry, 8), deck - 0.06, "dark", z=deck, shrink=0.84, only=("roof",))
    p.place(turn(180, "X"))
    p.hole([(x, -y) for x, y in reversed(low)], -0.06, only=("trim",))
    p.place(at())
    for x in (hx - 0.55, hx + 0.35):
        p.beam((x, hy - hry, 0.36), (x, hy + hry, 0.36), 0.075, "rust", caps=False)
    p.beam((hx - hrx, hy + 0.15, 0.48), (hx + hrx, hy + 0.05, 0.44), 0.05, "rust", caps=False)
    p.beam((hx + 0.75, hy - 0.45, 0.3), (hx + 0.35, hy - 0.3, -0.75), 0.025, "rust", sides=3)
    for x, y, rx, ry in ((-4.7, 1.3, 0.8, 0.7), (-0.6, 1.6, 1.0, 0.5), (5.6, 2.1, 0.5, 0.6)):
        p.patch(blob(rng, x, y, rx, ry), "rust", deck, only=("roof",))
    p.patch(blob(rng, -4.4, -1.8, 1.2, 0.8, 7), "sand", deck, only=("roof",))

    # Rust eating up the fascia from its lower edge, and down from the top.
    band = 0.2, h - 0.12
    skin = ("accent", "accent_alt")
    p.place(at(0, -d / 2, 0) @ FRONT)
    for x, y, rx, ry in ((-5.3, 0.18, 0.55, 0.28), (-1.6, 0.86, 0.6, 0.2), (1.55, 0.14, 0.6, 0.24), (5.75, 0.8, 0.5, 0.36)):
        p.patch(blob(rng, x, y, rx, ry), "rust", only=skin)
    p.place(turn(180) @ at(0, -d / 2, 0) @ FRONT)
    for x, y, rx, ry in ((-5.0, 0.8, 0.8, 0.35), (2.6, 0.2, 0.9, 0.3)):
        p.patch(blob(rng, x, y, rx, ry), "rust", only=skin)
    for side in (-90, 90):
        p.place(turn(side) @ at(0, -w / 2, 0) @ FRONT)
        for x, y, rx, ry in ((-1.6, 0.15, 0.8, 0.32), (1.3, 0.85, 0.7, 0.3)):
            p.patch(blob(rng, x, y, rx, ry), "rust", only=skin)

    # Name on the fascia, coming apart, and the panel that swung down on its last bolt.
    p.place(at(0, -d / 2, 0) @ FRONT)
    text(p, "GAS", 0.5, sum(band) / 2, 0, 0.06, "panel", slipped={1: (-24, 0.13)})
    x0, x1 = FASCIA_GAP
    p.pit(rect(x1 - x0, band[1] - band[0], 0, (x0 + x1) / 2, sum(band) / 2), 0.16, "trim", "void")
    for x in (x0 + 0.42, x1 - 0.42):
        p.bar(x - 0.04, x + 0.04, *band, -0.15, -0.03, "rust")
    p.posed(about((x0 + 0.08, -d / 2, band[1] - 0.06), 64, "Y"))
    p.bar(x0 + 0.02, x1 - 0.02, band[0] + 0.01, band[1] - 0.01, 0.02, 0.06, "accent", back=True)
    p.patch(blob(rng, x1 - 0.2, 0.3, 0.5, 0.4), "rust", 0.06)
    p.posed(at())
    p.place(turn(180) @ at(0, -d / 2, 0) @ FRONT)
    text(p, "GA ", 0.5, sum(band) / 2, 0, 0.06, "panel", slipped={1: (12, 0.05)})
    p.slice(CREASE)
    p.warps.append(sagged)
    p.finish()


def island_mesh(name, hoops, wreck=False):
    """Raised curb with a guard hoop at each end, each tilted by its degrees or gone when None;
    wreck leaves the foot of the pump at its right end. Origin on the ground."""
    p = Part(name, kind="Island")
    h = ISLAND_H + PAD_H
    c = 0.45
    p.loft(
        [
            (rect(ISLAND_L, ISLAND_D, c), PAD_H),
            (rect(ISLAND_L, ISLAND_D, c), h - 0.05),
            (rect(ISLAND_L - 0.1, ISLAND_D - 0.1, c), h),
        ],
        "concrete", top="concrete",
    )  # fmt: skip
    for sx, tilt in zip((-1, 1), hoops, strict=True):
        if tilt is None:
            continue
        x = sx * (ISLAND_L / 2 - 0.3)
        p.place(at(x, 0, h) @ turn(90)).posed(about((x, 0, h), tilt, "Y"))
        hoop = [(-0.34, 0, -0.14), (-0.34, 0, 0.72), (-0.23, 0, 0.85), (0.23, 0, 0.85), (0.34, 0, 0.72), (0.34, 0, -0.14)]
        p.tube(hoop, 0.055, 5, "accent_alt")
    p.posed(at())
    if wreck:
        p.place(at(PUMP_OFFSET, 0, h))
        p.box(PUMP_W + 0.1, PUMP_D + 0.1, 0, 0.08, "rust", c=0.06)
        p.patch(rect(PUMP_W - 0.1, PUMP_D - 0.1), "void", 0.08)
        for x, y, tip in ((-0.25, 0.05, (-0.32, 0.2, 0.42)), (0.05, -0.08, (0.12, -0.02, 0.62)), (0.25, 0.08, (0.4, 0.2, 0.3))):
            p.beam((x, y, 0.06), tip, 0.03, "metal", sides=3)
    p.place(at())

    def chipped(v):  # a corner of the curb knocked off
        gone = v.x > ISLAND_L / 2 - 0.5 and v.y < -0.1 and v.z > PAD_H + 0.01
        return Vector((v.x - 0.12, v.y + 0.1, v.z - 0.11)) if gone and v.z < h + 1e-3 else v

    p.warps.append(chipped)
    return p.mesh()


def column_mesh(name, buckled=False):
    """Canopy column. A buckled one is pushed back at the knee, and as short as the canopy sags."""
    p = Part(name, kind="CanopyColumn")
    rng = random.Random(17)
    z0 = ISLAND_H + PAD_H
    top = CANOPY_Z + 0.06 - LOT_H
    w, c = COLUMN_W, 0.07
    clad = w + 0.14
    p.loft(
        [
            (rect(clad, clad, c), z0),
            (rect(clad, clad, c), z0 + COLUMN_CLAD_H - 0.07),
            (rect(w, w, c), z0 + COLUMN_CLAD_H),
            *([(rect(w + 0.06, w - 0.1, c), COLUMN_KNEE), (rect(w, w, c), 2.75)] if buckled else []),
            (rect(w, w, c), top - 0.45),
            (rect(COLUMN_HEAD_W, COLUMN_HEAD_W, c * 2), top - 0.1),
            (rect(COLUMN_HEAD_W, COLUMN_HEAD_W, c * 2), top),
        ],
        ["accent_alt", "accent_alt", *(["trim", "trim"] if buckled else []), "trim", "trim", "trim"],
    )
    for side in range(4):
        p.place(turn(side * 90) @ at(0, -w / 2, 0) @ FRONT)
        if not buckled and side < 2:
            p.patch(blob(rng, rng.uniform(-0.1, 0.1), rng.uniform(1.4, 3.4), 0.2, 0.4), "rust", only=("trim",))
        p.place(turn(side * 90) @ at(0, -clad / 2, 0) @ FRONT)
        p.patch(blob(rng, rng.uniform(-0.2, 0.2), z0 + 0.05, 0.3, rng.uniform(0.2, 0.45)), "rust", only=("accent_alt",))
    p.place(at())
    if buckled:
        offset = ISLAND_SPACING / 2  # of this column from the middle of the canopy

        def buckle(v):
            clad_top = z0 + COLUMN_CLAD_H
            up = min(max(v.z - clad_top, 0) / (top - 0.45 - clad_top), 1)
            if v.z > top - 0.2:
                drop = canopy_drop(offset + v.x, v.y)
            else:
                drop = canopy_drop(offset, 0) * up
            push = COLUMN_PUSH * (v.z - z0) / (COLUMN_KNEE - z0)
            if v.z > COLUMN_KNEE:
                push = COLUMN_PUSH * max(1 - (v.z - COLUMN_KNEE) / (top - 0.45 - COLUMN_KNEE), 0)
            return Vector((v.x, v.y + push, v.z - drop))

        p.warps.append(buckle)
    return p.mesh()


HOSES = {  # paths in the pump's XZ plane, from its head
    "hung": [(0.0, 0, 1.6), (0.17, 0, 1.62), (0.31, 0, 1.5), (0.37, 0, 1.2), (0.36, 0, 0.75), (0.29, 0, 0.45),
             (0.2, 0, 0.42), (0.14, 0, 0.6), (0.13, 0, 0.93)],
    "down": [(0.0, 0, 1.6), (0.17, 0, 1.62), (0.29, 0, 1.45), (0.33, 0, 0.8), (0.36, 0, 0.2), (0.46, 0, 0.05), (0.8, 0, 0.035)],
    "torn": [(0.0, 0, 1.6), (0.17, 0, 1.62), (0.27, 0, 1.45), (0.29, 0, 1.0), (0.24, 0, 0.8)],
}  # fmt: skip


def pump_mesh(name, seed, pose, hoses, screens, open_door=False):
    """Fuel dispenser with a face on both sides and a hose at each end; origin at its foot. Hoses,
    from HOSES, and screens are for its front and its back; open_door lays the front's inside bare."""
    p = Part(name, kind="Pump").posed(pose)
    rng = random.Random(seed)
    w, d, h = PUMP_W, PUMP_D, PUMP_H
    waist, head = 1.05, h - 0.3
    c = 0.06
    p.box(w + 0.1, d + 0.1, 0, 0.12, "dark", c=c, bevel=0.03, bottom="void")
    # Lower cabinet in the brand color, upper body light, cap overhanging on top.
    p.loft([(rect(w, d, c), 0.12), (rect(w, d, c), waist - 0.05), (rect(w - 0.1, d - 0.1, c), waist)], "accent")
    p.loft([(rect(w - 0.1, d - 0.1, c), waist), (rect(w - 0.1, d - 0.1, c), head)], "panel")
    p.loft(
        [
            (rect(w - 0.1, d - 0.1, c), head),
            (rect(w + 0.1, d + 0.12, c), head + 0.04),
            (rect(w + 0.1, d + 0.12, c), head + 0.1),
            (rect(w + 0.1, d + 0.12, c), h - 0.06),
            (rect(w, d + 0.02, c), h),
        ],
        ["accent", "accent_alt", "accent", "accent"], top="accent",
    )  # fmt: skip
    for side, hose, screen in zip((0, 180), hoses, screens, strict=True):
        spin = turn(side)
        bare = open_door and side == 0
        # Display: a frame standing off the body with the screen set into it.
        p.place(spin @ at(0, -(d - 0.1) / 2, 0) @ FRONT)
        p.loft(
            [
                (rect(0.62, 0.42, 0, 0, 1.4), 0),
                (rect(0.62, 0.42, 0, 0, 1.4), 0.06),
                (rect(0.52, 0.32, 0, 0, 1.4), 0.06),
                (rect(0.52, 0.32, 0, 0, 1.4), 0.03),
            ],
            "trim", top=screen,
        )  # fmt: skip
        if screen == "void":  # smashed
            shards(p, (-0.26, 0.26, 1.24, 1.56), 0.04, rng, 3, "display")
        # Keypad, and a drop on the lower door.
        if rng.random() < 0.8:
            p.bar(-0.27, 0.27, 1.09, 1.15, 0, 0.03, "accent_alt")
        if side == 0:
            p.patch(blob(rng, rng.choice((-0.33, 0.33)), rng.uniform(1.1, 1.6), 0.16, 0.24), "rust", only=("panel",))
        p.place(spin @ at(0, -d / 2, 0) @ FRONT)
        if bare:
            p.pit(rect(0.71, 0.72, 0, 0, 0.56), 0.3, "metal", "void")
            p.beam((-0.2, 0.2, -0.12), (-0.16, 0.92, -0.14), 0.05, "rust", caps=False)
            p.bar(0.0, 0.26, 0.3, 0.62, -0.3, -0.08, "accent_alt")
        else:
            p.patch(blob(rng, rng.uniform(-0.3, 0.3), rng.choice((0.18, 0.95)), 0.34, 0.2), "rust", only=("accent",))
            p.shape([drop_loop(0.13, 0, 0.5)], 0, 0.03, "panel")
        p.place(spin @ at(w / 2, 0, 0) @ turn(90) @ FRONT)
        p.patch(blob(rng, rng.uniform(-0.15, 0.15), rng.uniform(0.15, 0.5), 0.2, 0.26), "rust", only=("accent",))
        # The holster, with its nozzle while the hose still hangs there, at the right end.
        p.place(spin @ at(w / 2 - 0.05, -0.06, 0))
        p.box(0.1, 0.24, waist + 0.0, waist + 0.4, "dark", cx=0.05, bottom="dark", bevel=0.03)
        if hose == "hung":
            p.tube([(0.13, 0, 0.92), (0.14, 0, 1.12), (0.12, 0, 1.3), (0.06, 0, 1.36)], 0.045, 5, "metal")
        elif hose == "down":
            p.beam((0.78, 0, 0.04), (1.02, 0, 0.05), 0.045, "metal", sides=5)
        if hose:
            p.tube(HOSES[hose], HOSE_R, HOSE_SIDES, "dark", cap=hose == "torn")
        p.place(Matrix.Identity(4))
    p.place(at())
    p.patch(blob(rng, rng.uniform(-0.3, 0.3), 0.1, 0.3, 0.2), "rust", h, only=("accent",))
    return p.mesh()


def build_forecourt():
    islands = (island_mesh("Island_1", (0, 26)), island_mesh("Island_2", (-14, None), wreck=True))
    columns = (column_mesh("CanopyColumn_1"), column_mesh("CanopyColumn_2", buckled=True))
    # The last pump was knocked off the island onto its back.
    toppled = at(0.35, 1.05, PUMP_D / 2 + 0.06 - ISLAND_H) @ turn(-24) @ turn(-90, "X")
    pumps = (
        pump_mesh("Pump_1", 21, turn(-5, "Y") @ turn(3), ("hung", "down"), ("display", "void")),
        pump_mesh("Pump_2", 22, turn(3, "X"), ("torn", "hung"), ("void", "display"), open_door=True),
        pump_mesh("Pump_3", 23, turn(-9, "Y") @ turn(-8), ("down", "torn"), ("void", "display")),
        pump_mesh("Pump_4", 24, toppled, ("torn", None), ("void", "void")),
    )
    for i, side in enumerate((-1, 1)):
        x = CANOPY_X + side * ISLAND_SPACING / 2
        add_object(f"Island_{i + 1}", islands[i], (x, CANOPY_Y, LOT_H))
        add_object(f"CanopyColumn_{i + 1}", columns[i], (x, CANOPY_Y, LOT_H))
        for j, end in enumerate((-1, 1)):
            origin = (x + end * PUMP_OFFSET, CANOPY_Y, LOT_H + PAD_H + ISLAND_H)
            add_object(f"Pump_{i * 2 + j + 1}", pumps[i * 2 + j], origin)

    # The door off the second pump, leaning on the island.
    p = Part("PumpDoor", (CANOPY_X - ISLAND_SPACING / 2 + PUMP_OFFSET + 0.1, CANOPY_Y - ISLAND_D / 2 - 0.3, LOT_H + PAD_H))
    p.place(turn(12) @ turn(-28, "X") @ FRONT)
    p.bar(-0.355, 0.355, 0, 0.72, -0.02, 0.02, "accent", back=True)
    p.patch(blob(random.Random(4), 0.2, 0.1, 0.3, 0.25), "rust", 0.02)
    p.shape([drop_loop(0.13, 0, 0.32)], 0.02, 0.04, "panel")
    p.finish()


def shards(p, opening, z, rng, count, role="glass"):
    """Jagged glass left around the edges of a smashed pane, on the current facade."""
    x0, x1, y0, y1 = opening
    w, h = x1 - x0, y1 - y0
    for i in range(count):
        a = rng.uniform(0.0, 0.6)
        b = a + rng.uniform(0.25, 0.4)
        tip, deep = rng.uniform(a, b), rng.uniform(0.18, 0.42)
        pts = {
            0: [(a, 0), (b, 0), (tip, deep)],
            1: [(0, b), (0, a), (deep, tip)],
            2: [(b, 1), (a, 1), (tip, 1 - deep)],
            3: [(1, a), (1, b), (1 - deep, tip)],
        }[i % 4]
        p.face([(x0 + u * w, y0 + v * h, z) for u, v in pts], role)


def window(p, x0, x1, y0, y1, mullions, transom=None):
    """Frame and mullions standing in an opening, just inside the wall face."""
    t, back, front = 0.08, -RECESS, -0.04
    w, h, cx, cy = x1 - x0, y1 - y0, (x0 + x1) / 2, (y0 + y1) / 2
    outer, inner = rect(w, h, 0, cx, cy), rect(w - 2 * t, h - 2 * t, 0, cx, cy)
    p.loft([(outer, front), (inner, front), (inner, back)], "trim")
    for i in range(1, mullions + 1):
        x, a, b = x0 + w * i / (mullions + 1), y0 + t, y1 - t
        p.face([(x - t / 2, a, front), (x + t / 2, a, front), (x + t / 2, b, front), (x - t / 2, b, front)], "trim")
        p.face([(x - t / 2, a, back), (x - t / 2, a, front), (x - t / 2, b, front), (x - t / 2, b, back)], "trim")
        p.face([(x + t / 2, a, front), (x + t / 2, a, back), (x + t / 2, b, back), (x + t / 2, b, front)], "trim")
    if transom:
        p.bar(x0 + t, x1 - t, transom - t / 2, transom + t / 2, back, front + 0.01, "trim")


def smash(p, opening, rng, left_over):
    """Break the glass set into an opening of the current facade, leaving some pieces in its frame."""
    x0, x1, y0, y1 = opening
    p.patch([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], "void", -RECESS, only=("glass",))
    if left_over:
        shards(p, (x0 + 0.05, x1 - 0.05, y0 + 0.06, y1 - 0.06), 0.02 - RECESS, rng, left_over)


def build_shop():
    center_y = SHOP_FRONT_Y + SHOP_D / 2
    p = Part("Shop", (SHOP_X, center_y, SHOP_BASE_Z))
    w, d, h = SHOP_W, SHOP_D, SHOP_WALL_H
    rng = random.Random(11)

    # Front: window, double door, window, then solid wall for the vending machine.
    left, door, right = (-4.6, -1.45, 0.55, 2.55), (-0.95, 0.95, SILL, 2.4), (1.45, 3.35, 0.55, 2.55)
    p.place(at(0, -d / 2, 0) @ FRONT)
    p.wall(w, h, [(*left, "glass"), (*door, "glass"), (*right, "glass")], plinth=0.4)
    window(p, *left, 2)
    window(p, *right, 1)
    window(p, *door, 1, transom=2.0)
    p.bar(-0.16, -0.1, 0.85, 1.45, -0.05, 0.03, "metal", back=True)
    pane = (left[1] - left[0]) / 3
    smash(p, (left[0], left[0] + pane, *left[2:]), rng, 6)
    smash(p, (left[0] + pane, left[0] + 2 * pane, *left[2:]), rng, 5)
    smash(p, (door[0], 0.0, door[2], 2.0), rng, 4)
    smash(p, (0.0, door[1], door[2], 2.0), rng, 5)
    smash(p, right, rng, 0)
    for x, y, length, angle in ((-3.45, 1.95, 2.5, -7), (-3.65, 1.2, 2.1, 9)):
        p.board(x, y, length, 0.24, angle)
    p.board(0, 1.25, 2.35, 0.24, 31)
    p.board(0, 1.2, 2.3, 0.24, -27, z=BOARD_T)
    p.board(0.05, 0.55, 2.2, 0.22, 4, z=2 * BOARD_T)
    for y, angle in ((0.72, 2), (1.08, -4), (1.46, 3), (1.84, -2), (2.27, 6)):
        p.board(sum(right[:2]) / 2 + rng.uniform(-0.08, 0.08), y, 2.25, 0.3, angle)
    for x, y, rx, ry in ((-4.85, 0.9, 0.3, 0.6), (-1.2, 1.75, 0.24, 0.5), (1.2, 0.7, 0.3, 0.45), (4.1, 2.45, 0.7, 0.4)):
        p.patch(blob(rng, x, y, rx, ry), "brick", only=("wall",))

    # Left side, seen from the road: one wide window. Right side: a small high one.
    side_window, high = (-1.4, 1.4, 0.85, 2.45), (-1.0, 1.0, 1.7, 2.45)
    p.place(turn(-90) @ at(0, -w / 2, 0) @ FRONT)
    p.wall(d, h, [(*side_window, "glass")], plinth=0.4)
    window(p, *side_window, 1)
    smash(p, (0.0, *side_window[1:]), rng, 6)
    smash(p, (side_window[0], 0.0, *side_window[2:]), rng, 3)
    p.board(-0.35, 1.95, 2.5, 0.26, 8)
    p.board(-0.5, 1.35, 2.2, 0.24, -11, z=BOARD_T)
    for x, y, rx, ry in ((-2.15, 1.3, 0.45, 0.9), (1.95, 2.5, 0.5, 0.55), (1.8, 0.7, 0.4, 0.3)):
        p.patch(blob(rng, x, y, rx, ry, 7), "brick", only=("wall",))
    p.place(turn(90) @ at(0, -w / 2, 0) @ FRONT)
    p.wall(d, h, [(*high, "glass")], plinth=0.4)
    window(p, *high, 1)
    smash(p, (0.0, *high[1:]), rng, 4)
    for x, y, rx, ry in ((-1.7, 0.9, 0.7, 0.55), (1.9, 2.0, 0.4, 0.8)):
        p.patch(blob(rng, x, y, rx, ry, 7), "brick", only=("wall",))

    # Back: a service door with its handle and a step light, and a small window.
    back_door, small = (-3.3, -2.2, SILL, 2.2), (1.6, 3.0, 1.5, 2.3)
    p.place(turn(180) @ at(0, -d / 2, 0) @ FRONT)
    p.wall(w, h, [(*back_door, "accent_alt"), (*small, "glass")], plinth=0.4)
    window(p, *small, 1)
    p.bar(-2.45, -2.35, 0.95, 1.15, -RECESS, -0.05, "metal")
    p.bar(-3.0, -2.5, 2.4, 2.55, 0, 0.16, "glow")
    smash(p, small, rng, 5)
    p.board(sum(small[:2]) / 2, 1.95, 1.9, 0.24, -9)
    p.patch(blob(rng, -2.5, 0.3, 0.6, 0.45), "rust", -RECESS, only=("accent_alt",))
    p.patch(blob(rng, -3.2, 1.9, 0.3, 0.4), "rust", -RECESS, only=("accent_alt",))
    for x, y, rx, ry in ((-4.5, 2.4, 0.6, 0.6), (3.9, 0.9, 0.9, 0.55), (0.6, 2.95, 0.8, 0.35)):
        p.patch(blob(rng, x, y, rx, ry, 7), "brick", only=("wall",))

    # Fascia band and recessed roof.
    p.place(at(0, 0, h))
    o, f = 2 * SHOP_FASCIA_OUT, SHOP_FASCIA_H
    p.loft(
        [
            (rect(w, d), 0),
            (rect(w + o, d + o), 0),
            (rect(w + o, d + o), 0.16),
            (rect(w + o, d + o), f - 0.1),
            (rect(w + o, d + o), f),
            (rect(w + o - 0.5, d + o - 0.5), f),
            (rect(w + o - 0.5, d + o - 0.5), f - 0.3),
        ],
        ["trim", "accent_alt", "accent", "trim", "trim", "trim"], top="roof",
    )  # fmt: skip
    # Hole in the roof with its joists showing.
    hx, hy, hrx, hry = SHOP_ROOF_HOLE
    p.pit(blob(rng, hx, hy, hrx, hry, 7), 0.42, "dark", "void", z=f - 0.3, only=("roof",))
    for x in (hx - 0.4, hx + 0.25):
        p.beam((x, hy - hry, f - 0.42), (x + 0.05, hy + hry, f - 0.42), 0.07, "wood", caps=False)
    p.patch(blob(rng, 3.0, -1.0, 1.3, 0.9, 7), "sand", f - 0.3, only=("roof",))
    skin = ("accent", "accent_alt")
    p.place(at(0, -(d + o) / 2, h) @ FRONT)
    for x, y, rx, ry in ((-4.8, 0.2, 0.5, 0.25), (3.2, 0.1, 0.8, 0.28), (4.7, 0.65, 0.5, 0.25)):
        p.patch(blob(rng, x, y, rx, ry), "rust", only=skin)
    p.place(turn(-90) @ at(0, -(w + o) / 2, h) @ FRONT)
    for x, y, rx, ry in ((-1.3, 0.1, 0.9, 0.26), (1.6, 0.68, 0.7, 0.28)):
        p.patch(blob(rng, x, y, rx, ry), "rust", only=skin)
    p.place(turn(90) @ at(0, -(w + o) / 2, h) @ FRONT)
    p.patch(blob(rng, 0.8, 0.1, 1.0, 0.3), "rust", only=skin)
    p.place(turn(180) @ at(0, -(d + o) / 2, h) @ FRONT)
    for x, y, rx, ry in ((-3.6, 0.65, 0.9, 0.3), (0.8, 0.1, 0.9, 0.26), (4.6, 0.3, 0.5, 0.4)):
        p.patch(blob(rng, x, y, rx, ry), "rust", only=skin)
    # Bite out of the front parapet.
    for x, _ in PARAPET_NOTCH:
        p.slice(x, lambda c: c.y < -d / 2 + 0.1 and c.z > h + 0.16)

    def notched(v):
        if v.y < -d / 2 + 0.11 and v.z > h + f - 0.11:
            deep = np.interp(v.x, *zip(*PARAPET_NOTCH, strict=True))
            return Vector((v.x, v.y, v.z - deep))
        return v

    p.warps.append(notched)

    # Name panel standing over the door, come loose at its right end.
    sw, sh, out = SHOP_SIGN_W, SHOP_SIGN_H, SHOP_FASCIA_OUT + 0.2
    p.posed(about((-sw / 2, -d / 2 - out, h - 0.05), SHOP_SIGN_DROP, "Y"))
    p.place(at(0, -d / 2 - out, h - 0.05) @ FRONT)
    cy = sh / 2
    p.loft(
        [
            (rect(sw, sh, 0.15, 0, cy), -0.55),
            (rect(sw, sh, 0.15, 0, cy), -0.05),
            (rect(sw - 0.1, sh - 0.1, 0.14, 0, cy), 0),
            (rect(sw - 0.26, sh - 0.26, 0.1, 0, cy), 0),
            (rect(sw - 0.26, sh - 0.26, 0.1, 0, cy), -0.05),
        ],
        "accent", bottom="accent", top="panel",
    )  # fmt: skip
    p.pit(blob(rng, 1.45, cy - 0.1, 0.36, 0.38, 7), 0.3, "trim", "void", z=-0.05, only=("panel",))
    p.patch(blob(rng, -1.7, 0.2, 0.4, 0.25), "rust", -0.05, only=("panel",))
    text(p, "SHO ", 0.78, cy, -0.05, 0.09, slipped={2: (-17, 0.06)})
    p.posed(at())

    # Striped awning over the windows and the door, in tatters, on bare ribs where it is gone.
    p.place(at(0, -d / 2, 0))
    aw = AWNING_W / AWNING_SLICES
    x_mid = (left[0] + right[1]) / 2
    top, low, reach, val = AWNING_TOP, AWNING_LOW, -AWNING_OUT, AWNING_VALANCE
    for i in range(AWNING_SLICES):
        x0 = x_mid - AWNING_W / 2 + i * aw
        x1 = x0 + aw
        role = "accent" if i % 2 == 0 else "panel"
        if i in AWNING_GONE:
            p.beam((x0, reach + 0.04, low - 0.06), (x1, reach + 0.04, low - 0.06), 0.03, "rust", caps=False)
            if i - 1 in AWNING_GONE or i + 1 not in AWNING_GONE:
                p.beam((x0 + aw / 2, reach + 0.04, low - 0.06), (x0 + aw / 2, 0, top - 0.08), 0.03, "rust", caps=False)
            continue
        p.face([(x0, reach, low), (x1, reach, low), (x1, 0, top), (x0, 0, top)], role)
        # The valance hangs down in rags, so it shows on both sides below the lining.
        a, b, c = (low - val * rng.choice((1.0, 1.5, 2.1, 2.7)) for _ in range(3))
        middle = (x0 + x1) / 2
        rag = [(x0, reach, a), (middle, reach, b), (x1, reach, c), (x1, reach, low), (x0, reach, low)]
        p.face(rag, role)
        rag[3:] = [(x1, reach + 0.004, low - val + 0.01), (x0, reach + 0.004, low - val + 0.01)]
        if min(a, b, c) < low - val:
            p.face([(x, reach + 0.004, z) for x, _, z in rag[::-1]], role)
        p.face([(x0, 0, low), (x1, 0, low), (x1, reach, low - val), (x0, reach, low - val)], role)
        if i == 0 or i - 1 in AWNING_GONE:
            p.face([(x0, 0, low), (x0, reach, low - val), (x0, reach, low), (x0, 0, top)], role)
        if i == AWNING_SLICES - 1 or i + 1 in AWNING_GONE:
            p.face([(x1, reach, low - val), (x1, 0, low), (x1, 0, top), (x1, reach, low)], role)
    p.finish()

    # Walkway the shop stands on.
    p = Part("ShopWalkway")
    y0, y1 = SHOP_FRONT_Y - WALK_FRONT, SHOP_FRONT_Y + SHOP_D + WALK_BACK
    p.place(at(SHOP_X, (y0 + y1) / 2))
    p.box(SHOP_W + 2 * WALK_SIDE, y1 - y0, LOT_H, SHOP_BASE_Z, "concrete", c=0.3, bevel=0.04)
    p.finish()

    # Roof units.
    roof_z = SHOP_BASE_Z + h + f - 0.3
    p = Part("ShopRoofUnits", (SHOP_X, center_y, roof_z))
    rng = random.Random(13)
    for x, y, uw, ud, uh, moved in (
        (-2.6, 0.7, 1.7, 1.3, 0.85, about((-2.6, 1.35, 0), 9, "X") @ about((-2.6, 0.7, 0), 14)),
        (2.4, 0.9, 1.2, 1.2, 0.65, at()),
    ):
        p.place(at(x, y)).posed(moved)
        p.box(uw, ud, 0, uh, "metal", c=0.08, bevel=0.05)
        for side, half in ((0, ud), (-90, uw)):
            p.place(at(x, y) @ turn(side) @ at(0, -half / 2, 0) @ FRONT)
            p.patch(blob(rng, rng.uniform(-0.5, 0.5), rng.choice((0.05, uh - 0.1)), 0.42, 0.26), "rust", only=("metal",))
        p.place(at(x, y, uh))
        r = ud * 0.36
        p.loft([(ngon(r, 8), 0), (ngon(r, 8), 0.1), (ngon(r - 0.07, 8), 0.1), (ngon(r - 0.07, 8), 0.02)],
               "metal", top="dark")  # fmt: skip
    p.place(at(0.3, 1.5)).posed(about((0.3, 1.5, 0), 19, "Y"))
    p.loft([(ngon(0.09, 6), 0), (ngon(0.09, 6), 0.8)], "rust")
    p.loft([(ngon(0.09, 6), 0.8), (ngon(0.17, 6), 0.8), (ngon(0.06, 6), 0.95)], "metal", top="metal")
    p.finish()


def build_street_furniture():
    front = SHOP_FRONT_Y
    rng = random.Random(19)
    # Vending machine against the solid part of the shop front, smashed and tipped against the wall.
    vw, vd, vh = 1.0, 0.76, 1.95
    p = Part("VendingMachine", (SHOP_X + 4.2, front - 0.62, SHOP_BASE_Z))
    p.posed(about((-vw / 2, vd / 2, 0), 5, "Y") @ turn(-9) @ about((0, vd / 2, 0), -5, "X"))
    p.place(at(0, -vd / 2, 0) @ FRONT)
    p.wall(vw, vh, [(-0.42, 0.18, 0.62, 1.5, "void"), (0.26, 0.42, 1.0, 1.3, "display"),
                    (-0.42, 0.18, 0.2, 0.42, "void")], role="accent_deep", depth=0.06)  # fmt: skip
    shards(p, (-0.42, 0.18, 0.62, 1.5), -0.045, rng, 5)
    p.bar(-0.42, 0.42, 1.6, 1.86, 0, 0.03, "glow")
    p.patch(blob(rng, 0.35, 0.15, 0.3, 0.4), "rust", only=("accent_deep",))
    x, y = vw / 2, vd
    p.face([(x, 0, 0), (x, 0, -y), (x, vh, -y), (x, vh, 0)], "accent_deep")
    p.face([(-x, 0, -y), (-x, 0, 0), (-x, vh, 0), (-x, vh, -y)], "accent_deep")
    p.face([(-x, vh, 0), (x, vh, 0), (x, vh, -y), (-x, vh, -y)], "accent_deep")
    p.face([(x, 0, -y), (-x, 0, -y), (-x, vh, -y), (x, vh, -y)], "accent_deep")
    for side in (-90, 90):
        p.place(turn(side) @ at(0, -vw / 2, 0) @ FRONT)
        p.patch(blob(rng, rng.uniform(-0.2, 0.2), rng.choice((0.1, 1.8)), 0.4, 0.4), "rust", only=("accent_deep",))
    p.finish()

    # Bin beside the door, tipped over.
    p = Part("Bin", (SHOP_X + 1.2, front - 0.36, SHOP_BASE_Z))
    p.posed(at(-0.1, -0.15, 0.27) @ turn(-28) @ turn(87, "Y"))
    p.loft(
        [(ngon(0.2, 8), 0), (ngon(0.25, 8), 0.72), (ngon(0.29, 8), 0.72), (ngon(0.29, 8), 0.82), (ngon(0.24, 8), 0.82),
         (ngon(0.2, 8), 0.4)],
        ["dark", "accent_alt", "accent_alt", "accent_alt", "void"], bottom="dark", top="void",
    )  # fmt: skip
    p.finish()

    # Bollards along the walkway edge, with a colored band: leaning, snapped off, or lying down.
    for i, (x, moved) in enumerate((
        (-4.4, turn(12, "Y")), (-2.9, None), (-1.4, turn(-7, "X")), (1.4, turn(-16, "Y") @ turn(9, "X")),
        (2.9, at(-0.25, 0.3, 0.1) @ turn(35) @ turn(90, "Y")), (4.4, turn(4, "Y")),
    )):  # fmt: skip
        p = Part(f"Bollard_{i + 1}", (SHOP_X + x, front - WALK_FRONT + 0.28, SHOP_BASE_Z), kind="Bollard")
        if moved is None:
            jag = [(*q, 0.3 + rng.uniform(-0.09, 0.09)) for q in ngon(0.1, 6)]
            p.loft([(ngon(0.1, 6), 0), (jag, 0)], "accent_alt", top="void")
        else:
            p.posed(moved)
            p.loft(
                [(ngon(0.1, 6), 0), (ngon(0.1, 6), 0.6), (ngon(0.1, 6), 0.76), (ngon(0.1, 6), 0.86), (ngon(0.05, 6), 0.92)],
                ["accent_alt", "panel", "accent_alt", "accent_alt"], bottom="void" if i == 4 else None, top="accent_alt",
            )  # fmt: skip
        p.finish()

    # Air and water stand at the end of the parking bays, its hose on the ground.
    p = Part("AirStand", (10.1, 4.2, LOT_H))
    p.box(0.9, 0.9, 0, 0.14, "concrete", c=0.12, bevel=0.04)
    p.posed(about((0, 0, 0.14), -8, "Y") @ about((0, 0, 0.14), 5, "X"))
    p.loft([(rect(0.5, 0.42, 0.05), 0.14), (rect(0.5, 0.42, 0.05), 1.05)], "accent_alt")
    p.loft([(rect(0.5, 0.42, 0.05), 1.05), (rect(0.6, 0.52, 0.05), 1.09), (rect(0.6, 0.52, 0.05), 1.5),
            (rect(0.5, 0.42, 0.05), 1.58)], "accent", top="accent")  # fmt: skip
    p.place(at(0, -0.26, 0) @ FRONT)
    p.loft([([(x, y + 1.29) for x, y in ngon(0.15, 8)], 0), ([(x, y + 1.29) for x, y in ngon(0.15, 8)], 0.04)],
           "trim", top="panel")  # fmt: skip
    p.place(at(0, -0.21, 0) @ FRONT)
    p.patch(blob(rng, 0.15, 0.2, 0.25, 0.3), "rust", only=("accent_alt",))
    for side in (-90, 90):
        p.place(turn(side) @ at(0, -0.25, 0) @ FRONT)
        p.patch(blob(rng, 0, rng.uniform(0.3, 0.9), 0.2, 0.35), "rust", only=("accent_alt",))
    p.place(at(-0.25, 0, 0))
    p.tube([(0.02, 0, 0.95), (-0.14, 0, 0.93), (-0.2, 0, 0.6), (-0.24, 0, 0.26), (-0.36, 0, 0.13), (-0.75, 0, 0.18)],
           HOSE_R, HOSE_SIDES, "dark", cap=True)  # fmt: skip
    p.finish()


def cabinet(p, outline, half, frame, panel):
    """Two sided sign box in a facade: outline(inset) seen from the front, a panel set into each side."""
    lip, chamfer, sink = 0.13, 0.05, 0.05
    p.loft(
        [
            (outline(lip), -half + sink), (outline(lip), -half), (outline(chamfer), -half),
            (outline(0), -half + chamfer), (outline(0), half - chamfer),
            (outline(chamfer), half), (outline(lip), half), (outline(lip), half - sink),
        ],
        frame, bottom=panel, top=panel,
    )  # fmt: skip
    return half - sink


def build_sign():
    bed_z = LOT_H + BED_H - 0.08
    p = Part("RoadsideSign", (SIGN_X, SIGN_Y, LOT_H))
    half = SIGN_DEPTH / 2
    header_z = BOARD_Z + BOARD_H + HEADER_GAP
    disc_z = header_z + HEADER_H + DISC_R - DISC_SINK
    rng = random.Random(29)
    # All of it leans toward the canopy, with the header and the disc hanging crooked on top.
    lean = turn(SIGN_LEAN, "Y") @ turn(-SIGN_LEAN_BACK, "X")
    header_pose = lean @ about((-0.3, 0, header_z), HEADER_TILT, "Y")
    disc_pose = header_pose @ about((0, 0, header_z + HEADER_H), DISC_TILT, "Y")
    p.posed(lean)

    # Posts, with a footing, up to the board and across the gap to the header.
    for sx in (-1, 1):
        p.place(at(sx * SIGN_POST_X, 0, 0))
        w = SIGN_POST_W
        p.loft(
            [
                (rect(w + 0.2, w + 0.2, 0.06), bed_z - LOT_H - 0.12),
                (rect(w + 0.2, w + 0.2, 0.06), 0.55),
                (rect(w, w, 0.05), 0.62),
                (rect(w, w, 0.05), BOARD_Z + 0.02),
            ],
            ["accent_alt", "accent_alt", "trim"],
        )
        p.loft([(rect(w, w, 0.05), BOARD_Z + BOARD_H - 0.02), (rect(w, w, 0.05), header_z + 0.12)], "rust")
        for side, height in ((0, rng.uniform(0.9, 1.4)), (0, rng.uniform(2.6, 3.6)), (90, 1.0), (180, 1.8)):
            p.place(at(sx * SIGN_POST_X, 0, 0) @ turn(side) @ at(0, -w / 2, 0) @ FRONT)
            p.patch(blob(rng, rng.uniform(-0.08, 0.08), height, 0.2, rng.uniform(0.35, 0.6)), "rust", only=("trim",))

    cy = BOARD_Z + BOARD_H / 2
    p.place(FRONT)
    board = cabinet(p, lambda i: rect(BOARD_W - 2 * i, BOARD_H - 2 * i, 0.12, 0, cy), half - 0.05, "trim", "screen")
    hy = header_z + HEADER_H / 2
    p.posed(header_pose)
    header = cabinet(p, lambda i: rect(HEADER_W - 2 * i, HEADER_H - 2 * i, 0.22, 0, hy), half, "accent", "panel")

    def broken_disc(inset):  # with a piece of its rim gone
        rim = ngon(1, DISC_SIDES)
        reach = [DISC_BITE.get(i, DISC_R) - inset for i in range(DISC_SIDES)]
        return [(x * r, y * r + disc_z) for (x, y), r in zip(rim, reach, strict=True)]

    p.posed(disc_pose)
    disc = cabinet(p, broken_disc, half - 0.08, "accent_alt", "panel")

    row = (BOARD_H - 0.36) / len(PRICES)
    for angle in (0, 180):
        p.place(turn(angle) @ FRONT).posed(header_pose)
        # The middle letter fell and took some of the panel with it.
        if angle == 0:
            p.pit(blob(rng, 0.12, hy - 0.08, 0.34, 0.42, 7), 0.16, "trim", "void", z=header, only=("panel",))
        text(p, "G  " if angle else "G S", 0.92, hy, header, 0.09, slipped={2: (-13, 0.05)})
        for x, y, rx, ry in ((-1.5, -0.72, 0.55, 0.2), (1.75, 0.3, 0.2, 0.55))[: 1 if angle else 2]:
            p.patch(blob(rng, x, hy + y, rx, ry), "rust", half, only=("accent",))
        if angle == 0:
            p.patch(blob(rng, 1.3, hy + 0.55, 0.45, 0.25), "rust", header, only=("panel",))
        p.posed(disc_pose)
        p.shape([drop_loop(0.46, 0, disc_z - 0.2)], disc, disc + 0.09, "accent_deep")
        p.posed(lean)
        for x, y, rx, ry in ((-1.4, BOARD_Z + 0.1, 0.45, 0.4), (1.42, BOARD_Z + 1.9, 0.2, 0.6))[: 1 if angle else 2]:
            p.patch(blob(rng, x, y, rx, ry), "rust", half - 0.05, only=("trim",))
        for i, price in enumerate(PRICES_BACK if angle else PRICES):
            y = cy + (1 - i) * row
            # Grade tag, then the price.
            p.shape([rect(0.62, row * 0.6, 0.08, -0.92, y)], board, board + 0.05, ("accent", "accent_alt", "panel")[i])
            digits(p, price, row * 0.8, -0.2, y, board, 0.04)
    p.finish()

    # Letters that came down: one from the sign, beside its bed, and one from the shop's.
    p = Part("FallenLetters")
    for ch, height, spot in (
        ("A", 0.92, at(-8.1, -5.35, LOT_H - 0.01) @ turn(24) @ turn(3, "X")),
        ("P", 0.78, at(-2.35, 1.42, SHOP_BASE_Z - 0.01) @ turn(-22) @ turn(2, "X")),
    ):
        p.place(spot)
        p.shape([[(x * height, y * height) for x, y in loop] for loop in letter_loops(ch)], 0, 0.09, "accent_deep")
    p.finish()

    # Bed around the posts, dried out.
    p = Part("SignBed", (SIGN_X, SIGN_Y, LOT_H))
    bw, bd = BED_W, BED_D
    p.loft(
        [
            (rect(bw, bd, 0.3), 0),
            (rect(bw, bd, 0.3), BED_H - 0.04),
            (rect(bw - 0.08, bd - 0.08, 0.3), BED_H),
            (rect(bw - 0.4, bd - 0.4, 0.22), BED_H),
            (rect(bw - 0.4, bd - 0.4, 0.22), BED_H - 0.08),
        ],
        "concrete", top="soil",
    )  # fmt: skip
    p.finish()

    # What is left of the shrubs: bare branches, and one clump of dry leaves.
    p = Part("SignShrubs", (SIGN_X, SIGN_Y, bed_z))
    rng = random.Random(7)
    for x, y, r in ((-1.75, 0.05, 0.75), (-0.4, -0.2, 0.95), (0.45, 0.2, 0.7), (1.75, -0.1, 0.85)):
        for i in range(6):
            a, out = math.radians(60 * i + rng.uniform(-25, 25)), rng.uniform(0.35, 0.75)
            tip = Vector((x + math.cos(a) * r * out, y + math.sin(a) * r * out * 0.8, r * rng.uniform(0.7, 1.1)))
            foot = Vector((x, y, -0.03))
            p.beam(foot, tip, 0.032, "wood", end=0, sides=3, caps=False)
            fork = foot.lerp(tip, rng.uniform(0.4, 0.6))
            twig = Vector((rng.uniform(-0.3, 0.3), rng.uniform(-0.3, 0.3), rng.uniform(0.2, 0.4))) * r
            p.beam(fork, fork + twig, 0.018, "wood", end=0, sides=3, caps=False)
    ball = bmesh.new()
    bmesh.ops.create_icosphere(ball, subdivisions=1, radius=0.34)
    spots = {v: Vector((v.co.x, v.co.y, v.co.z * 0.7 + 0.14)) * rng.uniform(0.8, 1.2) for v in ball.verts}
    p.place(at(1.05, -0.35))
    for f in ball.faces:
        p.face([spots[v] for v in f.verts], "foliage")
    ball.free()
    p.finish()


def pane(p, quad, margin, depth, frame, inner):
    """Window in a four sided face: a frame around an inset pane."""
    a, b, c, d = (Vector(q) for q in quad)
    n = (b - a).cross(d - a).normalized()

    def spot(u, v):
        return a.lerp(b, u).lerp(d.lerp(c, u), v)

    mu, mv = margin / (b - a).length, margin / (d - a).length
    near = [spot(mu, mv), spot(1 - mu, mv), spot(1 - mu, 1 - mv), spot(mu, 1 - mv)]
    deep = [q - n * depth for q in near]
    for i in range(4):
        j = (i + 1) % 4
        p.face([(a, b, c, d)[i], (a, b, c, d)[j], near[j], near[i]], frame)
        p.face([near[i], near[j], deep[j], deep[i]], frame)
    p.face(deep, inner)


def build_car():
    """Burnt out car that ran into the right column. It is built facing +Y, its front."""
    p = Part("CarWreck", (CAR_X, CAR_Y, LOT_H + PAD_H))
    rng = random.Random(37)
    pose = turn(CAR_YAW) @ turn(1.5, "X") @ turn(-3, "Y")  # down on the corner with no wheel
    p.posed(pose)
    w, l, waist = CAR_W, CAR_L, CAR_WAIST
    p.loft(
        [(rect(w - 0.12, l - 0.2, 0.16), 0.22), (rect(w, l, 0.2), 0.3), (rect(w, l, 0.2), waist - 0.14),
         (rect(w - 0.12, l - 0.14, 0.2), waist)],
        ["dark", "accent_deep", "accent_deep"], bottom="dark", top="accent_deep",
    )  # fmt: skip
    # Cabin, its glass gone but for some shards.
    foot, roof = rect(w - 0.2, 2.35, 0, 0, -0.3), rect(w - 0.48, 1.25, 0, 0, -0.4)
    low, high = [(x, y, waist) for x, y in foot], [(x, y, CAR_ROOF) for x, y in roof]
    p.face(high, "accent_deep")
    for i in (0, 2):
        pane(p, [low[i], low[(i + 1) % 4], high[(i + 1) % 4], high[i]], 0.08, 0.05, "accent_deep", "void")
    for i in (1, 3):
        a, b, c, d = (Vector(q) for q in (low[i], low[(i + 1) % 4], high[(i + 1) % 4], high[i]))
        m, n = a.lerp(b, 0.48), d.lerp(c, 0.48)
        pane(p, [a, m, n, d], 0.07, 0.05, "accent_deep", "void")
        pane(p, [m, b, c, n], 0.07, 0.05, "accent_deep", "void")

    # Wheels in their arches: the one at the front left is gone.
    for side in (-90, 90):
        p.place(turn(side) @ at(0, -w / 2, 0) @ FRONT)
        for end in (-1, 1):
            u = end * CAR_WHEEL_Y
            arch = [(u + 0.4 * math.cos(math.radians(a)), 0.3 + 0.38 * math.sin(math.radians(a))) for a in range(0, 181, 36)]
            p.patch(arch, "void", only=("accent_deep",))
            if side == -90 and end == -1:
                continue
            r = CAR_WHEEL_R
            p.place(turn(side) @ at(u, -w / 2, r - 0.03) @ FRONT)
            p.loft([(ngon(r, 8), -0.16), (ngon(r, 8), 0.0), (ngon(r * 0.62, 8), 0.03)], "dark", bottom="dark", top="rust")
            p.place(turn(side) @ at(0, -w / 2, 0) @ FRONT)
        for x, y, rx, ry in ((-0.2, 0.3, 0.55, 0.2), (0.75, 0.66, 0.4, 0.22)):
            p.patch(blob(rng, x, y, rx, ry), "rust", only=("accent_deep",))

    # Tail: lamps, one of them smashed, and a bumper hanging off one end.
    p.place(at(0, -l / 2, 0) @ FRONT)
    p.patch(rect(0.3, 0.14, 0, -0.48, 0.58), "accent", only=("accent_deep",))
    p.patch(rect(0.3, 0.14, 0, 0.48, 0.58), "void", only=("accent_deep",))
    p.patch(rect(0.4, 0.13, 0, 0, 0.5), "panel", only=("accent_deep",))
    p.posed(pose @ about((-0.7, -l / 2, 0.36), 9, "Y"))
    p.bar(-0.8, 0.8, 0.3, 0.42, 0.01, 0.09, "metal", back=True)
    p.posed(pose)
    # Nose, crushed against the column, under the sprung hood.
    p.place(turn(180) @ at(0, -l / 2, 0) @ FRONT)
    p.patch(rect(1.1, 0.24, 0, 0, 0.52), "void", only=("accent_deep",))
    p.place(at(0, 0, waist))
    p.patch(rect(1.3, 1.0, 0, 0, 1.45), "void", only=("accent_deep",))
    p.box(0.55, 0.5, -0.02, 0.09, "rust", cx=0.05, cy=1.4)
    p.patch(blob(rng, 0.2, -1.75, 0.6, 0.3), "rust", only=("accent_deep",))
    p.place(at(0, 0, CAR_ROOF))
    p.patch(blob(rng, 0.1, -0.5, 0.5, 0.5, 7), "rust", only=("accent_deep",))
    p.posed(pose @ about((0, 0.92, waist), 38, "X") @ about((0, 0.92, waist), 5, "Y"))
    p.place(at(0, 0, waist))
    p.box(1.4, 1.1, 0.0, 0.05, "accent_deep", c=0.1, bottom="rust", cy=1.47)
    p.patch(blob(rng, -0.3, 1.7, 0.45, 0.35), "rust", 0.05, only=("accent_deep",))

    back = pose.inverted()

    def crushed(v):
        q = back @ v
        if q.y > 1.5 and q.z < waist + 0.02:
            q.y -= (0.26 * (1 - abs(q.x) / w) + 0.1 * (q.z - 0.3)) * (q.y - 1.5) / (l / 2 - 1.5)
        return pose @ q

    p.warps.append(crushed)
    p.finish()


def build_debris():
    """What blew in, fell off, and was dragged here since."""
    rng = random.Random(41)
    p = Part("SandDrifts")
    for x, y, rx, ry, h in DRIFTS:
        angles = [2 * math.pi * (i + rng.uniform(-0.2, 0.2)) / 8 for i in range(8)]
        rims = [(rng.uniform(0.86, 1.0), a) for a in angles]
        outer = [(x + k * rx * math.cos(a), y + k * ry * math.sin(a), LOT_H - 0.04) for k, a in rims]
        inner = [(x + 0.55 * k * rx * math.cos(a), y + 0.55 * k * ry * math.sin(a), LOT_H + h * 0.68) for k, a in rims]
        p.loft([(outer, 0), (inner, 0)], "sand")
        top = (x + rng.uniform(-0.15, 0.15) * rx, y + rng.uniform(-0.15, 0.15) * ry, LOT_H + h)
        for i in range(8):
            p.face([inner[i], inner[(i + 1) % 8], top], "sand")
    p.finish()

    p = Part("Rubble")
    for x, y, z, spread, count, size, role in RUBBLE:
        for _ in range(count):
            a, out, s = rng.uniform(0, 2 * math.pi), spread * math.sqrt(rng.random()), size * rng.uniform(0.35, 1.0)
            px, py = x + out * math.cos(a), y + out * math.sin(a)
            px, py = (max(-half, min(half, v)) for v, half in ((px, LOT_W / 2 - 0.55), (py, LOT_D / 2 - 0.55)))
            spot = at(px, py, z - 0.02) @ turn(rng.uniform(0, 360))
            p.place(spot @ turn(rng.uniform(-14, 14), "X"))
            low = [(px * rng.uniform(0.75, 1.1), py * rng.uniform(0.75, 1.1)) for px, py in rect(s, s * 0.75)]
            high = [(px * 0.8, py * 0.8, s * rng.uniform(0.3, 0.6)) for px, py in low]
            p.loft([(low, -0.05), (high, 0)], role, top=role)
    p.place(at())
    for a, b in (((0.7, -4.9, 0.25), (1.5, -4.4, 0.95)), ((1.3, -5.1, 0.25), (1.0, -5.5, 0.85)), ((-3.7, -8.05, 0.1), (-3.5, -8.35, 0.5))):
        p.beam(a, b, 0.018, "rust", sides=3)
    p.finish()

    p = Part("Weeds")
    for x, y, z, h in WEEDS:
        for i in range(4):
            a, tall = math.radians(90 * i + rng.uniform(-35, 35)), h * rng.uniform(0.6, 1.1)
            foot = (x + 0.05 * math.cos(a), y + 0.05 * math.sin(a), z - 0.03)
            tip = (x + tall * 0.5 * math.cos(a), y + tall * 0.5 * math.sin(a), z + tall)
            p.beam(foot, tip, 0.036, "foliage", end=0, sides=3, caps=False)
    p.finish()

    p = Part("Tires")
    r, tw = TIRE_R, TIRE_W
    for x, y, level in TIRES:
        p.place(at(x, y, LOT_H + level * tw))
        p.loft(
            [(ngon(r - 0.04, 8), 0), (ngon(r, 8), tw / 2), (ngon(r - 0.04, 8), tw), (ngon(r * 0.58, 8), tw), (ngon(r * 0.58, 8), 0)],
            "dark",
        )
    p.finish()

    # A low wall of sandbags facing the road, curved around whoever stood there.
    p = Part("Sandbags", (*SANDBAGS_AT, LOT_H))
    bw, bd, bh = SANDBAG
    for level, count in enumerate((5, 4, 2)):
        for i in range(count):
            k = i - (count - 1) / 2 - (0.5 if level == 2 else 0)
            p.place(at(k * bw * 0.95, 0.09 * k * k, level * bh * 0.92) @ turn(k * 10 + rng.uniform(-5, 5)))
            slack = rect(bw * 0.84, bd * 0.68)
            p.loft([(slack, 0), (rect(bw, bd), bh * 0.5), (slack, bh)], "canvas", top="canvas")
    p.finish()

    # Oil drum with a fire still going in it.
    p = Part("FireBarrel", (*BARREL_AT, LOT_H))
    r, h = BARREL_R, BARREL_H
    jag = [(*q, rng.uniform(0.1, 0.5)) for q in ngon(r, 10)]
    p.loft([(ngon(r, 10), 0), (jag, 0), (ngon(r, 10), h), (ngon(r - 0.03, 10), h), (ngon(r - 0.04, 10), h - 0.14)],
           ["rust", "accent", "rust", "void"], top="fire")  # fmt: skip
    side = r * math.cos(math.pi / 10)
    for i in (1, 4, 7):
        p.place(turn(36 * i) @ turn(90) @ at(0, -side, 0) @ FRONT)
        p.patch(rect(0.07, 0.1, 0, 0, 0.62), "fire", only=("accent",))
    p.place(at())
    for x, y, tall, lean in ((0, 0.02, 0.62, 0.03), (0.11, -0.06, 0.42, 0.07), (-0.1, -0.07, 0.36, -0.06)):
        foot, mid, tip = (x, y, h - 0.16), (x + lean, y, h - 0.16 + tall * 0.4), (x + lean * 0.3, y, h - 0.16 + tall)
        p.beam(foot, mid, 0.07, "fire", end=0.095, caps=False)
        p.beam(mid, tip, 0.095, "fire", end=0, caps=False)
    p.finish()


# ---------------------------------------------------------------- coloring
def palette_image(name, rows):
    """Image with a column for each role and a row, from the top, for each scheme's colors."""
    width, height = len(ROLES) * SWATCH, len(rows) * SWATCH
    image = bpy.data.images.new(name, width, height)
    pixels = []
    for row in reversed(rows):  # Blender stores the bottom row first
        line = []
        for role in ROLES:
            color = row[role]
            line += [*(int(color[i : i + 2], 16) / 255 for i in (0, 2, 4)), 1.0] * SWATCH
        pixels += line * SWATCH
    image.pixels.foreach_set(pixels)
    image.update()
    image.pack()
    return image


def palette_material():
    material = bpy.data.materials.new("Palette")
    material.use_backface_culling = True
    material["palette"] = {"roles": ROLES, "schemes": list(SCHEMES)}
    nodes, links = material.node_tree.nodes, material.node_tree.links
    bsdf = nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = 0.8
    bsdf.inputs["Emission Strength"].default_value = 1.0
    unlit = dict.fromkeys(ROLES, "000000")
    glow = [unlit | EMISSION.get(scheme, {}) for scheme in SCHEMES]
    for name, rows, socket in (
        ("palette", list(SCHEMES.values()), "Base Color"),
        ("palette-emission", glow, "Emission Color"),
    ):
        texture = nodes.new("ShaderNodeTexImage")
        texture.image = palette_image(name, rows)
        texture.interpolation, texture.extension = "Closest", "EXTEND"
        links.new(texture.outputs["Color"], bsdf.inputs[socket])
    return material


def color_model():
    """Give every mesh the palette material, and each face the UV of its role's swatch."""
    material = palette_material()
    v = 1 - (list(SCHEMES).index(DEFAULT_SCHEME) + 0.5) / len(SCHEMES)
    for mesh in bpy.data.meshes:
        mesh.materials.append(material)
        roles = mesh.attributes["role"].data
        uvs = mesh.uv_layers.new(name="Palette").uv
        for face in mesh.polygons:
            u = (roles[face.index].value + 0.5) / len(ROLES)
            for corner in face.loop_indices:
                uvs[corner].vector = (u, v)


# ---------------------------------------------------------------- detail: unwrapping
def no_detail(part, role, shown, center):
    """Faces left neutral: glowing ones, black insides, and lettering, hoses, twigs, and handles too
    small for marks. role is the one the face was built with, and shown the one it has now."""
    if role in ("glow", "display") or shown in ("fire", "void", "display") or part == "Weeds":
        return True
    if part == "SignShrubs" and role == "wood":
        return True
    if part in ("Canopy", "RoadsideSign", "Shop") and role == "accent_deep" or (part, role) == ("Canopy", "panel"):
        return True  # letters and logos
    if role == "metal" and part in ("Pump", "Shop"):
        return True
    if role == "dark" and part in ("Pump", "AirStand", "ShopRoofUnits", "VendingMachine"):
        return not (part == "Pump" and center.z < 0.13)  # the pump's plinth takes detail
    return False


class Surface:
    """A mesh's faces as arrays, placed where its first object stands."""

    def __init__(self, obj):
        mesh = obj.data
        mesh.calc_loop_triangles()
        self.obj, self.mesh, self.name, self.kind = obj, mesh, mesh.name, KINDS[mesh.name]
        self.origin = np.array(obj.location, float)
        self.points = np.array([v.co for v in mesh.vertices], float)
        self.normals = [np.array(p.normal, float) for p in mesh.polygons]
        self.shown = [d.value for d in mesh.attributes["role"].data]
        # Where the part was before it was damaged, and what each face was.
        self.roles = [d.value for d in mesh.attributes["base"].data]
        self.rest = np.array([d.vector for d in mesh.attributes["rest"].data], float)
        self.rest_normals = []
        for p in mesh.polygons:
            ring = self.rest[list(p.vertices)]
            n = np.cross(ring - ring[0], np.roll(ring, -1, 0) - ring[0]).sum(0)
            self.rest_normals.append(n / max(np.linalg.norm(n), 1e-12))
        self.tris = [[] for _ in mesh.polygons]
        for tri in mesh.loop_triangles:
            self.tris[tri.polygon_index].append(tuple(tri.vertices))
        # Faces by the edges they run along, in their own direction.
        self.edges = {}
        for p in mesh.polygons:
            ring = list(p.vertices)
            for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                self.edges.setdefault((min(a, b), max(a, b)), []).append((p.index, a, b))


def hidden_faces(surface, tree, rays):
    """Faces no ray leaves the model from, and the underside of the lot."""
    hidden = set()
    for p in surface.mesh.polygons:
        n = surface.normals[p.index]
        center = np.array(p.center, float) + surface.origin
        if n[2] < -0.9 and center[2] < 0.01:
            hidden.add(p.index)
            continue
        corners = [surface.points[v] + surface.origin for v in p.vertices]
        spots = [center, *(center + (c - center) * f for c in corners for f in (0.5, 0.95))]
        ways = [Vector(d) for d in rays @ frame(n)]
        if not any(tree.ray_cast(Vector(s + n * 0.004), d)[0] is None for s in spots for d in ways):
            hidden.add(p.index)
    return hidden


def frame(n):
    """Rows: two directions along a face, and its normal."""
    side = np.cross(n, (0, 0, 1) if abs(n[2]) < 0.9 else (1, 0, 0))
    side /= np.linalg.norm(side)
    return np.array([side, np.cross(n, side), n])


def unfold(points, n, a, b, a2, b2):
    """Lay a face flat with its edge a to b on a2 to b2: gives its 2D x and y axes and offset."""
    e = (points[b] - points[a]) / np.linalg.norm(points[b] - points[a])
    e2 = (b2 - a2) / np.linalg.norm(b2 - a2)
    m, m2 = np.cross(n, e), np.array([-e2[1], e2[0]])
    axes = np.outer(e2, e) + np.outer(m2, m)
    return axes, a2 - axes @ points[a]


def overlap(s, t):
    """Whether two 2D triangles overlap, by more than touching."""
    for one in (s, t):
        for i in range(3):
            d = one[(i + 1) % 3] - one[i]
            across = np.array([-d[1], d[0]]) / max(np.hypot(*d), 1e-9)
            p, q = s @ across, t @ across
            if min(p.max(), q.max()) - max(p.min(), q.min()) < SLACK:
                return False
    return True


def make_islands(surface, skip):
    """Unfold faces into islands of neighbors that lie flat together: {face: (axes, offset)} each."""
    pts, edges, normals = surface.points, surface.edges, surface.normals
    polygons = surface.mesh.polygons
    left = {p.index for p in polygons} - skip
    islands = []
    for seed in sorted(left, key=lambda i: (-polygons[i].area, i)):
        if seed not in left:
            continue
        ring = list(polygons[seed].vertices)
        sides = list(zip(ring, ring[1:] + ring[:1], strict=True))

        def spread(side):
            """The box the face takes up when laid out along one of its sides, and which side is longest."""
            along = pts[side[1]] - pts[side[0]]
            along /= max(np.linalg.norm(along), 1e-9)
            flat = pts[ring] @ np.array([along, np.cross(normals[seed], along)]).T
            return round(float(np.ptp(flat, 0).prod()), 3), -round(np.linalg.norm(pts[side[1]] - pts[side[0]]), 4)

        a, b = min(sides, key=spread)
        length = np.linalg.norm(pts[b] - pts[a])
        flat = unfold(pts, normals[seed], a, b, np.zeros(2), np.array([length, 0.0]))
        island, placed, queue = {}, [], [(0.0, seed, flat)]
        area, low, high = 0.0, np.full(2, np.inf), np.full(2, -np.inf)
        while queue:
            queue.sort(key=lambda q: q[0])  # flattest joints first
            _, f, (axes, offset) = queue.pop(0)
            if f not in left:
                continue
            tris = [np.array([axes @ pts[v] + offset for v in t]) for t in surface.tris[f]]
            corners = np.concatenate(tris)
            lo, hi = np.minimum(low, corners.min(0)), np.maximum(high, corners.max(0))
            size = hi - lo
            grows = bool(island) and size.prod() > (high - low).prod() + 1e-6
            total = area + polygons[f].area
            if grows and (total < 0.6 * size[0] * size[1] and size.min() > 0.15):
                continue  # would leave too much of the texture empty
            if grows and size.prod() - (high - low).prod() > 2.2 * polygons[f].area + 0.05:
                continue  # sticks out
            if island and size.max() * TEXELS > max(DETAIL_SIZE) - 4 * ISLAND_PAD:
                continue
            if any(overlap(s, t) for s in tris for t in placed):
                continue
            left.discard(f)
            island[f] = (axes, offset)
            placed += tris
            area, low, high = total, lo, hi
            ring = list(polygons[f].vertices)
            for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
                joined = edges[min(a, b), max(a, b)]
                if len(joined) != 2:
                    continue
                for g, _, _ in joined:
                    bend = math.degrees(math.acos(np.clip(normals[f] @ normals[g], -1, 1)))
                    if g not in left or bend > UNFOLD:
                        continue
                    a2, b2 = axes @ pts[a] + offset, axes @ pts[b] + offset
                    # The neighbor runs along the edge the other way.
                    queue.append((bend, g, unfold(pts, normals[g], b, a, b2, a2)))
        if area > TINY:
            islands.append((surface, island, low, high))
    return islands


def pack(sizes, width, height):
    """Place rectangles, largest first, where they fit most tightly: (x, y, turned) each."""
    free = np.array([[0, 0, width, height]])  # x0, y0, x1, y1
    places = [None] * len(sizes)
    for i in sorted(range(len(sizes)), key=lambda i: (-max(sizes[i]), -min(sizes[i]), i)):
        best = None
        for turned in (False, True):
            w, h = sizes[i][::-1] if turned else sizes[i]
            spare = np.stack([free[:, 2] - free[:, 0] - w, free[:, 3] - free[:, 1] - h], 1)
            score = np.where(spare.min(1) >= 0, spare.min(1) * 10000 + spare.max(1), np.iinfo(int).max)
            k = int(score.argmin())
            if spare[k].min() >= 0 and (best is None or score[k] < best[0]):
                best = (score[k], free[k][0], free[k][1], w, h, turned)
        if best is None:
            raise SystemExit("The detail does not fit its texture: lower TEXELS or raise DETAIL_SIZE.")
        _, x, y, w, h, turned = best
        places[i] = (int(x), int(y), turned)
        hit = (free[:, 0] < x + w) & (free[:, 2] > x) & (free[:, 1] < y + h) & (free[:, 3] > y)
        cut = []
        for x0, y0, x1, y1 in free[hit]:
            cut += [(x0, y0, x, y1), (x + w, y0, x1, y1), (x0, y0, x1, y), (x0, y + h, x1, y1)]
        cut = [c for c in cut if c[2] - c[0] > 2 * ISLAND_PAD and c[3] - c[1] > 2 * ISLAND_PAD]
        free = np.unique(np.concatenate([free[~hit], np.array(cut, int).reshape(-1, 4)]), axis=0)
        inside = (free[:, None, :2] >= free[None, :, :2]).all(2) & (free[:, None, 2:] <= free[None, :, 2:]).all(2)
        np.fill_diagonal(inside, False)
        free = free[~inside.any(1)]
    return places


# ---------------------------------------------------------------- detail: brushes
# Turns the noise's grid away from the model's axes, so it does not show on flat faces.
TILT = np.array(Matrix.Rotation(0.6, 3, (0.48, 0.60, 0.64)))


def noise(points, size, seed):
    """Smooth 3D value noise in -1..1, with features about size meters across."""
    p = points @ TILT / size + 1000.0
    cell = np.floor(p).astype(np.int64)
    t = (p - cell).astype(np.float32)
    t = t * t * (3 - 2 * t)
    total = np.zeros(len(points), np.float32)
    for corner in range(8):
        bits = [corner >> k & 1 for k in range(3)]
        weight = np.prod([t[:, k] if bit else 1 - t[:, k] for k, bit in enumerate(bits)], axis=0)
        total += weight * scatter(*(cell[:, k] + bit for k, bit in enumerate(bits)), seed)
    return total


def scatter(i, j, k, seed):
    """A fixed random number in -1..1 for each cell."""
    h = (i * 374761393 + j * 668265263 + k * 2147483647 + seed * 1274126177) & 0xFFFFFFFF
    h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
    h = ((h ^ (h >> 16)) * 2246822519) & 0xFFFFFFFF
    return ((h ^ (h >> 13)) / 0x7FFFFFFF - 1).astype(np.float32)


def every(c, step, start=0.0):
    """Distance to the nearest of evenly spaced lines, one of them at start."""
    return np.abs((c - start + step / 2) % step - step / 2)


def around(a, b, a0, a1, b0, b1):
    """Signed distance to a rectangle's outline, negative inside."""
    return np.maximum(np.maximum(a0 - a, a - a1), np.maximum(b0 - b, b - b1))


def ramp(x, start, end):
    """0 at start to 1 at end, eased."""
    t = np.clip((x - start) / (end - start), 0, 1)
    return t * t * (3 - 2 * t)


@lru_cache
def crack_lines(seed, starts):
    """Cracks wandering from each start, and forking, as lines that thin toward their ends."""
    rng, lines = random.Random(seed), []

    def walk(x, y, heading, length, width):
        whole = length
        while length > 0:
            step = rng.uniform(0.10, 0.34)
            heading += rng.gauss(0, 0.5)
            x1, y1 = x + step * math.cos(heading), y + step * math.sin(heading)
            lines.append((x, y, x1, y1, width * (0.35 + 0.65 * length / whole)))
            if length > 0.5 and rng.random() < 0.24:
                walk(x1, y1, heading + rng.choice((-1, 1)) * rng.uniform(0.6, 1.2), length * 0.45, width * 0.7)
            x, y, length = x1, y1, length - step

    for x, y, degrees, length in starts:
        walk(x, y, math.radians(degrees), length, CRACK_WIDTH)
    return lines


STROKES = {  # letters one unit tall and 0.6 wide, as brush strokes
    "A": [[(0, 0), (0.3, 1), (0.6, 0)], [(0.12, 0.38), (0.5, 0.36)]],
    "E": [[(0.55, 0.98), (0.03, 1), (0, 0), (0.58, 0.02)], [(0, 0.52), (0.45, 0.5)]],
    "G": [[(0.56, 0.85), (0.35, 1), (0.08, 0.85), (0, 0.45), (0.1, 0.1), (0.35, 0), (0.58, 0.15), (0.58, 0.45), (0.32, 0.44)]],
    "H": [[(0, 1.02), (0.02, 0)], [(0.58, 1), (0.6, -0.03)], [(0, 0.5), (0.6, 0.52)]],
    "K": [[(0.02, 1), (0, 0)], [(0.56, 1), (0.03, 0.45), (0.6, 0)]],
    "L": [[(0.02, 1), (0, 0), (0.55, 0.03)]],
    "N": [[(0, 0), (0.02, 1), (0.56, 0), (0.6, 1.02)]],
    "O": [[(0.3, 1), (0.06, 0.82), (0, 0.45), (0.1, 0.1), (0.32, 0), (0.55, 0.14), (0.6, 0.55), (0.52, 0.88), (0.28, 1.01)]],
    "P": [[(0, 0), (0.02, 1), (0.42, 0.98), (0.58, 0.78), (0.42, 0.52), (0.02, 0.48)]],
    "S": [[(0.55, 0.88), (0.3, 1), (0.05, 0.83), (0.1, 0.6), (0.48, 0.42), (0.57, 0.2), (0.32, 0), (0, 0.12)]],
    "T": [[(0, 0.98), (0.6, 1)], [(0.3, 1), (0.31, -0.02)]],
    "U": [[(0, 1), (0.02, 0.2), (0.28, 0), (0.55, 0.18), (0.6, 1)]],
}  # fmt: skip


def sprayed(word, height, cu, cv, width):
    """Lines of a word centered at cu, cv, with a drip under some of its strokes."""
    rng, lines, pitch = random.Random(len(word)), [], 0.86
    start = -(pitch * len(word) - 0.26) / 2
    for i, ch in enumerate(word):
        lift, size = rng.uniform(-0.04, 0.04), rng.uniform(0.94, 1.05)
        for stroke in STROKES.get(ch, []):
            pts = [(cu + (start + i * pitch + x * size) * height, cv + (y * size - 0.5 + lift) * height) for x, y in stroke]
            lines += [(*a, *b, width * TEXELS) for a, b in zip(pts, pts[1:], strict=False)]
            if rng.random() < 0.45:
                x, y = pts[-1]
                lines.append((x, y, x, y - rng.uniform(0.15, 0.32) * height, width * TEXELS * 0.25))
    return lines


class Texels:
    """The texels of one island: their place on the part and in the scene, and the paint so far."""

    def __init__(self, local, normals, roles, shown, world, up):
        """local, normals, and roles are as the part was built; shown, world, and up as it is now."""
        self.x, self.y, self.z = local.T
        self.world, self.up = world, up
        self.nx, self.ny, self.nz = normals.T
        self.roles, self.shown = roles, shown
        self.paint = np.ones(len(local), np.float32)
        self.upright = np.abs(self.nz) < 0.5
        # Along the face for upright ones, whichever way they look.
        self.sideways = np.abs(self.nx) > 0.75
        self.along = np.where(self.sideways, self.y, self.x)

    def role(self, *names):
        return np.isin(self.roles, [ROLES.index(n) for n in names])

    def shows(self, *names):
        return np.isin(self.shown, [ROLES.index(n) for n in names])

    def near_lines(self, u, v, lines, where=True):
        """Cover, 0 to 1, of lines drawn at u and v in meters, each (u0, v0, u1, v1, width in texels)."""
        cover = np.zeros(len(self.paint), np.float32)
        spots = np.nonzero(np.broadcast_to(where, cover.shape))[0]
        if not len(spots):
            return cover
        u, v = u[spots], v[spots]
        for u0, v0, u1, v1, width in lines:
            reach = (width / 2 + 1) / TEXELS
            hit = np.nonzero(
                (u > min(u0, u1) - reach) & (u < max(u0, u1) + reach) & (v > min(v0, v1) - reach) & (v < max(v0, v1) + reach)
            )[0]  # fmt: skip
            if not len(hit):
                continue
            a, b, du, dv = u[hit] - u0, v[hit] - v0, u1 - u0, v1 - v0
            s = np.clip((a * du + b * dv) / max(du * du + dv * dv, 1e-9), 0, 1)
            far = np.hypot(a - s * du, b - s * dv) * TEXELS
            cover[spots[hit]] = np.maximum(cover[spots[hit]], np.clip(width / 2 + 0.5 - far, 0, 1))
        return cover

    def cracks(self, kind, u, v, where=True):
        """Dark cracks, with a chipped light lip along one side."""
        lines = crack_lines(*kind)
        self.lighten(self.near_lines(u + 0.02, v - 0.02, lines, where), 0.22)
        self.darken(self.near_lines(u, v, lines, where), CRACK_DARK)

    def spray(self, word, u, v, where, amount, light=False):
        """A sprayed word: rough at the edges, and running a little."""
        letters, height, cu, cv, width = word
        lines = sprayed(letters, height, cu, cv, width)
        rough = noise(self.world, 0.05, 71)
        cover = self.near_lines(u + 0.012 * rough, v + 0.012 * noise(self.world, 0.05, 72), lines, where)
        cover = cover * np.clip(0.88 + 0.35 * noise(self.world, 0.14, 73), 0, 1)
        if light:
            self.paint += (1 + amount - self.paint) * cover
        else:
            self.paint += (1 - amount - self.paint) * cover

    def darken(self, cover, amount):
        self.paint *= 1 - amount * cover

    def lighten(self, cover, amount):
        self.paint *= 1 + amount * cover

    def line(self, distance, width, amount, where=True):
        """A dark line of a width in texels, where the distance to it in meters is 0."""
        self.darken(np.clip(width / 2 + 0.5 - np.abs(distance) * TEXELS, 0, 1) * where, amount)

    def seam(self, distance, where=True):
        self.line(distance, SEAM_WIDTH, SEAM_DARK, where)

    def joint(self, distance, where=True):
        self.line(distance, JOINT_WIDTH, JOINT_DARK, where)

    def bolts(self, da, db, where=True):
        self.darken(np.clip((BOLT_R - np.hypot(da, db)) * TEXELS + 0.5, 0, 1) * where, BOLT_DARK)

    def louvers(self, a, b, a0, a1, b0, b1, where=True):
        """Slots across a from b0 up to b1."""
        inside = np.clip(-around(a, b, a0, a1, b0 - 0.03, b1 + 0.03) * TEXELS, 0, 1)
        self.line(every(b, LOUVER_STEP, b0), LOUVER_WIDTH, LOUVER_DARK, inside * where)

    def grain(self, kind, where=True):
        size, amount, seed = kind
        self.paint *= 1 + amount * noise(self.world, size, seed) * where

    def slabs(self, i, j, where=True):
        amount, seed = SLAB_TONE
        self.paint *= 1 + amount * scatter(np.floor(i).astype(int), np.floor(j).astype(int), 0, seed) * where

    def scuffs(self, height, spread, where=True):
        """Faint broken rubs around a height."""
        size, amount, seed = SCUFF
        band = 1 - ramp(np.abs(self.z - height), 0, spread)
        self.darken(ramp(noise(self.world, size, seed), 0.0, 0.5) * band * where, amount)

    def concrete(self):
        where = self.role("concrete")
        self.grain(CONCRETE_TONE, where)
        self.grain(CONCRETE_GRAIN, where)
        return where


# ---------------------------------------------------------------- detail: what each part shows
# Each painter works in its part's own coordinates, as the part was built. weather goes over all
# of them, and knows the scene as it is now.
def weather(t):
    """Bleaching, grime, streaks, and dirt on everything, and what rust, brick, wood, and dust look like."""
    rust, brick, wood, sand = (t.shows(name) for name in ("rust", "brick", "wood", "sand"))
    # Rust, brick, and dust cover the seams and marks of what they were cut into.
    t.paint[rust | brick | sand] = 1
    t.grain(BLEACH)
    size, amount, seed = GRIME
    blotches = ramp(noise(t.world, size, seed) + 0.5 * noise(t.world, size / 3, seed + 100), 0.1, 0.9)
    t.darken(blotches * ~sand, amount)
    t.grain(SPECKLE)

    upright = np.abs(t.up) < 0.5
    size, amount, seed = STREAK
    long = t.world * np.array([1, 1, 1 / STREAK_LENGTH])
    t.darken(ramp(noise(long, size, seed), 0.15, 0.75) * upright * ~brick, amount)
    low = 1 - ramp(t.world[:, 2] - LOT_H, 0, DIRT_REACH)
    t.darken(low * (0.65 + 0.35 * noise(t.world, 0.2, 69)) * upright * ~sand, DIRT_DARK)

    t.grain(RUST_BLOOM, rust)
    t.grain(RUST_GRAIN, rust)
    size, amount, seed = WOOD_GRAIN
    fibers = noise(t.world * np.array([1 / WOOD_GRAIN_LENGTH, 1 / WOOD_GRAIN_LENGTH, 1]), size, seed)
    t.darken(ramp(fibers, 0.0, 0.6) * wood, amount)
    course = np.floor(t.world[:, 2] / BRICK_H)
    joints = np.minimum(every(t.world[:, 2], BRICK_H), every(t.along + (course % 2) * BRICK_W / 2, BRICK_W))
    row = np.floor((t.along + (course % 2) * BRICK_W / 2) / BRICK_W)
    t.paint *= 1 + 0.22 * scatter(row.astype(int), course.astype(int), 0, 70) * brick
    t.lighten(np.clip(1.6 - joints * TEXELS, 0, 1) * brick, MORTAR_LIGHT)
    bend = t.world[:, 0] + 0.5 * t.world[:, 1] + 0.10 * noise(t.world, 0.6, 74)
    t.darken((0.5 + 0.5 * np.sin(bend * 2 * math.pi / SAND_RIPPLE)) * sand, SAND_RIPPLE_DARK)


def paint_plain(t):
    """Parts with no seams of their own."""


def paint_car(t):
    body = t.role("accent_deep")
    sides = body & (np.abs(t.nx) > 0.9) & (t.z < CAR_WAIST - 0.13)
    t.darken(ramp(t.y + 0.7 * noise(t.world, 0.5, 80), 0.0, 1.9), SOOT_DARK)
    for y in (0.82, -0.25, -1.1):
        t.seam(t.y - y, sides & (t.z > 0.36))
    t.seam(t.z - 0.37, sides & (np.abs(t.y) < 0.82))
    t.seam(np.hypot(t.y - 0.05, (t.z - 0.62) * 3) - 0.07, sides)
    t.seam(np.hypot(t.y + 1.02, (t.z - 0.62) * 3) - 0.07, sides)
    t.seam(around(t.x, t.y, -0.68, 0.68, -2.3, -1.52), body & (t.nz > 0.9) & (t.z < CAR_WAIST + 0.01))


def paint_barrel(t):
    for z in (0.3, 0.58):
        t.seam(t.z - z * BARREL_H / 0.88, t.upright)
        t.lighten(np.clip(2.5 - np.abs(t.z - z - 0.035) * TEXELS, 0, 1) * t.upright, 0.3)


def paint_sandbags(t):
    t.grain((0.03, 0.22, 75))


def paint_lot(t):
    concrete, asphalt = t.concrete(), t.role("asphalt")
    t.grain(ASPHALT_TONE, asphalt)
    t.grain(ASPHALT_GRAIN, asphalt | t.role("marking"))
    t.grain(SOIL_GRAIN, t.role("soil"))
    size, amount, seed = WEAR
    t.darken(ramp(noise(t.world, size, seed) + 0.6 * noise(t.world, size * 3, seed), -0.15, 0.25) * t.role("marking"), amount)
    t.line(every(t.y, PAVING_STEP, CANOPY_Y + CANOPY_D / 2 + PAD_MARGIN + 0.9), PAVING_WIDTH, PAVING_DARK, asphalt)

    # Slabs of the forecourt pad, in line with the islands, and faint tracks beside the pumps.
    x, y = t.x - CANOPY_X, t.y - CANOPY_Y
    w, d = CANOPY_W + 2 * PAD_MARGIN, CANOPY_D + 2 * PAD_MARGIN
    pad = concrete & (np.abs(x) < w / 2 + 0.05) & (np.abs(y) < d / 2 + 0.05)
    sx, sy = w / 8, d / 4
    t.slabs(x / sx + 40, y / sy + 40, pad)
    t.joint(np.minimum(every(x, sx), every(y, sy)), pad)
    fade = 1 - ramp(np.abs(x), w / 2 - 2.2, w / 2 - 0.3)
    for lane in (1.25, 2.75):
        broken = 0.7 + 0.3 * noise(t.world, 0.8, 52)
        t.darken((1 - ramp(np.abs(np.abs(y) - lane), 0.04, TRACK_WIDTH / 2)) * fade * broken * pad, TRACK_DARK)

    # Curb around the lot, jointed on its top, chamfer, and side alike.
    curb = concrete & ~pad
    long_side = LOT_D / 2 - np.abs(t.y) < LOT_W / 2 - np.abs(t.x)
    t.joint(np.where(long_side, every(t.x, 2.0, 1.0), every(t.y, 2.0, 1.0)), curb)

    for cx, cy in COVERS:
        r = np.hypot(t.x - cx, t.y - cy)
        t.lighten((1 - ramp(r, COVER_R + 0.11, COVER_R + 0.13)) * asphalt, COVER_LIGHT)
        t.darken((1 - ramp(r, COVER_R - 0.02, COVER_R)) * asphalt, COVER_DARK)
        t.line(r - COVER_R, SEAM_WIDTH, COVER_DARK, asphalt)
        t.line(r - COVER_R * 0.62, SEAM_WIDTH, COVER_DARK * 0.7, asphalt)
        t.bolts(np.abs(t.x - cx) - COVER_R * 0.28, t.y - cy, asphalt)
    gx, gy, gw, gd = GRATE
    a, b = t.x - gx, t.y - gy
    edge = around(a, b, -gw / 2, gw / 2, -gd / 2, gd / 2)
    t.lighten(np.clip(0.5 - (edge - 0.07) * TEXELS, 0, 1) * asphalt, COVER_LIGHT)
    slots = np.clip(-(edge + 0.02) * TEXELS, 0, 1) * asphalt
    t.line(every(a, gw / 14, gw / 28), 4.2, COVER_DARK * 1.2, slots)
    t.line(edge, SEAM_WIDTH, COVER_DARK, asphalt)

    for ox, oy, r in OIL:
        ragged = np.hypot(t.x - ox, t.y - oy) + 0.35 * r * noise(t.world, r * 0.7, 78)
        t.darken((1 - ramp(ragged, r * 0.55, r)) * (asphalt | concrete), OIL_DARK)
    t.cracks(CRACKS_LOT, t.x, t.y, asphalt | curb)
    t.cracks(CRACKS_PAD, t.x, t.y, pad)


def paint_wheel_stops(t):
    t.concrete()
    along = t.x - (PARK_LINES_X[0] + PARK_LINES_X[1]) / 2
    t.bolts(every(along, PARK_LINES_X[1] - PARK_LINES_X[0], 0.6), t.y - PARK_Y - PARK_LEN / 2 + 0.45, t.nz > 0.9)
    t.bolts(every(along, PARK_LINES_X[1] - PARK_LINES_X[0], -0.6), t.y - PARK_Y - PARK_LEN / 2 + 0.45, t.nz > 0.9)
    t.scuffs(LOT_H + 0.09, 0.09, t.ny < -0.5)


def paint_canopy(t):
    w, d, h = CANOPY_W, CANOPY_D, CANOPY_H
    # Fascia panels, seamed up over the parapet's cap.
    long_side = d / 2 - np.abs(t.y) < w / 2 - np.abs(t.x)
    seams = np.where(long_side, every(t.x, w / 8, w / 16), every(t.y, d / 4, d / 8))
    deck, soffit = t.role("roof"), t.role("trim") & (t.nz < -0.95) & (np.abs(t.y) < d / 2 - 0.25)
    t.seam(seams, ~deck & ~soffit & (t.nz > -0.95))
    # Soffit panels run across the canopy; the lights hang below them.
    t.seam(every(t.x, w / 16, w / 32), soffit & (np.abs(t.x) < w / 2 - 0.3) & (t.z > 0.03))
    paint_roof(t, deck, every(t.x, w / 8, w / 16), [(-w / 4, 0), (w / 4, 0)])


def spray_canopy(t):
    """What someone painted on it later, over the weather."""
    t.spray(HELP, t.x, t.y, t.role("roof"), SPRAY_LIGHT, light=True)
    front = t.role("accent", "accent_alt") & (t.ny < -0.95) & (t.y > -CANOPY_D / 2 - 0.005)
    t.spray(KEEP_OUT, t.x, t.z, front, SPRAY_DARK)


def spray_shop(t):
    back = t.role("wall") & (t.ny > 0.95)
    t.spray(NO_GAS, -t.x, t.z, back, SPRAY_DARK)


def paint_roof(t, deck, seams, drains):
    t.grain(ROOF_TONE, deck)
    t.line(seams, ROOF_SEAM_WIDTH, ROOF_SEAM_DARK, deck)
    for cx, cy in drains:
        r = np.hypot(t.x - cx, t.y - cy)
        t.darken((1 - ramp(r, ROOF_DRAIN_R, ROOF_DRAIN_R * 3)) * deck, 0.10)
        t.line(r - ROOF_DRAIN_R, SEAM_WIDTH, SEAM_DARK, deck)
        t.darken((1 - ramp(r, 0.05, 0.08)) * deck, 0.55)


def paint_island(t):
    concrete = t.concrete()
    t.joint(every(t.x, ISLAND_L / 4), concrete)
    t.scuffs(0.55, 0.3, t.role("accent_alt"))
    t.scuffs(PAD_H + 0.1, 0.1, concrete & t.upright)


def paint_column(t):
    z0 = ISLAND_H + PAD_H
    clad, trim = t.role("accent_alt") & t.upright, t.role("trim") & t.upright
    t.seam(t.z - z0 - COLUMN_CLAD_H * 0.5, clad)
    for z in (0.12, COLUMN_CLAD_H - 0.2):
        t.bolts(np.abs(t.along) - 0.18, t.z - z0 - z, clad)
    t.scuffs(z0 + 0.12, 0.22, clad)
    t.seam(t.z - 2.75, trim)


def paint_pump(t):
    accent, panel = t.role("accent"), t.role("panel")
    faces, ends = np.abs(t.ny) > 0.75, np.abs(t.nx) > 0.75
    # The door on each face, with its lock and vent, and a cover on each end.
    t.seam(around(t.x, t.z, -0.355, 0.355, 0.2, 0.92), accent & faces)
    t.bolts(np.abs(t.x) - 0.27, t.z - 0.83, accent & faces)
    t.louvers(t.x, t.z, -0.24, 0.24, 0.255, 0.345, accent & faces)
    t.seam(around(t.y, t.z, -0.17, 0.17, 0.2, 0.92), accent & ends)
    t.louvers(t.y, t.z, -0.11, 0.11, 0.3, 0.57, accent & ends)
    # The electronics cover around the display, and the joint of the ends below the head.
    t.seam(around(t.x, t.z, -0.36, 0.36, 1.03, 1.655), panel & faces & (t.z > 1.06))
    t.seam(t.z - 1.58, panel & ends)
    t.bolts(np.abs(t.x) - 0.38, np.abs(t.y) - 0.22, accent & (t.nz > 0.9) & (t.z > 1.9))


def paint_shop(t):
    w, d, h = SHOP_W, SHOP_D, SHOP_WALL_H
    low = t.z < h - 0.01
    wall, trim = t.role("wall"), t.role("trim")
    t.line(every(t.z - 0.4, SIDING_STEP, SIDING_STEP), SIDING_WIDTH, SIDING_DARK, wall)
    outside = (np.abs(t.y) > d / 2 - 0.005) | (np.abs(t.x) > w / 2 - 0.005)
    plinth = trim & outside & t.upright & (t.z < 0.41)
    t.seam(every(t.along, 1.25), plinth)

    # Sky in the windows: a wide and a narrow slanted band.
    glass = t.role("glass")
    slant = (t.along - 0.55 * t.z) % 1.55
    band = np.minimum(ramp(slant, 0.2, 0.25), 1 - ramp(slant, 0.55, 0.6))
    thin = np.minimum(ramp(slant, 0.70, 0.74), 1 - ramp(slant, 0.80, 0.84))
    t.lighten(np.maximum(band, thin) * glass, GLASS_BAND)
    t.darken((1 - ramp(t.z, 0.0, 2.3)) * glass, GLASS_FADE)
    t.cracks(CRACKS_WALL, t.along, t.z, wall & low)
    # Panes still whole are starred: cracks running out from where something hit them.
    star = [(-2.1, 1.7, -2.1 + 0.9 * math.cos(a), 1.7 + 0.9 * math.sin(a), 2.0) for a in (0.3, 1.2, 2.3, 3.0, 4.1, 5.2, 5.9)]
    t.lighten(t.near_lines(t.x, t.z, star, glass & (t.ny < -0.9)), 0.6)

    # Service door on the back: a vented lower panel and a plain upper one.
    door = t.role("accent_alt") & (t.y > d / 2 - 0.2) & (t.ny > 0.9) & (t.z < 2.3)
    t.seam(around(t.x, t.z, 2.4, 3.1, 0.24, 0.82), door)
    t.louvers(t.x, t.z, 2.5, 3.0, 0.35, 0.71, door)
    t.seam(around(t.x, t.z, 2.4, 3.1, 1.28, 2.0), door)

    # Fascia panels, seamed over the parapet's cap; the name panel stands in front of them.
    fw, fd = w + 2 * SHOP_FASCIA_OUT, d + 2 * SHOP_FASCIA_OUT
    long_side = fd / 2 - np.abs(t.y) < fw / 2 - np.abs(t.x)
    seams = np.where(long_side, every(t.x, fw / 6, fw / 12), every(t.y, fd / 3, fd / 6))
    t.seam(seams, ~low & (t.nz > -0.5) & (t.y > -fd / 2 - 0.005) & t.role("accent", "accent_alt", "trim"))
    paint_roof(t, t.role("roof"), every(t.y, fd / 4, fd / 8), [(0.3, -0.7)])

    # Awning: seams where the stripes meet, and a stitched hem.
    awning = low & t.role("accent", "panel") & (t.y < -d / 2 - 0.001) & (t.nz > -0.5)
    middle = (-4.6 + 3.35) / 2
    t.seam(every(t.x, AWNING_W / AWNING_SLICES, middle), awning & (np.abs(t.x - middle) < AWNING_W / 2 - 0.05))
    t.line(t.z - AWNING_LOW + AWNING_VALANCE - 0.055, SEAM_WIDTH, SEAM_DARK * 0.7, awning)


def paint_walkway(t):
    where = t.concrete()
    y0, y1 = SHOP_FRONT_Y - WALK_FRONT, SHOP_FRONT_Y + SHOP_D + WALK_BACK
    x = t.x - SHOP_X
    sides = (np.abs(x) > SHOP_W / 2) & (t.y > SHOP_FRONT_Y) & (t.y < SHOP_FRONT_Y + SHOP_D)
    step = (SHOP_W + 2 * WALK_SIDE) / 8
    t.slabs(x / step + 40, np.where(sides, (t.y - SHOP_FRONT_Y) / 1.25 + 1, t.y > SHOP_FRONT_Y), where)
    t.joint(np.where(sides, every(t.y, 1.25, SHOP_FRONT_Y), every(x, step)), where)
    t.joint(t.y - SHOP_FRONT_Y, where & (np.abs(x) > SHOP_W / 2))
    # A tooled line set in from the front edge.
    t.joint(t.y - y0 - 0.12, where & (t.nz > 0.9) & (t.y < y1))
    t.cracks(CRACKS_WALK, t.x, t.y, where & (t.nz > 0.9))


def paint_roof_units(t):
    metal = t.role("metal")
    for cx, cy, uw, ud, uh in ((-2.6, 0.7, 1.7, 1.3, 0.85), (2.4, 0.9, 1.2, 1.2, 0.65)):
        x, y = t.x - cx, t.y - cy
        unit = metal & (np.abs(x) < uw / 2 + 0.05) & (np.abs(y) < ud / 2 + 0.05) & (t.z < uh + 0.005)
        half = np.where(t.sideways, ud, uw) / 2 - 0.17
        along, faces = np.where(t.sideways, y, x), unit & t.upright & (np.maximum(np.abs(t.nx), np.abs(t.ny)) > 0.9)
        t.seam(around(along, t.z, -half, half, 0.1, uh - 0.13), faces)
        t.louvers(along, t.z, -half + 0.09, half - 0.09, 0.19, uh - 0.2, faces)
        t.bolts(np.abs(x) - uw / 2 + 0.14, np.abs(y) - ud / 2 + 0.14, unit & (t.nz > 0.9))


def paint_vending(t):
    body = t.role("accent_deep")
    front, ends = t.ny < -0.9, np.abs(t.nx) > 0.9
    t.seam(around(t.x, t.z, -0.46, 0.215, 0.13, 1.55), body & front)
    t.seam(around(t.x, t.z, 0.25, 0.43, 0.92, 1.38), body & front)
    t.seam(t.z - 0.1, body & (front | ends))
    t.seam(around(t.y, t.z, -0.28, 0.28, 0.2, 1.82), body & ends)
    t.louvers(t.y, t.z, -0.18, 0.18, 0.3, 0.57, body & ends)


def paint_bin(t):
    body = t.role("accent_alt")
    t.seam(t.z - 0.1, body)
    t.seam(t.z - 0.62, body)
    t.scuffs(0.15, 0.2, body)


def paint_bollard(t):
    t.seam(np.minimum(np.abs(t.z - 0.6), np.abs(t.z - 0.76)), t.upright)
    t.scuffs(0.3, 0.25, t.role("accent_alt"))


def paint_air_stand(t):
    t.concrete()
    t.bolts(np.abs(t.x) - 0.34, np.abs(t.y) - 0.34, t.role("concrete") & (t.nz > 0.9))
    body, head = t.role("accent_alt") & t.upright, t.role("accent") & t.upright
    half = np.where(t.sideways, 0.42, 0.5) / 2 - 0.085
    t.seam(around(t.along, t.z, -half, half, 0.24, 0.96), body)
    t.louvers(t.along, t.z, -half + 0.05, half - 0.05, 0.34, 0.52, body & (np.abs(t.ny) > 0.9))
    t.seam(around(t.along, t.z, -half - 0.03, half + 0.03, 1.15, 1.43), head & (t.sideways | (t.ny > 0)))
    # Dial: a scale of eight ticks and a needle.
    dial = t.role("panel")
    r, angle = np.hypot(t.x, t.z - 1.29), np.arctan2(t.z - 1.29, t.x)
    t.seam(r * np.sin(every(angle, math.pi / 4, math.pi / 8)), dial & (r > 0.085) & (r < 0.13))
    needle = np.abs((t.x * math.sin(1.1)) - (t.z - 1.29) * math.cos(1.1))
    t.line(needle, SEAM_WIDTH, 0.75, dial & (t.x > -0.01) & (t.z > 1.28) & (r < 0.08))


def paint_sign(t):
    trim, footing = t.role("trim"), t.role("accent_alt") & (t.z < 0.7)
    board_top = BOARD_Z + BOARD_H
    header_z = board_top + HEADER_GAP
    post = np.abs(t.x) - SIGN_POST_X
    along = np.where(t.sideways, t.y, post)
    t.bolts(np.abs(along) - 0.15, t.z - 0.44, footing & t.upright)
    t.seam(every(t.z, 1.5, 0.8), trim & (t.z < BOARD_Z - 0.3) & (t.z > 0.7))

    # Cabinets: a seam around the middle of the sides, and screws in the frames.
    cabinet_sides = (np.abs(t.ny) < 0.3) & (t.z > BOARD_Z - 0.05) & (np.abs(t.y) < 0.17)
    t.seam(t.y, cabinet_sides)
    frame_face = np.abs(t.ny) > 0.9
    for width, height, z0, role, rows in (
        (BOARD_W, BOARD_H, BOARD_Z, "trim", 2),
        (HEADER_W, HEADER_H, header_z, "accent", 1),
    ):
        inset = 0.09
        frame_role = t.role(role) & frame_face & (t.z > z0 - 0.01) & (t.z < z0 + height + 0.01)
        across, up = np.abs(t.x) - width / 2 + inset, t.z - z0 - height / 2
        steps = (height - 0.7) / rows
        t.bolts(across, every(up, steps, steps / 2), frame_role & (np.abs(up) < height / 2 - 0.2))
        t.bolts(every(t.x, 1.0, 0.5), np.abs(up) - height / 2 + inset, frame_role)
    # Rows of the price board, lighter since the board is almost black.
    row = (BOARD_H - 0.36) / len(PRICES)
    rows = np.abs(np.abs(t.z - BOARD_Z - BOARD_H / 2) - row / 2)
    t.lighten(np.clip(SEAM_WIDTH / 2 + 0.5 - rows * TEXELS, 0, 1) * t.role("screen"), 0.95)


def paint_bed(t):
    t.joint(every(t.x, BED_W / 4), t.concrete())
    t.grain(SOIL_GRAIN, t.role("soil"))


def paint_shrubs(t):
    t.grain(LEAF_GRAIN)
    t.darken(1 - ramp(t.z, 0.0, 0.5), LEAF_SHADE)


PAINTERS = {
    "Lot": paint_lot,
    "WheelStops": paint_wheel_stops,
    "Canopy": paint_canopy,
    "Island": paint_island,
    "CanopyColumn": paint_column,
    "Pump": paint_pump,
    "Shop": paint_shop,
    "ShopWalkway": paint_walkway,
    "ShopRoofUnits": paint_roof_units,
    "VendingMachine": paint_vending,
    "Bin": paint_bin,
    "Bollard": paint_bollard,
    "AirStand": paint_air_stand,
    "RoadsideSign": paint_sign,
    "SignBed": paint_bed,
    "SignShrubs": paint_shrubs,
    "PumpDoor": paint_plain,
    "FallenLetters": paint_plain,
    "CarWreck": paint_car,
    "SandDrifts": paint_plain,
    "Rubble": paint_plain,
    "Tires": paint_plain,
    "Sandbags": paint_sandbags,
    "FireBarrel": paint_barrel,
}
SPRAYERS = {"Canopy": spray_canopy, "Shop": spray_shop}  # these go over the weather
# No light along the edges between their sides.
ROUND_PARTS = ("Bollard", "Bin", "Island", "SignShrubs", "Tires", "FireBarrel", "Sandbags", "SandDrifts")


# ---------------------------------------------------------------- detail: painting
def blur(a, sigma):
    reach = math.ceil(sigma * 2.5)
    for axis in (0, 1):
        padded = np.pad(a, [(reach, reach) if k == axis else (0, 0) for k in (0, 1)])
        a = sum(
            math.exp(-0.5 * (k / sigma) ** 2) * np.roll(padded, k, axis).take(range(reach, reach + a.shape[axis]), axis)
            for k in range(-reach, reach + 1)
        )
    return a


def contact(world, normals, inside, faces, tree, rays):
    """How much nearby parts close in on each texel, 0 to 1: cast at some texels, blurred to the rest."""
    h, w = inside.shape
    step = int(np.clip(min(h, w) // 5, 1, 5))
    rows, cols = np.nonzero(inside)
    keep = (rows % step == step // 2) & (cols % step == step // 2)
    if keep.sum() < 4:
        keep[:], step = True, 1
    hits, weight = np.zeros((h, w), np.float32), np.zeros((h, w), np.float32)
    ways = {}
    for r, c in zip(rows[keep], cols[keep], strict=True):
        f = faces[r, c]
        n = normals[r, c]
        if f not in ways:
            ways[f] = [Vector(d) for d in rays @ frame(n.astype(float))]
        start, closed = Vector(world[r, c] + n * 0.004), 0.0
        for d in ways[f]:
            distance = tree.ray_cast(start, d, CONTACT_REACH)[3]
            if distance is not None:
                closed += 1 - distance / CONTACT_REACH
        hits[r, c], weight[r, c] = closed / len(rays), 1
    sigma = max(step * 0.6, 0.8)
    hits, weight = blur(hits, sigma), blur(weight, sigma)
    return np.where(weight > 1e-4, hits / np.maximum(weight, 1e-4), 0)


def outer_edges(surface, f):
    """The face's edges where the surface turns away outward, as pairs of vertices."""
    found, n = [], surface.normals[f]
    ring = list(surface.mesh.polygons[f].vertices)
    for a, b in zip(ring, ring[1:] + ring[:1], strict=True):
        joined = surface.edges[min(a, b), max(a, b)]
        if len(joined) != 2:
            continue
        g = joined[0][0] if joined[1][0] == f else joined[1][0]
        away = np.array(surface.mesh.polygons[g].center, float) - surface.points[a]
        if n @ surface.normals[g] > 0.92 or n @ away > -1e-6:
            continue
        run = surface.points[b] - surface.points[a]
        if surface.kind in ROUND_PARTS and abs(run[2]) > 0.3 * np.linalg.norm(run):
            continue
        found.append((a, b))
    return found


def paint_island_of_faces(surface, island, low, high, tree, rays):
    """Paint one island: its paint and which texels it covers, with row 0 at the bottom."""
    w, h = (int(v) for v in np.ceil((high - low) * TEXELS) + 2 * ISLAND_PAD)
    near = np.full((h, w), np.inf, np.float32)
    faces = np.full((h, w), -1)
    for f, (axes, offset) in island.items():
        for tri in surface.tris[f]:
            q = (np.array([axes @ surface.points[v] + offset for v in tri]) - low) * TEXELS + ISLAND_PAD
            x0, y0 = np.maximum(np.floor(q.min(0) - ISLAND_PAD), 0).astype(int)
            x1, y1 = np.minimum(np.ceil(q.max(0) + ISLAND_PAD), (w, h)).astype(int)
            gx, gy = np.arange(x0, x1) + 0.5, (np.arange(y0, y1) + 0.5)[:, None]
            out = np.full((y1 - y0, x1 - x0), -np.inf)
            for i in range(3):
                a, d = q[i], q[(i + 1) % 3] - q[i]
                out = np.maximum(out, ((gx - a[0]) * d[1] - (gy - a[1]) * d[0]) / max(np.hypot(*d), 1e-9))
            best = out < near[y0:y1, x0:x1]
            near[y0:y1, x0:x1][best] = out[best]
            faces[y0:y1, x0:x1][best] = f
    covered = near <= ISLAND_PAD
    faces[~covered] = -1

    # Where each texel is on the part, past the faces' edges too.
    flat = np.stack(np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5), 2)
    flat = (flat - ISLAND_PAD) / TEXELS + low
    local, normals = np.zeros((h, w, 3)), np.zeros((h, w, 3))
    rest, rest_normals = np.zeros((h, w, 3)), np.zeros((h, w, 3))
    roles, shown, edge = np.zeros((h, w), int), np.zeros((h, w), int), np.full((h, w), np.inf)
    for f, (axes, offset) in island.items():
        rows, cols = np.nonzero(faces == f) if len(island) > 1 else np.nonzero(covered)
        if not len(rows):
            continue
        n, anchor = surface.normals[f], surface.points[surface.mesh.polygons[f].vertices[0]]
        q = flat[rows, cols]
        local[rows, cols] = anchor + (q - (axes @ anchor + offset)) @ axes
        normals[rows, cols] = n
        # The same spots on the part before its damage: the map that takes the face's corners back.
        ring = list(surface.mesh.polygons[f].vertices)
        corners = np.column_stack([surface.points[ring] @ axes.T + offset, np.ones(len(ring))])
        back = np.linalg.lstsq(corners, surface.rest[ring], rcond=1e-6)[0]
        rest[rows, cols] = np.column_stack([q, np.ones(len(q))]) @ back
        rest_normals[rows, cols] = surface.rest_normals[f]
        roles[rows, cols], shown[rows, cols] = surface.roles[f], surface.shown[f]
        for a, b in outer_edges(surface, f):
            a2, b2 = axes @ surface.points[a] + offset, axes @ surface.points[b] + offset
            run = b2 - a2
            s = np.clip((q - a2) @ run / (run @ run), 0, 1)
            edge[rows, cols] = np.minimum(edge[rows, cols], np.linalg.norm(q - a2 - s[:, None] * run, axis=1))

    world = local[covered] + surface.origin
    t = Texels(rest[covered], rest_normals[covered], roles[covered], shown[covered], world, normals[covered][:, 2])
    PAINTERS[surface.kind](t)
    weather(t)
    if surface.kind in SPRAYERS:
        SPRAYERS[surface.kind](t)
    # Light along the edges, where they are not worn or caked.
    light = np.array([EDGE_LIGHT.get(role, 0.0) for role in ROLES])[t.shown]
    kept = ramp(noise(world, WEAR[0], WEAR[2]), -0.3, 0.3)
    t.lighten(np.clip(EDGE_WIDTH + 0.5 - edge[covered] * TEXELS, 0, 1) * kept, light)
    closed = contact(local + surface.origin, normals, near <= 0, faces, tree, rays)
    t.darken(np.clip(closed[covered], 0, 1), CONTACT_DARK)
    paint = np.ones((h, w), np.float32)
    paint[covered] = t.paint
    return paint, covered


def write_gray_png(path, rows):
    """8 bit grayscale PNG with nothing in it about color."""

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    h, w = rows.shape
    lines = np.concatenate([np.zeros((h, 1), np.uint8), rows], 1).tobytes()
    header = struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(lines, 9)) + chunk(b"IEND", b"")
    )


def detail_model(path):
    """Unwrap every mesh on a second UV set, paint its detail to path, and declare it."""
    # The surfaces of the whole model, to cast rays at. Parts sharing a mesh share their paint.
    points, polygons, surfaces = [], [], {}
    for obj in bpy.context.scene.objects:
        offset = len(points)
        points += [v.co + obj.location for v in obj.data.vertices]
        polygons += [[v + offset for v in p.vertices] for p in obj.data.polygons]
        if obj.data.name not in surfaces:
            surfaces[obj.data.name] = Surface(obj)
    tree = BVHTree.FromPolygons(points, polygons)
    spread = (np.arange(CONTACT_RAYS) + 0.5) / CONTACT_RAYS
    turns = np.arange(CONTACT_RAYS) * math.pi * (3 - math.sqrt(5))
    rays = np.stack([np.sqrt(spread) * np.cos(turns), np.sqrt(spread) * np.sin(turns), np.sqrt(1 - spread)], 1)

    islands = []
    for surface in surfaces.values():
        skip = hidden_faces(surface, tree, rays)
        for p in surface.mesh.polygons:
            role, shown = ROLES[surface.roles[p.index]], ROLES[surface.shown[p.index]]
            if no_detail(surface.kind, role, shown, Vector(surface.rest[list(p.vertices)].mean(0))):
                skip.add(p.index)
        islands += make_islands(surface, skip)

    width, height = DETAIL_SIZE
    sizes = [tuple(int(v) for v in np.ceil((hi - lo) * TEXELS) + 2 * ISLAND_PAD) for _, _, lo, hi in islands]
    patch = 4 * ISLAND_PAD
    places = pack([*sizes, (patch, patch)], width, height)

    sheet = np.ones((height, width), np.float32)  # row 0 at the bottom, as UVs run
    px, py, _ = places.pop()
    neutral = ((px + patch / 2) / width, (py + patch / 2) / height)
    layers = {}
    for name, surface in surfaces.items():
        layer = surface.mesh.uv_layers.new(name="Detail", do_init=False)
        layers[name] = layer.uv
        for corner in range(len(surface.mesh.loops)):
            layers[name][corner].vector = neutral
        surface.mesh.uv_layers.active_index = 0
    for (surface, island, low, high), (x, y, turned) in zip(islands, places, strict=True):
        paint, covered = paint_island_of_faces(surface, island, low, high, tree, rays)
        h = paint.shape[0]
        if turned:  # a quarter turn: up the island runs left on the sheet
            paint, covered = paint.T[:, ::-1], covered.T[:, ::-1]
        sheet[y : y + paint.shape[0], x : x + paint.shape[1]][covered] = paint[covered]
        for f, (axes, offset) in island.items():
            p = surface.mesh.polygons[f]
            for corner, v in zip(p.loop_indices, p.vertices, strict=True):
                u, r = (axes @ surface.points[v] + offset - low) * TEXELS + ISLAND_PAD
                if turned:
                    u, r = h - r, u
                layers[surface.name][corner].vector = ((x + u) / width, (y + r) / height)

    write_gray_png(path, np.clip(np.round(sheet[::-1] * 128), 0, 255).astype(np.uint8))
    bpy.data.materials["Palette"]["detail"] = path.name
    used = sum(w * h for w, h in sizes) / (width * height)
    print(f"Detail: {len(islands)} islands on {used:.0%} of {width} x {height} at {TEXELS:g} texels a meter")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blend", type=Path, help="also save the built scene here")
    args = parser.parse_args()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    build_lot()
    build_canopy()
    build_forecourt()
    build_shop()
    build_street_furniture()
    build_sign()
    build_car()
    build_debris()
    color_model()
    detail_model(Path(__file__).resolve().with_name(DETAIL_FILE))

    out = Path(__file__).resolve().with_name("model.glb")
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_extras=True)
    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))


if __name__ == "__main__":
    main()
