# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.2.*"]
# ///
"""A clay mouse, looking along -Y in Blender (+Z in glTF), resting on Z=0.

Run with uv run --script model.py [--blend mouse.blend].
Measurements are in millimeters here, converted to meters at mesh creation.
Like the neighboring alligator, soft forms are joined as distance fields,
and color boundaries follow cut edges. 'role' is an integer face attribute.
_ROLE carries the same indices at corners for glTF readers. The first UV set
points to the matching swatches in the shared clay palette.
The second UV set samples model-detail.png as data. Twice that value
modulates the palette in linear light. All paint is calculated in meters.
"""
import argparse
import heapq
import struct
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import bpy
import numpy as np

ROLES = ("skin", "belly", "spot", "inner_ear", "nose", "eye", "pupil", "glint",
         "tooth", "tail", "paw", "whisker", "muzzle", "mouth")
(SKIN, BELLY, SPOT, EAR, NOSE, EYE, PUPIL, GLINT, TOOTH, TAIL,
 PAW, WHISKER, MUZZLE, MOUTH) = range(len(ROLES))

# Fully lit sRGB. Keep the mouse study's dusty plum and coral, with the
# alligator's honey belly, cream eyes and teeth. Append new rows at the end.
SCHEMES = {
    "clay": {
        "skin": "#968493",
        "belly": "#d4a961",
        "spot": "#725d6c",
        "inner_ear": "#ec9486",
        "nose": "#cb6263",
        "eye": "#eecfa7",
        "pupil": "#2d1504",
        "glint": "#faf7f3",
        "tooth": "#e8c698",
        "tail": "#df8f7e",
        "paw": "#e6a08d",
        "whisker": "#533939",
        "muzzle": "#dcb17d",
        "mouth": "#673e39",
    },
}
DEFAULT_SCHEME = "clay"
ROUGHNESS = .85

# Hand-worked clay, using the neighboring alligator's stroke and noise model.
# 0.96 texel/pixel at the alligator's 1920 px viewing length, across .740 m.
# Groove widths are in texels (radius to 1/e), other distances in meters. Strengths
# are in log lightness, with a softer ceiling on the raised, light side.
DETAIL_FILE = "model-detail.png"
DETAIL_TEXELS, DETAIL_PAD = 2480, 6
DETAIL_ROLES = (SKIN, BELLY, SPOT, EAR, NOSE, EYE, PAW, MUZZLE, TAIL)
CHART_AREA = .0095
RELIEF, LIGHTEST, DARKEST = .45, .30, 1.20

# Two layers of fingerprint ridges, interrupted and curling into whorls.
RIDGE_SEED = 3
RIDGE_SPACINGS, RIDGE_SPACING_VARIES = (.0039, .0029), .18
RIDGE_LENGTH, RIDGE_BREADTH = 4.2, .95  # in spacings
RIDGE_STRAY, RIDGE_ROUNDS = 6, 60
RIDGE_WAVER, RIDGE_WAVER_SIZE = .0012, .011
RIDGE_PATCHES, RIDGE_FAINTEST = .040, .30
RIDGE_STRENGTH = {SKIN: .45, SPOT: .50, BELLY: .135, EYE: .016, MUZZLE: .15,
                  EAR: .17, PAW: .24, NOSE: .15, TAIL: .20}
FLOW_WANDER, FLOW_WANDER_SIZE = 42, .070
WHORLS, WHORL_RADII = 125, (.014, .028)
TOE_MARKS = .60

# Broader, broken wrinkles along the same flow.
WRINKLE_SEED, WRINKLE_SPACING, WRINKLE_LEGS, WRINKLE_PATCHES = 5, .0085, 2.0, .05
WRINKLE_STRENGTH = {SKIN: .09, SPOT: .10, BELLY: .028, EYE: .018, MUZZLE: .05,
                    EAR: .075, PAW: .055, NOSE: .035, TAIL: .105}

# Tool scratches and raised burrs, and shorter jagged splits.
SCRATCH_SEED, SCRATCHES, SCRATCH_RAISED = 29, 17500, .45
SCRATCH_LENGTHS, SCRATCH_WIDTHS = (.005, .022), (1.65, 2.6)
SCRATCH_STRENGTH = {SKIN: .62, SPOT: .85, BELLY: .21, EYE: .05, MUZZLE: .22,
                    EAR: .26, PAW: .32, NOSE: .16, TAIL: .36}
CRACK_SEED, CRACKS = 13, 380
CRACK_LENGTHS, CRACK_WIDTHS = (.008, .033), (2.35, 3.9)
CRACK_STRENGTH = {SKIN: .70, SPOT: .55, BELLY: .28, EYE: .095, MUZZLE: .25,
                  EAR: .28, PAW: .34, NOSE: .18, TAIL: .38}

# Thumb presses, crumbly clay grain, small pinholes and loose crumbs.
PRESS_SEED, PRESS_SIZES = 7, (.060, .022)
PRESS_STRENGTH = {SKIN: .11, SPOT: .12, BELLY: .055, EYE: .05, MUZZLE: .058,
                  EAR: .11, PAW: .085, NOSE: .095, TAIL: .085}
GRAIN_SEED, GRAIN_SIZES = 9, (.0055, .0026)
GRAIN_STRENGTH = {SKIN: .15, SPOT: .34, BELLY: .05, EYE: .04, MUZZLE: .072,
                  EAR: .12, PAW: .10, NOSE: .14, TAIL: .12}
PIT_SEED, PITS, CRUMBS, PIT_RADII = 17, 1120, 820, (.0009, .0017)
PIT_STRENGTH = {SKIN: .38, SPOT: .36, BELLY: .20, EYE: .05, MUZZLE: .22,
                EAR: .20, PAW: .24, NOSE: .21, TAIL: .26}

# Soft broken folds and narrow press lines where separate pieces meet.
FOLD_SEED, FOLD_WIDTH, FOLD_WOBBLE = 19, 4.1, .0045
FOLD_SCALES = (.05, .012, .040)
FOLD_BELLY, FOLD_ANKLE = (.093, .067, .043), (.057, .061)
FOLD_STRENGTH = {SKIN: .36, BELLY: .22}
SEAM_SEED, SEAM_WIDTH, SEAM_SMUDGE = 23, 3.4, .006
SEAM_WAVER, SEAM_WAVER_SIZE, SEAM_PATCHES = .0005, .007, .025
SEAM_KINDS = {"neck": .48, "leg": .80, "toe": .75, "eye": .90, "ear": .8,
              "nose": .74, "mouth": .7, "whisker": .60, "tuft": .75, "tail": .8}
SEAM_STRENGTH = {SKIN: 1.05, SPOT: .80, BELLY: .45, EYE: .16, MUZZLE: .54,
                 EAR: .48, PAW: .62, NOSE: .38, TAIL: .52}
SEAM_SMUDGE_STRENGTH = {SKIN: .24, SPOT: .20, BELLY: .12, EYE: .06, MUZZLE: .15,
                        EAR: .16, PAW: .14, NOSE: .14, TAIL: .16}

MM = 0.001
HEAD_GRID, BODY_GRID = 1.95, 2.45
HEAD_TARGET, BODY_TARGET = 27400, 28400
LINE_WEIGHT = .32

# Centers and radii of the kneaded shapes. The positive X side is the mouse's left.
RUMP = ((0, 51, 127), (132, 172, 117))
CHEST = ((0, -58, 129), (105, 109, 105))
RUMP_TAPER = .12
HAUNCH = ((105, 112, 96), (61, 76, 77))
HEEL = ((122, 142, 56), (41, 46, 45))
SHOULDER = ((76, -85, 110), (41, 49, 57))
WRIST = (87, -111, 34)
ARM_RADII = (38, 31)
# Foot center, radii, toe tips (x, y), toe radius and height of the sock.
FRONT_FOOT = ((89, -117, 24), (39, 42, 31),
              ((66, -161), (94, -167), (120, -153)), 18.5, 39)
HIND_FOOT = ((132, 113, 24), (43, 58, 32),
             ((135, 53), (164, 60), (185, 82)), 19.5, 40)
BELLY_PATCH = ((0, -54, 23), (106, 194, 132))
# Three pressed-in color spots on either haunch, as on the alligator.
SPOTS = (((149, 116, 142), 20), ((154, 78, 117), 13), ((164, 114, 102), 10))

# Face. The mouth corners follow the receding sides of the whisker pads.
HEAD_OFFSET = (0, -16, 5)
HEAD_ROLL = np.radians(3.5)
SKULL = ((0, -111, 222), (129, 120, 116))
CHEEK = ((66, -157, 190), (70, 75, 66))
BRIDGE = ((0, -215, 209), (54, 81, 49))
ROLL = ((52, -206, 192), (55, 58, 43))
PAD = ((30, -247, 192), (45, 52, 39))
CHIN = ((0, -205, 171), (83, 78, 47))
SMILE_Z, SMILE_RISE, SMILE_WIDTH = 158, 24, 94
DIMPLE = (91, -229, 181)
SMILE_DEPTH, SMILE_RADIUS = 7.3, 5.0
NOSE_CENTER, NOSE_RADII = (0, -298, 216), (32, 25, 23)
INCISOR = (11.6, -282, 156)
INCISOR_RADII = (11.1, 8.0, 21.6)

# Lids, bulging eyeballs, pupil caps and pinpoints of light.
EYE_CENTER, EYE_RADIUS = (55, -220, 265), 41.0
LID = ((55, -195, 266), (52, 61, 52))
LID_OPENING = (.34, -.91, -.23)
EYE_GAZE = (-.15, -.98, .11)
PUPIL_ANGLE, PUPIL_RADIUS = np.radians(30.5), 24.5
GLINT_OFFSET, GLINT_RADIUS = (-5.3, 10.6), 3.8
EYE_SEGMENTS = 52

# Each ear has a hand-rolled rim around a thumb hollow.
# center, opening direction, lean of top edge, scale
EARS = {
    1: ((127, -87, 313), (.43, -.89, .18), 27, 1.0),
   -1: ((123, -86, 322), (.29, -.94, .13), 16, .97),
}
EAR_RADII = (93, 98)
EAR_SECTIONS, EAR_STEPS = 72, 32
# Radius as fraction of width, depth in mm. First point is inside the cup.
EAR_PROFILE = [(0, -9), (.34, -6), (.56, 1), (.68, 12), (.74, 22),
               (.82, 28), (.91, 26), (.978, 18), (1, 7), (.975, -5),
               (.884, -18), (.70, -30), (.45, -37), (.2, -40), (0, -41)]
EAR_LINING_EDGE = .74

# Hand-rolled clay strands. Rows contain x, y, z and radius.
TAIL_KEYS = [(0, 196, 104, 17.8), (17, 243, 56, 15.2),
             (54, 286, 21, 13.6), (97, 318, 12.6, 12.9),
             (151, 347, 18, 12.0), (200, 374, 44, 11.1),
             (227, 390, 85, 10.1), (223, 383, 127, 9.2),
             (201, 357, 155, 8.3), (172, 325, 155, 7.2),
             (153, 302, 135, 6.1), (151, 293, 111, 5.1)]
TAIL_STEPS, TAIL_SIDES = 120, 24
WHISKERS = [
    [(42,-283,202,3.7), (88,-287,219,3.2), (143,-273,235,2.5), (181,-246,237,1.55)],
    [(48,-282,191,3.6), (95,-289,198,3.2), (152,-273,201,2.4), (198,-241,191,1.5)],
]
WHISKER_STEPS, WHISKER_SIDES = 23, 12
LOCKS = [
    [(-21,-131,324,17), (-17,-131,341,15), (-3,-127,356,11), (14,-118,362,5.3)],
    [(5,-141,324,16), (11,-141,339,13), (26,-136,349,9), (40,-129,351,4.2)],
]
LOCK_STEPS, LOCK_SIDES = 23, 24


def unit(a):
    return a / np.maximum(np.linalg.norm(a, axis=-1, keepdims=True), 1e-12)


def fade(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2*t)


# The smooth union, surface net and color line cuts use the alligator's method.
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


def mirrored(p):
    return p * np.array([-1.0, 1.0, 1.0])


def centered(p):
    q = p.copy()
    q[:, 0] = np.abs(q[:, 0])
    return q


def paired(p, shape, width):
    return union(ellipsoid(p, *shape), ellipsoid(mirrored(p), *shape), width)


def paw(p, foot):
    center, radii, tips, radius, _ = foot
    palm = ellipsoid(p, center, radii)
    toes = np.full(len(p), np.inf)
    for x, y in tips:
        tip = np.array([x, y, radius - .9])
        root = tip * .31 + np.array(center) * .69
        toes = union(toes, segment(p, tip, root, radius, radius*1.13), 4.0)
    return union(palm, toes, 8)


def body_parts(p):
    q = centered(p)
    a = p.copy()
    a[:, 0] *= 1 - RUMP_TAPER * np.clip((p[:, 1]-51)/170, -1, 1)
    core = union(ellipsoid(a, *RUMP), ellipsoid(p, *CHEST), 58)
    upper = segment(q, np.array(SHOULDER[0]), np.array(WRIST), *ARM_RADII)
    front = union(upper, ellipsoid(q, *SHOULDER), 18)
    front = union(front, paw(q, FRONT_FOOT), 16)
    back = union(ellipsoid(q, *HAUNCH), ellipsoid(q, *HEEL), 23)
    back = union(back, paw(q, HIND_FOOT), 9)
    return core, np.minimum(front, back)


def body(p):
    core, legs = body_parts(p)
    return cut(union(core, legs, 9.5), -p[:, 2], 8)


def belly_side(p):
    core, legs = body_parts(p)
    return np.maximum(ellipsoid(p, *BELLY_PATCH), (core - legs) * .6)


def sock_side(p):
    x, y, z = centered(p).T
    front = z - FRONT_FOOT[-1] - .14*(x-88) + .16*(y+117)
    back = z - HIND_FOOT[-1] - .11*(x-132) + .06*(y-113)
    return np.minimum(np.maximum.reduce([front, 45-x, y+57]),
                      np.maximum.reduce([back, 91-x, 28-y]))


def spot_side(p):
    q = centered(p)
    return np.minimum.reduce([np.linalg.norm(q-c, axis=1)-r for c, r in SPOTS])


def mouth_level(p):
    x = p[:, 0] / SMILE_WIDTH
    return SMILE_Z + SMILE_RISE*x**4 + 4.5*np.exp(-(x/.21)**2)


def smile(p):
    x, y, z = centered(p).T
    # An upward sweep going from under each pad into the cheek.
    under = (mouth_level(p) - z) / np.sqrt(1 + (4*SMILE_RISE/SMILE_WIDTH*(x/SMILE_WIDTH)**3)**2)
    extent = fade(-y, 202, 237) * fade(x, 101, 87)
    return under, extent


def eyelid(q):
    eye = (q - EYE_CENTER) @ unit(np.array(LID_OPENING))
    return cut(ellipsoid(q, *LID), eye + 6, 13)


def head(p):
    q = centered(p)
    skull = union(ellipsoid(p, *SKULL), paired(p, CHEEK, 20), 46)
    lid = union(eyelid(p), eyelid(mirrored(p)), 16)
    skull = union(skull, lid, 28)
    bridge = union(ellipsoid(p, *BRIDGE), paired(p, ROLL, 24), 32)
    upper = union(bridge, paired(p, PAD, 12), 22)
    # Roll the edge of the upper lip before pressing it into the lower jaw.
    under, extent = smile(p)
    upper = cut(upper, under - 28*(1-extent), 14)
    chin = ellipsoid(p, *CHIN)
    muzzle = union(upper, chin, 6)
    base = union(muzzle, skull, 31)
    corner = ((q - DIMPLE)**2).sum(1)
    return (base + SMILE_DEPTH * extent * np.exp(-((under-.45)/SMILE_RADIUS)**2)
            + 6*np.exp(-corner/11.5**2))


def muzzle_side(p):
    x,y,z = centered(p).T
    bib = z - 191 + .0021*x**2 + .13*(y + 245)
    cheek = ellipsoid(centered(p), (35, -254, 181), (69, 97, 46))
    return cut(union(bib, cheek, 31), y+145 + .0047*x*x, 37)


def mouth_side(p):
    under, extent = smile(p)
    return np.maximum(np.abs(under-.45) - 1.95, 10*(.41-extent))


def gradient(field, p, e=.16):
    return np.stack([(field(p+d)-field(p-d))/(2*e) for d in np.eye(3)*e], 1)


def onto(field, p, steps=3):
    """Points moved onto the surface of a field."""
    for _ in range(steps):
        g = gradient(field, p)
        p = p - (field(p) / np.maximum((g * g).sum(1), 0.05))[:, None] * g
    return p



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
    near = np.argwhere(np.abs(values) < 1.28 * skip * step)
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


def half_reduced(verts, faces, triangles, grid, lines):
    """The +X half of a mesh, cut on x = 0 and reduced to a number of triangles, fewer lost along the color lines and fine smile."""
    import bmesh

    mesh = bpy.data.meshes.new("half")
    mesh.from_pydata(verts.tolist(), [], faces.tolist())
    bm = bmesh.new()
    bm.from_mesh(mesh)
    everything = bm.verts[:] + bm.edges[:] + bm.faces[:]
    bmesh.ops.bisect_plane(bm, geom=everything, dist=grid * 0.2, plane_co=(0, 0, 0), plane_no=(1, 0, 0), clear_inner=True)
    bmesh.ops.triangulate(bm, faces=bm.faces[:])
    bm.to_mesh(mesh)
    bm.free()
    thing = bpy.data.objects.new("half", mesh)
    bpy.context.collection.objects.link(thing)
    reduce = thing.modifiers.new("reduce", "DECIMATE")
    reduce.ratio = triangles / len(mesh.polygons)
    points = np.array([v.co for v in mesh.vertices])
    line = np.minimum.reduce([np.abs(side(points)) for side, _ in lines])
    group = thing.vertex_groups.new(name="free")
    for near, weight in ((line >= 4.3, 1.0), (line < 4.3, LINE_WEIGHT)):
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
    verts = onto(field, verts, 1)
    verts[middle, 0] = 0
    return verts, faces



def knead(field, low, high, grid, target, lines):
    """Relax and simplify a half surface, cut its boundaries and weld the mirror."""
    verts, faces = surface_net(field, (-4*grid, *low), high, grid)
    verts = relaxed(verts, faces, field, 2)
    verts, faces = half_reduced(verts, faces, target//2, grid, lines)
    # Three consecutive boundary points can form a sliver after reduction.
    # Remove it before welding so it never doubles up with its reflection.
    while True:
        on_seam = on_middle(verts, faces)[faces].all(1)
        if not on_seam.any():
            break
        verts, faces = used_only(verts, faces[~on_seam])
    middle = on_middle(verts, faces)
    verts = onto(field, verts, 2)
    verts[middle, 0] = 0
    for line, _ in lines:
        verts, faces = cut_line(verts, faces, line, field, snap=.18)
    centers = verts[faces].mean(1)
    roles = np.full(len(faces), SKIN)
    for line, role in lines:
        roles[line(centers) < 0] = role
    middle = on_middle(verts, faces)
    other = np.arange(len(verts)) + len(verts)
    other[middle] = np.flatnonzero(middle)
    faces = np.concatenate([faces, other[faces][:, ::-1]])
    verts, faces = used_only(np.concatenate([verts, mirrored(verts)]), faces)
    normals = unit(gradient(field, verts, 1.05))
    if field is body:
        verts[:, 2] = np.maximum(verts[:, 2], 0)
    return verts, faces, np.tile(roles, 2), normals


# Revolved parts use the same pupil cap as the alligator.
def frame(direction, up=(0, 0, 1)):
    """Right, up, and out axes for something that faces a direction."""
    w = np.asarray(direction, float) / np.linalg.norm(direction)
    u = np.cross(up, w)
    u /= np.linalg.norm(u)
    return np.stack([u, np.cross(w, u), w], 1)


def revolved(profile, segments, roles):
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
    # The back of the ball goes deep into the lid, so space those rings farther apart.
    ball = np.concatenate([np.linspace(PUPIL_ANGLE, np.radians(112), 15)[1:], np.radians([124, 144, 164, 180])])
    profile = [(PUPIL_RADIUS * np.sin(a), dome_h + PUPIL_RADIUS * np.cos(a)) for a in dome]
    profile += [(EYE_RADIUS * np.sin(a), EYE_RADIUS * np.cos(a)) for a in ball]
    profile[-1] = (0, -EYE_RADIUS)
    kinds = [PUPIL] * (len(dome) - 1) + [EYE] * len(ball)
    verts, faces, roles = revolved(profile, EYE_SEGMENTS, kinds)

    # The highlight is a low button on the pupil's dome, on the same side of both, as from one light.
    x, y = GLINT_OFFSET
    out = np.array([x, y, np.sqrt(PUPIL_RADIUS**2 - x * x - y * y)])
    button = [(0, .85), (GLINT_RADIUS*.56, .64), (GLINT_RADIUS*.91, .13),
              (GLINT_RADIUS, -.5), (0, -1.0)]
    gv, gf, gr = revolved(button, 20, [GLINT]*4)
    gv = gv @ frame(out).T + out * (1 + .17/PUPIL_RADIUS) + np.array([0, 0, dome_h])
    return (
        center + np.concatenate([verts, gv]) @ axes.T,
        np.concatenate([faces, gf + len(verts)]),
        np.concatenate([roles, gr]),
    )


def curve(keys, steps):
    """Interpolating cubic through the given clay centerline and thicknesses."""
    a = np.asarray(keys, float)
    p = np.vstack([2*a[0]-a[1], a, 2*a[-1]-a[-2]])
    u = np.linspace(0, len(a)-1, steps+1)
    i = np.minimum(u.astype(int), len(a)-2)
    t = (u-i)[:, None]
    b,c = p[i+1], p[i+2]
    m,n = (c-p[i])/2, (p[i+3]-b)/2
    return b + t*(m + t*(3*(c-b)-2*m-n + t*(2*(b-c)+m+n)))


def ear(side):
    center, direction, lean, scale = EARS[side]
    profile = curve(EAR_PROFILE, EAR_STEPS)
    roles = np.where(np.arange(EAR_STEPS) < np.argmin(abs(profile[:,0]-EAR_LINING_EDGE)
                     + (profile[:,1]<0)), EAR, SKIN)
    verts, faces, roles = revolved(profile, EAR_SECTIONS, roles)
    u,v,d = verts.T
    # A slight pinch at the root and an outward roll of the upper rim.
    x = EAR_RADII[0]*u*(1+.112*v-.052*v*v)
    z = EAR_RADII[1]*v*(1-.039*u)
    depth = d - 9*u*v - 7*v*v + 3*u**3
    a = np.radians(lean)
    c,s = np.cos(a), np.sin(a)
    local = np.stack([x*c+z*s, z*c-x*s, depth], 1)
    verts = (local @ frame(direction).T * scale + center) * (side,1,1)
    return verts, faces[:, ::side], roles


def bulb(role, sides, steps, exponent):
    lat = np.linspace(0, np.pi, steps+1)
    v,f,r = revolved(zip(np.sin(lat), np.cos(lat)), sides, [role]*steps)
    return np.sign(v)*np.abs(v)**exponent, f, r


def nose():
    v,f,r = bulb(NOSE, 44, 24, .91)
    v[:,0] *= 1 + .285*v[:,2]
    v[:,1] -= .12*v[:,2]
    v[:,2] -= .065*np.exp(-(v[:,0]/.36)**2)*np.maximum(v[:,2],0)**3
    return v * NOSE_RADII + NOSE_CENTER, f, r


def tooth(side):
    v,f,r = bulb(TOOTH, 28, 16, .47)
    v[:,0] *= .97 + .046*v[:,2]
    v[:,1] += .18*v[:,0]**2 - .76*v[:,2] + .14*v[:,2]**2
    return (v * INCISOR_RADII + INCISOR)*(side,1,1), f[:, ::side], r


def strand(keys, role, steps, sides):
    stations = curve(keys, steps)
    points, radii = stations[:,:3], stations[:,3]
    tangent = unit(np.gradient(points, axis=0))
    circle = np.arange(sides)*2*np.pi/sides
    u = unit(np.cross(tangent[0], [0,0,1]))
    verts, rows = [], []

    def section(i, a):
        pos = points[i] + radii[i]*np.sin(a)*tangent[i]
        if abs(np.cos(a)) < 1e-6:
            rows.append([len(verts)]*sides)
            verts.append(pos)
        else:
            v = np.cross(tangent[i], u)
            ring = np.outer(np.cos(circle),u) + np.outer(np.sin(circle),v)
            rows.append(list(range(len(verts),len(verts)+sides)))
            verts.extend(pos + ring*(radii[i]*np.cos(a)))

    for a in [-90, -60, -30]:
        section(0, np.radians(a))
    for i in range(len(points)):
        u = unit(u - tangent[i]*(u @ tangent[i]))
        section(i, 0)
    for a in [22, 45, 67, 90]:
        section(-1, np.radians(a))
    faces = []
    for a,b in zip(rows,rows[1:]):
        for i in range(sides):
            j = (i+1)%sides
            if a[i] != a[j]:
                faces.append([a[i],a[j],b[j]])
            if b[i] != b[j]:
                faces.append([a[i],b[j],b[i]])
    verts = np.array(verts)
    if role == TAIL:
        verts[:,2] = np.maximum(0, verts[:,2])
    return verts, np.array(faces), np.full(len(faces), role)


def add_part(name, shape, parent=None, origin=(0,0,0)):
    verts, faces, roles, *normals = shape
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(((verts-np.asarray(origin))*MM).tolist(), [], faces.tolist())
    mesh.attributes.new("role", "INT", "FACE").data.foreach_set("value", roles.astype(np.int32))
    # Corner indexing allows a shared, smooth vertex to have different roles on either side.
    mesh.attributes.new("_ROLE", "FLOAT", "CORNER").data.foreach_set(
        "value", np.repeat(roles, 3).astype(np.float32))
    mesh.shade_smooth()
    if normals:
        mesh.normals_split_custom_set_from_vertices(normals[0].tolist())
    obj = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(obj)
    obj.location = np.array(origin)*MM
    obj.parent = parent
    print(name, len(faces), "triangles", [ROLES[r] for r in np.unique(roles)], flush=True)
    return obj


def center_on_floor(root):
    """Keep the root at identity and center even the asymmetrical ear and tail extents."""
    bpy.context.view_layer.update()
    points = np.array([obj.matrix_world @ v.co for obj in bpy.context.scene.objects
                       for v in obj.data.vertices])
    lower, upper = points.min(0), points.max(0)
    offset = -(lower+upper)*.5
    offset[2] = -lower[2]
    from mathutils import Matrix
    root.data.transform(Matrix.Translation(offset))
    for child in root.children:
        child.location = np.array(child.location)+offset
    return offset


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    torso = knead(body, (-195,-10), (221,241,265), BODY_GRID, BODY_TARGET,
                  [(belly_side,BELLY), (spot_side,SPOT), (sock_side,PAW)])
    mouse = add_part("Mouse", torso)
    mouse["roles"] = list(ROLES)
    face = knead(head, (-320,103), (161,24,360), HEAD_GRID, HEAD_TARGET,
                 [(muzzle_side,MUZZLE), (mouth_side,MOUTH)])
    skull = add_part("Head", face, mouse)
    skull.rotation_euler.y = HEAD_ROLL
    pivot = np.array(SKULL[0])*MM
    skull.location = pivot - np.array(skull.rotation_euler.to_matrix()) @ pivot + np.array(HEAD_OFFSET)*MM
    add_part("Nose", nose(), skull, NOSE_CENTER)
    for side, label in [(1,"L"), (-1,"R")]:
        mirror = np.array([side,1,1])
        add_part("Ear."+label, ear(side), skull, EARS[side][0]*mirror)
        add_part("Eye."+label, build_eye(side), skull, EYE_CENTER*mirror)
        add_part("Incisor."+label, tooth(side), skull, INCISOR*mirror)
        for j,keys in enumerate(WHISKERS,1):
            rows = np.array(keys)*(side,1,1,1)
            shape = strand(rows, WHISKER, WHISKER_STEPS, WHISKER_SIDES)
            add_part(f"Whisker.{j}.{label}", shape, skull, rows[0,:3])
    for j,keys in enumerate(LOCKS,1):
        add_part(f"Tuft.{j}", strand(keys, SKIN, LOCK_STEPS, LOCK_SIDES), skull, keys[0][:3])
    add_part("Tail", strand(TAIL_KEYS, TAIL, TAIL_STEPS, TAIL_SIDES), mouse, TAIL_KEYS[0][:3])
    return center_on_floor(mouse)


def palette_material():
    """Pack one sRGB pixel per swatch, with the first scheme at the top."""
    pixels = np.full((len(SCHEMES), len(ROLES), 4), 255, dtype=np.uint8)
    for row, scheme in enumerate(SCHEMES.values()):
        for col, role in enumerate(ROLES):
            pixels[row, col, :3] = tuple(bytes.fromhex(scheme[role].removeprefix("#")))
    image = bpy.data.images.new("palette", width=len(ROLES), height=len(SCHEMES))
    image.colorspace_settings.name = "sRGB"
    # Blender stores the bottom row first.
    image.pixels.foreach_set((pixels[::-1].astype(np.float32) / 255).ravel())
    image.pack()

    material = bpy.data.materials.new("Clay")
    material.use_backface_culling = True
    material["palette"] = {"roles": list(ROLES), "schemes": list(SCHEMES)}
    nodes, links = material.node_tree.nodes, material.node_tree.links
    shader = next(n for n in nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Metallic"].default_value = 0
    shader.inputs["Roughness"].default_value = ROUGHNESS
    texture = nodes.new("ShaderNodeTexImage")
    texture.image = image
    texture.interpolation = "Closest"
    texture.extension = "EXTEND"
    texture.location = (-380, 300)
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = "Palette"
    uv.location = (-640, 300)
    links.new(uv.outputs["UV"], texture.inputs["Vector"])
    links.new(texture.outputs["Color"], shader.inputs["Base Color"])
    return material


def color_mouse():
    """Map each corner's existing role to a swatch without changing the mesh."""
    material = palette_material()
    row = list(SCHEMES).index(DEFAULT_SCHEME)
    for obj in bpy.context.scene.objects:
        if obj.type != "MESH":
            continue
        mesh = obj.data
        roles = np.empty(len(mesh.loops), dtype=np.float32)
        mesh.attributes["_ROLE"].data.foreach_get("value", roles)
        uvs = np.empty((len(roles), 2), dtype=np.float32)
        uvs[:, 0] = (roles + .5) / len(ROLES)
        uvs[:, 1] = 1 - (row + .5) / len(SCHEMES)
        mesh.uv_layers.new(name="Palette").uv.foreach_set("vector", uvs.ravel())
        mesh.materials.append(material)
    return material


# Clay painting tools shared with claymation-alligator. These work on the
# built model and do not depend on the reference file at build time.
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


def split_charts(verts, faces, groups, chart_area=CHART_AREA):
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
        count = min(len(inside), max(1, round(areas[inside].sum() / chart_area)))
        if count == 1:
            chart[inside] = made
            made += 1
            continue
        look = np.concatenate([normals[inside], centers[inside] * np.sqrt(0.5 * np.pi / chart_area)], 1)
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


def relax_uvs(points, indices, flat):
    """Correct shearing of thin triangles left by the mesh reduction.

    Lay each 3D triangle on its own complex plane. A similar UV triangle
    satisfies sum(uv * opposite_edge) == 0. Project toward this constraint
    where the two directional scales differ by more than about 20%.
    Accumulate the changes on shared vertices so the island stays whole.
    """
    a = points[:, 1] - points[:, 0]
    b = points[:, 2] - points[:, 0]
    ab = np.linalg.norm(a, axis=1)
    ac = (unit(a)*b).sum(1) + 1j * np.linalg.norm(np.cross(unit(a), b), axis=1)
    edges = np.stack([ab-ac, ac, -ab], 1)
    negative = triangle_areas(flat) < 0
    edges[negative] = edges[negative].conj()
    edges /= np.maximum(np.linalg.norm(edges, axis=1, keepdims=True), 1.e-15)
    coords = np.empty(indices.max()+1, complex)
    coords[indices] = flat[..., 0] + 1j * flat[..., 1]
    for _ in range(36):
        uv = coords[indices]
        error = (uv * edges).sum(1)
        tolerance = .085 * np.abs((uv * edges.conj()).sum(1))
        bad = abs(error) > tolerance
        if not bad.any():
            break
        shift = error[bad] * (1 - tolerance[bad] / abs(error[bad]))
        change = shift[:, None] * edges[bad].conj()
        touched = indices[bad].ravel()
        total = np.zeros_like(coords)
        np.add.at(total, touched, change.ravel())
        coords -= total / np.maximum(1, np.bincount(touched, minlength=len(coords)))
    uv = coords[indices]
    return np.stack([uv.real, uv.imag], -1)


def flattened(verts, faces, chart, seams):
    """Each face's corners laid flat, in texels, with every island at one density and turned to fit a small box."""
    # Duplicate a single meridian on rolled parts in this temporary UV mesh.
    keys, corner = np.unique((2 * chart[:, None] + seams) * len(verts) + faces, return_inverse=True)
    mesh = bpy.data.meshes.new("flat")
    mesh.from_pydata(verts[keys % len(verts)].tolist(), [], corner.reshape(-1, 3).tolist())
    mesh.uv_layers.new(name="flat")
    thing = bpy.data.objects.new("flat", mesh)
    bpy.context.collection.objects.link(thing)
    bpy.context.view_layer.objects.active = thing
    thing.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.unwrap(method="MINIMUM_STRETCH", iterations=50, margin=0.001)
    bpy.ops.object.mode_set(mode="OBJECT")
    flat = np.zeros(len(faces) * 6, np.float32)
    mesh.uv_layers["flat"].uv.foreach_get("vector", flat)
    flat = flat.reshape(-1, 3, 2).astype(float)
    bpy.data.objects.remove(thing)
    bpy.data.meshes.remove(mesh)

    flat = relax_uvs(verts[faces], corner.reshape(-1, 3), flat)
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


def covered(corners, inset=0):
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
            inside &= side * ((b[:, 0] - a[:, 0]) * (y + 0.5 - a[:, 1]) - (b[:, 1] - a[:, 1]) * (x + 0.5 - a[:, 0])) >= inset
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


def mouse_surface(offset):
    """Collect the finished meshes in the original sculpt's coordinate frame, in meters."""
    from mathutils.bvhtree import BVHTree

    bpy.context.view_layer.update()
    objects = [o for o in bpy.context.scene.objects if o.type == "MESH"]
    arrays = {key: [] for key in ("verts", "normals", "faces", "roles", "face", "groups")}
    parts, trees = {}, {}
    for obj in objects:
        mesh = obj.data
        world = np.array(obj.matrix_world)
        verts = np.array([v.co for v in mesh.vertices]) @ world[:3, :3].T + world[:3, 3] - offset
        faces = np.array([f.vertices[:] for f in mesh.polygons])
        roles = np.empty(len(faces), np.int32)
        mesh.attributes["role"].data.foreach_get("value", roles)
        parts[obj.name] = verts, faces, roles
        trees[obj.name] = BVHTree.FromPolygons(verts, faces, all_triangles=True)

    def distance(p, name):
        def signed(point):
            pos, normal, _, d = trees[name].find_nearest(point)
            return d if (point - pos) @ normal >= 0 else -d
        return np.array([signed(point) for point in p])

    # Keep a border under each joint. Entire ear disks and the rolled
    # strands stay unbroken so a slight change of pose won't expose a seam.
    starts = {}
    size = 0
    for group, obj in enumerate(objects):
        name = obj.name
        verts, faces, roles = parts[name]
        keep = np.isin(roles, DETAIL_ROLES)
        if not keep.any():
            continue
        if name in ("Mouse", "Head") or name.startswith("Eye."):
            other = "Mouse" if name == "Head" else "Head"
            keep &= distance(verts, other)[faces].max(1) > -.003
        chosen = np.flatnonzero(keep)
        normals = np.array([v.normal for v in obj.data.vertices]) @ np.array(obj.matrix_world)[:3, :3].T
        starts[group] = size
        for key, data in (("verts", verts), ("normals", normals), ("faces", faces[chosen] + size),
                          ("roles", roles[chosen]), ("face", chosen), ("groups", np.full(len(chosen), group))):
            arrays[key].append(data)
        size += len(verts)

    surface = {key: np.concatenate(seq) for key, seq in arrays.items()}
    skull = np.array(bpy.data.objects["Head"].matrix_world)
    surface.update(objects=objects, starts=starts, rotation=skull[:3, :3], pivot=skull[:3, 3]-offset)
    # Measure intersections on both pieces, including the roots of each
    # whisker on its pad. Use the actual posed meshes for these distances.
    contacts = np.ones((size, len(SEAM_KINDS), 2), np.float32)
    kind_index = list(SEAM_KINDS).index
    for group, start in starts.items():
        name = objects[group].name
        p = parts[name][0]
        fields = contacts[start:start+len(p)]
        for child in objects:
            if child.parent and child.parent.name == name:
                kind = child.name.split(".")[0].lower()
                kind = {"head": "neck", "incisor": "mouth"}.get(kind, kind)
                pair = fields[:, kind_index(kind)]
                d = distance(p, child.name)
                pick = np.abs(d) < np.abs(pair[:, 0])
                pair[pick] = d[pick, None]
        if objects[group].parent:
            kind = "neck" if name == "Head" else name.split(".")[0].lower()
            fields[:, kind_index(kind)] = distance(p, objects[group].parent.name)[:, None]
        if name == "Mouse":
            q = centered(p) / MM
            core, legs = body_parts(q)
            fields[:, kind_index("leg")] = (np.stack([core, legs], 1) - 9.5/4) * MM
            # The smallest two toe distances agree at the crease between them.
            for foot in (FRONT_FOOT, HIND_FOOT):
                center, _, tips, r, _ = foot
                toes = []
                for x, y in tips:
                    tip = np.array([x, y, r - .9])
                    root = tip * .31 + np.array(center) * .69
                    toes.append(segment(q, tip, root, r, r*1.13))
                on_foot = q[:, 1]*center[1] > 0
                fields[on_foot, kind_index("toe")] = (np.sort(np.stack(toes, 1), axis=1)[on_foot, :2] - 1) * MM
        if name == "Head":
            local = ((p - surface["pivot"]) @ surface["rotation"]) / MM
            under, extent = smile(local)
            mouth = fields[:, kind_index("mouth")]
            lip = np.stack([under-.45, 28*(1-extent)], 1) * MM
            pick = np.max(abs(lip), axis=1) < abs(mouth[:, 0])
            mouth[pick] = lip[pick]
    surface["contacts"] = contacts
    return surface


def boundary_crosses(flat):
    """Detect even subpixel overlaps of the boundary of a curved island."""
    points, corner = np.unique(flat.reshape(-1, 2), axis=0, return_inverse=True)
    tri = corner.reshape(-1, 3)
    edges = np.vstack([tri[:, [0,1]], tri[:, [1,2]], tri[:, [2,0]]])
    pairs, count = np.unique(np.sort(edges, axis=1), axis=0, return_counts=True)
    a, b = points[pairs[count == 1]].transpose(1, 0, 2)
    low, high = np.minimum(a, b), np.maximum(a, b)
    i, j = np.nonzero(np.triu((low[:, None, 0] <= high[:, 0]) & (high[:, None, 0] >= low[:, 0]) &
                              (low[:, None, 1] <= high[:, 1]) & (high[:, None, 1] >= low[:, 1]), 1))

    def straddles(i, j):
        ab, ac, ad = b[i]-a[i], a[j]-a[i], b[j]-a[i]
        return (ab[:, 0]*ac[:, 1]-ab[:, 1]*ac[:, 0]) * (ab[:, 0]*ad[:, 1]-ab[:, 1]*ad[:, 0]) < 0
    return (straddles(i, j) & straddles(j, i)).any()


def mouse_islands(surface):
    """Follow the revolved rings of each ear and the full length of each strand."""
    faces, verts = surface["faces"], surface["verts"]
    chart = np.zeros(len(faces), int)
    seams = np.zeros_like(faces)
    next_chart = 0
    for group, start in surface["starts"].items():
        name = surface["objects"][group].name
        rows = np.flatnonzero(surface["groups"] == group)
        indices = faces[rows] - start
        if name in ("Mouse", "Head"):
            local = split_charts(verts, faces[rows], surface["groups"][rows])
        elif name.startswith(("Ear.", "Tuft.")) or name == "Tail":
            if name.startswith("Ear."):
                sides = EAR_SECTIONS
                profile = curve(EAR_PROFILE, EAR_STEPS)
                lo = np.argmin(abs(profile[:, 0]-EAR_LINING_EDGE) + (profile[:, 1]<0))
                hi = np.argmin(abs(profile[:, 1]+13) + 100*(profile[:, 0]<.8))
            else:
                sides, steps = (TAIL_SIDES, TAIL_STEPS) if name == "Tail" else (LOCK_SIDES, LOCK_STEPS)
                lo, hi = 2, steps+5
            ring = (indices-1)//sides + 1
            local = np.where(ring.max(1)<=lo, 0, np.where(ring.min(1)>=hi, 2, 1))
            # Cut just one edge down the reverse of the band.
            around = (indices-1) % sides
            at_cut = (local == 1) & (around.max(1) == sides-1)
            seams[rows[at_cut]] = around[at_cut] == 0
        elif name == "Nose":
            # Keep the entire front of the snout on one island, and roll
            # the band open along the meridian buried in the muzzle.
            ring = (indices-1)//44 + 1
            local = np.where(ring.max(1)<=7, 0, np.where(ring.min(1)>=17, 2, 1))
            around = (indices-1-11) % 44
            at_cut = (local == 1) & (around.max(1) == 43)
            seams[rows[at_cut]] = around[at_cut] == 0
        else:  # Eye whites form open bands around the pupils.
            local = ((indices-1) % EYE_SEGMENTS < EYE_SEGMENTS//2).sum(1) >= 2
        ids = np.unique(local, return_inverse=True)[1]
        chart[rows] = next_chart + ids
        next_chart += int(ids.max())+1
    flat = flattened(verts, faces, chart, seams)
    # A concave cut (especially around a dimple) can double back on
    # itself even with all the triangles oriented consistently. Refine
    # just those charts, leaving the rolled bands intact.
    for level in range(4):
        redo = []
        for c in range(next_chart):
            rows = np.flatnonzero(chart == c)
            if not len(rows) or surface["objects"][surface["groups"][rows[0]]].name not in ("Mouse", "Head"):
                continue
            _, x, y = covered(flat[rows], inset=1.e-6)
            pixels = x + 65536*y
            # Split either side of a deeply pressed smile where flattening
            # has compressed or expanded many adjacent triangles.
            density = np.sqrt(np.abs(triangle_areas(flat[rows])) / triangle_areas(verts[faces[rows]]))
            distorted = np.count_nonzero(abs(density/DETAIL_TEXELS - 1) > .20)
            if len(np.unique(pixels)) < len(pixels) or distorted > 15 or boundary_crosses(flat[rows]):
                redo.append(rows)
        if not redo:
            break
        for rows in redo:
            area = triangle_areas(verts[faces[rows]]).sum()
            sub = split_charts(verts, faces[rows], surface["groups"][rows], area/3)
            flat[rows] = flattened(verts, faces[rows], sub, seams[rows])
            chart[rows[sub > 0]] = next_chart + sub[sub > 0]-1
            next_chart += int(sub.max())
    return packed(flat, chart), next_chart


def ridge_flow(surface, p, normals, groups, near, rng):
    """The direction ridges run at each point: worked out by part, turned at random, evened out, and curled into whorls."""
    u, v = across(normals)
    twice = np.zeros((len(p), 2))  # directions as doubled angles, so opposite ones agree

    def add(where, way, weight):
        a, b = (way * u[where]).sum(1), (way * v[where]).sum(1)
        twice[where] += weight[:, None] * np.stack([a * a - b * b, 2 * a * b], 1)

    for group in np.unique(groups):
        mine = np.flatnonzero(groups == group)
        name = surface["objects"][group].name
        q, n = p[mine], normals[mine]
        full = np.ones(len(mine))
        rotation = surface["rotation"]
        if name == "Mouse":
            core, limbs = body_parts(q / MM)
            leg = fade(core-limbs, -5, 6)
            front = q[:, 1:2] < 0
            axis = unit(np.where(front, [0, .27, 1], [0, -.18, 1]))
            add(mine, np.cross(n, axis), leg)
            tilt = np.interp(q[:, 1], [-.14, 0, .2], [-.5, -.22, .31])
            add(mine, np.cross(n, np.stack([0*tilt, tilt, full], 1)), 1-leg)
            flank = unit(gradient(lambda x: body_parts(x)[1], q / MM))
            add(mine, np.cross(n, flank), 2*(1-leg)*np.exp(-np.maximum(limbs, 0)/19))
        elif name == "Head":
            # Curve around the rolled lids, whisker pads and smile dimples.
            head_space = (q - surface["pivot"]) @ rotation
            mirror = np.where(head_space[:, :1] < 0, [-1, 1, 1], 1)
            add(mine, np.cross(n, rotation @ [0, -.34, 1]), full)
            for center, r, weight in ((EYE_CENTER, .061, 3.8), (PAD[0], .060, 3.0),
                                      (DIMPLE, .043, 1.9), (NOSE_CENTER, .035, 2.4)):
                delta = head_space - mirror * np.array(center) * MM
                add(mine, np.cross(n, unit(delta) @ rotation.T),
                    weight*np.exp(-((delta/r)**2).sum(1)))
        elif name.startswith("Ear."):
            side = 1 if name.endswith("L") else -1
            center, direction, _, _ = EARS[side]
            center = np.array(center) * (side,1,1) * MM
            axis = rotation @ unit(np.array(direction)*(side,1,1))
            radial = q - (surface["pivot"] + rotation @ center)
            # Thumb swirls on both disks continue around the rolled rim.
            tangent = unit(np.cross(axis, radial))
            add(mine, tangent, full)
        elif name.startswith("Tuft.") or name == "Tail":
            # The tail and tufts are rolled between palms along their spines.
            if name == "Tail":
                spine = curve(TAIL_KEYS, TAIL_STEPS)[:, :3]*MM
            else:
                keys = LOCKS[int(name.split(".")[1])-1]
                spine = curve(keys, LOCK_STEPS)[:, :3]*MM @ rotation.T + surface["pivot"]
            closest = np.argmin(((q[:, None] - spine)**2).sum(2), axis=1)
            axis = unit(np.gradient(spine, axis=0))[closest]
            way = np.cross(n, axis)
            add(mine, axis if name != "Tail" else way + .28*axis, full)
        else:
            add(mine, np.cross(n, rotation @ [0, -.22, 1]), full)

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
    print(f"  {count:,} strokes at {spacing*1000:.1f} mm", flush=True)
    p, normals, groups, _ = scattered(surface, count, rng)
    near = near_points(p, groups, p, groups, 1.8 * along)[:, 1:]  # each is its own nearest
    way = ridge_flow(surface, p, normals, groups, near, rng)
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
    # Discard strokes too far off-axis to cover any part of a triangle.
    # Do it in batches so even the large wrinkle neighborhoods fit in RAM.
    corners = surface["verts"][surface["faces"]]
    centers = corners.mean(1)
    margin = np.linalg.norm(corners-centers[:, None], axis=2).max(1) + 2*RIDGE_WAVER
    neighbors = []
    for part in np.array_split(np.arange(len(centers)), 16):
        ids = near_points(p, groups, centers[part], surface["groups"][part], 2*along+.003)
        delta = centers[part, None] - p[ids]
        advance = np.einsum("ijk,ijk->ij", delta, way[ids])
        off2 = np.einsum("ijk,ijk->ij", delta, delta) - advance**2
        valid = (ids >= 0) & (off2 < (3*broad + margin[part, None])**2)
        rows, cols = np.nonzero(valid)
        sizes = valid.sum(1)
        nearest = np.full((len(part), sizes.max()), -1, np.int32)
        nearest[rows, np.arange(len(rows)) - np.repeat(np.cumsum(sizes)-sizes, sizes)] = ids[rows, cols]
        neighbors.append(nearest)
    columns = max(a.shape[1] for a in neighbors)
    nearby = np.concatenate([np.pad(a, ((0,0), (0,columns-a.shape[1])), constant_values=-1) for a in neighbors])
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
        "near": nearby,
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
    widths = np.asarray(widths) / DETAIL_TEXELS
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
    """Short splits are most likely near the joints and crown."""
    rng = np.random.default_rng(CRACK_SEED)
    p, normals, groups, face = scattered(surface, CRACKS * 12, rng)
    fields = surface["contacts"][surface["faces"][face]].mean(1)
    gap = np.abs(fields).max(2).min(1)
    crown = (p - surface["pivot"]) @ surface["rotation"] - np.array(SKULL[0])*MM
    crown[:, 2] -= SKULL[1][2]*MM
    weight = .36 + np.exp(-gap/.014) + 1.65*np.exp(-((crown/.062)**2).sum(1))
    pick = rng.choice(len(p), CRACKS, replace=False, p=weight/weight.sum())
    first = p[pick], normals[pick], groups[pick]
    return drag_lines(surface, strokes, first, CRACK_LENGTHS, CRACK_WIDTHS, 9, .5, .42, rng)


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


def by_role(strengths, roles):
    return np.array([strengths.get(role, 0.0) for role in range(len(ROLES))], np.float32)[roles]


def folds_at(p, normals, roles, on_leg):
    """Broken folds where the clay bunches over the ankle and under the chest."""
    slope = np.sqrt(np.maximum(1 - normals[:, 2]**2, .05))
    z = p[:, 2] + FOLD_WOBBLE * (noise(p, FOLD_SCALES[0], FOLD_SEED) + .25 * noise(p, FOLD_SCALES[1], FOLD_SEED+1))
    broken = fade(noise(p, FOLD_SCALES[2], FOLD_SEED+2), -.65, .05) * fade(slope, .35, .6)

    def fold(height):
        gap = (z-height) / slope * (DETAIL_TEXELS/FOLD_WIDTH)
        return broken * (.4*np.exp(-(abs(gap)-2.2)**2) - np.exp(-gap*gap))

    front = np.where(p[:, 1] < 0, FOLD_ANKLE[0], FOLD_ANKLE[1])
    chest = (roles == BELLY) * fade(-p[:, 1], -.005, .055)
    return on_leg * fold(front) + chest * sum(fold(h) for h in FOLD_BELLY)


def paint_detail(offset, path):
    """Lay out the second UV set and paint in 3D across all its boundaries."""
    surface = mouse_surface(offset)
    verts, faces, roles = surface["verts"], surface["faces"], surface["roles"]
    print(f"Unwrapping {len(faces)} clay faces", flush=True)
    (flat, width, height), count = mouse_islands(surface)
    print(f"{count} islands in {width} x {height}", flush=True)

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

    print(f"Laying strokes for {len(texels):,} texels", flush=True)
    ridges = [lay_strokes(surface, spacing, RIDGE_SEED + 20 * i) for i, spacing in enumerate(RIDGE_SPACINGS)]
    wrinkles = lay_strokes(surface, WRINKLE_SPACING, WRINKLE_SEED)
    cracks, (cuts, burrs), pits = split_cracks(surface, ridges[0]), cut_scratches(surface, ridges[0]), scatter_pits(surface)
    seams = surface["contacts"]
    torso = surface["objects"].index(bpy.data.objects["Mouse"])
    seam_depth = np.array(list(SEAM_KINDS.values()), np.float32)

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
        rest, limbs = meets[:, list(SEAM_KINDS).index("leg")].T
        on_leg = fade(rest-limbs, -.002, .006) * (surface["groups"][f] == torso)

        q = np.stack([noise(p, RIDGE_WAVER_SIZE, RIDGE_SEED + 5 + i) for i in range(3)], 1) * RIDGE_WAVER + p
        q = q.astype(np.float32)
        pressed = RIDGE_FAINTEST + (1 - RIDGE_FAINTEST) * fade(noise(p, RIDGE_PATCHES, RIDGE_SEED + 8), -0.45, 0.45)
        by_toes = 1 - (1 - TOE_MARKS) * on_leg * fade(0.055 - p[:, 2], 0, 0.02)
        pressed *= by_toes
        finer = fade(noise(p, RIDGE_PATCHES, RIDGE_SEED + 9), -0.35, 0.35)
        wide, fine = (lines_at(strokes, q, n, f) for strokes in ridges)
        amount = by_role(RIDGE_STRENGTH, role) * pressed * ((1 - 0.65 * finer) * wide + (0.35 + 0.65 * finer) * fine)
        folded = by_toes * fade(noise(p, WRINKLE_PATCHES, WRINKLE_SEED + 8), -0.5, 0.4)
        amount += by_role(WRINKLE_STRENGTH, role) * folded * (1 + (WRINKLE_LEGS - 1) * on_leg) * lines_at(wrinkles, q, n, f)

        soft = 0.65 * noise(p, PRESS_SIZES[0], PRESS_SEED) + 0.6 * noise(p, PRESS_SIZES[1], PRESS_SEED + 1)
        amount += by_role(PRESS_STRENGTH, role) * soft
        grain = 0.5 * noise(p, GRAIN_SIZES[0], GRAIN_SEED) + 0.8 * noise(p, GRAIN_SIZES[1], GRAIN_SEED + 1)
        amount += by_role(GRAIN_STRENGTH, role) * grain

        amount += by_role(SCRATCH_STRENGTH, role) * pressed * (dragged_at(burrs, q, f, 0.3) - dragged_at(cuts, q, f))
        amount -= by_role(CRACK_STRENGTH, role) * dragged_at(cracks, q, f)
        amount += by_role(PIT_STRENGTH, role) * pits_at(pits, q, f)
        amount += by_role(FOLD_STRENGTH, role) * folds_at(p, n, role, on_leg)

        gap = np.maximum(np.abs(meets).max(2) + SEAM_WAVER * noise(p, SEAM_WAVER_SIZE, SEAM_SEED)[:, None], 0)
        uneven = .25 + .85 * fade(noise(p, SEAM_PATCHES, SEAM_SEED + 1), -.6, .5)
        groove = (seam_depth * np.exp(-(gap * (DETAIL_TEXELS / SEAM_WIDTH))**2)).max(1)
        smudge = (seam_depth * np.exp(-gap / SEAM_SMUDGE)).max(1)
        amount -= uneven * (by_role(SEAM_STRENGTH, role) * groove + by_role(SEAM_SMUDGE_STRENGTH, role) * smudge)
        limit = np.where(amount > 0, LIGHTEST, DARKEST)
        return limit * np.tanh(amount / limit)

    print("Painting clay", flush=True)
    pieces = np.array_split(np.arange(len(face)), max(1, len(face) // 18000))
    with ThreadPoolExecutor(8) as pool:
        amounts = np.exp(np.concatenate(list(pool.map(paint, pieces))))
    # Preserve the mean of every swatch. Leave room at the light end for
    # the cream eyes and coral ears, even under full white illumination.
    for role in DETAIL_ROLES:
        mine = roles[face] == role
        if not mine.any():
            continue
        painted = owned.ravel()[texels[mine]]
        light = max(max(bytes.fromhex(s[ROLES[role]][1:])) for s in SCHEMES.values()) / 255
        limit = max(1, ((light+.055)/1.055)**-2.4)
        values = amounts[mine]
        for _ in range(3):
            values = np.minimum(values/values[painted].mean(), limit)
        amounts[mine] = values
    image = np.full(width * height, 128, np.uint8)
    image[texels] = np.clip(np.round(amounts * 127.5), 10, 255).astype(np.uint8)
    write_grayscale(path, image.reshape(height, width))
    print(f"{path.name}: {width} by {height}, {count} islands, {owned.mean():.0%} covered")
    for group, obj in enumerate(surface["objects"]):
        mesh = obj.data
        uv = np.full((len(mesh.polygons), 3, 2), 8.0)  # middle of the neutral patch
        mine = surface["groups"] == group
        uv[surface["face"][mine]] = flat[mine]
        uv = np.stack([uv[..., 0]/width, 1 - uv[..., 1]/height], -1)
        mesh.uv_layers.new(name="Detail").uv.foreach_set("vector", uv.astype(np.float32).ravel())
        mesh.uv_layers.active_index = 0


def detail_material(source, uv_name, folder):
    """Multiply the imported palette by twice the second UV's linear data."""
    mat = source.copy()
    mat.name = "Clay with detail"
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    base = next(n for n in nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"]
    palette = base.links[0].from_socket
    uv = nodes.new("ShaderNodeUVMap")
    uv.uv_map = uv_name
    detail = nodes.new("ShaderNodeTexImage")
    detail.image = bpy.data.images.load(str(folder / source["detail"]))
    detail.image.colorspace_settings.name = "Non-Color"
    detail.interpolation = "Linear"
    detail.extension = "EXTEND"
    links.new(uv.outputs["UV"], detail.inputs["Vector"])
    scale = nodes.new("ShaderNodeVectorMath")
    scale.operation = "SCALE"
    scale.inputs["Scale"].default_value = 2.
    links.new(detail.outputs["Color"], scale.inputs[0])
    mul = nodes.new("ShaderNodeVectorMath")
    mul.operation = "MULTIPLY"
    links.new(palette, mul.inputs[0])
    links.new(scale.outputs[0], mul.inputs[1])
    links.new(mul.outputs[0], base)
    for node, x, y in ((uv, -880, -80), (detail, -670, -80), (scale, -350, -80), (mul, -90, 300)):
        node.location = x, y
    for node in nodes:
        if node.type in {"BSDF_PRINCIPLED", "OUTPUT_MATERIAL"}:
            node.location.x += 300
    return mat


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--blend", type=Path, help="also save the built scene here")
    args = parser.parse_args()
    offset = build()
    material = color_mouse()
    paint_detail(offset, Path(__file__).with_name(DETAIL_FILE))
    material["detail"] = DETAIL_FILE
    bpy.context.scene.view_settings.view_transform = "Standard"
    out = Path(__file__).with_name("model.glb")
    bpy.ops.export_scene.gltf(filepath=str(out),
        export_format="GLB", export_extras=True, export_attributes=True, export_yup=True,
        export_materials="EXPORT", export_texcoords=True)
    # As on the alligator, disable mipmaps so even distant swatches stay separate.
    # Blender exports Closest as 9984. Changing only the four digits keeps all offsets intact.
    glb = out.read_bytes()
    header_end = 20 + int.from_bytes(glb[12:16], "little")
    header = glb[:header_end].replace(b'"minFilter":9984', b'"minFilter":9728')
    out.write_bytes(header + glb[header_end:])

    if args.blend:
        # Only the Blender preview needs explicit multiply nodes. Keep
        # the exported material's palette and its sampler unchanged.
        preview = detail_material(material, "Detail", out.parent)
        for node in preview.node_tree.nodes:
            if node.type == "TEX_IMAGE" and not node.image.packed_file:
                node.image.pack()
        for obj in bpy.context.scene.objects:
            if obj.type == "MESH":
                obj.data.materials[0] = preview
        bpy.context.preferences.filepaths.save_version = 3
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))


if __name__ == "__main__":
    main()

