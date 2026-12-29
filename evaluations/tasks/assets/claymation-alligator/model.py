# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.2.*"]
# ///
"""Builds the claymation alligator and exports model.glb beside this file.

    uv run --script model.py [--blend scene.blend]

Units are meters in Blender's axes: the alligator faces -Y (glTF +Z), +X is its own left side, Z is up, and the
origin is on the ground under its middle.

The skin (head, body, tail, legs) is one watertight mesh. Each named part is a signed distance function, and the
parts are joined with small blends so they crease where they meet, as pressed clay does. The surface is meshed on
one half, reduced, cut along the lines where its color changes, and mirrored. The eyes, teeth, and scutes are their
own objects that sit on it.

Every face has a role from ROLES, kept in the mesh's `role` face attribute (its index in ROLES).

One material colors every mesh from a palette, an image with a column for each role and a row for each scheme. All
the corners of a face have the same UV, the center of its role's swatch in the row of DEFAULT_SCHEME.

The handmade surface of the clay is painted in model-detail.png, a grayscale image the renderer multiplies the base
color by twice, on the second UV set. Every mark is worked out from the place on the model a texel covers, never from
the texture, so marks run across the edges of its islands. Pupils, their glints, and teeth are smooth and take none.
"""

import argparse
import heapq
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import bpy
import numpy as np

# ---------------------------------------------------------------------------------------------- roles

ROLES = [
    "skin",  # olive green: head, back, sides, tail, legs
    "belly",  # warm tan: lower jaw, chest, belly, underside of the tail
    "scute",  # dark olive: the bumps down the back
    "spot",  # dark olive, a little browner than the scutes: three flat spots on each side
    "eye",  # pale cream eyeball
    "pupil",  # near-black brown
    "glint",  # white highlight on the pupil
    "tooth",  # cream fangs
]
SKIN, BELLY, SCUTE, SPOT, EYE, PUPIL, GLINT, TOOTH = range(len(ROLES))

# ---------------------------------------------------------------------------------------------- colors
# sRGB, as a fully lit face shows them. A scheme is a row of the palette, in this order, and a new one goes last.

SCHEMES = {
    # Measured on the lit faces of references/claymation-alligator.png, whose light is close to white, less the pale
    # sheen on them, which a renderer adds back. The greens measure olive, red and green about even.
    "clay": {
        "skin": "#a0a148",
        "belly": "#d4a961",
        "scute": "#7d7a37",
        "spot": "#766f33",
        "eye": "#eecfa7",
        "pupil": "#2d1504",
        "glint": "#faf7f3",
        "tooth": "#e8c698",
    },
}
DEFAULT_SCHEME = "clay"
ROUGHNESS = 0.85  # matte, as clay is

# ---------------------------------------------------------------------------------------------- mesh density

GRID = 0.003  # spacing of the grid the skin is sampled on
SKIN_TRIANGLES = 64000  # skin triangles after reducing, before the color lines are cut in
LINE_WEIGHT = 0.22  # how readily triangles along the color lines and nostrils are reduced, next to 1 elsewhere

# ---------------------------------------------------------------------------------------------- body and tail
# Spheres along the spine: y, z of the center, radius, width over height. They are joined in this order.

SPINE = np.array(
    [
        (-0.165, 0.180, 0.142, 0.82),
        (-0.100, 0.180, 0.153, 1.02),
        (-0.015, 0.176, 0.160, 1.20),
        (0.060, 0.175, 0.153, 1.24),
        (0.120, 0.170, 0.136, 1.22),
        (0.175, 0.162, 0.113, 1.15),
        (0.235, 0.149, 0.088, 1.10),
        (0.300, 0.140, 0.066, 1.05),
        (0.364, 0.139, 0.049, 1.02),
        (0.428, 0.147, 0.037, 1.00),
        (0.475, 0.165, 0.025, 1.00),
    ]
)

# ---------------------------------------------------------------------------------------------- head

# The upper jaw, as spheres from the nose back: y, z of the center, radius, width over height.
MUZZLE = np.array(
    [
        (-0.427, 0.308, 0.0625, 1.72),
        (-0.380, 0.295, 0.0610, 2.24),
        (-0.330, 0.285, 0.0580, 2.62),
        (-0.270, 0.281, 0.0560, 2.80),
    ]
)
LIP = np.array(  # the roll along the left of the upper lip, from the nose to the mouth's corner: x, y, z, radius
    [(0.040, -0.428, 0.304, 0.056), (0.078, -0.396, 0.300, 0.053), (0.098, -0.350, 0.299, 0.049), (0.108, -0.295, 0.302, 0.044)]
)
BRIDGE_CENTER, BRIDGE_RADII = (0, -0.335, 0.318), (0.050, 0.120, 0.036)  # from between the eyes to the nose
NOSE_CENTER, NOSE_RADII = (0.046, -0.431, 0.328), (0.040, 0.045, 0.040)  # a bump around each nostril
NOSTRIL_CENTER, NOSTRIL_RADII = (0.043, -0.462, 0.350), (0.0080, 0.021, 0.0150)
NOSTRIL_TILT = np.radians(28)  # its top leans outward
JAW_CENTER, JAW_RADII = (0, -0.292, 0.260), (0.144, 0.174, 0.104)
CRANIUM_CENTER, CRANIUM_RADII = (0, -0.186, 0.296), (0.142, 0.088, 0.112)
CHEEK_CENTER, CHEEK_RADII = (0.113, -0.205, 0.278), (0.072, 0.084, 0.084)
BROW_CENTER, BROW_RADII = (0.0725, -0.2165, 0.391), (0.0590, 0.070, 0.066)  # the lid around each eye
MOUTH_Z, MOUTH_CURVE = 0.248, 77.0  # the smile: z = MOUTH_Z + MOUTH_CURVE * x^4
MOUTH_GROOVE, MOUTH_GROOVE_WIDTH = 0.0065, 0.0055  # the crease pressed in along it
MOUTH_CORNER, MOUTH_CORNER_RADIUS, MOUTH_CORNER_DEPTH = (0.150, -0.284, 0.288), 0.013, 0.010

# ---------------------------------------------------------------------------------------------- eyes and teeth

EYE_CENTER, EYE_RADIUS = (0.0735, -0.2550, 0.388), 0.048
EYE_OPENING, EYE_OPENING_BACK = (0.42, -0.76, -0.49), 0.005  # the way the lid opens, and how far behind the ball's center
EYE_GAZE = (-0.27, -0.96, 0.01)  # a little cross-eyed
PUPIL_ANGLE, PUPIL_RADIUS = np.radians(28), 0.0265  # edge of the pupil on the ball, and radius of its dome
GLINT_OFFSET, GLINT_RADIUS = (-0.005, 0.0135), 0.0042  # right and up on the pupil, the same way on both eyes
EYE_SEGMENTS = 56

TOOTH_X, TOOTH_RADIUS, TOOTH_TIP_RADIUS = 0.067, 0.0140, 0.0068
TOOTH_SHOWS, TOOTH_HIDDEN = 0.0265, 0.020  # its length below the lip, and up inside it
TOOTH_OUT, TOOTH_LEAN = 0.0010, 0.4  # how far its middle stands off the jaw, and how much it follows the jaw back
TOOTH_SEGMENTS = 24

# ---------------------------------------------------------------------------------------------- legs
# The left legs; the right ones mirror them. Limbs are spheres joined in order: x, y, z, radius.

FRONT_LIMB = np.array([(0.110, -0.142, 0.145, 0.055), (0.125, -0.150, 0.100, 0.0510), (0.146, -0.153, 0.050, 0.046)])
FRONT_FOOT = ((0.149, -0.158, 0.027), (0.047, 0.050, 0.037))  # center, radii
FRONT_TOES = [(0.122, -0.221), (0.156, -0.215), (0.185, -0.187)]  # x, y of the tips' centers
HIND_LIMB = np.array([(0.158, 0.156, 0.134, 0.058), (0.180, 0.165, 0.092, 0.053), (0.201, 0.178, 0.048, 0.046)])
HIND_FOOT = ((0.205, 0.179, 0.026), (0.045, 0.045, 0.036))
HIND_TOES = [(0.208, 0.115), (0.238, 0.133), (0.257, 0.164)]
TOE_RADIUS, TOE_ROOT_RADIUS, TOE_ROOT_RISE = 0.0215, 0.0245, 0.012
TOE_LENGTH = 0.70  # how far back toward the foot's center each toe reaches

# ---------------------------------------------------------------------------------------------- scutes
# Pairs down the back: y, x of each side, radius. Then one alone at the neck.

SCUTE_PAIRS = [
    (-0.088, 0.077, 0.0335),
    (-0.012, 0.080, 0.0375),
    (0.065, 0.078, 0.0365),
    (0.140, 0.069, 0.0330),
    (0.201, 0.056, 0.0285),
    (0.255, 0.046, 0.0255),
    (0.303, 0.0375, 0.0235),
    (0.346, 0.0300, 0.0212),
    (0.386, 0.0225, 0.0190),
    (0.422, 0.0180, 0.0165),
    (0.453, 0.0145, 0.0137),
]
SCUTE_NECK = (-0.110, 0.0, 0.0260)
SCUTE_SHAPE = (0.90, 1.0, 0.95)  # across, along, and up, times the radius
SCUTE_SINK = 0.08  # how far its center is under the skin, times the radius
SCUTE_SEGMENTS, SCUTE_LEAST_SEGMENTS = 36, 20  # sides of the largest and the smallest

# ---------------------------------------------------------------------------------------------- color lines

SPOTS = [  # center near the skin and radius, on the left side
    ((0.172, 0.030, 0.230), 0.0385),
    ((0.178, -0.034, 0.187), 0.0250),
    ((0.185, 0.030, 0.165), 0.0190),
]
# Below these heights, by y, the body and the head behind the mouth are cream.
BODY_LINE = np.array(
    [
        (-0.30, 0.420),
        (-0.226, 0.300),
        (-0.216, 0.220),
        (-0.205, 0.160),
        (-0.190, 0.122),
        (-0.165, 0.104),
        (-0.120, 0.100),
        (-0.040, 0.097),
        (0.080, 0.096),
        (0.180, 0.106),
        (0.240, 0.116),
        (0.300, 0.109),
        (0.364, 0.110),
        (0.400, 0.115),
        (0.430, 0.1215),
        (0.452, 0.1270),
        (0.475, 0.1290),  # under the tail from here on, so its tip is green
        (0.52, 0.125),
    ]
)
HEAD_LINE = np.array(
    [(-0.30, 0.330), (-0.283, 0.289), (-0.266, 0.266), (-0.248, 0.249), (-0.22, 0.232), (-0.19, 0.222), (-0.14, 0.217), (0, 0.217)]
)

# ---------------------------------------------------------------------------------------------- blends
# How far around a seam two parts blend. A small one leaves a crease.

BLEND_ROLL, BLEND_NOSE, BLEND_BRIDGE, BLEND_LIP = 0.040, 0.035, 0.045, 0.020
BLEND_MOUTH, BLEND_NOSTRIL = 0.004, 0.011
BLEND_CHEEK, BLEND_BROW, BLEND_LID, BLEND_FACE = 0.050, 0.043, 0.014, 0.034
BLEND_NECK, BLEND_LEG = 0.012, 0.009
BLEND_TOE, BLEND_PAW, BLEND_ANKLE, BLEND_SOLE = 0.004, 0.006, 0.030, 0.012

# ---------------------------------------------------------------------------------------------- surface detail
# Strengths are how much a mark lightens or darkens, as a natural logarithm: 0.2 is about 22% either way. Those given
# by role are for a role's own clay, and a role left out has none of that mark. Sizes are in meters.

DETAIL_FILE = "model-detail.png"
DETAIL_TEXELS = 1928  # texels a meter: one a pixel when the model's 0.996 m is 1920 pixels long
DETAIL_PAD = 6  # texels painted past the edges of each island
DETAIL_ROLES = (SKIN, BELLY, SCUTE, SPOT, EYE)
CHART_AREA = 0.017  # about the most surface in one island

# Marks that stand up or sink in are a little lighter where they face up, as from the light overhead that most scenes
# have. This is how much, next to the lightness of a ridge and the darkness of a groove.
RELIEF = 0.45

# The most that all marks together lighten and darken. Clay shows its texture by its grooves, and bright ridges look oily.
LIGHTEST, DARKEST = 0.30, 1.20

# Ridges: the fine lines that fingers leave, which flow around the shape, fork, and turn in whorls. They are drawn in
# short strokes at two spacings, and one spacing or the other shows more from patch to patch.
RIDGE_SEED = 3
RIDGE_SPACINGS, RIDGE_SPACING_VARIES = (0.0041, 0.0030), 0.18
RIDGE_LENGTH, RIDGE_BREADTH = 4.2, 0.95  # how far a stroke carries along and across its lines, in spacings
RIDGE_STRAY, RIDGE_ROUNDS = 6, 60  # degrees strokes stray from the flow, and rounds of lining up: fewer is rougher
RIDGE_WAVER, RIDGE_WAVER_SIZE = 0.0013, 0.011  # how far the lines wander
RIDGE_PATCHES, RIDGE_FAINTEST = 0.040, 0.30  # size of the patches where they are pressed harder or smeared faint
RIDGE_STRENGTH = {SKIN: 0.45, BELLY: 0.135, SCUTE: 0.18, SPOT: 0.50, EYE: 0.016}
TOE_MARKS = 0.40  # times as strong on the toes: ridges, wrinkles, and scratches
FLOW_WANDER, FLOW_WANDER_SIZE = 42, 0.070  # degrees the flow turns by, at random
WHORLS, WHORL_RADII = 170, (0.014, 0.028)  # thumbprints, where ridges curl around a point

# Wrinkles: coarser, broken lines along the same flow, most on the legs.
WRINKLE_SEED = 5
WRINKLE_SPACING = 0.0085
WRINKLE_STRENGTH = {SKIN: 0.09, BELLY: 0.028, SCUTE: 0.16, SPOT: 0.10, EYE: 0.018}
WRINKLE_LEGS = 2.0  # times as strong on the legs

# Scratches: single fine strokes along the flow, most cut in and some raised.
SCRATCH_SEED = 29
SCRATCHES, SCRATCH_LENGTHS, SCRATCH_WIDTHS = 24000, (0.005, 0.022), (0.0006, 0.0010)
SCRATCH_RAISED = 0.45  # how many are raised
SCRATCH_STRENGTH = {SKIN: 0.62, BELLY: 0.21, SCUTE: 0.42, SPOT: 0.85, EYE: 0.050}

# Presses: soft, broad patches where fingers thinned or thickened the clay.
PRESS_SEED = 7
PRESS_SIZES = (0.060, 0.022)
PRESS_STRENGTH = {SKIN: 0.11, BELLY: 0.055, SCUTE: 0.24, SPOT: 0.12, EYE: 0.050}

# Grain: the crumbly tooth of the clay itself.
GRAIN_SEED = 9
GRAIN_SIZES = (0.0055, 0.0026)
GRAIN_STRENGTH = {SKIN: 0.15, BELLY: 0.050, SCUTE: 0.32, SPOT: 0.34, EYE: 0.040}

# Cracks: short dark splits with a raised lip, where clay was bent or smeared.
CRACK_SEED = 13
CRACKS, CRACK_LENGTHS, CRACK_WIDTHS = 520, (0.008, 0.034), (0.0009, 0.0015)
CRACK_STRENGTH = {SKIN: 0.70, BELLY: 0.28, SCUTE: 0.60, SPOT: 0.55, EYE: 0.12}

# Pits and crumbs: pinholes, and specks of clay stuck on.
PIT_SEED = 17
PITS, CRUMBS, PIT_RADII = 1500, 1100, (0.0009, 0.0017)
PIT_STRENGTH = {SKIN: 0.38, BELLY: 0.20, SCUTE: 0.36, SPOT: 0.36, EYE: 0.05}

# Folds: creases bent around the chest and belly, by height, and around each ankle.
FOLD_SEED = 19
FOLD_BELLY, FOLD_ANKLE = (0.104, 0.070, 0.041), (0.066, 0.058)
FOLD_WIDTH, FOLD_WOBBLE = 0.0016, 0.0045
FOLD_STRENGTH = {SKIN: 0.38, BELLY: 0.22}

# Seams: the groove where one piece of clay is pressed onto another, and the smudge that gathers along it.
SEAM_SEED = 23
# How deep each seam is, in the order seam_parts finds them.
SEAM_KINDS = {"neck": 0.45, "leg": 0.80, "toe": 0.75, "other toe": 0.75, "eye": 0.9, "scute": 1.0, "mouth": 0.7}
SEAM_WIDTH, SEAM_SMUDGE = 0.0013, 0.0060
SEAM_STRENGTH = {SKIN: 1.05, BELLY: 0.45, SCUTE: 0.55, SPOT: 0.80, EYE: 0.16}
SEAM_SMUDGE_STRENGTH = {SKIN: 0.24, BELLY: 0.12, SCUTE: 0.30, SPOT: 0.20, EYE: 0.06}


# ============================================================================================== distance functions


def union(a, b, k):
    """The nearer of two parts, blended within k."""
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.minimum(a, b) - h * h * k / 4


def cut(a, b, k):
    """The part of a inside b, with the edge rounded within k."""
    return -union(-a, -b, k)


def ellipsoid(p, center, radii):
    q = (p - np.asarray(center)) / np.asarray(radii)
    k0 = np.sqrt((q * q).sum(1))
    k1 = np.sqrt(((q / np.asarray(radii)) ** 2).sum(1))
    return np.where(k1 > 1e-9, k0 * (k0 - 1) / np.maximum(k1, 1e-9), -min(radii))


def segment(p, a, b, ra, rb):
    ab = b - a
    t = np.clip(((p - a) @ ab) / (ab @ ab), 0, 1)
    d = p - a - t[:, None] * ab
    return np.sqrt((d * d).sum(1)) - (ra + (rb - ra) * t)


def spline(xs, ys, x):
    """A smooth curve through points that does not overshoot them, held flat past its ends."""
    h, d = np.diff(xs), np.diff(ys) / np.diff(xs)
    m = np.zeros_like(ys)
    same = d[:-1] * d[1:] > 0
    w1, w2 = 2 * h[1:] + h[:-1], h[1:] + 2 * h[:-1]
    m[1:-1][same] = ((w1 + w2)[same]) / (w1[same] / d[:-1][same] + w2[same] / d[1:][same])
    m[0], m[-1] = d[0], d[-1]
    x = np.clip(x, xs[0], xs[-1])
    i = np.clip(np.searchsorted(xs, x) - 1, 0, len(xs) - 2)
    t = (x - xs[i]) / h[i]
    return (
        ys[i] * (1 + 2 * t) * (1 - t) ** 2
        + h[i] * m[i] * t * (1 - t) ** 2
        + ys[i + 1] * t * t * (3 - 2 * t)
        + h[i] * m[i + 1] * t * t * (t - 1)
    )


def chain(p, balls, steps, widths=None):
    """Spheres, as rows of x, y, z, radius, joined in order by a smooth tube. Widths stretch it across, by its y."""
    at = np.arange(len(balls), dtype=float)
    fine = np.linspace(0, len(balls) - 1, steps)
    c = np.stack([spline(at, balls[:, i], fine) for i in range(4)], 1)
    wide = np.ones(len(p)) if widths is None else spline(balls[:, 1], widths, p[:, 1])
    q = np.stack([p[:, 0] / wide, p[:, 1], p[:, 2]], 1)
    d, slope = np.full(len(p), np.inf), np.ones(len(p))
    for a, b in zip(c[:-1], c[1:]):
        ab = b[:3] - a[:3]
        t = np.clip(((q - a[:3]) @ ab) / (ab @ ab), 0, 1)
        e = q - a[:3] - t[:, None] * ab
        long = np.sqrt((e * e).sum(1))
        here = long - (a[3] + (b[3] - a[3]) * t)
        nearer = here < d
        d = np.where(nearer, here, d)
        if widths is not None:  # keeps distances true where it is stretched, so blends stay even
            stretched = np.sqrt((e[:, 0] / wide) ** 2 + e[:, 1] ** 2 + e[:, 2] ** 2) / np.maximum(long, 1e-9)
            slope = np.where(nearer, np.maximum(stretched, 0.3), slope)
    return d / slope


def spine(rows):
    """Spheres on the middle plane, and their widths, from rows of y, z, radius, width over height."""
    return np.stack([0 * rows[:, 0], rows[:, 0], rows[:, 1], rows[:, 2]], 1), rows[:, 3]


def mirrored(p):
    return p * np.array([-1.0, 1.0, 1.0])


def both_sides(part, p, k):
    return union(part(p), part(mirrored(p)), k)


# ============================================================================================== parts of the skin


def body(p):
    balls, widths = spine(SPINE)
    return chain(p, balls, 121, widths)


def mouth_height(x):
    return MOUTH_Z + MOUTH_CURVE * x**4


def nostril(p):
    q = p - np.array(NOSTRIL_CENTER)
    c, s = np.cos(NOSTRIL_TILT), np.sin(NOSTRIL_TILT)
    return ellipsoid(np.stack([c * q[:, 0] - s * q[:, 2], q[:, 1], s * q[:, 0] + c * q[:, 2]], 1), (0, 0, 0), NOSTRIL_RADII)


def brow(p):
    lid = ellipsoid(p, BROW_CENTER, BROW_RADII)
    facing = np.array(EYE_OPENING) / np.linalg.norm(EYE_OPENING)
    return cut(lid, (p - np.array(EYE_CENTER)) @ facing + EYE_OPENING_BACK, BLEND_LID)


def head(p):
    nose = both_sides(lambda q: ellipsoid(q, NOSE_CENTER, NOSE_RADII), p, 0.02)
    balls, widths = spine(MUZZLE)
    upper = union(chain(p, balls, 61, widths), both_sides(lambda q: chain(q, LIP, 46), p, 0.03), BLEND_ROLL)
    upper = union(upper, nose, BLEND_NOSE)
    upper = union(upper, ellipsoid(p, BRIDGE_CENTER, BRIDGE_RADII), BLEND_BRIDGE)
    x = p[:, 0]
    under = (mouth_height(x) - p[:, 2]) / np.sqrt(1 + (4 * MOUTH_CURVE * x**3) ** 2)
    upper = cut(upper, under, BLEND_LIP)
    upper = cut(upper, -both_sides(nostril, p, 0.004), BLEND_NOSTRIL)
    snout = union(upper, ellipsoid(p, JAW_CENTER, JAW_RADII), BLEND_MOUTH)
    snout = snout + MOUTH_GROOVE * np.exp(-((under - 0.001) / MOUTH_GROOVE_WIDTH) ** 2)
    skull = ellipsoid(p, CRANIUM_CENTER, CRANIUM_RADII)
    skull = union(skull, both_sides(lambda q: ellipsoid(q, CHEEK_CENTER, CHEEK_RADII), p, 0.02), BLEND_CHEEK)
    skull = union(skull, both_sides(brow, p, 0.03), BLEND_BROW)
    d = union(snout, skull, BLEND_FACE)
    corner = p - np.array(MOUTH_CORNER)
    corner[:, 0] = np.abs(p[:, 0]) - MOUTH_CORNER[0]
    return d + MOUTH_CORNER_DEPTH * np.exp(-(corner * corner).sum(1) / MOUTH_CORNER_RADIUS**2)


def toe(p, foot, x, y):
    tip = np.array([x, y, TOE_RADIUS])
    root = tip + TOE_LENGTH * (np.array([foot[0][0], foot[0][1], TOE_RADIUS + TOE_ROOT_RISE]) - tip)
    return segment(p, tip, root, TOE_RADIUS, TOE_ROOT_RADIUS)


def leg(p, limb, foot, toes):
    first, *rest = (toe(p, foot, x, y) for x, y in toes)
    paw = first
    for other in rest:
        paw = union(paw, other, BLEND_TOE)
    d = union(chain(p, limb, 33), ellipsoid(p, *foot), BLEND_ANKLE)
    d = union(d, paw, BLEND_PAW)
    return cut(d, -p[:, 2], BLEND_SOLE)


def legs(p):
    left = p.copy()
    left[:, 0] = np.abs(p[:, 0])  # the legs are far enough apart not to meet in the middle
    return np.minimum(leg(left, FRONT_LIMB, FRONT_FOOT, FRONT_TOES), leg(left, HIND_LIMB, HIND_FOOT, HIND_TOES))


def skin(p):
    return union(union(body(p), head(p), BLEND_NECK), legs(p), BLEND_LEG)


def gradient(field, p, e=4e-4):
    g = np.zeros_like(p)
    for s in np.array([(1, 1, 1), (1, -1, -1), (-1, 1, -1), (-1, -1, 1)], float):
        g += s * field(p + e * s)[:, None]
    return g / (4 * e)


def onto(field, p, steps=3):
    """Points moved onto the surface of a field."""
    for _ in range(steps):
        g = gradient(field, p)
        p = p - (field(p) / np.maximum((g * g).sum(1), 0.05))[:, None] * g
    return p


# ---------------------------------------------------------------------------------------------- where colors change


def above(line, y, z):
    """How far a point is above a line drawn by y and z, straight to the line, so it stays even where it is steep."""
    here, e = spline(line[:, 0], line[:, 1], y), 0.002
    slope = (spline(line[:, 0], line[:, 1], y + e) - spline(line[:, 0], line[:, 1], y - e)) / (2 * e)
    return (z - here) / np.sqrt(1 + slope * slope)


def belly_side(p):
    """Below 0 where the skin is cream, above 0 where it is green."""
    x, y, z = p.T
    trunk, face, limbs = body(p), head(p), legs(p)
    on_body = above(BODY_LINE, y, z)
    on_head = np.maximum(z - mouth_height(x) + 0.0015, above(HEAD_LINE, y, z))
    t = np.clip((trunk - face) / 0.03 + 0.5, 0, 1)
    side = on_body + (on_head - on_body) * t * t * (3 - 2 * t)
    return cut(side, np.minimum(trunk, face) - limbs, 0.010)


def spot_side(p):
    """Below 0 inside a spot."""
    q = np.stack([np.abs(p[:, 0]), p[:, 1], p[:, 2]], 1)
    d = np.min([np.linalg.norm(q - c, axis=1) - r for c, r in SPOT_CENTERS], axis=0)
    return np.maximum(d, np.minimum(body(p), head(p)) - legs(p))


SPOT_CENTERS = [(onto(body, np.array([c], float), 8)[0], r) for c, r in SPOTS]


# ============================================================================================== meshing the skin


def surface_net(field, low, high, step):
    """Quads around the zero surface of a field, one vertex for each grid cell it passes through."""
    axes = [np.arange(a, b + step, step) for a, b in zip(low, high)]
    shape = tuple(len(a) for a in axes)
    # A coarse pass finds the points near the surface, and only those are sampled finely.
    skip = 4
    coarse_axes = [np.append(a[::skip], a[-1]) for a in axes]
    grid = np.stack(np.meshgrid(*coarse_axes, indexing="ij"), -1)
    coarse = field(grid.reshape(-1, 3)).reshape(grid.shape[:3])
    pick = [np.minimum((np.arange(n) + skip // 2) // skip, len(c) - 1) for n, c in zip(shape, coarse_axes)]
    values = coarse[np.ix_(*pick)].astype(np.float32)
    near = np.argwhere(np.abs(values) < 1.8 * skip * step)
    for part in np.array_split(near, max(1, len(near) // 200000)):
        points = np.stack([axes[i][part[:, i]] for i in range(3)], 1)
        values[tuple(part.T)] = field(points)
    inside = values < 0

    cells = np.zeros(tuple(n - 1 for n in shape), np.uint8)
    for i, j, k in np.ndindex(2, 2, 2):
        cells += inside[i : shape[0] - 1 + i, j : shape[1] - 1 + j, k : shape[2] - 1 + k]
    crossed = np.argwhere((cells > 0) & (cells < 8))
    index = np.full(cells.shape, -1, np.int64)
    index[tuple(crossed.T)] = np.arange(len(crossed))

    total, count = np.zeros((len(crossed), 3)), np.zeros(len(crossed))
    corners = np.array(list(np.ndindex(2, 2, 2)))
    for a in corners:
        for axis in range(3):
            if a[axis]:
                continue
            b = a.copy()
            b[axis] = 1
            va, vb = values[tuple((crossed + a).T)], values[tuple((crossed + b).T)]
            hit = (va < 0) != (vb < 0)
            t = np.where(hit, va / np.where(hit, va - vb, 1), 0)
            total += np.where(hit, 1, 0)[:, None] * (a + t[:, None] * (b - a))
            count += hit
    verts = np.array(low) + (crossed + total / count[:, None]) * step

    quads = []
    for axis in range(3):
        u, v = (axis + 1) % 3, (axis + 2) % 3
        one = [slice(None)] * 3
        two = [slice(None)] * 3
        one[axis], two[axis] = slice(0, -1), slice(1, None)
        edges = np.argwhere(inside[tuple(one)] != inside[tuple(two)])
        edges = edges[(edges[:, u] > 0) & (edges[:, v] > 0)]
        starts = inside[tuple(edges.T)]
        ring = []
        for du, dv in ((1, 1), (0, 1), (0, 0), (1, 0)):
            c = edges.copy()
            c[:, u] -= du
            c[:, v] -= dv
            ring.append(index[tuple(c.T)])
        ring = np.stack(ring, 1)
        quads.append(np.where(starts[:, None], ring, ring[:, ::-1]))
    return verts, np.concatenate(quads)


def neighbors_mean(verts, faces):
    total, count = np.zeros_like(verts), np.zeros(len(verts))
    n = faces.shape[1]
    for i in range(n):
        for a, b in ((faces[:, i], faces[:, (i + 1) % n]), (faces[:, (i + 1) % n], faces[:, i])):
            np.add.at(total, a, verts[b])
            np.add.at(count, a, 1)
    return total / np.maximum(count, 1)[:, None]


def relaxed(verts, faces, field, rounds, strength=0.5):
    """Evens out the spacing of vertices along the surface, without moving them off it."""
    for _ in range(rounds):
        n = gradient(field, verts)
        n /= np.linalg.norm(n, axis=1)[:, None]
        move = strength * (neighbors_mean(verts, faces) - verts)
        verts = onto(field, verts + move - (move * n).sum(1)[:, None] * n, 1)
    return verts


def half_reduced(verts, faces, triangles):
    """The +X half of a mesh, cut on x = 0 and reduced to a number of triangles, fewer lost along the color lines and nostrils."""
    import bmesh

    mesh = bpy.data.meshes.new("half")
    mesh.from_pydata(verts.tolist(), [], faces.tolist())
    bm = bmesh.new()
    bm.from_mesh(mesh)
    everything = bm.verts[:] + bm.edges[:] + bm.faces[:]
    bmesh.ops.bisect_plane(bm, geom=everything, dist=GRID * 0.2, plane_co=(0, 0, 0), plane_no=(1, 0, 0), clear_inner=True)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    thing = bpy.data.objects.new("half", mesh)
    bpy.context.collection.objects.link(thing)
    reduce = thing.modifiers.new("reduce", "DECIMATE")
    reduce.ratio = triangles / len(mesh.polygons)
    points = np.array([v.co for v in mesh.vertices])
    line = np.min([np.abs(belly_side(points)), np.abs(spot_side(points)), np.abs(nostril(points))], axis=0)
    group = thing.vertex_groups.new(name="free")
    for near, weight in ((line >= 0.006, 1.0), (line < 0.006, LINE_WEIGHT)):
        group.add(np.flatnonzero(near).tolist(), weight, "REPLACE")
    reduce.vertex_group, reduce.vertex_group_factor = "free", 1.0
    done = thing.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh()
    v = np.array([c.co for c in done.vertices])
    f = np.array([t.vertices for t in done.polygons])
    bpy.data.objects.remove(thing)
    bpy.data.meshes.remove(mesh)
    return mended(v, f)


def used_only(verts, faces):
    """The vertices that faces use, and the faces renumbered to them."""
    used = np.unique(faces)
    renumber = np.zeros(len(verts), int)
    renumber[used] = np.arange(len(used))
    return verts[used], renumber[faces]


def mended(verts, faces):
    """A mesh without the tiny folds reducing can leave, where more than two faces share an edge."""
    while True:
        edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1)
        unique, count = np.unique(edges, axis=0, return_counts=True)
        folds = unique[count > 2]
        if not len(folds):
            return used_only(verts, faces)
        a, b = folds[0]
        faces = np.where(faces == b, a, faces)
        faces = faces[(faces[:, 0] != faces[:, 1]) & (faces[:, 1] != faces[:, 2]) & (faces[:, 2] != faces[:, 0])]
        _, which, count = np.unique(np.sort(faces, 1), axis=0, return_inverse=True, return_counts=True)
        faces = faces[count[which.ravel()] == 1]  # two faces on the same corners are what is left of a fold


def on_middle(verts, faces):
    """The vertices of the open edge of a half mesh."""
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1)
    unique, count = np.unique(edges, axis=0, return_counts=True)
    middle = np.zeros(len(verts), bool)
    middle[unique[count == 1].ravel()] = True
    return middle


def cut_line(verts, faces, side, field, snap=0.22):
    """Triangles split so that edges run along the line where `side` is 0."""
    middle = on_middle(verts, faces)
    f = side(verts)
    edges = np.unique(np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1), axis=0)
    a, b = edges.T
    hit = f[a] * f[b] < 0
    a, b = a[hit], b[hit]
    t = f[a] / (f[a] - f[b])
    # A vertex close to the line moves onto it, which avoids slivers.
    near = np.concatenate([np.stack([t, a, b], 1)[t < snap], np.stack([1 - t, b, a], 1)[t > 1 - snap]])
    verts, f = verts.copy(), f.copy()
    moved = np.zeros(len(verts), bool)
    start = verts.copy()
    for amount, v, w in near[np.argsort(near[:, 0])]:
        v, w = int(v), int(w)
        if moved[v] or (middle[v] and not middle[w]):
            continue
        verts[v] = start[v] + amount * (start[w] - start[v])
        moved[v] = True
        f[v] = 0
    made = {}
    points = [verts]
    size = len(verts)

    def crossing(i, j):
        nonlocal size
        key = (min(i, j), max(i, j))
        if key not in made:
            s = f[key[0]] / (f[key[0]] - f[key[1]])
            points.append((verts[key[0]] + s * (verts[key[1]] - verts[key[0]]))[None])
            made[key] = size
            size += 1
        return made[key]

    signs = np.sign(f)
    fs = signs[faces]
    whole = ~((fs.min(1) < 0) & (fs.max(1) > 0))
    out = [faces[whole]]
    extra = []
    for tri in faces[~whole]:
        s = signs[tri]
        if (s == 0).any():
            i = int(np.argmax(s == 0))
            o, p, q = tri[i], tri[(i + 1) % 3], tri[(i + 2) % 3]
            m = crossing(p, q)
            extra += [(o, p, m), (o, m, q)]
        else:
            i = int(np.argmax([s[0] != s[1] and s[0] != s[2], s[1] != s[0] and s[1] != s[2], s[2] != s[0] and s[2] != s[1]]))
            o, p, q = tri[i], tri[(i + 1) % 3], tri[(i + 2) % 3]
            m, n = crossing(o, p), crossing(o, q)
            extra += [(o, m, n), (m, p, q), (m, q, n)]
    out.append(np.array(extra, int).reshape(-1, 3))
    verts, faces = np.concatenate(points), np.concatenate(out)
    middle = on_middle(verts, faces)
    verts = onto(field, verts, 2)
    verts[middle, 0] = 0
    return verts, faces


def build_skin():
    # The +X half, with a little past the middle to cut back to it.
    low, high = (-4 * GRID, -0.53, -0.012), (0.30, 0.53, 0.50)
    verts, faces = surface_net(skin, low, high, GRID)
    verts = relaxed(onto(skin, verts), faces, skin, 3)
    verts, faces = half_reduced(verts, faces, SKIN_TRIANGLES // 2)
    middle = on_middle(verts, faces)
    verts = onto(skin, verts, 2)
    verts[middle, 0] = 0
    for side in (belly_side, spot_side):
        verts, faces = cut_line(verts, faces, side, skin)

    centers = verts[faces].mean(1)
    roles = np.full(len(faces), SKIN)
    roles[belly_side(centers) < 0] = BELLY
    roles[spot_side(centers) < 0] = SPOT

    middle = on_middle(verts, faces)
    other = np.arange(len(verts)) + len(verts)
    other[middle] = np.flatnonzero(middle)
    flipped = other[faces][:, ::-1]
    verts, faces = np.concatenate([verts, mirrored(verts)]), np.concatenate([faces, flipped])
    roles = np.concatenate([roles, roles])
    verts, faces = used_only(verts, faces)
    normals = gradient(skin, verts, 0.0012)
    normals /= np.linalg.norm(normals, axis=1)[:, None]
    return verts, faces, roles, normals


# ============================================================================================== eyes, teeth, scutes


def frame(direction, up=(0, 0, 1)):
    """Right, up, and out axes for something that faces a direction."""
    w = np.asarray(direction, float) / np.linalg.norm(direction)
    u = np.cross(up, w)
    u /= np.linalg.norm(u)
    return np.stack([u, np.cross(w, u), w], 1)


def revolved(profile, segments, roles, close=True):
    """A closed shape turned around its out axis, from (radius, height) points that start and end on the axis."""
    turn = np.linspace(0, 2 * np.pi, segments, endpoint=False)
    ring = np.stack([np.cos(turn), np.sin(turn)], 1)
    verts, rows = [], []
    for r, h in profile:
        if r < 1e-9:
            rows.append([len(verts)] * segments)
            verts.append((0, 0, h))
        else:
            rows.append(list(range(len(verts), len(verts) + segments)))
            verts += [(r * c, r * s, h) for c, s in ring]
    faces, kinds = [], []
    for a, b, role in zip(rows[:-1], rows[1:], roles):
        for i in range(segments):
            j = (i + 1) % segments
            quad = [a[i], b[i], b[j], a[j]]
            corners = list(dict.fromkeys(quad))
            tris = [corners] if len(corners) == 3 else [quad[:3], [quad[0], quad[2], quad[3]]]
            faces += tris
            kinds += [role] * len(tris)
    return np.array(verts, float), np.array(faces), np.array(kinds)


def build_eye(side):
    center = np.array(EYE_CENTER) * (side, 1, 1)
    axes = frame(np.array(EYE_GAZE) * (side, 1, 1))
    edge_r, edge_h = EYE_RADIUS * np.sin(PUPIL_ANGLE), EYE_RADIUS * np.cos(PUPIL_ANGLE)
    dome_h = edge_h - np.sqrt(PUPIL_RADIUS**2 - edge_r**2)
    dome = np.linspace(0, np.arcsin(edge_r / PUPIL_RADIUS), 10)
    ball = np.concatenate([np.linspace(PUPIL_ANGLE, np.radians(145), 20)[1:], np.radians([162, 180])])
    profile = [(PUPIL_RADIUS * np.sin(a), dome_h + PUPIL_RADIUS * np.cos(a)) for a in dome]
    profile += [(EYE_RADIUS * np.sin(a), EYE_RADIUS * np.cos(a)) for a in ball]
    profile[-1] = (0, -EYE_RADIUS)
    kinds = [PUPIL] * (len(dome) - 1) + [EYE] * len(ball)
    verts, faces, roles = revolved(profile, EYE_SEGMENTS, kinds)

    # The highlight is a low button on the pupil's dome, on the same side of both, as from one light.
    x, y = GLINT_OFFSET
    out = np.array([x, y, np.sqrt(PUPIL_RADIUS**2 - x * x - y * y)])
    button = [(0, 0.0008), (GLINT_RADIUS * 0.55, 0.0006), (GLINT_RADIUS * 0.9, 0.0001), (GLINT_RADIUS, -0.0006)]
    gv, gf, gr = revolved(button, 20, [GLINT] * 3)
    gv = gv @ frame(out).T + out * (1 + 0.0002 / PUPIL_RADIUS) + np.array([0, 0, dome_h])
    return (
        center + np.concatenate([verts, gv]) @ axes.T,
        np.concatenate([faces, gf + len(verts)]),
        np.concatenate([roles, gr]),
    )


def build_tooth(side):
    jaw = lambda q: ellipsoid(q, JAW_CENTER, JAW_RADII)  # noqa: E731
    ys = np.linspace(-0.52, -0.30, 2201)
    lip = mouth_height(TOOTH_X)
    front = [ys[np.argmax(jaw(np.stack([0 * ys + TOOTH_X, ys, 0 * ys + z], 1)) < 0)] for z in (lip, lip - TOOTH_SHOWS)]
    down = np.array([0, TOOTH_LEAN * (front[1] - front[0]), -TOOTH_SHOWS])
    down /= np.linalg.norm(down)
    start = np.array([TOOTH_X, front[0] - TOOTH_OUT, lip]) - down * TOOTH_HIDDEN
    length = TOOTH_HIDDEN + TOOTH_SHOWS
    reach = length - TOOTH_TIP_RADIUS
    walls = [(TOOTH_RADIUS + (TOOTH_TIP_RADIUS - TOOTH_RADIUS) * t**1.5, reach * t) for t in np.linspace(0, 1, 7)]
    tip = [(TOOTH_TIP_RADIUS * np.cos(a), reach + TOOTH_TIP_RADIUS * np.sin(a)) for a in np.radians([22, 45, 68])]
    profile = [(0, 0)] + walls + tip + [(0, length)]
    verts, faces, roles = revolved(profile, TOOTH_SEGMENTS, [TOOTH] * (len(profile) - 1))
    verts = start + verts @ frame(down, up=(0, -1, 0)).T
    faces, roles = faces[TOOTH_SEGMENTS:, ::-1], roles[TOOTH_SEGMENTS:]  # open at the root, inside the lip
    verts, faces = used_only(verts, faces)
    if side < 0:
        verts, faces = mirrored(verts), faces[:, ::-1]
    return verts, faces, roles


def scute_places():
    """The center, axes, as columns, and radius of each scute."""
    places = []
    for y, x, r in [SCUTE_NECK] + [(y, s * x, r) for y, x, r in SCUTE_PAIRS for s in (1, -1)]:
        zs = np.linspace(0.45, 0.05, 1601)
        top = zs[np.argmax(body(np.stack([0 * zs + x, 0 * zs + y, zs], 1)) < 0)]
        spot = np.array([[x, y, top]])
        up = gradient(body, spot)[0]
        up /= np.linalg.norm(up)
        along = np.array([0, 1, 0]) - up[1] * up
        along /= np.linalg.norm(along)
        places.append((spot[0] - up * r * SCUTE_SINK, np.stack([np.cross(along, up), along, up], 1), r))
    return places


def build_scutes():
    all_verts, all_faces, size = [], [], 0
    for center, axes, r in scute_places():
        segments = int(np.clip(round(SCUTE_SEGMENTS * r / 0.0375), SCUTE_LEAST_SEGMENTS, SCUTE_SEGMENTS))
        angles = np.linspace(0, np.pi * 0.66, max(6, round(segments * 0.3)) + 1)
        profile = [(np.sin(a), np.cos(a)) for a in angles]
        profile[0] = (0, 1)
        verts, faces, _ = revolved(profile, segments, [SCUTE] * (len(profile) - 1))
        verts = center + (verts * np.array(SCUTE_SHAPE) * r) @ axes.T
        # Only what shows above the skin is kept, with a margin tucked under it.
        faces = faces[skin(verts)[faces].max(1) > -0.004]
        verts, faces = used_only(verts, faces)
        all_verts.append(verts)
        all_faces.append(faces + size)
        size += len(verts)
    faces = np.concatenate(all_faces)
    return np.concatenate(all_verts), faces, np.full(len(faces), SCUTE)


# ============================================================================================== detail: tools


def unit(v):
    return v / np.maximum(np.linalg.norm(v, axis=-1, keepdims=True), 1e-12)


def fade(x, low, high):
    """0 below low, 1 above high, and smooth between."""
    t = np.clip((x - low) / (high - low), 0, 1)
    return t * t * (3 - 2 * t)


def noise(p, size, seed):
    """Smooth 3D noise, mostly within -1 to 1, whose bumps are about a size across."""
    rng = np.random.default_rng(seed)
    turn = rng.permutation(256)
    slopes = unit(rng.normal(size=(256, 3))).astype(np.float32)
    q = p / size + rng.uniform(0, 256, 3)
    cell = np.floor(q)
    f = (q - cell).astype(np.float32)
    cell = cell.astype(np.int64)
    s = f * f * f * (f * (f * 6 - 15) + 10)
    total = np.zeros(len(p), np.float32)
    for i, j, k in np.ndindex(2, 2, 2):
        g = slopes[turn[(turn[(turn[(cell[:, 0] + i) & 255] + cell[:, 1] + j) & 255] + cell[:, 2] + k) & 255]]
        dot = g[:, 0] * (f[:, 0] - i) + g[:, 1] * (f[:, 1] - j) + g[:, 2] * (f[:, 2] - k)
        near = [s[:, a] if b else 1 - s[:, a] for a, b in enumerate((i, j, k))]
        total += near[0] * near[1] * near[2] * dot
    return total * 1.9


def near_points(points, point_groups, centers, center_groups, reach):
    """The points of the same group within reach of each center, nearest first, as rows filled out with -1."""
    low = np.minimum(points.min(0), centers.min(0)) - 2 * reach

    def key(cells):
        return (cells[:, 0] * 4096 + cells[:, 1]) * 4096 + cells[:, 2]

    keys = key(np.floor((points - low) / reach).astype(np.int64))
    order = np.argsort(keys, kind="stable")
    keys = keys[order]
    home = np.floor((centers - low) / reach).astype(np.int64)
    rows, hits, gaps = [], [], []
    for step in np.ndindex(3, 3, 3):
        k = key(home + np.array(step) - 1)
        first = np.searchsorted(keys, k, "left")
        count = np.searchsorted(keys, k, "right") - first
        row = np.repeat(np.arange(len(centers)), count)
        hit = order[np.repeat(first - np.cumsum(count) + count, count) + np.arange(count.sum())]
        gap = np.linalg.norm(points[hit] - centers[row], axis=1)
        keep = (gap < reach) & (point_groups[hit] == center_groups[row])
        rows.append(row[keep])
        hits.append(hit[keep])
        gaps.append(gap[keep])
    row, hit = np.concatenate(rows), np.concatenate(hits)
    order = np.lexsort((np.concatenate(gaps), row))
    row, hit = row[order], hit[order]
    count = np.bincount(row, minlength=len(centers))
    near = np.full((len(centers), max(1, count.max())), -1)
    near[row, np.arange(len(row)) - np.repeat(np.cumsum(count) - count, count)] = hit
    return near


def triangle_areas(corners):
    a, b = corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]
    if corners.shape[2] == 2:
        return (a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2
    return np.linalg.norm(np.cross(a, b), axis=1) / 2


def write_grayscale(path, image):
    """An 8 bit grayscale PNG with no color space, since it holds amounts."""
    height, width = image.shape
    up = np.diff(image.astype(np.int16), axis=0, prepend=np.zeros((1, width), np.int16)).astype(np.uint8)
    rows = np.concatenate([np.full((height, 1), 2, np.uint8), up], 1).tobytes()

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    head = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


# ============================================================================================== detail: islands


def split_charts(verts, faces, groups):
    """An island number for each face. Islands never mix groups, and each bends little, so it lies flat evenly."""
    corners = verts[faces]
    centers, areas = corners.mean(1), triangle_areas(corners)
    normals = unit(np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]))
    edges = np.sort(np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]), 1)
    owner = np.tile(np.arange(len(faces)), 3)
    order = np.lexsort((edges[:, 1], edges[:, 0]))
    edges, owner = edges[order], owner[order]
    same = (edges[1:] == edges[:-1]).all(1)
    beside = [[] for _ in faces]
    for a, b in zip(owner[:-1][same].tolist(), owner[1:][same].tolist()):
        if groups[a] == groups[b]:
            beside[a].append(b)
            beside[b].append(a)

    piece = np.full(len(faces), -1)
    pieces = 0
    for start in range(len(faces)):
        if piece[start] >= 0:
            continue
        piece[start], stack = pieces, [start]
        while stack:
            for other in beside[stack.pop()]:
                if piece[other] < 0:
                    piece[other] = pieces
                    stack.append(other)
        pieces += 1

    chart, made = np.full(len(faces), -1), 0
    for number in range(pieces):
        inside = np.flatnonzero(piece == number)
        count = max(1, round(areas[inside].sum() / CHART_AREA))
        if count == 1:
            chart[inside] = made
            made += 1
            continue
        look = np.concatenate([normals[inside], centers[inside] * np.sqrt(0.5 * np.pi / CHART_AREA)], 1)
        seeds = [0]
        gap = np.full(len(inside), np.inf)
        while len(seeds) < count:
            gap = np.minimum(gap, ((look - look[seeds[-1]]) ** 2).sum(1))
            seeds.append(int(np.argmax(gap)))
        middles = look[seeds]
        local = {f: i for i, f in enumerate(inside.tolist())}
        links = [[local[o] for o in beside[f]] for f in inside.tolist()]
        for _ in range(12):
            cost = ((look[:, None] - middles[None]) ** 2).sum(2)
            seeds = [int(np.argmin(cost[:, c])) for c in range(count)]
            given = [-1] * len(inside)
            queue = [(0.0, s, c) for c, s in enumerate(seeds)]
            costs = cost.tolist()
            while queue:
                _, f, c = heapq.heappop(queue)
                if given[f] >= 0:
                    continue
                given[f] = c
                for other in links[f]:
                    if given[other] < 0:
                        heapq.heappush(queue, (costs[other][c], other, c))
            given = np.array(given)
            weight = areas[inside]
            for c in range(count):
                mine = given == c
                if mine.any():
                    middles[c] = (look[mine] * weight[mine, None]).sum(0) / weight[mine].sum()
        for c in np.unique(given):
            chart[inside[given == c]] = made
            made += 1
    return chart


def flattened(verts, faces, chart):
    """Each face's corners laid flat, in texels, with every island at one density and turned to fit a small box."""
    keys, corner = np.unique(chart[:, None] * len(verts) + faces, return_inverse=True)
    mesh = bpy.data.meshes.new("flat")
    mesh.from_pydata(verts[keys % len(verts)].tolist(), [], corner.reshape(-1, 3).tolist())
    mesh.uv_layers.new(name="flat")
    thing = bpy.data.objects.new("flat", mesh)
    bpy.context.collection.objects.link(thing)
    bpy.context.view_layer.objects.active = thing
    thing.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="MINIMUM_STRETCH", iterations=40, margin=0.001)
    bpy.ops.object.mode_set(mode="OBJECT")
    flat = np.zeros(len(faces) * 6, np.float32)
    mesh.uv_layers["flat"].uv.foreach_get("vector", flat)
    flat = flat.reshape(-1, 3, 2).astype(float)
    bpy.data.objects.remove(thing)
    bpy.data.meshes.remove(mesh)

    areas, flat_areas = triangle_areas(verts[faces]), np.abs(triangle_areas(flat))
    for c in range(chart.max() + 1):
        mine = chart == c
        island = flat[mine] * np.sqrt(areas[mine].sum() / flat_areas[mine].sum()) * DETAIL_TEXELS
        best = None
        for angle in np.radians(np.arange(0, 90, 3)):
            turn = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
            turned = island @ turn.T
            size = np.ptp(turned.reshape(-1, 2), axis=0)
            if best is None or size.prod() < best[0]:
                best = (size.prod(), turned - turned.reshape(-1, 2).min(0))
        flat[mine] = best[1]
    return flat


def covered(corners):
    """The texels whose centers are in each triangle: the triangle, column, and row of each."""
    low = np.ceil(corners.min(1) - 0.5).astype(np.int64)
    size = np.maximum(np.floor(corners.max(1) - 0.5).astype(np.int64) - low + 1, 0)
    count = size.prod(1)
    found = []
    for part in np.array_split(np.arange(len(corners)), max(1, count.sum() // 4000000)):
        which = np.repeat(part, count[part])
        step = np.arange(len(which)) - np.repeat(np.cumsum(count[part]) - count[part], count[part])
        x, y = low[which, 0] + step % size[which, 0], low[which, 1] + step // size[which, 0]
        side = np.sign(triangle_areas(corners))[which]
        inside = side != 0
        for i in range(3):
            a, b = corners[which, i], corners[which, (i + 1) % 3]
            inside &= side * ((b[:, 0] - a[:, 0]) * (y + 0.5 - a[:, 1]) - (b[:, 1] - a[:, 1]) * (x + 0.5 - a[:, 0])) >= -1e-3
        found.append((which[inside], x[inside], y[inside]))
    return tuple(np.concatenate(part) for part in zip(*found))


def packed(flat, chart):
    """The islands moved apart onto the smallest power of two texture that holds them, whose first corner stays neutral."""
    cell = 4
    islands = []
    for c in range(chart.max() + 1):
        mine = np.flatnonzero(chart == c)
        shapes = []
        for turn in range(4):
            shape = flat[mine]
            for _ in range(turn):
                shape = np.stack([-shape[..., 1], shape[..., 0]], -1)
            shape = shape - shape.reshape(-1, 2).min(0) + DETAIL_PAD + 1
            _, x, y = covered(shape)
            size = np.ceil((shape.reshape(-1, 2).max(0) + DETAIL_PAD + 1) / cell).astype(int)
            mask = np.zeros((size[1], size[0]), bool)
            mask[y // cell, x // cell] = True
            for _ in range(int(np.ceil(DETAIL_PAD / cell))):
                grown = mask.copy()
                grown[1:] |= mask[:-1]
                grown[:-1] |= mask[1:]
                grown[:, 1:] |= mask[:, :-1]
                grown[:, :-1] |= mask[:, 1:]
                mask = grown
            shapes.append((shape, mask))
        islands.append((mine, shapes))
    islands.sort(key=lambda island: -island[1][0][1].sum())
    needed = sum(shapes[0][1].sum() for _, shapes in islands) * cell * cell
    for width, height in ((1024, 1024), (2048, 1024), (2048, 2048), (4096, 2048), (4096, 4096), (8192, 4096)):
        if needed > width * height:
            continue
        rows, columns = height // cell, width // cell
        taken = np.zeros((rows, columns), np.float32)
        taken[: 16 // cell, : 16 // cell] = 1
        placed = np.zeros_like(flat)
        for mine, shapes in islands:
            spectrum, best = np.fft.rfft2(taken), None
            for shape, mask in shapes:
                h, w = mask.shape
                if h > rows or w > columns:
                    continue
                overlap = np.fft.irfft2(spectrum * np.conj(np.fft.rfft2(mask, taken.shape)), taken.shape)
                free = np.argwhere(overlap[: rows - h + 1, : columns - w + 1] < 0.5)
                if len(free):
                    # Kept toward the left, so what is left over stays in one piece.
                    score = free[:, 1] * 1.0 + w + 0.02 * free[:, 0]
                    i = int(np.argmin(score))
                    if best is None or score[i] < best[0]:
                        best = (score[i], free[i], shape, mask)
            if best is None:
                break
            _, (row, column), shape, mask = best
            taken[row : row + mask.shape[0], column : column + mask.shape[1]] += mask
            placed[mine] = shape + np.array([column, row]) * cell
        else:
            return placed, width, height
    raise RuntimeError("the detail does not fit; lower DETAIL_TEXELS")


# ============================================================================================== detail: marks


def scattered(surface, count, rng):
    """Points spread evenly over a surface, with the normal, group, and face of each."""
    verts, faces = surface["verts"], surface["faces"]
    corners = verts[faces]
    # Faces taken in the order of a curve that fills space keep points drawn along it apart.
    cells = (corners.mean(1) - verts.min(0)) / np.ptp(verts, axis=0).max() * 1023
    code = np.zeros(len(faces), np.int64)
    for bit in range(10):
        for axis in range(3):
            code |= ((cells[:, axis].astype(np.int64) >> bit) & 1) << (3 * bit + axis)
    order = np.argsort(code, kind="stable")
    total = np.cumsum(triangle_areas(corners)[order])
    face = order[np.searchsorted(total, (np.arange(count) + rng.random(count)) / count * total[-1] * 0.999999)]
    a, b = np.sqrt(rng.random(count)), rng.random(count)
    share = np.stack([1 - a, a * (1 - b), a * b], 1)[..., None]
    normals = unit((surface["normals"][faces[face]] * share).sum(1))
    return (corners[face] * share).sum(1), normals, surface["groups"][face], face


def across(normals):
    """Two axes along the surface at each point."""
    helper = np.where(np.abs(normals[:, 2:]) < 0.8, np.array([[0.0, 0, 1]]), np.array([[1.0, 0, 0]]))
    u = unit(np.cross(helper, normals))
    return u, np.cross(normals, u)


def skin_flow(p, normals):
    """The directions ridges run on the skin, and how surely each does, before they wander.

    Most follow the contours of a stack of tilted planes, which circle the head and body and climb toward the back.
    They circle the legs, eyes, nostrils, corners of the mouth, and the body where a leg joins it.
    """
    side = np.where(p[:, :1] < 0, np.array([[-1.0, 1, 1]]), 1.0)
    p, n = p * side, normals * side
    trunk, face, limbs = body(p), head(p), legs(p)
    leg_share = fade(np.minimum(trunk, face) - limbs, -0.004, 0.004)
    head_share = fade(trunk - face, -0.006, 0.006) * (1 - leg_share)
    body_share = (1 - fade(trunk - face, -0.006, 0.006)) * (1 - leg_share)

    def contour(tilt):
        tilt = np.radians(tilt) * np.ones(len(p))
        return np.cross(n, np.stack([0 * tilt, -np.sin(tilt), np.cos(tilt)], 1))

    def around(center):
        return np.cross(n, unit(p - np.array(center)))

    front, hind = (unit(limb[-1, :3] - limb[0, :3]) for limb in (FRONT_LIMB, HIND_LIMB))
    y = p[:, 1]
    eye = np.linalg.norm(p - np.array(EYE_CENTER), axis=1) - EYE_RADIUS
    corner = np.linalg.norm(p - np.array(MOUTH_CORNER), axis=1)
    return side, [
        (np.cross(n, np.where(y[:, None] < 0, front, hind)), leg_share),
        (contour(np.interp(y, [-0.15, 0.03, 0.14, 0.24, 0.45], [34, 26, 14, -6, -14])), body_share),
        (np.cross(n, unit(gradient(legs, p))), 2.0 * body_share * np.exp(-np.maximum(limbs, 0) / 0.020)),
        (contour(20), head_share),
        (around(EYE_CENTER), 3.0 * head_share * np.exp(-np.maximum(eye, 0) / 0.016)),
        (around(NOSTRIL_CENTER), 2.5 * head_share * np.exp(-np.maximum(nostril(p), 0) / 0.007)),
        (around(MOUTH_CORNER), 1.8 * head_share * np.exp(-((corner / 0.048) ** 2))),
        (np.cross(n, np.cross(np.array([[1.0, 0, 0]]), n)), np.full(len(p), 0.08)),
    ]


def ridge_flow(p, normals, groups, near, rng):
    """The direction ridges run at each point: worked out by part, turned at random, evened out, and curled into whorls."""
    u, v = across(normals)
    twice = np.zeros((len(p), 2))  # directions as doubled angles, so opposite ones agree

    def add(where, way, weight):
        a, b = (way * u[where]).sum(1), (way * v[where]).sum(1)
        twice[where] += weight[:, None] * np.stack([a * a - b * b, 2 * a * b], 1)

    skin_points = np.flatnonzero(groups == 0)
    side, ways = skin_flow(p[skin_points], normals[skin_points])
    for way, weight in ways:
        add(skin_points, way * side, weight)
    for group in np.unique(groups[groups > 0]):  # scutes and eyes are each rolled their own way
        mine = np.flatnonzero(groups == group)
        axis = unit(rng.normal(size=3) * (1, 1, 0.5))
        add(mine, np.cross(normals[mine], axis), np.ones(len(mine)))

    def turned(angles):
        c, s = np.cos(2 * angles), np.sin(2 * angles)
        return np.stack([c * twice[:, 0] - s * twice[:, 1], s * twice[:, 0] + c * twice[:, 1]], 1)

    wander = noise(p, FLOW_WANDER_SIZE, RIDGE_SEED + 1) + 0.45 * noise(p, FLOW_WANDER_SIZE * 0.38, RIDGE_SEED + 2)
    twice = unit(turned(np.radians(FLOW_WANDER) * wander))

    for center in rng.choice(len(p), WHORLS, replace=False):
        radius = rng.uniform(*WHORL_RADII)
        slide = rng.normal(size=2) * 0.45 * radius
        middle = p[center] + slide[0] * u[center] + slide[1] * v[center]
        gap = np.linalg.norm(p - p[center], axis=1)
        mine = np.flatnonzero((gap < radius) & (groups == groups[center]))
        add(mine, np.cross(normals[mine], unit(p[mine] - middle)), 4 * fade(1 - gap[mine] / radius, 0, 0.6))

    for _ in range(3):
        angle = np.arctan2(twice[:, 1], twice[:, 0]) / 2
        way = np.cos(angle)[:, None] * u + np.sin(angle)[:, None] * v
        total = np.zeros_like(twice)
        for column in range(min(9, near.shape[1])):
            other = near[:, column]
            a, b = (way[other] * u).sum(1), (way[other] * v).sum(1)
            total += (other >= 0)[:, None] * np.stack([a * a - b * b, 2 * a * b], 1)
        twice = total
    angle = np.arctan2(twice[:, 1], twice[:, 0]) / 2
    return np.cos(angle)[:, None] * u + np.sin(angle)[:, None] * v


def lay_strokes(surface, spacing, seed):
    """Short strokes of parallel lines all over a surface, each shifted toward lining up with the strokes around it.

    A stroke is a wave across the flow, `spacing` apart, that fades out along and across its lines. Lined up in part,
    they make lines that keep their spacing, break off, and fork where they must, as fingerprints and brushed clay do.
    """
    rng = np.random.default_rng(seed)
    along, broad = RIDGE_LENGTH * spacing, RIDGE_BREADTH * spacing
    count = int(triangle_areas(surface["verts"][surface["faces"]]).sum() / (0.81 * along * broad))
    p, normals, groups, _ = scattered(surface, count, rng)
    near = near_points(p, groups, p, groups, 1.8 * along)[:, 1:]  # each is its own nearest
    way = ridge_flow(p, normals, groups, near, rng)
    turn = np.radians(RIDGE_STRAY) * rng.normal(size=(count, 1))
    way = np.cos(turn) * way + np.sin(turn) * np.cross(normals, way)
    pace = 2 * np.pi / (spacing * np.exp(RIDGE_SPACING_VARIES * (noise(p, 0.035, seed + 3) + 0.4 * rng.normal(size=count))))
    wave = np.cross(normals, way) * pace[:, None]

    gap = p[:, None] - p[near]
    run = (gap * way[near]).sum(2)
    pull = np.exp(-((gap**2).sum(2) - run**2) / (2 * broad**2) - run**2 / (2 * along**2)) * (near >= 0)
    pull *= np.clip((normals[:, None] * normals[near]).sum(2), 0, 1)
    sign = np.where((wave[:, None] * wave[near]).sum(2) < 0, -1.0, 1.0)
    ahead = sign * (wave[near] * gap).sum(2)
    phase = rng.uniform(0, 2 * np.pi, count)
    for _ in range(RIDGE_ROUNDS):
        some = rng.random(count) < 0.5
        told = ahead[some] + sign[some] * phase[near[some]]
        phase[some] = np.arctan2((pull[some] * np.sin(told)).sum(1), (pull[some] * np.cos(told)).sum(1))
    force = 0.15 + 0.85 * rng.random(count) ** 1.5
    centers = surface["verts"][surface["faces"]].mean(1)
    return {
        "p": p.astype(np.float32),
        "normals": normals.astype(np.float32),
        "groups": groups,
        "way": way.astype(np.float32),
        "wave": wave.astype(np.float32),
        "phase": phase.astype(np.float32),
        "force": force.astype(np.float32),
        "along": along,
        "broad": broad,
        "near": near_points(p, groups, centers, surface["groups"], 2.0 * along + 0.003),
    }


def lines_at(strokes, p, normals, face):
    """How light the lines are at each point, about -1 in a groove to 1 on a ridge, fading out where strokes disagree."""
    near = strokes["near"][face]
    near = near[:, : (near >= 0).sum(1).max()]
    gap = p[:, None] - strokes["p"][near]
    run = np.einsum("ikj,ikj->ik", gap, strokes["way"][near])
    far = np.einsum("ikj,ikj->ik", gap, gap) - run * run
    pull = np.exp(-far / (2 * strokes["broad"] ** 2) - run * run / (2 * strokes["along"] ** 2))
    pull *= strokes["force"][near] * (near >= 0)
    pull *= np.clip(np.einsum("ij,ikj->ik", normals, strokes["normals"][near]), 0, 1)
    wave = strokes["wave"][near]
    sign = np.where(np.einsum("ikj,ij->ik", wave, wave[:, 0]) < 0, np.float32(-1), np.float32(1))
    angle = sign * (np.einsum("ikj,ikj->ik", wave, gap) + strokes["phase"][near])
    a, b = (pull * np.cos(angle)).sum(1), (pull * np.sin(angle)).sum(1)
    size = np.maximum(np.sqrt(a * a + b * b), 1e-9)
    height = 1 - 2 * np.clip((1 - a / size) / 2, 0, 1) ** 1.9  # broad ridges and narrow grooves
    lit = RELIEF * b / size * unit(wave[:, 0])[:, 2]
    return (height + lit) * fade(size / np.maximum(pull.sum(1), 1e-9), 0.02, 0.55)


def drag_lines(surface, strokes, first, lengths, widths, steps, stray, bend, rng):
    """Lines that wander over the surface from some of its points, roughly along the flow, as chains of short straight ones.

    `first` is the points, normals, and groups they start from, and `stray` and `bend` how far they turn from the flow
    at the start and at each step, in radians.
    """
    p, normals, groups = first
    count = len(p)
    guides = strokes["p"].astype(float), strokes["groups"]

    def guide(at):
        return near_points(*guides, at, groups, 0.014)[:, 0]

    by = guide(p)
    way = strokes["way"][by] * rng.choice([-1, 1], count)[:, None]
    way = unit(way - (way * normals).sum(1)[:, None] * normals)
    step = lengths[0] * (lengths[1] / lengths[0]) ** rng.random(count) / steps
    width = rng.uniform(*widths, count)
    path = [p]
    for number in range(steps):
        turn = rng.normal(size=count) * (bend if number else stray)
        way = np.cos(turn)[:, None] * way + np.sin(turn)[:, None] * np.cross(normals, way)
        ahead = p + way * step[:, None]
        by = guide(ahead)
        normals = strokes["normals"][by].astype(float)
        ahead -= ((ahead - strokes["p"][by]) * normals).sum(1)[:, None] * normals
        p = np.where(((by >= 0) & (np.linalg.norm(ahead - p, axis=1) < 1.5 * step))[:, None], ahead, p)
        way = unit(way - (way * normals).sum(1)[:, None] * normals)
        path.append(p)
    path = np.stack(path)
    depth = np.sin(np.pi * np.linspace(0.06, 0.94, steps + 1)) ** 0.6 * rng.uniform(0.35, 1.0, (count, 1))
    ends = [part.reshape(-1, 3).astype(np.float32) for part in (path[:-1], path[1:])]
    centers = surface["verts"][surface["faces"]].mean(1)
    reach = lengths[1] / steps / 2 + 3.5 * widths[1] + 0.004
    return {
        "ends": ends,
        "width": np.tile(width, steps).astype(np.float32),
        "depths": [depth.T[:-1].ravel().astype(np.float32), depth.T[1:].ravel().astype(np.float32)],
        "near": near_points((ends[0] + ends[1]) / 2.0, np.tile(groups, steps), centers, surface["groups"], reach),
    }


def split_cracks(surface, strokes):
    rng = np.random.default_rng(CRACK_SEED)
    p, normals, groups, _ = scattered(surface, CRACKS * 12, rng)
    # More of them open where clay bends: beside the seams, between the eyes, and behind the head.
    trunk, face, limbs = body(p), head(p), legs(p)
    by_seam = np.minimum(np.maximum(np.abs(trunk), np.abs(face)), np.maximum(np.abs(np.minimum(trunk, face)), np.abs(limbs)))
    crown = np.exp(-(((p - np.array([0, -0.245, 0.345])) / np.array([0.05, 0.07, 0.07])) ** 2).sum(1))
    liking = np.where(groups == 0, 0.30 + np.exp(-by_seam / 0.014) + 2.0 * crown, 0.45)
    first = rng.choice(len(p), CRACKS, replace=False, p=liking / liking.sum())
    first = p[first], normals[first], groups[first]
    return drag_lines(surface, strokes, first, CRACK_LENGTHS, CRACK_WIDTHS, 9, 0.5, 0.42, rng)


def cut_scratches(surface, strokes):
    """Two sets of scratches, those cut in and those raised."""
    rng = np.random.default_rng(SCRATCH_SEED)
    p, normals, groups, _ = scattered(surface, SCRATCHES, rng)
    raised = rng.random(SCRATCHES) < SCRATCH_RAISED
    return [
        drag_lines(surface, strokes, (p[some], normals[some], groups[some]), SCRATCH_LENGTHS, SCRATCH_WIDTHS, 4, 0.22, 0.16, rng)
        for some in (~raised, raised)
    ]


def dragged_at(lines, p, face, lip_height=0.45):
    """How deep the lines are at each point, up to 1, less a lip along each side, brighter on the side that faces up."""
    (a, b), width, (deep_a, deep_b), near = lines["ends"], lines["width"], lines["depths"], lines["near"]
    groove, lip = np.zeros(len(p), np.float32), np.zeros(len(p), np.float32)
    for column in range(near.shape[1]):
        line = near[face, column]
        some = np.flatnonzero(line >= 0)
        if not len(some):
            break
        line, q = line[some], p[some]
        run = b[line] - a[line]
        t = np.clip(((q - a[line]) * run).sum(1) / np.maximum((run * run).sum(1), 1e-12), 0, 1)
        off = (q - a[line] - t[:, None] * run) / width[line][:, None]
        gap = np.linalg.norm(off, axis=1)
        deep = deep_a[line] + (deep_b[line] - deep_a[line]) * t
        groove[some] = np.maximum(groove[some], deep * np.exp(-gap * gap))
        up = 1 - RELIEF * np.clip(off[:, 2] / np.maximum(gap, 1e-6), -1, 1)
        lip[some] = np.maximum(lip[some], deep * up * np.exp(-((gap - 2.0) ** 2) * 1.2))
    return groove - lip_height * lip * (1 - groove)


def scatter_pits(surface):
    rng = np.random.default_rng(PIT_SEED)
    p, _, groups, _ = scattered(surface, PITS + CRUMBS, rng)
    kind = np.where(rng.permutation(len(p)) < PITS, -1.0, 0.8) * rng.uniform(0.4, 1.0, len(p))
    radius = rng.uniform(*PIT_RADII, len(p))
    centers = surface["verts"][surface["faces"]].mean(1)
    near = near_points(p, groups, centers, surface["groups"], 2.5 * PIT_RADII[1] + 0.004)
    return p.astype(np.float32), kind.astype(np.float32), radius.astype(np.float32), near


def pits_at(pits, p, face):
    centers, kind, radius, near = pits
    total = np.zeros(len(p), np.float32)
    for column in range(near.shape[1]):
        pit = near[face, column]
        some = np.flatnonzero(pit >= 0)
        if not len(some):
            break
        pit = pit[some]
        off = (p[some] - centers[pit]) / radius[pit][:, None]
        gap = np.linalg.norm(off, axis=1)
        # A crumb is lighter above its middle, and a pit below it, where each faces up.
        total[some] += kind[pit] * (np.exp(-gap * gap) + RELIEF * off[:, 2] * np.exp(-0.6 * gap * gap))
    return total


def seam_parts(surface, places):
    """How far each vertex is from the two parts that meet at each kind of seam, or 1 where it has none.

    Kept apart until a texel is painted, since each changes evenly across a face, and the farther of the two is close
    to 0 only along the seam.
    """
    p, group = surface["verts"], surface["vert_groups"]
    parts = np.ones((len(p), len(SEAM_KINDS), 2))
    on_skin = group == 0
    q = p[on_skin] * np.where(p[on_skin][:, :1] < 0, np.array([[-1.0, 1, 1]]), 1.0)
    trunk, face, limbs = body(q), head(q), legs(q)
    mine = np.ones((len(q), len(SEAM_KINDS), 2))
    mine[:, 0] = np.stack([trunk, face], 1) - BLEND_NECK / 4
    mine[:, 1] = np.stack([np.minimum(trunk, face), limbs], 1) - BLEND_LEG / 4
    front = q[:, 1] < 0
    toes = [np.where(front, toe(q, FRONT_FOOT, *f), toe(q, HIND_FOOT, *h)) for f, h in zip(FRONT_TOES, HIND_TOES)]
    mine[:, 2] = np.stack(toes[:2], 1) - BLEND_TOE / 4
    mine[:, 3] = np.stack(toes[1:], 1) - BLEND_TOE / 4
    mine[:, 4] = (np.linalg.norm(q - np.array(EYE_CENTER), axis=1) - EYE_RADIUS)[:, None]
    bumps = [ellipsoid((p[on_skin] - c) @ axes, (0, 0, 0), np.array(SCUTE_SHAPE) * r) for c, axes, r in places]
    mine[:, 5] = np.min(bumps, axis=0)[:, None]
    x = q[:, 0]
    under = (mouth_height(x) - q[:, 2]) / np.sqrt(1 + (4 * MOUTH_CURVE * x**3) ** 2)
    past = 3 * np.maximum(q[:, 1] - MOUTH_CORNER[1], 0) + 3 * np.maximum(face - trunk, 0)  # behind the corner, or not on the head
    mine[:, 6] = np.stack([under, past], 1)
    parts[on_skin] = mine
    parts[~on_skin, 5] = skin(p[~on_skin])[:, None]
    return parts.astype(np.float32)


def folds_at(p, normals, roles, parts):
    trunk, face = parts[:, 0].T
    rest, limbs = parts[:, 1].T
    slope = np.sqrt(np.maximum(1 - normals[:, 2] ** 2, 0.05))
    z = p[:, 2] + FOLD_WOBBLE * noise(p, 0.05, FOLD_SEED) + 0.25 * FOLD_WOBBLE * noise(p, 0.012, FOLD_SEED + 1)
    broken = fade(noise(p, 0.040, FOLD_SEED + 2), -0.65, 0.05)
    total = np.zeros(len(p), np.float32)

    def fold(height, where):
        gap = (z - height) / slope / FOLD_WIDTH
        return where * broken * (0.4 * np.exp(-((np.abs(gap) - 2.2) ** 2)) - np.exp(-gap * gap))

    chest = (roles == BELLY) * fade(face - trunk, 0.0, 0.012) * fade(0.01 - p[:, 1], 0, 0.06) * fade(slope, 0.35, 0.6)
    for height in FOLD_BELLY:
        total += fold(height, chest)
    on_leg = (roles != BELLY) * fade(rest - limbs, 0.002, 0.012)
    for height, where in zip(FOLD_ANKLE, (p[:, 1] < 0, p[:, 1] >= 0)):
        total += fold(height, on_leg * where)
    return total


def nostril_calm(p):
    """0 inside the nostrils, which are smooth, and 1 away from them."""
    return fade(nostril(np.concatenate([np.abs(p[:, :1]), p[:, 1:]], 1)), 0.0012, 0.0075)


def by_role(strengths, roles):
    return np.array([strengths.get(role, 0.0) for role in range(len(ROLES))], np.float32)[roles]


# ============================================================================================== detail: painting


def detailed_surface(parts):
    """The faces that take detail, from every part, as one surface. A group is a piece of clay: the skin, a scute, an eye."""
    surface = {name: [] for name in ("verts", "faces", "normals", "groups", "vert_groups", "roles", "part", "face")}
    size = groups = 0
    for number, (name, verts, faces, roles, normals) in enumerate(parts):
        keep = np.isin(roles, DETAIL_ROLES)
        if number == 0:
            keep &= nostril_calm(verts)[faces].max(1) > 0
        else:  # what is tucked under the skin takes none
            keep &= skin(verts)[faces].max(1) > -0.0015
        kept = np.flatnonzero(keep)
        if not len(kept):
            continue
        if normals is None:
            corners = verts[faces]
            flat = np.cross(corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0])
            normals = np.zeros_like(verts)
            for i in range(3):
                np.add.at(normals, faces[:, i], flat)
            normals = unit(normals)
        group = np.zeros(len(verts), int)
        if number:  # the pieces are apart, so each vertex takes the lowest number it is joined to
            group = np.arange(len(verts))
            while True:
                lowest = group.copy()
                for i in range(3):
                    np.minimum.at(lowest, faces[:, i], group[faces].min(1))
                if (lowest == group).all():
                    break
                group = lowest
            group = np.unique(group, return_inverse=True)[1]
        group = group + groups
        groups = group.max() + 1
        for key, value in {
            "verts": verts,
            "normals": normals,
            "vert_groups": group,
            "faces": faces[kept] + size,
            "groups": group[faces[kept, 0]],
            "roles": roles[kept],
            "part": np.full(len(kept), number),
            "face": kept,
        }.items():
            surface[key].append(value)
        size += len(verts)
    return {key: np.concatenate(value) for key, value in surface.items()}


def paint_detail(parts, path):
    """Paints the detail texture, and returns each part's UVs on it, a row of three corners for each face."""
    surface = detailed_surface(parts)
    verts, faces, roles = surface["verts"], surface["faces"], surface["roles"]
    chart = split_charts(verts, faces, 2 * surface["groups"] + (roles == BELLY))
    flat, width, height = packed(flattened(verts, faces, chart), chart)

    owner = np.full((height, width), -1, np.int32)
    face, x, y = covered(flat)
    owner[y, x] = face
    owned = owner >= 0
    for _ in range(DETAIL_PAD):  # past its edges, an island goes on with its nearest face
        grown = owner.copy()
        for to, by in (((slice(1, None),), (slice(-1),)), ((slice(-1),), (slice(1, None),))):
            for wide in ((), (slice(None),)):
                here, there = grown[wide + to], owner[wide + by]
                np.copyto(here, there, where=(here < 0) & (there >= 0))
        owner = grown
    texels = np.flatnonzero(owner.ravel() >= 0)
    face = owner.ravel()[texels]
    order = np.argsort(face, kind="stable")
    texels, face = texels[order], face[order]

    ridges = [lay_strokes(surface, spacing, RIDGE_SEED + 20 * i) for i, spacing in enumerate(RIDGE_SPACINGS)]
    wrinkles = lay_strokes(surface, WRINKLE_SPACING, WRINKLE_SEED)
    cracks, (cuts, burrs), pits = split_cracks(surface, ridges[0]), cut_scratches(surface, ridges[0]), scatter_pits(surface)
    seams = seam_parts(surface, scute_places())
    seam_depth = np.array(list(SEAM_KINDS.values()), np.float32)
    group_tone = np.random.default_rng(PRESS_SEED + 9).uniform(-0.6, 0.6, surface["groups"].max() + 1).astype(np.float32)
    group_tone[0] = 0

    corners, points = flat, verts[faces]
    edge = np.stack([corners[:, 1] - corners[:, 0], corners[:, 2] - corners[:, 0]], 1)
    det = edge[:, 0, 0] * edge[:, 1, 1] - edge[:, 0, 1] * edge[:, 1, 0]
    det = np.where(np.abs(det) < 1e-6, 1e-6, det)

    def paint(part):
        f = face[part]
        at = np.stack([texels[part] % width, texels[part] // width], 1) + 0.5 - corners[f, 0]
        b1 = (at[:, 0] * edge[f, 1, 1] - at[:, 1] * edge[f, 1, 0]) / det[f]
        b2 = (at[:, 1] * edge[f, 0, 0] - at[:, 0] * edge[f, 0, 1]) / det[f]
        share = np.stack([1 - b1 - b2, b1, b2], 1)
        inside = np.clip(share, 0, 1)
        inside /= inside.sum(1)[:, None]
        p, held = np.einsum("ij,ijk->ik", share, points[f]), np.einsum("ij,ijk->ik", inside, points[f])
        far = np.linalg.norm(p - held, axis=1) > 1.6 * DETAIL_PAD / DETAIL_TEXELS
        p = np.where(far[:, None], held, p)
        inside = inside.astype(np.float32)
        n = unit(np.einsum("ij,ijk->ik", inside, surface["normals"][faces[f]])).astype(np.float32)
        meets = np.einsum("ij,ijkl->ikl", inside, seams[faces[f]])
        role = roles[f]
        rest, limbs = meets[:, 1].T
        on_leg = fade(rest - limbs, -0.002, 0.006) * (surface["groups"][f] == 0)

        q = np.stack([noise(p, RIDGE_WAVER_SIZE, RIDGE_SEED + 5 + i) for i in range(3)], 1) * RIDGE_WAVER + p
        q = q.astype(np.float32)
        pressed = RIDGE_FAINTEST + (1 - RIDGE_FAINTEST) * fade(noise(p, RIDGE_PATCHES, RIDGE_SEED + 8), -0.45, 0.45)
        by_toes = 1 - (1 - TOE_MARKS) * on_leg * fade(0.055 - p[:, 2], 0, 0.02)
        pressed *= by_toes
        finer = fade(noise(p, RIDGE_PATCHES, RIDGE_SEED + 9), -0.35, 0.35)
        wide, fine = (lines_at(strokes, q, n, f) for strokes in ridges)
        amount = by_role(RIDGE_STRENGTH, role) * pressed * ((1 - 0.65 * finer) * wide + (0.35 + 0.65 * finer) * fine)
        folded = by_toes * fade(noise(p, 0.05, WRINKLE_SEED + 8), -0.5, 0.4)
        amount += by_role(WRINKLE_STRENGTH, role) * folded * (1 + (WRINKLE_LEGS - 1) * on_leg) * lines_at(wrinkles, q, n, f)

        soft = 0.65 * noise(p, PRESS_SIZES[0], PRESS_SEED) + 0.6 * noise(p, PRESS_SIZES[1], PRESS_SEED + 1)
        amount += by_role(PRESS_STRENGTH, role) * (soft + group_tone[surface["groups"][f]])
        grain = 0.5 * noise(p, GRAIN_SIZES[0], GRAIN_SEED) + 0.8 * noise(p, GRAIN_SIZES[1], GRAIN_SEED + 1)
        amount += by_role(GRAIN_STRENGTH, role) * grain

        amount += by_role(SCRATCH_STRENGTH, role) * pressed * (dragged_at(burrs, q, f, 0.3) - dragged_at(cuts, q, f))
        amount -= by_role(CRACK_STRENGTH, role) * dragged_at(cracks, q, f)
        amount += by_role(PIT_STRENGTH, role) * pits_at(pits, q, f)
        amount += by_role(FOLD_STRENGTH, role) * folds_at(p, n, role, meets)
        calm = nostril_calm(p)
        amount *= calm

        gap = np.maximum(np.abs(meets).max(2) + 0.0005 * noise(p, 0.007, SEAM_SEED)[:, None], 0)
        uneven = 0.25 + 0.85 * fade(noise(p, 0.025, SEAM_SEED + 1), -0.6, 0.5)
        groove = (seam_depth * np.exp(-((gap / SEAM_WIDTH) ** 2))).max(1)
        smudge = (seam_depth * np.exp(-gap / SEAM_SMUDGE)).max(1)
        amount -= uneven * (by_role(SEAM_STRENGTH, role) * groove + by_role(SEAM_SMUDGE_STRENGTH, role) * smudge)
        limit = np.where(amount > 0, LIGHTEST, DARKEST)
        return limit * np.tanh(amount / limit), calm

    pieces = np.array_split(np.arange(len(face)), max(1, len(face) // 60000))
    with ThreadPoolExecutor(12) as pool:
        amounts, calm = (np.concatenate(part) for part in zip(*pool.map(paint, pieces)))
    amounts = np.exp(amounts)
    for role in DETAIL_ROLES:  # on the whole, each role keeps its color
        mine = roles[face] == role
        amounts[mine] /= amounts[mine & owned.ravel()[texels]].mean() ** calm[mine]
    image = np.full(width * height, 128, np.uint8)
    image[texels] = np.clip(np.round(amounts * 127.5), 10, 255).astype(np.uint8)
    write_grayscale(path, image.reshape(height, width))
    print(f"{path.name}: {width} by {height}, {chart.max() + 1} islands, {owned.mean():.0%} covered")

    uvs = []
    for number, (_, _, part_faces, _, _) in enumerate(parts):
        uv = np.full((len(part_faces), 3, 2), 8.0)  # the middle of the neutral corner
        mine = surface["part"] == number
        uv[surface["face"][mine]] = flat[mine]
        uvs.append(np.stack([uv[..., 0] / width, 1 - uv[..., 1] / height], -1))
    return uvs


# ============================================================================================== scene and export


def palette_material():
    """The one material, whose base color is the palette: a pixel for each role, from the left, and scheme, from the top."""
    rows = [[[int(scheme[role][i : i + 2], 16) / 255 for i in (1, 3, 5)] + [1.0] for role in ROLES] for scheme in SCHEMES.values()]
    image = bpy.data.images.new("palette", len(ROLES), len(SCHEMES))
    image.pixels = np.array(rows[::-1]).ravel().tolist()  # Blender's rows go up from the bottom
    image.pack()

    material = bpy.data.materials.new("Clay")
    material.use_backface_culling = True
    material["palette"] = {"roles": ROLES, "schemes": list(SCHEMES)}
    material["detail"] = DETAIL_FILE
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Metallic"].default_value = 0.0
    shader.inputs["Roughness"].default_value = ROUGHNESS
    texture = nodes.new("ShaderNodeTexImage")
    texture.image, texture.interpolation, texture.extension = image, "Closest", "EXTEND"
    uvs = nodes.new("ShaderNodeUVMap")
    uvs.uv_map = "Palette"
    links.new(uvs.outputs["UV"], texture.inputs["Vector"])
    links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    return material


def color(mesh, roles, material):
    """Points every corner of each face at the center of its role's swatch."""
    row = list(SCHEMES).index(DEFAULT_SCHEME)
    u = (np.repeat(roles, 3) + 0.5) / len(ROLES)
    v = np.full(len(u), 1 - (row + 0.5) / len(SCHEMES))
    mesh.uv_layers.new(name="Palette").uv.foreach_set("vector", np.stack([u, v], 1).astype(np.float32).ravel())
    mesh.materials.append(material)


def add_object(name, material, detail_uvs, verts, faces, roles, normals=None, origin=(0, 0, 0), parent=None):
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((verts - np.array(origin)).tolist(), [], faces.tolist())
    mesh.attributes.new("role", "INT", "FACE").data.foreach_set("value", roles.astype(np.int32))
    color(mesh, roles, material)
    mesh.uv_layers.new(name="Detail").uv.foreach_set("vector", detail_uvs.astype(np.float32).ravel())
    mesh.shade_smooth()
    if normals is not None:
        mesh.normals_split_custom_set_from_vertices(normals.tolist())
    thing = bpy.data.objects.new(name, mesh)
    thing.location = origin
    bpy.context.collection.objects.link(thing)
    if parent:
        thing.parent = parent
    counts = ", ".join(f"{ROLES[r]} {n}" for r, n in zip(*np.unique(roles, return_counts=True)))
    print(f"{name}: {len(faces)} triangles ({counts})")
    return thing


def build(folder):
    """Builds the scene, and paints its detail texture into a folder."""
    bpy.ops.wm.read_factory_settings(use_empty=True)
    parts = [("Alligator", *build_skin()), ("Scutes", *build_scutes(), None)]
    origins = {}
    for side, letter in ((1, "L"), (-1, "R")):
        parts.append((f"Eye.{letter}", *build_eye(side), None))
        parts.append((f"Tooth.{letter}", *build_tooth(side), None))
        origins[f"Eye.{letter}"] = np.array(EYE_CENTER) * (side, 1, 1)
    detail = paint_detail(parts, folder / DETAIL_FILE)
    clay, alligator = palette_material(), None
    for (name, *shape), uvs in zip(parts, detail):
        thing = add_object(name, clay, uvs, *shape, origin=origins.get(name, (0, 0, 0)), parent=alligator)
        alligator = alligator or thing


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blend", type=Path, help="also save the built scene here")
    args = parser.parse_args()
    out = Path(__file__).resolve().parent / "model.glb"
    build(out.parent)
    if args.blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_extras=True, export_yup=True)
    # Blender writes Closest as nearest of the nearest mipmap (9984), and a mipmap would average swatches together.
    out.write_bytes(out.read_bytes().replace(b'"minFilter":9984', b'"minFilter":9728'))
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
