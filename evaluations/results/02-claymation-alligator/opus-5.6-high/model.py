# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.2.*"]
# ///
"""Claymation alligator, built from an empty scene and exported to model.glb.

The skin (head, torso, tail, legs, toes) is one distance field of clay-like blobs pressed
together, meshed as a half and mirrored, so it is a single closed surface. Eyes, teeth, and
scutes are their own objects pushed into it.

Dimensions are in design units (the alligator is about 7.6 long) and SCALE turns them into
meters. Blender axes: the alligator faces -Y, its left is +X, up is +Z, the ground is z = 0.
Lists marked "half" describe the +X side and are mirrored.

Each face carries its role in the integer face attribute "role", an index into ROLES. After the
parts are built, paint() turns roles into color: one material whose base color is a palette, a
column for each role and a row for each scheme, with every face's UVs on its role's swatch.

paint_detail() then unwraps the faces onto a second UV set and paints the handmade clay surface into
model-detail.png, a grayscale texture a renderer multiplies the base color by twice.
"""

import argparse
import functools
import heapq
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from statistics import NormalDist

import bpy  # first: it makes bmesh and mathutils importable
import bmesh
import numpy as np
from mathutils import Matrix, kdtree

HERE = Path(__file__).resolve().parent

# ---------------------------------------------------------------- roles
ROLES = [
    "skin",  # main green body
    "belly",  # cream lower jaw, throat, belly, underside of the tail
    "spot",  # dark green round patches on the flanks
    "scute",  # dark green bumps along the back
    "eye_white",  # cream eyeball
    "iris",  # dark brown iris
    "pupil",  # darker middle of the iris
    "eye_highlight",  # white glint on the iris
    "tooth",  # off-white teeth
]
ROLE = {name: i for i, name in enumerate(ROLES)}

# ---------------------------------------------------------------- colors
# sRGB, as a fully lit face shows them; the first scheme is the one the model shows
SCHEMES = {
    "clay": {  # sampled from the lit faces of references/claymation-alligator.png
        "skin": "#9fa245",
        "belly": "#dab169",
        "spot": "#746f36",
        "scute": "#7a7b36",
        "eye_white": "#f0cfa0",
        "iris": "#3a1b0a",
        "pupil": "#1e0c04",
        "eye_highlight": "#fffaf4",
        "tooth": "#eecda5",
    },
}
ROUGHNESS = 0.8

# ---------------------------------------------------------------- size and density
SCALE = 0.131  # meters per design unit, for a length of 1 m
VOXEL = 0.03  # sampling of the skin, in design units
# edge lengths of the skin's triangles, in design units
EDGE_RANGE = (0.034, 0.12)
EDGE_BEND = 0.27  # radians of bend allowed along one edge
EDGE_AT_COLOR = 0.04  # where two colors meet
EDGE_GRADING = 0.35
GROUND_BLEND = 0.05

# ---------------------------------------------------------------- torso and tail
# y, top z, bottom z, half width
TORSO = np.array([
    (-2.30, 1.75, 1.12, 0.52),
    (-2.05, 1.95, 0.80, 0.76),
    (-1.70, 2.12, 0.46, 0.84),
    (-1.30, 2.24, 0.25, 0.92),
    (-0.80, 2.31, 0.13, 1.14),
    (-0.20, 2.32, 0.09, 1.32),
    (0.40, 2.25, 0.12, 1.25),
    (1.00, 2.06, 0.21, 1.04),
    (1.50, 1.85, 0.29, 0.90),
    (2.00, 1.63, 0.36, 0.74),
    (2.60, 1.41, 0.47, 0.57),
    (3.20, 1.28, 0.65, 0.41),
    (3.60, 1.24, 0.83, 0.28),
    (3.90, 1.23, 0.96, 0.15),
])
CHEST_BALL = ((0, -2.0, 1.35), (0.70, 0.50, 0.55))
TAIL_TIP = ((0, 3.83, 1.095), 0.145)

# ---------------------------------------------------------------- legs (half)
# joints: (x, y, z, radius)
FRONT_LEG = [(0.78, -1.27, 0.98, 0.39), (0.99, -1.47, 0.36, 0.32)]
FRONT_PAD = ((1.00, -1.63, 0.17), (0.33, 0.37, 0.27))
FRONT_TOES = [((0.76, -1.84, 0.18), -8), ((1.04, -1.88, 0.18), 10), ((1.27, -1.72, 0.18), 35)]
HIND_LEG = [(1.00, 0.72, 0.94, 0.47), (1.21, 0.78, 0.36, 0.34)]
HIND_PAD = ((1.28, 0.76, 0.17), (0.38, 0.37, 0.26))
HIND_TOES = [((1.36, 0.43, 0.18), 32), ((1.55, 0.65, 0.18), 58), ((1.53, 0.93, 0.18), 85)]
TOE_SIZE = (0.155, 0.29, 0.20)  # half width, half length, half height
LEG_BLEND = 0.045
TOE_BLEND = 0.045

# ---------------------------------------------------------------- head
CRANIUM = ((0, -1.68, 2.04), (1.20, 0.76, 0.82))
CHEEK = ((0.84, -1.88, 2.06), (0.42, 0.50, 0.50))  # half
EYE_MOUND = ((0.50, -1.77, 2.65), (0.445, 0.53, 0.53))  # half
SNOUT_TIP = ((0, -3.14, 2.06), (0.98, 0.56, 0.49))
SNOUT_BRIDGE = ((0, -2.55, 2.06), (1.10, 0.95, 0.41))
NOSTRIL_BUMP = ((0.35, -3.22, 2.20), (0.36, 0.36, 0.34))  # half
NOSTRIL = ((0.32, -3.52, 2.35), (0.05, 0.12, 0.09), -20)  # half; radii, roll degrees
JAW = ((0, -2.20, 1.76), (1.15, 1.25, 0.61))
# mouth line height along the head, y then z
MOUTH = np.array([(-3.80, 1.83), (-3.50, 1.81), (-3.10, 1.81), (-2.80, 1.88), (-2.43, 2.08), (-2.10, 2.32)])
MOUTH_CORNER_Y = -2.46
LIP_ROUND = 0.20
LIP_GROOVE = 0.05
LIP_EDGE = 0.035  # how far under the lip, out of sight, the cream reaches
HEAD_BLEND = 0.04

# ---------------------------------------------------------------- color edges on the skin
# height of the edge between green and cream along the body, y then z; the mouth line ahead of it
BELLY_LINE = np.array([
    (-2.40, 2.10), (-2.25, 1.90), (-2.05, 1.70), (-1.75, 1.46), (-1.40, 1.10), (-1.00, 0.85),
    (-0.50, 0.80), (0.20, 0.76), (1.00, 0.74), (1.80, 0.72), (2.40, 0.72), (3.00, 0.80), (3.40, 0.87), (3.70, 0.90),
])
# half width of the cream on the chest between the front legs, y then x
CHEST_WIDTH = np.array([(-2.30, 1.10), (-1.90, 0.94), (-1.65, 0.78), (-1.45, 0.72), (-1.15, 0.85), (-0.80, 1.60)])
SPOTS = [(-0.20, 1.67, 0.255), (-0.65, 1.38, 0.165), (-0.20, 1.18, 0.12)]  # both sides; y, z, radius

# ---------------------------------------------------------------- eyes (half)
EYE_CENTER = (0.49, -2.00, 2.60)
EYE_RADIUS = 0.37
EYE_GAZE = (-8, 10)  # degrees: outward, up
IRIS_ANGLE = 30  # half angle of the iris as seen from the eye's center
IRIS_BULGE = 0.03
PUPIL_RINGS = 2  # of the iris's 6 rings of faces, the ones in the middle that are pupil
LID_FACING = (28, 4)  # degrees outward and up that the lid's opening faces
LID_OFFSET = 0.02  # how far ahead of the eye's center the lid ends
LID_ROUND = 0.07
SOCKET = 0.02  # how far inside the eyeball the socket's wall is
SOCKET_DEPTH = 0.15  # how far behind the lid's opening the socket reaches
SOCKET_ROUND = 0.07
GLINT = ((-0.075, 0.115), 0.033)  # offset right and up on the iris, radius

# ---------------------------------------------------------------- teeth (half)
TOOTH = ((0.50, -3.29, 1.90), 0.10, 0.29)  # root, radius, length

# ---------------------------------------------------------------- scutes: y, x of the row, half length
SCUTES = [
    (-0.90, 0.48, 0.205), (-0.42, 0.53, 0.24), (0.10, 0.54, 0.25), (0.61, 0.51, 0.24), (1.08, 0.45, 0.22),
    (1.51, 0.41, 0.195), (1.89, 0.35, 0.18), (2.25, 0.29, 0.165), (2.58, 0.24, 0.145), (2.88, 0.195, 0.13),
    (3.15, 0.15, 0.11),
]
SCUTE_MIDDLE = (-0.98, 0.16)  # one more on the midline behind the head: y, half length
SCUTE_WIDTH = 0.80  # of the half length
SCUTE_HEIGHT = 0.92


# ---------------------------------------------------------------- surface detail
# Sizes are in meters and strengths are the part of the color a mark takes away or adds.
DETAIL_FILE = "model-detail.png"
TEXELS_PER_METER = 1600
TEXTURE_SIZES = [(1024, 1024), (2048, 1024), (2048, 2048), (4096, 2048), (4096, 4096)]  # the smallest that fits
DOME_BEND = 105  # the same for the scutes, eyes, and teeth, so each stays whole
PAD = 4  # texels painted past each island's edge
CHART_BEND = 70  # degrees an island's faces may turn from its middle direction
SMOOTH_ROLES = ("iris", "pupil", "eye_highlight")  # glossy, so they take no detail

# grooves the fingers leave, running along the clay like a fingerprint
GROOVE_SEED = 11
GROOVE_SPACING = 0.0030
GROOVE_LENGTH = 0.012
GROOVE_DARK, GROOVE_LIGHT = 0.16, 0.10
GROOVE_RELIEF = 0.11  # lighter on the side of a ridge that faces up, darker on the other
LEG_GROOVES = 1.4  # the legs are rougher, all in rings with no strokes across
# strokes laid over those at another angle, in patches the size of a thumb
STROKE_SEED = 18
STROKE_SIZE = 0.06
STROKE_TURN = 32  # degrees across the grooves under it
STROKE_SHARE = 0.35  # of the surface
# the grain of the clay: small lumps and pits, lit from above the same way
GRAIN_SEED = 12
GRAIN_SIZE = 0.0046
GRAIN = 0.10
# where the thumb pressed lighter, the grooves are fainter
PRESS_SEED = 13
PRESS_SIZE = 0.07
PRESS_FAINTEST = 0.45
# the way the grooves wander from the way the part was smoothed
SWIRL_SEED = 14
SWIRL_SIZE = 0.19
SWIRL_TURN = 38  # degrees
# short deep nicks along the grooves, and raised flecks that catch the light
NICK_SEED = 15
NICK_SPACING = 0.0048
NICK_LENGTH = 0.012
NICK_DARK, FLECK_LIGHT = 0.26, 0.20
# long thin creases where the clay folded, with a raised lip
CREASE_SEED = 16
CREASE_SIZE = 0.13
CREASE_WIDTH = 0.0013
CREASE_DARK, CREASE_LIGHT = 0.36, 0.16
# lighter and darker patches
MOTTLE_SEED = 17
MOTTLE_SIZE = 0.055
MOTTLE = 0.06
# the pressed joins: where legs meet the body, under scutes, around eyes and teeth, in the smile
JOIN_WIDTH = 0.0030
JOIN_DARK = 0.45
JOIN_SOFT_WIDTH = 0.011
JOIN_SOFT_DARK = 0.14
JOIN_CLEAN = 0.5  # of those widths on eyes and teeth, which are smoother
# worn tops of the scutes
CREST_LIGHT = 0.16
# the fold at the corners of the smile, and the shade inside the nostrils
SMILE_FOLD_WIDTH = 0.0045
SMILE_FOLD_DARK = 0.78
NOSTRIL_DARK = 0.55
# the thin line where one color of clay was laid into another
INLAY_WIDTH = 0.0016
INLAY_DARK = 0.22
# pressed lines across the chest, and the seam down the back of the head
CHEST_LINES = [0.42, 0.66, 0.93]  # heights in design units
CHEST_LINE_WIDTH = 0.0020
CHEST_LINE_DARK = 0.28
HEAD_SEAM_WIDTH = 0.0017
HEAD_SEAM_DARK = 0.38

# how strongly each role takes the grooves, nicks, and creases, and how strongly the grain
ROLE_GROOVES = {"skin": 1.0, "belly": 0.32, "spot": 0.7, "scute": 0.75, "eye_white": 0.12, "tooth": 0.0}
ROLE_GRAIN = {"skin": 0.7, "belly": 0.36, "spot": 1.5, "scute": 1.3, "eye_white": 0.12, "tooth": 0.12}


# ================================================================ distance fields
def spline(knots, t):
    """Natural cubic spline through (t, value) knots, held flat past both ends."""
    x, y = knots[:, 0], knots[:, 1]
    n, h = len(x), np.diff(x)
    a, b = np.eye(n), np.zeros(n)
    for i in range(1, n - 1):
        a[i, i - 1 : i + 2] = h[i - 1], 2 * (h[i - 1] + h[i]), h[i]
        b[i] = 6 * ((y[i + 1] - y[i]) / h[i] - (y[i] - y[i - 1]) / h[i - 1])
    m = np.linalg.solve(a, b)
    t = np.clip(t, x[0], x[-1])
    i = np.clip(np.searchsorted(x, t) - 1, 0, n - 2)
    u, v, w = x[i + 1] - t, t - x[i], h[i]
    return (m[i] * u**3 + m[i + 1] * v**3) / (6 * w) + (y[i] / w - m[i] * w / 6) * u + (y[i + 1] / w - m[i + 1] * w / 6) * v


def smin(a, b, k):
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.minimum(a, b) - h * h * k * 0.25


def smax(a, b, k):
    return -smin(-a, -b, k)


def smoothstep(a, b, t):
    t = np.clip((t - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


def ellipsoid(p, center, radii, turn=0, roll=0):
    """turn is about +Z from facing -Y toward +X, roll about the facing axis, in degrees."""
    q = p - np.array(center)
    if turn:
        c, s = np.cos(np.radians(turn)), np.sin(np.radians(turn))
        q = np.stack([c * q[..., 0] + s * q[..., 1], -s * q[..., 0] + c * q[..., 1], q[..., 2]], -1)
    if roll:
        c, s = np.cos(np.radians(roll)), np.sin(np.radians(roll))
        q = np.stack([c * q[..., 0] + s * q[..., 2], q[..., 1], -s * q[..., 0] + c * q[..., 2]], -1)
    r = np.array(radii)
    k0 = np.linalg.norm(q / r, axis=-1)
    k1 = np.linalg.norm(q / r**2, axis=-1)
    return np.where(k1 > 1e-6, k0 * (k0 - 1) / np.maximum(k1, 1e-6), -r.min())


def round_cone(p, a, b):
    a, b = np.array(a), np.array(b)
    ab = b[:3] - a[:3]
    t = np.clip((p - a[:3]) @ ab / (ab @ ab), 0, 1)
    return np.linalg.norm(p - a[:3] - t[..., None] * ab, axis=-1) - (a[3] + t * (b[3] - a[3]))


def direction(outward, up):
    o, u = np.radians(outward), np.radians(up)
    return np.array([np.sin(o) * np.cos(u), -np.cos(o) * np.cos(u), np.sin(u)])


def torso(p):
    y = p[..., 1]
    top, bottom, w = (spline(TORSO[:, [0, i]], y) for i in (1, 2, 3))
    c, h = (top + bottom) / 2, (top - bottom) / 2
    x, z = p[..., 0], p[..., 2] - c
    k0 = np.sqrt((x / w) ** 2 + (z / h) ** 2)
    k1 = np.sqrt((x / w**2) ** 2 + (z / h**2) ** 2)
    d = np.where(k1 > 1e-6, k0 * (k0 - 1) / np.maximum(k1, 1e-6), -np.minimum(w, h))
    d = smax(d, y - TORSO[-1, 0], 0.25)
    d = smax(d, TORSO[0, 0] - y, 0.3)
    d = smin(d, ellipsoid(p, *CHEST_BALL), 0.3)
    return smin(d, np.linalg.norm(p - np.array(TAIL_TIP[0]), axis=-1) - TAIL_TIP[1], 0.12)


def leg(p, joints, pad, toes):
    d = round_cone(p, *joints)
    d = smin(d, ellipsoid(p, *pad), 0.18)
    t = np.full(p.shape[:-1], 9.0)
    for center, turn in toes:
        t = smin(t, ellipsoid(p, center, TOE_SIZE, turn), 0.025)
    return smin(d, t, TOE_BLEND)


def legs(p):
    return np.minimum(leg(p, FRONT_LEG, FRONT_PAD, FRONT_TOES), leg(p, HIND_LEG, HIND_PAD, HIND_TOES))


def jaws(p):
    """The snout above the mouth line and the jaw below it, before they join the skull."""
    z = p[..., 2]
    mouth = spline(MOUTH, p[..., 1])
    snout = smin(ellipsoid(p, *SNOUT_TIP), ellipsoid(p, *SNOUT_BRIDGE), 0.25)
    snout = smin(snout, ellipsoid(p, *NOSTRIL_BUMP), 0.18)
    snout = smax(snout, mouth - z, LIP_ROUND)
    return snout, smax(ellipsoid(p, *JAW), z - mouth - 0.05, 0.05)


def head(p):
    skull = smin(ellipsoid(p, *CRANIUM), ellipsoid(p, *CHEEK), 0.25)
    snout, jaw = jaws(p)
    upper = smin(snout, skull, 0.30)

    lid = (p - np.array(EYE_CENTER)) @ direction(*LID_FACING) - LID_OFFSET
    upper = smin(upper, smax(ellipsoid(p, *EYE_MOUND), lid, LID_ROUND), 0.16)

    lower = smin(jaw, skull, 0.22)
    d = smin(upper, lower, 0.02)
    # press the smile's corner in, where the snout and jaw have already run together
    y, z = p[..., 1], p[..., 2]
    along = np.exp(-(((y - MOUTH_CORNER_Y) / 0.16) ** 2))
    d = d + LIP_GROOVE * along * np.exp(-(((z - spline(MOUTH, y)) / 0.06) ** 2))
    # clear the skin from in front of the eye, so the whole opening of the lid shows eyeball
    ball = np.linalg.norm(p - np.array(EYE_CENTER), axis=-1) - (EYE_RADIUS - SOCKET)
    d = smax(d, -smax(ball, -lid - SOCKET_DEPTH, 0.15), SOCKET_ROUND)
    center, radii, roll = NOSTRIL
    return smax(d, -ellipsoid(p, center, radii, 0, roll), 0.06)


def skin(p):
    """The whole skin, for the +X half: p is folded across the midline."""
    p = np.concatenate([np.abs(p[..., :1]), p[..., 1:]], -1)
    d = smin(torso(p), legs(p), LEG_BLEND)
    d = smin(d, head(p), HEAD_BLEND)
    return smax(d, -p[..., 2], GROUND_BLEND)


def gradient(field, p, e=0.004):
    return np.stack([(field(p + e * a) - field(p - e * a)) / (2 * e) for a in np.eye(3)], -1)


def project(p, steps=4):
    """Move points onto the skin's surface."""
    for _ in range(steps):
        g = gradient(skin, p)
        p = p - np.clip(skin(p), -0.05, 0.05)[:, None] * g / np.maximum((g * g).sum(-1), 0.2)[:, None]
    return p


def belly_edge(p):
    """Negative on the cream of the jaw, throat, belly, and tail."""
    y, z = p[..., 1], p[..., 2]
    start = BELLY_LINE[0, 0]
    line = np.where(y < start, spline(MOUTH, y), spline(BELLY_LINE, y))
    q = np.concatenate([np.abs(p[..., :1]), p[..., 1:]], -1)
    # along the lips the edge is just under the lip, in the crease, then it eases onto the line at the corner
    snout, jaw = jaws(q)
    corner = smoothstep(MOUTH_CORNER_Y - 0.40, MOUTH_CORNER_Y + 0.05, y)
    d = (1 - corner) * (jaw - snout - LIP_EDGE) + corner * (z - line)
    face, trunk = head(q), torso(q)
    chest = np.minimum(q[..., 0] - spline(CHEST_WIDTH, y), 4 * (face - 0.03))
    d = np.maximum(np.maximum(d, np.minimum(trunk, face) - legs(q)), chest)
    return np.maximum(d, y - BELLY_LINE[-1, 0])


@functools.cache
def on_flank(y, z):
    """The point on the +X flank at this y and z."""
    x = np.linspace(0, 2, 2001)
    d = torso(np.stack([x, np.full_like(x, y), np.full_like(x, z)], -1))
    return np.array([x[np.argmax(d > 0)], y, z])


def spots_edge(p):
    """Negative inside the flank spots."""
    q = np.concatenate([np.abs(p[..., :1]), p[..., 1:]], -1)
    return np.min([np.linalg.norm(q - on_flank(y, z), axis=-1) - r for y, z, r in SPOTS], axis=0)


# ================================================================ meshing
def surface_net(field, low, high, step):
    """Quads through the zero surface of a field sampled on a grid."""
    n = np.ceil((np.array(high) - low) / step).astype(int) + 1
    axes = [low[i] + step * np.arange(n[i]) for i in range(3)]
    v = np.empty(n, np.float32)
    for i, x in enumerate(axes[0]):
        v[i] = field(np.stack(np.meshgrid([x], axes[1], axes[2], indexing="ij"), -1))[0]
    # where only opposite corners of a grid square are inside, the surface would pinch: join them
    for _ in range(10):
        pinched = False
        for axis in range(3):
            w = np.moveaxis(v, axis, 0)
            a, b, c, d = w[:, :-1, :-1], w[:, 1:, 1:], w[:, 1:, :-1], w[:, :-1, 1:]
            i, j = (a < 0) & (b < 0) & (c >= 0) & (d >= 0), (a >= 0) & (b >= 0) & (c < 0) & (d < 0)
            c[i & (c <= d)] = -1e-4
            d[i & (c >= 0) & (d >= 0)] = -1e-4
            a[j & (a <= b)] = -1e-4
            b[j & (a >= 0) & (b >= 0)] = -1e-4
            pinched |= i.any() or j.any()
        if not pinched:
            break
    inside = v < 0
    corners = [(i, j, k) for i in (0, 1) for j in (0, 1) for k in (0, 1)]
    cut = lambda a, c: a[c[0] : n[0] - 1 + c[0], c[1] : n[1] - 1 + c[1], c[2] : n[2] - 1 + c[2]]
    count = sum(cut(inside, c).astype(int) for c in corners)
    cells = np.argwhere((count > 0) & (count < 8))
    index = np.full(n - 1, -1)
    index[tuple(cells.T)] = np.arange(len(cells))
    total, hits = np.zeros((len(cells), 3)), np.zeros(len(cells))
    for a in corners:
        for axis in range(3):
            if a[axis]:
                continue
            b = tuple(1 if i == axis else a[i] for i in range(3))
            va, vb = v[tuple((cells + a).T)], v[tuple((cells + b).T)]
            on = (va < 0) != (vb < 0)
            t = np.where(on, va / np.where(on, va - vb, 1), 0)
            total += on[:, None] * (np.array(a) + t[:, None] * np.eye(3)[axis])
            hits += on
    points = np.array(low) + step * (cells + total / hits[:, None])
    quads = []
    for axis in range(3):
        u, w = (axis + 1) % 3, (axis + 2) % 3
        a = np.moveaxis(inside, axis, 0)
        edges = np.argwhere(a[:-1] != a[1:])
        flip = a[tuple(edges.T)]
        e = np.empty_like(edges)
        e[:, axis], rest = edges[:, 0], [i for i in range(3) if i != axis]
        e[:, rest[0]], e[:, rest[1]] = edges[:, 1], edges[:, 2]
        keep = (e[:, u] > 0) & (e[:, w] > 0) & (e[:, u] < n[u] - 1) & (e[:, w] < n[w] - 1)
        e, flip = e[keep], flip[keep]
        du, dw = np.eye(3, dtype=int)[u], np.eye(3, dtype=int)[w]
        q = np.stack([index[tuple((e - o).T)] for o in (du + dw, dw, 0 * du, du)], -1)
        q[~flip] = q[~flip][:, ::-1]
        quads.append(q)
    return points, np.concatenate(quads)


def cut_edge(points, faces, roles, field, inside_role, only_role):
    """Cut triangles along a field's zero line, on the skin, and give the inside its role."""
    f = field(points)
    # pull vertices that are nearly on the line onto it, so no slivers are cut
    e = np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]])
    length = np.linalg.norm(points[e[:, 0]] - points[e[:, 1]], axis=1)
    shortest = np.full(len(points), np.inf)
    np.minimum.at(shortest, e.ravel(), np.repeat(length, 2))
    near = np.abs(f) < 0.33 * shortest
    near &= np.abs(points[:, 0]) > 1e-6
    p = points[near]
    for _ in range(4):
        g = gradient(field, p)
        normal = gradient(skin, p)
        normal /= np.maximum(np.linalg.norm(normal, axis=1), 1e-6)[:, None]
        g -= (g * normal).sum(1)[:, None] * normal
        step = field(p)[:, None] * g / np.maximum((g * g).sum(1), 0.15)[:, None]
        p = project(p - step, 1)
    good = (np.abs(field(p)) < 0.01) & (np.linalg.norm(p - points[near], axis=1) < 0.45 * shortest[near])
    original, points = points, points.copy()
    ids = np.flatnonzero(near)[good]
    points[ids] = p[good]
    normal_of = lambda q: np.cross(q[faces[:, 1]] - q[faces[:, 0]], q[faces[:, 2]] - q[faces[:, 0]])
    before = normal_of(original)
    for _ in range(4):  # put back any vertex whose move folded a triangle
        after = normal_of(points)
        kept = (before * after).sum(1) > 0.6 * np.linalg.norm(before, axis=1) * np.linalg.norm(after, axis=1)
        ids = np.setdiff1d(ids, faces[~kept].ravel())
        moved = points
        points = original.copy()
        points[ids] = moved[ids]
    f = field(points)
    f[ids] = 0
    f[np.abs(f) < 1e-5] = 0
    sign = np.sign(f).astype(int)

    new_points, new_faces, new_roles, made = [], [], [], {}

    def crossing(a, b):
        key = (min(a, b), max(a, b))
        if key not in made:
            a, b = key
            t = f[a] / (f[a] - f[b])
            made[key] = len(points) + len(new_points)
            new_points.append(points[a] + t * (points[b] - points[a]))
        return made[key]

    for tri, role in zip(faces.tolist(), roles.tolist()):
        s = [sign[i] for i in tri]
        if role != only_role or not (min(s) < 0 < max(s)):
            new_faces.append(tri)
            new_roles.append(inside_role if role == only_role and sum(s) < 0 else role)
            continue
        zero = s.index(0) if 0 in s else None
        if zero is not None:
            a, b, c = tri[zero], tri[(zero + 1) % 3], tri[(zero + 2) % 3]
            m = crossing(b, c)
            parts = [((a, b, m), sign[b]), ((a, m, c), sign[c])]
        else:
            lone = next(i for i in range(3) if s[i] != s[(i + 1) % 3] and s[i] != s[(i + 2) % 3])
            a, b, c = tri[lone], tri[(lone + 1) % 3], tri[(lone + 2) % 3]
            m, n = crossing(a, b), crossing(a, c)
            parts = [((a, m, n), sign[a]), ((m, b, c), sign[b]), ((m, c, n), sign[b])]
        for part, side in parts:
            new_faces.append(list(part))
            new_roles.append(inside_role if side < 0 else role)
    if new_points:
        points = np.concatenate([points, np.array(new_points)])
    return points, np.array(new_faces), np.array(new_roles)


# ================================================================ remeshing
def target_sizes(points, faces):
    """Edge length wanted at each vertex: short where the skin bends, long where it is broad."""
    normals = gradient(skin, points)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    e = np.unique(np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1), axis=0)
    length = np.linalg.norm(points[e[:, 0]] - points[e[:, 1]], axis=1)
    bend = np.linalg.norm(normals[e[:, 0]] - normals[e[:, 1]], axis=1) / np.maximum(length, VOXEL / 3)
    worst = np.zeros(len(points))
    np.maximum.at(worst, e[:, 0], bend)
    np.maximum.at(worst, e[:, 1], bend)
    size = np.clip(EDGE_BEND / np.maximum(worst, 1e-6), *EDGE_RANGE)
    line = np.minimum(np.abs(belly_edge(points)), np.abs(spots_edge(points)))
    size = np.minimum(size, EDGE_AT_COLOR + 0.7 * line)
    for _ in range(12):  # let the size change gradually
        a, b = size[e[:, 0]] + EDGE_GRADING * length, size[e[:, 1]] + EDGE_GRADING * length
        np.minimum.at(size, e[:, 1], a)
        np.minimum.at(size, e[:, 0], b)
    return size


def remesh(points, faces, rounds=9):
    """Even triangles of the wanted sizes on the skin. The open edge stays at x = 0."""
    wanted = target_sizes(points, faces)
    tree = kdtree.KDTree(len(points))
    for i, p in enumerate(points.tolist()):
        tree.insert(p, i)
    tree.balance()
    size_at = lambda co: wanted[tree.find(co)[1]]

    bm = bmesh.new()
    size = bm.verts.layers.float.new("size")
    verts = [bm.verts.new(p) for p in points.tolist()]
    for f in faces.tolist():
        bm.faces.new([verts[i] for i in f])
    for v, s in zip(verts, wanted.tolist()):
        v[size] = s

    def ratio(e):
        return e.calc_length() / (0.5 * (e.verts[0][size] + e.verts[1][size]))

    for turn in range(rounds):
        # split long edges
        long = [e for e in bm.edges if ratio(e) > 1.35]
        if long:
            bmesh.ops.subdivide_edges(bm, edges=long, cuts=1)
            bmesh.ops.triangulate(bm, faces=[f for f in bm.faces if len(f.verts) > 3])
        # collapse short edges, a set at a time in which none touch
        for _ in range(8 if turn < 3 else 3):
            short = sorted(((ratio(e), i) for i, e in enumerate(bm.edges)))
            bm.edges.ensure_lookup_table()
            busy, weld = set(), {}
            for r, i in short:
                if r > 0.72:
                    break
                e = bm.edges[i]
                a, b = e.verts
                if a.is_boundary and b.is_boundary and not e.is_boundary:
                    continue
                if a.is_boundary and not b.is_boundary:
                    a, b = b, a  # a moves onto b
                around_a = {x.other_vert(a) for x in a.link_edges}
                around_b = {x.other_vert(b) for x in b.link_edges}
                ring = around_a | around_b
                if ring & busy or len(around_a & around_b) != (1 if e.is_boundary else 2):
                    continue
                target = b.co if b.is_boundary and not a.is_boundary else (a.co + b.co) / 2
                if any((v.co - target).length > 1.5 * 0.5 * (v[size] + b[size]) for v in ring - {a, b}):
                    continue
                folds = False
                for v, other in ((a, b), (b, a)):
                    for f in v.link_faces:
                        if other in f.verts:
                            continue
                        c = [target if x is v else x.co for x in f.verts]
                        if (c[1] - c[0]).cross(c[2] - c[0]).dot(f.normal) <= 0.2 * f.calc_area():
                            folds = True
                if folds:
                    continue
                busy |= ring
                weld[a] = b
                b.co = target
            if not weld:
                break
            bmesh.ops.weld_verts(bm, targetmap=weld)
            bm.normal_update()
        # flip edges toward six neighbors at each vertex
        for _ in range(2):
            for e in list(bm.edges):
                if not e.is_valid or len(e.link_faces) != 2:
                    continue
                a, b = e.verts
                f, g = e.link_faces
                c = next(v for v in f.verts if v not in (a, b))
                d = next(v for v in g.verts if v not in (a, b))
                if c is d or bm.edges.get((c, d)) or f.normal.dot(g.normal) < 0.8:
                    continue
                off = [len(v.link_edges) - (4 if v.is_boundary else 6) for v in (a, b, c, d)]
                gain = sum(x * x for x in off) - sum((x + s) ** 2 for x, s in zip(off, (-1, -1, 1, 1)))
                if gain <= 0:
                    continue
                n1, n2 = (d.co - c.co).cross(a.co - c.co), (b.co - c.co).cross(d.co - c.co)
                if n1.dot(n2) <= 0 or min(n1.length, n2.length) < 0.25 * f.calc_area():
                    continue
                bmesh.utils.edge_rotate(e, True)
            bm.normal_update()
        # even out along the surface, then return to it
        for _ in range(3):
            bm.verts.index_update()
            p = np.array([v.co for v in bm.verts])
            seam = np.array([v.is_boundary for v in bm.verts])
            t = np.array([[v.index for v in f.verts] for f in bm.faces])
            corner = p[t]
            area = np.linalg.norm(np.cross(corner[:, 1] - corner[:, 0], corner[:, 2] - corner[:, 0]), axis=1)
            s = np.array([v[size] for v in bm.verts])
            weight = area / s[t].mean(1) ** 2
            total, mean = np.zeros(len(p)), np.zeros_like(p)
            for k in range(3):
                np.add.at(total, t[:, k], weight)
                np.add.at(mean, t[:, k], weight[:, None] * corner.mean(1))
            move = mean / total[:, None] - p
            n = gradient(skin, p)
            n /= np.linalg.norm(n, axis=1)[:, None]
            move -= (move * n).sum(1)[:, None] * n
            move[seam] = 0
            p = project(p + 0.6 * move, 2)
            p[seam, 0] = 0
            for v, co in zip(bm.verts, p.tolist()):
                v.co = co
        for v in bm.verts:
            v[size] = size_at(v.co)
        bm.normal_update()
    # flatten any triangles left folded over in a tight crease
    for _ in range(20):
        folded = {v for e in bm.edges if len(e.link_faces) == 2 and e.calc_face_angle(0) > 1.9 for v in e.verts}
        folded = [v for v in folded if not v.is_boundary]
        if not folded:
            break
        bmesh.ops.smooth_vert(bm, verts=folded, factor=0.5, use_axis_x=True, use_axis_y=True, use_axis_z=True)
    bm.verts.index_update()
    points = np.array([v.co for v in bm.verts])
    faces = np.array([[v.index for v in f.verts] for f in bm.faces])
    bm.free()
    return points, faces


def make_mesh(name, points, faces):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(np.asarray(points).tolist(), [], [tuple(map(int, f)) for f in faces])
    mesh.update()
    return mesh


def add_object(name, points, faces, roles, origin=(0, 0, 0)):
    """An object in meters with its origin at a point given in design units."""
    origin = np.array(origin, float)
    mesh = make_mesh(name, (np.asarray(points) - origin) * SCALE, faces)
    mesh.attributes.new("role", "INT", "FACE").data.foreach_set("value", np.asarray(roles, np.int32))
    mesh.shade_smooth()
    mesh.validate()
    obj = bpy.data.objects.new(name, mesh)
    obj.location = origin * SCALE
    bpy.context.scene.collection.objects.link(obj)
    return obj


# ================================================================ parts
def build_body():
    # half, with a layer of cells centered on the midline that is then flattened onto it
    low = (-1.5 * VOXEL, -4.0, -2 * VOXEL)
    points, quads = surface_net(skin, low, (2.1, 4.05, 3.4), VOXEL)
    points = project(points)
    middle = points[:, 0] < 0.5 * VOXEL
    points[middle, 0] = np.where(points[middle, 0] < -0.5 * VOXEL, -1, 0)
    quads = quads[(points[quads, 0] >= 0).all(1)]
    quads = quads[(points[quads, 0] > 0).any(1)]

    used, quads = np.unique(quads, return_inverse=True)
    quads = quads.reshape(-1, 4)
    faces = np.concatenate([quads[:, [0, 1, 2]], quads[:, [0, 2, 3]]])
    points, faces = remesh(points[used], faces)
    points[np.abs(points[:, 0]) < 1e-6, 0] = 0

    roles = np.full(len(faces), ROLE["skin"])
    points, faces, roles = cut_edge(points, faces, roles, belly_edge, ROLE["belly"], ROLE["skin"])
    points, faces, roles = cut_edge(points, faces, roles, spots_edge, ROLE["spot"], ROLE["skin"])

    # mirror, sharing the vertices on the midline
    other = np.arange(len(points)) + len(points)
    on_seam = np.abs(points[:, 0]) < 1e-6
    other[on_seam] = np.flatnonzero(on_seam)
    points = np.concatenate([points, points * (-1, 1, 1)])
    faces = np.concatenate([faces, other[faces][:, ::-1]])
    roles = np.concatenate([roles, roles])
    used, faces = np.unique(faces, return_inverse=True)
    return add_object("Body", points[used], faces.reshape(-1, 3), roles)


def lathe(rings, sides):
    """Close a stack of (radius, height) rings, radius 0 at an end being a pole. Up is +Z."""
    points, faces, rows = [], [], []
    for r, h in rings:
        if r < 1e-6:
            rows.append([len(points)] * sides)
            points.append((0, 0, h))
        else:
            rows.append(list(range(len(points), len(points) + sides)))
            points += [(r * np.cos(a), r * np.sin(a), h) for a in np.arange(sides) * 2 * np.pi / sides]
    bands = []
    for band, (a, b) in enumerate(zip(rows, rows[1:])):
        for i in range(sides):
            j = (i + 1) % sides
            face = list(dict.fromkeys([a[i], a[j], b[j], b[i]]))
            if len(face) > 2:
                faces.append(face)
                bands.append(band)
    return np.array(points, float), faces, np.array(bands)


def frame(outward, up):
    """Columns right, up, forward for something looking along a direction."""
    f = direction(outward, up)
    r = np.cross((0, 0, 1.0), f)
    r /= np.linalg.norm(r)
    return np.stack([r, np.cross(f, r), f], 1)


def build_eye(name, side):
    iris = np.radians(IRIS_ANGLE)
    angles = np.concatenate([np.linspace(np.pi, iris, 15), np.linspace(iris, 0, 7)[1:]])
    rings = []
    for a in angles:
        bulge = IRIS_BULGE * np.sqrt(max(0.0, 1 - (a / iris) ** 2)) if a < iris else 0
        r = EYE_RADIUS + bulge
        rings.append((r * np.sin(a) if 1e-6 < a < np.pi - 1e-6 else 0, r * np.cos(a)))
    points, faces, bands = lathe(rings, 40)
    roles = np.where(bands >= 14, ROLE["iris"], ROLE["eye_white"])
    roles[bands > bands.max() - PUPIL_RINGS] = ROLE["pupil"]

    # the glint is a small flat dome on the iris, up and to the same side on both eyes
    (gx, gy), gr = GLINT
    gz = np.sqrt((EYE_RADIUS + IRIS_BULGE) ** 2 - gx**2 - gy**2)
    glint, glint_faces, _ = lathe([(gr, -0.012), (gr * 0.85, 0.004), (gr * 0.45, 0.010), (0, 0.012)], 14)
    n = np.array([gx, gy, gz]) / np.linalg.norm([gx, gy, gz])
    r = np.cross((0, 1.0, 0), n)
    r /= np.linalg.norm(r)
    glint = glint @ np.stack([r, np.cross(n, r), n]) + n * (EYE_RADIUS + IRIS_BULGE * 0.8)
    faces = faces + [[i + len(points) for i in f] for f in glint_faces]
    roles = np.concatenate([roles, np.full(len(glint_faces), ROLE["eye_highlight"])])
    points = np.concatenate([points, glint])

    center = np.array(EYE_CENTER) * (side, 1, 1)
    points = points @ frame(EYE_GAZE[0] * side, EYE_GAZE[1]).T + center
    return add_object(name, points, faces, roles, origin=center)


def build_teeth():
    root, radius, length = TOOTH
    points, faces = [], []
    profile = [(np.cos(t) ** 0.75 * (1 - 0.1 * np.sin(t)), -np.sin(t)) for t in np.linspace(0, np.pi / 2, 8)[:-1]]
    rings = [(radius, 0.06)] + [(radius * r, length * h) for r, h in profile] + [(0, -length)]
    for side in (1, -1):
        p, f, _ = lathe(rings[::-1], 16)
        faces += [[i + len(points) for i in q] for q in f]
        points += (p + np.array(root) * (side, 1, 1)).tolist()
    return add_object("Teeth", points, faces, np.full(len(faces), ROLE["tooth"]))


@functools.cache
def scute_places():
    """Where each scute stands: its center on the skin, its axes as rows (across, along, out), its radii."""
    places = [(s * x, y, r) for y, x, r in SCUTES for s in (1, -1)] + [(0, SCUTE_MIDDLE[0], SCUTE_MIDDLE[1])]
    found = []
    for x, y, r in places:
        # find the skin above this spot and stand the dome on it
        p = np.array([[x, y, float(spline(TORSO[:, [0, 1]], np.array([y]))[0])]])
        for _ in range(12):
            p[:, 2] -= np.clip(torso(p), -0.05, 0.05)
        n = gradient(torso, p)[0]
        n /= np.linalg.norm(n)
        along = np.array([0, 1.0, 0]) - n[1] * n
        along /= np.linalg.norm(along)
        found.append((p[0], np.stack([np.cross(along, n), along, n]), np.array([r * SCUTE_WIDTH, r, r * SCUTE_HEIGHT])))
    return found


def build_scutes():
    all_points, all_faces = [], []
    for center, axes, radii in scute_places():
        rings = [(np.cos(t), np.sin(t)) for t in np.radians([-20, 0, 15, 30, 45, 60, 75])] + [(0, 1)]
        q, f, _ = lathe(rings, 24)
        q = q * radii @ axes + center
        all_faces += [[i + len(all_points) for i in face] for face in f]
        all_points += q.tolist()
    return add_object("Scutes", all_points, all_faces, np.full(len(all_faces), ROLE["scute"]))


# ================================================================ color
def palette_material():
    """The one material: its base color is the palette, a pixel for each role in each scheme."""
    image = bpy.data.images.new("Palette", len(ROLES), len(SCHEMES), alpha=False)
    image.colorspace_settings.name = "sRGB"
    rows = [[[*bytes.fromhex(colors[role][1:]), 255] for role in ROLES] for colors in SCHEMES.values()]
    image.pixels.foreach_set((np.array(rows[::-1], np.float32) / 255).ravel())  # Blender's rows go up
    image.pack()

    material = bpy.data.materials.new("Palette")
    material.use_backface_culling = True
    material["palette"] = {"roles": ROLES, "schemes": list(SCHEMES)}
    tree = material.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Roughness"].default_value = ROUGHNESS
    shader.inputs["Metallic"].default_value = 0
    texture = tree.nodes.new("ShaderNodeTexImage")
    texture.image, texture.interpolation, texture.extension = image, "Closest", "EXTEND"
    tree.links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    material["detail"] = DETAIL_FILE
    return material


def paint(objects):
    """Put every corner of each face on the center of its role's swatch in the first scheme."""
    material = palette_material()
    for obj in objects:
        mesh = obj.data
        mesh.materials.append(material)
        roles, sides = np.empty(len(mesh.polygons), np.int32), np.empty(len(mesh.polygons), np.int32)
        mesh.attributes["role"].data.foreach_get("value", roles)
        mesh.polygons.foreach_get("loop_total", sides)
        u = (np.repeat(roles, sides) + 0.5) / len(ROLES)
        v = np.full(len(u), 1 - 0.5 / len(SCHEMES))
        mesh.uv_layers.new(name="Palette").uv.foreach_set("vector", np.stack([u, v], 1).astype(np.float32).ravel())


# ================================================================ surface detail
def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-9)


@functools.cache
class Noise:
    """Tileable 3D noise of one feature size: random waves whose lengths are all near `size`."""

    def __init__(self, seed, size, cells=128, per_wave=6, band=0.35):
        rng = np.random.default_rng(seed)
        spectrum = np.fft.rfftn(rng.standard_normal((cells,) * 3).astype(np.float32))
        f = np.fft.fftfreq(cells)
        radius = np.sqrt(f[:, None, None] ** 2 + f[None, :, None] ** 2 + np.fft.rfftfreq(cells)[None, None, :] ** 2)
        v = np.fft.irfftn(spectrum * np.exp(-(((radius * per_wave - 1) / band) ** 2)), s=(cells,) * 3, axes=(0, 1, 2))
        self.values = (v / v.std()).astype(np.float32).ravel()
        self.cells = cells
        # turned a random way, so repeats never line up with the model
        self.turn = (np.linalg.qr(rng.standard_normal((3, 3)))[0] * per_wave / size).astype(np.float32)

    def __call__(self, p):
        """At points in meters."""
        q = p.astype(np.float32) @ self.turn
        low = np.floor(q)
        t = q - low
        n = self.cells
        i = low.astype(np.int64) % n
        j = (i + 1) % n
        total = 0
        for a, wa in ((i[..., 0], 1 - t[..., 0]), (j[..., 0], t[..., 0])):
            for b, wb in ((i[..., 1], 1 - t[..., 1]), (j[..., 1], t[..., 1])):
                row, w = (a * n + b) * n, wa * wb
                total = total + w * (self.values[row + i[..., 2]] * (1 - t[..., 2]) + self.values[row + j[..., 2]] * t[..., 2])
        return total


def smear(noise, p, along, bend, length, step):
    s = np.arange(-length / 2, length / 2 + step / 2, step)
    w = np.hanning(len(s) + 2)[1:-1]
    return sum(weight * noise(p + offset * along + 0.5 * offset**2 * bend) for offset, weight in zip(s, w))


@functools.cache
def smear_spread(noise, length, step):
    rng = np.random.default_rng(0)
    return smear(noise, rng.random((50000, 3)), unit(rng.standard_normal((50000, 3))), 0, length, step).std()


def streaks(noise, p, along, bend, length, step):
    """Noise smeared along the grooves' direction, which curves by `bend`; about 1 in spread."""
    return smear(noise, p, along, bend, length, step) / smear_spread(noise, length, step)


def groove_direction(p, n):
    """The way the clay was smoothed at points on the skin or a part, in design units."""
    side = np.where(p[:, :1] < 0, -1.0, 1.0)
    flip = np.concatenate([side, np.ones_like(side), np.ones_like(side)], 1)
    q, m = p * flip, n * flip  # the +X side
    x, y, z = q.T
    trunk, limb, face = torso(q), legs(q), head(q)
    up = np.array([0, 0, 1.0])

    # arcs over the flanks and back that run on down the tail, and across the chest and belly
    arch = np.stack([0 * y, z - 0.1, -np.clip(y - 0.3, -1.1, 0.8)], 1)
    flank = (smoothstep(-1.6, -1.0, y) * smoothstep(0.5, 1.0, z))[:, None]
    body = (1 - flank) * np.cross(up, m) + flank * unit(arch)

    # rings around the legs
    front = y < -0.4
    axis = np.where(front[:, None], np.subtract(FRONT_LEG[0][:3], FRONT_LEG[1][:3]), np.subtract(HIND_LEG[0][:3], HIND_LEG[1][:3]))
    ring = np.cross(axis, m)

    # level lines around the skull, arcs over the snout, circles around the eyes
    skull = np.cross(up, m)
    muzzle = np.cross(np.array([0.15, -1.0, 0.55]), m) + 0.4 * np.cross(up, m)
    w = smoothstep(-2.3, -2.9, y)[:, None]
    face_way = (1 - w) * unit(skull) + w * unit(muzzle)
    from_eye = q - np.array(EYE_CENTER)
    around = np.cross(direction(*LID_FACING), from_eye)
    w = smoothstep(0.75, 0.45, np.linalg.norm(from_eye, axis=1))[:, None]
    face_way = (1 - w) * face_way + w * unit(around)

    part = np.argmin([trunk, limb, face], 0)[:, None]
    d = np.where(part == 0, unit(body), np.where(part == 1, unit(ring), unit(face_way))) * flip
    # turn it about the surface by slow noise, so it swirls
    turn = np.radians(SWIRL_TURN) * Noise(SWIRL_SEED, SWIRL_SIZE, cells=64, per_wave=8)(p * SCALE)
    d = unit(d - (d * n).sum(1)[:, None] * n)
    return unit(np.cos(turn)[:, None] * d + np.sin(turn)[:, None] * np.cross(n, d))


def grow_charts(normals, centers, areas, neighbors, faces, most):
    """Group connected faces that face about the same way, so each group flattens with little stretch."""
    limit = np.cos(np.radians(most))
    allowed = np.zeros(len(normals), bool)
    allowed[faces] = True
    seeds, ways = [int(faces[0])], [normals[faces[0]]]
    while True:
        chart = np.full(len(normals), -1)
        heap = [(0.0, f, c) for c, f in enumerate(seeds)]
        while heap:
            _, f, c = heapq.heappop(heap)
            if chart[f] >= 0:
                continue
            chart[f] = c
            for g in neighbors[f]:
                if allowed[g] and chart[g] < 0:
                    heapq.heappush(heap, (1 - float(normals[g] @ ways[c]), g, c))
        lost = faces[chart[faces] < 0]
        if len(lost):  # a piece no seed reaches
            seeds.append(int(lost[0]))
            ways.append(normals[lost[0]])
            continue
        off = np.einsum("ij,ij->i", normals[faces], np.array(ways)[chart[faces]])
        # move each seed to the middle of its chart
        for c in range(len(seeds)):
            mine = faces[chart[faces] == c]
            ways[c] = unit((normals[mine] * areas[mine, None]).sum(0))
            middle = np.average(centers[mine], axis=0, weights=areas[mine])
            away = np.linalg.norm(centers[mine] - middle, axis=1) + 0.1 * (1 - normals[mine] @ ways[c])
            seeds[c] = int(mine[np.argmin(away)])
        if off.min() > limit:
            return chart
        worst = int(faces[np.argmin(off)])
        seeds.append(worst)
        ways.append(normals[worst])


def unwrap(obj, detailed):
    """Flatten the faces that take detail into islands; gives each face's island and each corner's
    place in its island, in texels."""
    mesh = obj.data
    count = len(mesh.polygons)
    normals, centers, areas = np.empty(count * 3), np.empty(count * 3), np.empty(count)
    mesh.polygons.foreach_get("normal", normals)
    mesh.polygons.foreach_get("center", centers)
    mesh.polygons.foreach_get("area", areas)
    beside = {}
    for f in mesh.polygons:
        for e in f.edge_keys:
            beside.setdefault(e, []).append(f.index)
    neighbors = [[] for _ in range(count)]
    for pair in beside.values():
        if len(pair) == 2:
            neighbors[pair[0]].append(pair[1])
            neighbors[pair[1]].append(pair[0])
    chart = grow_charts(normals.reshape(-1, 3), centers.reshape(-1, 3), areas, neighbors, np.flatnonzero(detailed), DOME_BEND if obj.name != "Body" else CHART_BEND)

    layer = mesh.uv_layers.new(name="Detail")
    mesh.uv_layers.active = layer
    for e in mesh.edges:
        pair = beside[e.key]
        e.use_seam = len(pair) != 2 or bool(chart[pair[0]] != chart[pair[1]])
    mesh.polygons.foreach_set("select", detailed)
    for o in bpy.context.view_layer.objects:
        o.select_set(o is obj)
    bpy.context.view_layer.objects.active = obj
    bpy.context.scene.tool_settings.mesh_select_mode = (False, False, True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.uv.unwrap(method="MINIMUM_STRETCH", fill_holes=True, iterations=60, margin=0.001, correct_aspect=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    for e in mesh.edges:
        e.use_seam = False

    layer = mesh.uv_layers["Detail"]
    uv = np.empty(len(mesh.loops) * 2, np.float32)
    layer.uv.foreach_get("vector", uv)
    uv = uv.reshape(-1, 2).astype(float)
    # every island at the one texel density
    sides = np.empty(count, np.int32)
    mesh.polygons.foreach_get("loop_total", sides)
    owner = np.repeat(np.arange(count), sides)
    after = np.arange(len(uv)) + 1
    after[np.cumsum(sides) - 1] = np.cumsum(sides) - sides
    flat = np.bincount(owner, 0.5 * (uv[:, 0] * uv[after, 1] - uv[after, 0] * uv[:, 1]), count)
    for c in range(chart.max() + 1):
        mine = chart == c
        uv[mine[owner]] *= TEXELS_PER_METER * np.sqrt(areas[mine].sum() / abs(flat[mine].sum()))
    return chart, uv


def pack(islands):
    """Place islands, each a list of triangles' corners in texels, on the smallest texture they fit.
    Gives the texture's size and each island's turn and shift."""
    cell = 4
    lattice = np.array([(i, j) for i in range(13) for j in range(13 - i)]) / 12
    lattice = np.stack([1 - lattice.sum(1), lattice[:, 0], lattice[:, 1]], 1)
    gap = 2 * PAD // cell
    shapes = []
    for tri in islands:
        turned = []
        for angle in np.radians(np.arange(0, 180, 15)):
            turn = np.array([[np.cos(angle), np.sin(angle)], [-np.sin(angle), np.cos(angle)]])
            t = tri @ turn
            low = t.reshape(-1, 2).min(0)
            cells = np.floor(np.einsum("lk,tkd->tld", lattice, t - low).reshape(-1, 2) / cell).astype(int) + gap
            mask = np.zeros(cells.max(0) + gap + 1, bool)
            mask[tuple(cells.T)] = True
            bare = mask  # packed so that only one of two neighbors keeps its gap
            for axis in (0, 1):
                for _ in range(gap):
                    mask = mask | np.roll(mask, 1, axis) | np.roll(mask, -1, axis)
            turned.append((mask, bare, turn, gap * cell - low))
        shapes.append(turned)
    order = sorted(range(len(islands)), key=lambda i: -shapes[i][0][0].sum())
    for width, height in TEXTURE_SIZES:
        grid = np.array((width, height)) // cell
        if sum(s[0][1].sum() for s in shapes) > grid.prod():
            continue
        taken = np.zeros(grid, bool)
        taken[-3:, -3:] = True  # the neutral patch
        places = [None] * len(islands)
        for i in order:
            sky = np.fft.rfft2(taken.astype(np.float32))
            best = None
            for mask, bare, turn, shift in shapes[i]:
                room = grid - mask.shape
                if (room < 0).any():
                    continue
                hit = np.fft.irfft2(sky * np.conj(np.fft.rfft2(bare, s=tuple(grid), axes=(0, 1))), s=tuple(grid), axes=(0, 1))
                free = np.argwhere(hit[: room[0] + 1, : room[1] + 1] < 0.5)
                if len(free):
                    score = (free[:, 1] + mask.shape[1]) * 10 + free[:, 0] + mask.shape[0]
                    k = np.argmin(score)
                    if best is None or score[k] < best[0]:
                        best = score[k], mask, turn, shift, free[k]
            if best is None:
                break
            _, mask, turn, shift, at = best
            taken[at[0] : at[0] + mask.shape[0], at[1] : at[1] + mask.shape[1]] |= mask
            places[i] = turn, shift + at * cell
        else:
            return (width, height), places
    raise RuntimeError("the islands fit no texture size: lower TEXELS_PER_METER")


def rasterize(size, corners):
    """The triangle under each texel, up to 1.5 texels past its edges, and the texel's weights in it."""
    width, height = size
    owner = np.full((height, width), -1, np.int32)
    weights = np.zeros((height, width, 3), np.float32)
    a, b, c = corners[:, 0], corners[:, 1], corners[:, 2]
    area = (b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])
    opposite = np.stack([np.linalg.norm(c - b, axis=1), np.linalg.norm(a - c, axis=1), np.linalg.norm(b - a, axis=1)], 1)
    past = 1.5 * opposite / np.maximum(np.abs(area), 1e-6)[:, None]  # 1.5 texels, as a weight
    low = np.maximum(np.floor(corners.min(1) - 2).astype(int), 0)
    high = np.minimum(np.ceil(corners.max(1) + 2).astype(int), (width, height))
    for exact in (False, True):  # the texels really inside a triangle win
        for t in np.flatnonzero(np.abs(area) > 1e-4):
            (x0, y0), (x1, y1) = low[t], high[t]
            x, y = np.arange(x0, x1) + 0.5, (np.arange(y0, y1) + 0.5)[:, None]
            w1 = ((x - a[t, 0]) * (c[t, 1] - a[t, 1]) - (y - a[t, 1]) * (c[t, 0] - a[t, 0])) / area[t]
            w2 = ((b[t, 0] - a[t, 0]) * (y - a[t, 1]) - (b[t, 1] - a[t, 1]) * (x - a[t, 0])) / area[t]
            w0 = 1 - w1 - w2
            e = (0, 0, 0) if exact else past[t]
            hit = (w0 >= -e[0]) & (w1 >= -e[1]) & (w2 >= -e[2])
            owner[y0:y1, x0:x1][hit] = t
            weights[y0:y1, x0:x1][hit] = np.stack([w0, w1, w2], -1)[hit]
    return owner, weights


def line_mark(distance, width):
    return np.exp(-((distance / width) ** 2))


def clay_marks(p, n, along, bend, role):
    """The detail at points in design units, as a factor on the color: 1 is neutral."""
    m = p * SCALE
    grooves, grain = (np.array([by.get(r, 0) for r in ROLES])[role] for by in (ROLE_GROOVES, ROLE_GRAIN))
    is_ = lambda *names: np.isin(role, [ROLE[r] for r in names])
    lit = unit(np.array([0, -0.5, 1.0]))  # the marks' own relief is lit from above and a little ahead
    lit = lit - (n @ lit)[:, None] * n

    # ridges: smeared noise, less the same noise a third of a ridge to each side, which evens their spacing
    ridges = Noise(GROOVE_SEED, GROOVE_SPACING)

    def ridge_marks(m, along, bend):
        across = np.cross(n, along)
        step = GROOVE_SPACING / 3 * across
        middle, below, above = (streaks(ridges, m + d, along, bend, GROOVE_LENGTH, GROOVE_SPACING / 2.5) for d in (0, -step, step))
        groove = 1.2 * (middle - (below + above) / 2)
        relief = np.clip((below - above) * (across * lit).sum(1), -2, 2)
        return GROOVE_LIGHT * np.clip(groove, 0, 2) + GROOVE_DARK * np.clip(groove, -2, 0) + GROOVE_RELIEF * relief

    pressed = PRESS_FAINTEST + (1 - PRESS_FAINTEST) * smoothstep(-1.1, 0.7, Noise(PRESS_SEED, PRESS_SIZE, cells=64)(m))
    folded = np.concatenate([np.abs(p[:, :1]), p[:, 1:]], 1)
    on_leg = (role < ROLE["scute"]) & (legs(folded) < np.minimum(torso(folded), head(folded)))
    pressed *= np.where(on_leg, LEG_GROOVES, 1)
    turn = np.radians(STROKE_TURN) * np.sign(Noise(STROKE_SEED + 100, 0.2, cells=64)(m))[:, None]
    stroke = np.cos(turn) * along + np.sin(turn) * np.cross(n, along)
    bias = NormalDist().inv_cdf(1 - STROKE_SHARE)
    over = smoothstep(-0.25, 0.25, Noise(STROKE_SEED, STROKE_SIZE, cells=64)(m) - bias) * ~on_leg
    under = ridge_marks(m, along, bend)
    marks = (1 - over) * under + over * (0.9 * ridge_marks(m + 0.05, stroke, 0.5 * (bend * n).sum(1)[:, None] * n) + 0.35 * under)
    tone = 1 + grooves * pressed * marks
    lumps = Noise(GRAIN_SEED, GRAIN_SIZE, band=0.8)
    step = GRAIN_SIZE / 5 * lit
    tone *= 1 + grain * GRAIN * np.clip(lumps(m - step) - lumps(m + step), -2.5, 2.5)
    nick = streaks(Noise(NICK_SEED, NICK_SPACING), m, along, bend, NICK_LENGTH, NICK_SPACING / 3)
    tone *= 1 - grooves * NICK_DARK * smoothstep(1.5, 2.8, nick)
    tone *= 1 + grooves * FLECK_LIGHT * smoothstep(1.7, 2.8, -nick)

    # creases run where a slow noise crosses zero, and fade in and out by another
    fold = Noise(CREASE_SEED, CREASE_SIZE, cells=64)
    e = 0.0015
    value = fold(m)
    slope = np.stack([(fold(m + e * a) - value) / e for a in np.eye(3)], 1)
    slope -= (slope * n).sum(1)[:, None] * n
    steep = np.linalg.norm(slope, axis=1)
    away = value / np.maximum(steep, 8) + 0.0006 * Noise(CREASE_SEED + 100, 0.010, cells=64)(m)
    shown = np.minimum(1, grooves * 1.3) * smoothstep(0.3, 1.2, Noise(CREASE_SEED + 200, 0.05, cells=64)(m)) * smoothstep(8, 22, steep)
    tone *= 1 - CREASE_DARK * shown * line_mark(away, CREASE_WIDTH)
    tone *= 1 + CREASE_LIGHT * shown * line_mark(np.abs(away) - 2.2 * CREASE_WIDTH, CREASE_WIDTH)

    tone *= 1 + MOTTLE * np.clip(Noise(MOTTLE_SEED, MOTTLE_SIZE, cells=64, band=0.6)(m), -2, 2) * ~is_("tooth", "eye_white")

    # joins: how far each point is from the part it is pressed against, in meters
    q = np.concatenate([np.abs(p[:, :1]), p[:, 1:]], 1)
    on_skin = is_("skin", "belly", "spot")
    near = np.full(len(p), 9.0)
    other = lambda mask, d: np.minimum.at(near, np.flatnonzero(mask), np.abs(d))
    s = q[on_skin]

    # the gap between the nearest two of the body, legs, and head; along the skin, a gap that opens
    # slowly is farther from the join, and a smooth one is no crease
    fields = (torso, legs, head)
    reach = np.stack([f(s) for f in fields])
    first, second = np.argsort(reach, 0)[:2]
    each = np.arange(len(s))
    slopes = np.stack([gradient(f, s) for f in fields])
    opens = slopes[second, each] - slopes[first, each]
    folded_n = n[on_skin] * np.where(p[on_skin, :1] < 0, (-1, 1, 1), (1, 1, 1))
    opens = np.linalg.norm(opens - (opens * folded_n).sum(1)[:, None] * folded_n, axis=1)
    other(on_skin, (reach[second, each] - reach[first, each]) / np.maximum(opens, 0.1) + 0.3 * smoothstep(0.75, 0.25, opens))
    other(on_skin, np.linalg.norm(s - np.array(EYE_CENTER), axis=1) - EYE_RADIUS)
    snout, jaw = jaws(s)
    ahead = smoothstep(MOUTH_CORNER_Y + 0.12, MOUTH_CORNER_Y - 0.05, s[:, 1])
    other(on_skin, np.abs(jaw - snout) + 9 * (1 - ahead))
    root, radius, length = TOOTH
    other(on_skin, np.maximum(ellipsoid(s, root, (radius, radius, length)), 0) + 0.02)
    out = np.zeros(len(p))  # how far up a scute
    for center, axes, radii in scute_places():
        close = np.linalg.norm(p - center, axis=1) < 1.6 * radii.max()
        out[close] = np.maximum(out[close], (p[close] - center) @ axes[2] / radii[2])
        close &= on_skin
        other(close, ellipsoid((p[close] - center) @ axes.T, (0, 0, 0), radii))
    other(~on_skin, np.maximum(skin(p[~on_skin]), 0))
    near = np.maximum(near * SCALE + 0.0005 * on_skin * Noise(CREASE_SEED + 300, 0.012, cells=64)(m), 0)
    clean = np.where(is_("eye_white", "tooth"), JOIN_CLEAN, 1)
    tone *= 1 - JOIN_DARK * line_mark(near, JOIN_WIDTH * clean)
    tone *= 1 - JOIN_SOFT_DARK * clean * line_mark(near, JOIN_SOFT_WIDTH * clean)
    tone *= 1 + CREST_LIGHT * is_("scute") * smoothstep(0.45, 1.0, out)

    corner = np.zeros(len(p))
    fold_y = smoothstep(-2.90, -2.52, s[:, 1]) * smoothstep(-2.30, -2.42, s[:, 1]) * smoothstep(0.5, 0.7, s[:, 0])
    corner[on_skin] = fold_y * line_mark((s[:, 2] - spline(MOUTH, s[:, 1])) * SCALE, SMILE_FOLD_WIDTH)
    tone *= 1 - SMILE_FOLD_DARK * corner
    center, radii, roll = NOSTRIL
    corner[on_skin] = smoothstep(0.035, -0.005, ellipsoid(s, center, radii, 0, roll))
    tone *= 1 - NOSTRIL_DARK * corner

    # inlaid colors
    edge = np.full(len(p), 9.0)
    edge[on_skin] = np.minimum(np.abs(belly_edge(p[on_skin])), np.abs(spots_edge(p[on_skin])))
    tone *= 1 - INLAY_DARK * line_mark(edge * SCALE, INLAY_WIDTH)

    # chest lines sag toward the middle and fade out at the sides
    waver = 0.10 * Noise(CREASE_SEED + 400, 0.16, cells=64)(m)
    broken = 0.35 + 0.65 * smoothstep(-0.6, 0.6, Noise(CREASE_SEED + 500, 0.05, cells=64)(m))
    for height in CHEST_LINES:
        away = (p[:, 2] - height - 0.12 * p[:, 0] ** 2 - 0.25 * waver) * SCALE
        shown = is_("belly") * smoothstep(-0.9, -1.4, p[:, 1]) * smoothstep(0.75, 0.35, np.abs(p[:, 0]) + 2 * waver)
        tone *= 1 - CHEST_LINE_DARK * broken * shown * line_mark(away, CHEST_LINE_WIDTH)
    # the head's seam wanders about the midline
    wander = 0.4 * waver + 0.022 * Noise(CREASE_SEED + 600, 0.03, cells=64)(m)
    shown = is_("skin") * smoothstep(-1.85, -1.35, p[:, 1]) * smoothstep(-0.85, -1.1, p[:, 1]) * smoothstep(1.9, 2.2, p[:, 2])
    tone *= 1 - HEAD_SEAM_DARK * broken * shown * line_mark((p[:, 0] - wander) * SCALE, HEAD_SEAM_WIDTH)
    return tone


def write_gray(path, image):
    """An 8 bit grayscale PNG, rows from the top, with nothing about color in it."""
    height, width = image.shape
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    # each row as its difference from the one above, which packs smaller
    rows = np.zeros((height, width + 1), np.uint8)
    rows[:, 0] = 2
    rows[0, 1:] = image[0]
    rows[1:, 1:] = image[1:] - image[:-1]
    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows.tobytes(), 9)) + chunk(b"IEND", b"")
    )


def hidden(p, role):
    """Points on the skin inside an eye or a scute, or on another part under the skin."""
    on_skin = np.isin(role, [ROLE[r] for r in ("skin", "belly", "spot")])
    q = np.concatenate([np.abs(p[:, :1]), p[:, 1:]], 1)
    inside = np.linalg.norm(q - np.array(EYE_CENTER), axis=1) - EYE_RADIUS
    for center, axes, radii in scute_places():
        inside = np.minimum(inside, ellipsoid((p - center) @ axes.T, (0, 0, 0), radii))
    lid = (q - np.array(EYE_CENTER)) @ direction(*LID_FACING) - LID_OFFSET
    behind_lid = (role == ROLE["eye_white"]) & (lid < -LID_ROUND)
    socket = np.linalg.norm(q - np.array(EYE_CENTER), axis=1) - EYE_RADIUS
    return (np.where(on_skin, np.minimum(inside, 2 * socket), skin(p)) < -0.03) | behind_lid


def paint_detail(objects, middle):
    """Unwrap every face that takes detail, paint the clay's marks from where they are on the model,
    and save them as DETAIL_FILE. `middle` is how far the parts were moved back to center them."""
    islands, parts = [], []
    for obj in objects:
        mesh = obj.data
        mesh.calc_loop_triangles()
        points, normals = np.empty(len(mesh.vertices) * 3), np.empty(len(mesh.vertices) * 3)
        mesh.vertices.foreach_get("co", points)
        mesh.vertices.foreach_get("normal", normals)
        points = (points.reshape(-1, 3) + np.array(obj.location) + (0, middle, 0)) / SCALE
        normals = normals.reshape(-1, 3)
        count = len(mesh.loop_triangles)
        tris, loops, face = np.empty(count * 3, np.int32), np.empty(count * 3, np.int32), np.empty(count, np.int32)
        mesh.loop_triangles.foreach_get("vertices", tris)
        mesh.loop_triangles.foreach_get("loops", loops)
        mesh.loop_triangles.foreach_get("polygon_index", face)
        tris, loops = tris.reshape(-1, 3), loops.reshape(-1, 3)
        roles = np.empty(len(mesh.polygons), np.int32)
        mesh.attributes["role"].data.foreach_get("value", roles)

        role_at = np.zeros(len(points), np.int32)
        role_at[tris.ravel()] = np.repeat(roles[face], 3)
        out_of_sight = hidden(points, role_at)
        detailed = ~np.isin(roles, [ROLE[r] for r in SMOOTH_ROLES])
        seen = np.zeros(len(roles), bool)
        seen[face[~out_of_sight[tris].all(1)]] = True
        detailed &= seen
        chart, uv = unwrap(obj, detailed)
        first = len(islands)
        islands += [uv[loops[chart[face] == c]] for c in range(chart.max() + 1)]

        # the grooves' direction at each vertex, and how it bends as it goes along itself
        along = groove_direction(points, normals)
        ways = along[tris]
        ways[:, 1:] *= np.where((ways[:, 1:] * ways[:, :1]).sum(-1, keepdims=True) < 0, -1, 1)
        a, b, c = (points[tris[:, i]] * SCALE for i in range(3))
        across = np.cross(b - a, c - a)
        size2 = np.maximum((across**2).sum(1), 1e-18)[:, None]
        weight_b, weight_c = np.cross(across, a - c) / size2, np.cross(across, b - a) / size2
        way = unit(ways.mean(1))
        change = (way * weight_b).sum(1)[:, None] * (ways[:, 1] - ways[:, 0]) + (way * weight_c).sum(1)[:, None] * (ways[:, 2] - ways[:, 0])
        change /= np.maximum(1, np.linalg.norm(change, axis=1) / 60)[:, None]  # no tighter than 17 mm
        bend, total = np.zeros_like(points), np.zeros(len(points))
        for i in range(3):
            np.add.at(bend, tris[:, i], change)
            np.add.at(total, tris[:, i], 1)
        bend /= np.maximum(total, 1)[:, None]
        parts.append((mesh, first, chart, uv, loops, face, roles, tris, points, normals, ways, bend))

    size, places = pack(islands)
    corners, values, owner_role = [], [], []
    for mesh, first, chart, uv, loops, face, roles, tris, points, normals, ways, bend in parts:
        sides = np.empty(len(mesh.polygons), np.int32)
        mesh.polygons.foreach_get("loop_total", sides)
        island = np.repeat(chart, sides)
        for c in range(chart.max() + 1):
            turn, shift = places[first + c]
            uv[island == c] = uv[island == c] @ turn + shift
        uv[island < 0] = np.array(size) - 4  # the neutral patch
        mesh.uv_layers["Detail"].uv.foreach_set("vector", (uv / size).astype(np.float32).ravel())
        mesh.uv_layers.active = mesh.uv_layers["Palette"]
        mesh.uv_layers["Palette"].active_render = True
        shown = chart[face] >= 0
        corners.append(uv[loops[shown]])
        t = tris[shown]
        values.append(np.concatenate([points[t], normals[t], ways[shown], bend[t]], -1).astype(np.float32))
        owner_role.append(roles[face[shown]])
    corners, values, owner_role = (np.concatenate(x) for x in (corners, values, owner_role))

    owner, weights = rasterize(size, corners)
    painted = owner >= 0
    at = np.einsum("tk,tkd->td", weights[painted], values[owner[painted]])
    p, n, along, bend = at[:, :3], unit(at[:, 3:6]), unit(at[:, 6:9]), at[:, 9:]
    tone = np.ones(owner.shape)
    role = owner_role[owner[painted]]
    pieces = [slice(i, i + 60000) for i in range(0, len(p), 60000)]
    clay_marks(*(x[:100] for x in (p, n, along, bend, role)))  # makes the noise before the threads share it
    with ThreadPoolExecutor() as pool:
        marks = pool.map(lambda i: clay_marks(p[i], n[i], along[i], bend[i], role[i]), pieces)
        tone[painted] = np.concatenate(list(marks))
    # carry the paint past the islands' edges
    for _ in range(PAD - 1):
        total, hits = np.zeros(tone.shape), np.zeros(tone.shape)
        for shift in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            total += np.roll(tone * painted, shift, (0, 1))
            hits += np.roll(painted, shift, (0, 1))
        grown = ~painted & (hits > 0)
        tone[grown] = total[grown] / hits[grown]
        painted |= grown
    tone[~painted] = 1
    gray = np.clip(np.round(tone * 127.5), 0, 255).astype(np.uint8)
    write_gray(HERE / DETAIL_FILE, gray[::-1])
    print(f"detail: {size[0]} x {size[1]}, {len(islands)} islands covering {(owner >= 0).mean():.0%}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--blend", help="also save the built scene here")
    args = parser.parse_args()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    objects = [build_body(), build_eye("Eye_L", 1), build_eye("Eye_R", -1), build_teeth(), build_scutes()]
    for obj in objects:
        obj.data.calc_loop_triangles()
        print(f"{obj.name}: {len(obj.data.loop_triangles)} triangles")
    # the origin belongs under the middle of the whole model
    ends = [v.co.y + o.location.y for o in objects for v in o.data.vertices]
    middle = (min(ends) + max(ends)) / 2
    for obj in objects:
        if obj.location.length > 0:
            obj.location.y -= middle
        else:
            obj.data.transform(Matrix.Translation((0, -middle, 0)))
    paint(objects)
    paint_detail(objects, middle)
    print(f"length {max(ends) - min(ends):.3f} m, moved {-middle:.4f} m to center")
    print("total:", sum(len(o.data.loop_triangles) for o in objects))

    bpy.ops.export_scene.gltf(
        filepath=str(HERE / "model.glb"), export_format="GLB", export_yup=True, export_apply=True,
        export_materials="EXPORT", export_image_format="AUTO", export_texcoords=True,
        export_extras=True, export_animations=False,
    )
    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.blend).resolve()))


if __name__ == "__main__":
    main()
