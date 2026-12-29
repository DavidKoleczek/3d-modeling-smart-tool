# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.2.*", "xatlas==0.0.11", "scipy==1.18.*"]
# ///
"""Build the little clay alligator. Local sculpting units are millimeters."""
import argparse
import json
import math
import re
import struct
import zlib
from pathlib import Path

import bpy
import numpy as np
import xatlas
from mathutils.bvhtree import BVHTree
from scipy.ndimage import distance_transform_edt
from scipy.spatial import cKDTree

ROOT = Path(__file__).resolve().parent
MM = 0.001
TAU = math.tau

# Clay detail. Lengths are in meters, groove widths are in atlas texels.
# Sample as finely as the closest (face-on) studio view.
TEXELS_PER_METER = 2480
PADDING = 6
DETAIL = 'model-detail.png'
CLAY_SEED = 4409
CLAY_SCALES = (.026, .009, .0032, .00118, .00063)
CLAY_AMOUNTS = (.055, .066, .101, .146, .163)
PRINT_SEED = 7719
PRINT_PITCH = .00248
PRINT_RADIUS = .047
PRINT_STRENGTH = .207
PRINT_WARP = ((.021, .0041), (.006, .00078), (.0017, .00039), (.00084,.00016))
PRINT_BY_PART = {'Head': .95, 'Torso': .96, 'Chin': .75, 'Foreleg': 1.15,
                 'Hind': 1.05, 'Scute': .81, 'Eye': .09, 'Milk': .05}
RUB_SEED = 3653
RUB_SCALE = .024
RUB_STRENGTH = .74
SMEAR_SEED = 8711
SMEAR_SCALES = (.0065, .00148, .012)
SMEAR_STRENGTH = .236
CREAM_GRAIN = .50
CREAM_PRINT = .32
CREAM_EDGE = .004
CREAM_MAX_GAIN = .105
EYE_GRAIN = .32
TOOTH_GRAIN = .18
SCUTE_GRAIN = 1.18
DRAG_SEED = 6403
DRAG_SCALE = .016
DRAG_WIDTH = 3.1
DRAG_STRENGTH = .26
FLECK_SEED = 2513
FLECK_SCALE = .0033
FLECK_WIDTH = 3.1
FLECK_STRENGTH = .28
PORE_SEED = 2023
PORE_SCALE = .00165
PORE_STRENGTH = .205
FOLD_SEED = 5227
FOLD_STATIONS = (.186, .206, .234, .274, .325, .387, .448, .508)
FOLD_WIDTH = 5.1
FOLD_STRENGTH = .130
PRESS_SEED = 9327
PRESS_WIDTH = 8.0
PRESS_STRENGTH = .323
LIP_WIDTH = 12
LIP_STRENGTH = .22
WRIST_SEED = 5558
WRIST_HEIGHT = .046
WRIST_WIDTH = 4.3
WRIST_STRENGTH = .21
PINCH_SEED = 7081
PINCH_SCALE = .0084
PINCH_WIDTH = 3.05
PINCH_STRENGTH = .238

# Left to right in each palette row, in the same order as the face indices.
ROLES = ('hide', 'belly', 'jaw', 'nostril', 'spot', 'scute', 'sclera', 'pupil', 'tooth')
CLAY = {
    'hide':    '#AEB24C',
    'belly':   '#F1C87B',
    'jaw':     '#F3CA80',
    'nostril': '#797B24',
    'spot':    '#7D7530',
    'scute':   '#7E7C2E',
    'sclera':  '#FFDCAB',
    'pupil':   '#351905',
    'tooth':   '#FFE2B6',
}
SCHEMES = {'clay': CLAY}  # First row is the default.
CLAY_ROUGHNESS = .82
ROUGHNESS = {'pupil': .14, 'sclera': .70, 'tooth': .64}

# Dimensions taken in the side elevation. Stations run from nose to tail (+Y).
SNOUT = (0, 151, 231, 113, 122, 43)
CRANIUM = (0, 255, 219, 126, 86, 77)
CHEEK = (88, 268, 214, 60, 70, 64)
BROW = (53, 255, 284, 53, 57, 68)
LOWER_JAW = (0, 189, 175, 128, 130, 59)
NOSTRIL = (38, 44, 271)
NOSTRIL_RADII = (5.45, 9.15, 17)
SMILE_RISE = 16
SOCKET = (53, 190, 296, 43, 43, 41)
EYE_CENTER = (53, 213, 294)
EYE_RADII = (39.5, 33, 40.5)
PUPIL_RADIUS = 19.2
PUPIL_RISE = 6.1
TOOTH_CENTER = (55, 70, 201)
TOOTH_RADIUS, TOOTH_HEIGHT = 12.3, 25.0

# Station, radius, dorsal height, ventral height, belly angle from spine, lateral bend.
TRUNK = [
    (151,   0, 174, 174, 1.03,  0),
    (165,  55, 218, 130, 1.11,  0),
    (195,  88, 233,  86, 1.24,  0),
    (231, 103, 237,  46, 1.43,  0),
    (276, 115, 240,  25, 1.60,  0),
    (334, 135, 249,  12, 1.82,  0),
    (390, 149, 256,   2, 1.96,  0),
    (431, 152, 256,   2, 2.00,  0),
    (487, 145, 247,  13, 2.02,  0),
    (542, 120, 227,  31, 2.01,  0),
    (597,  95, 198,  40, 2.00,  2),
    (658,  71, 167,  52, 2.01, 14),
    (707,  54, 151,  66, 2.04, 32),
    (748,  39, 142,  82, 2.15, 51),
    (778,  27, 141,  97, 2.31, 65),
    (795,  17, 141, 109, 2.52, 72),
    (804,   9, 138, 119, 2.77, 75),
    (807,   0, 129, 129, 3.13, 76),
]
# Paired scutes, listed as station, longitude radius, transverse radius, rise, angle.
SCUTES = [
    (325, 24, 19, 24, .38), (376, 28, 21, 28, .40),
    (433, 29, 22, 28, .41), (491, 28, 21, 26, .40),
    (547, 25, 20, 24, .39), (597, 24, 18, 22, .37),
    (642, 22, 16, 20, .36), (684, 20, 14, 17, .36),
    (721, 17, 12, 14, .35), (753, 14, 10, 11, .35),
    (780, 11,  8,  8, .35),
]
# Station, distance around the flank in radians, horizontal and angular radii.
SPOTS = [(454, 1.055, 32, .217), (405, 1.439, 20, .126), (456, 1.57, 15, .102)]
FRONT_ARM = ((109, 314, 107, 42), (116, 307, 80, 41), (121, 291, 36, 38))
HIND_LEG = ((119, 543, 106, 44), (133, 544, 79, 48), (153, 566, 42, 39))
FRONT_FOOT = (119, 281, 22, 42, 37, 24)
HIND_FOOT = (153, 566, 22, 44, 43, 24)
DIGIT_SPACING = 28.6
DIGIT_RADIUS = 16.4
FOOT_TURNS = (.25, 1.09)


def mesh_part(name, points, faces, roles, normals=None):
    """Face roles live on the mesh, independently of material or UV setup."""
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((np.asarray(points) * MM).tolist(), [], faces)
    mesh.update()
    part = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(part)
    mesh.polygons.foreach_set('use_smooth', np.ones(len(mesh.polygons), dtype=bool))
    if normals is not None:
        mesh.normals_split_custom_set_from_vertices(np.asarray(normals).tolist())
    set_roles(part, roles)
    return part


def set_roles(part, roles):
    indices = [ROLES.index(r) for r in roles] if not isinstance(roles, str) else (
        [ROLES.index(roles)] * len(part.data.polygons))
    attr = part.data.attributes.get('role') or part.data.attributes.new('role', 'INT', 'FACE')
    attr.data.foreach_set('value', np.asarray(indices, dtype=np.int32))
    part['face_roles'] = json.dumps({i: ROLES[i] for i in sorted(set(indices))})


def unit(a):
    return a / np.maximum(1.e-12, np.linalg.norm(a, axis=-1, keepdims=True))


def oval(x, y, z, shape, power=2.0):
    cx, cy, cz, a, b, c = shape
    u, v, w = (x - cx) / a, (y - cy) / b, (z - cz) / c
    if power == 2:
        return (np.sqrt(u*u + v*v + w*w) - 1) * min(a, b, c)
    return ((abs(u)**power + abs(v)**power + abs(w)**power)**(1/power) - 1) * min(a, b, c)


def meld(a, b, width):
    return np.minimum(a, b) - .25/width * np.maximum(width - abs(a-b), 0)**2


def hollow(a, b, width):
    return -meld(-a, b, width)


def field_derivative(field, p):
    h = .08
    return np.stack([(field(*(p+k).T) - field(*(p-k).T)) / (2*h)
                     for k in np.eye(3) * h], axis=1)


def even_surface(points, edges, field, steps):
    """Tangentially relax each patch, returning its samples to the sculpted surface."""
    i, j = edges.T
    def sums(i, weights=None):
        return np.bincount(i, weights, minlength=len(points))
    valence = (sums(i) + sums(j)).reshape(-1, 1)
    for pass_no in range(steps + 2):
        if pass_no < steps:
            mean = np.stack([sums(i, points[j,k]) + sums(j, points[i,k])
                             for k in range(3)], axis=1) / valence
            points += (mean - points) * .36
        g = field_derivative(field, points)
        points -= g * (field(*points.T) / np.maximum(.05, (g*g).sum(1)))[:, None]
    return points


def reduce_interior(piece, field):
    """Use a coarser closed surface only where another volume covers this part."""
    x,y,z = (np.array([v.co[:] for v in piece.data.vertices]) / MM).T
    ys, widths, high, low, _, shift = np.array(TRUNK).T
    center = np.interp(y, ys, (high+low)/2)
    radius = np.maximum(1, np.interp(y, ys, (high-low)/2))
    width = np.maximum(1, np.interp(y, ys, widths))
    depth = (1 - np.hypot((z-center)/radius, (x-np.interp(y,ys,shift))/width))*radius
    if field is upper_head:
        depth = np.maximum(depth, -chin(x,y,z))
        depth = np.maximum(depth, -oval(abs(x),y,z, EYE_CENTER + EYE_RADII))
    if field is chin:
        depth = np.maximum(depth, -upper_head(x,y,z))
    bpy.ops.object.select_all(action='DESELECT')
    piece.select_set(True)
    bpy.context.view_layer.objects.active = piece
    bpy.context.tool_settings.mesh_select_mode = (True,False,False)
    mesh = piece.data
    mesh.polygons.foreach_set('select', np.zeros(len(mesh.polygons), dtype=bool))
    mesh.edges.foreach_set('select', np.zeros(len(mesh.edges), dtype=bool))
    mesh.vertices.foreach_set('select', np.asarray(depth > 7.0, dtype=bool))
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.decimate(ratio=.24)
    bpy.ops.mesh.select_all(action='DESELECT')
    bpy.ops.object.mode_set(mode='OBJECT')


def sculpt(name, field, bounds, spacing, budget, role):
    """Sample a smooth implicit sculpture with surface nets, reducing flatter regions."""
    axes = [np.arange(a, b, spacing, dtype=np.float32) for a,b in bounds]
    values = field(*np.ix_(*axes))
    inside = values < 0
    assert not any(np.take(inside, [0, -1], axis=k).any() for k in range(3)), name
    # A checkerboard of signs would let four quads share one edge. Resolve
    # sub-grid crevices on the solid side while samples are still a volume.
    for _ in range(6):
        edits = 0
        for axis in range(3):
            slab = np.moveaxis(inside, axis, 0)
            data = np.moveaxis(values, axis, 0)
            a, b, c, d = slab[:,:-1,:-1], slab[:,1:,:-1], slab[:,1:,1:], slab[:,:-1,1:]
            k, i, j = np.where((a==c) & (b==d) & (a!=b))
            if len(k):
                edits += len(k)
                corner = a[k,i,j]
                j0, j1 = j+corner, j+~corner
                second = data[k,i+1,j1] < data[k,i,j0]
                ij = k, i+second, np.where(second,j1,j0)
                slab[ij] = True
                data[ij] = -.1*spacing
        if not edits:
            break
    rings, samples = [], []
    for axis in range(3):
        xyz = np.array(np.nonzero(np.diff(inside, axis=axis))).T
        delta, a, b = np.roll(np.eye(3, dtype=int), -axis, axis=0)
        sign = inside[tuple(xyz.T)]
        v0, v1 = values[tuple(xyz.T)], values[tuple((xyz+delta).T)]
        samples.append(xyz + (v0 / (v0-v1))[:,None] * delta)
        quad = xyz[:,None] - np.stack([a+b, b, np.zeros(3, int), a])
        quad[~sign] = quad[~sign, ::-1]
        rings.append(quad)
    cells = np.concatenate(rings).transpose(2, 0, 1)
    _, ids = np.unique(np.ravel_multi_index(cells, values.shape), return_inverse=True)
    ids = ids.reshape(-1, 4)
    hits = np.concatenate(samples)
    points = np.stack([np.bincount(ids.ravel(), np.repeat(c,4)) for c in hits.T], axis=1)
    points /= np.bincount(ids.ravel())[:, None]
    points = points * spacing + np.array([ax[0] for ax in axes])
    edges = ids[:,[0,1,1,2,2,3,3,0]].reshape(-1,2)
    points = even_surface(points, edges, field, 4)
    piece = mesh_part(name, points, ids.tolist(), role)
    bpy.context.view_layer.objects.active = piece
    if 2*len(ids) > budget:
        mod = piece.modifiers.new('Curvature reduction', 'DECIMATE')
        mod.ratio = budget / (2*len(ids))
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod.name)
    reduce_interior(piece, field)
    mesh = piece.data
    points = np.array([v.co[:] for v in mesh.vertices]) / MM
    edges = np.array([e.vertices[:] for e in mesh.edges])
    points = even_surface(points, edges, field, 2)
    mesh.vertices.foreach_set('co', np.asarray(points*MM, dtype=np.float32).ravel())
    mesh.update()
    normals = unit(field_derivative(field, points))
    # Temper the normal change across the tiny rounded valleys between toes.
    smooth = np.array([v.normal[:] for v in mesh.vertices])
    normals = unit(.8*normals + .2*smooth)
    # At the contact patch use the geometric normals to keep each custom normal
    # in the outward hemisphere of all the triangles meeting there.
    facets = np.array([p.normal[:] for p in mesh.polygons])
    corners = np.array([p.vertices[:] for p in mesh.polygons])
    for _ in range(3):
        dots = (normals[corners]*facets[:,None]).sum(2)
        rows, cols = np.where(dots < .22)
        if not len(rows):
            break
        np.add.at(normals, corners[rows,cols], (.26-dots[rows,cols])[:,None]*facets[rows])
        normals = unit(normals)
    mesh.normals_split_custom_set_from_vertices(normals.tolist())
    return piece


def nare(x, y, z):
    u, v, w = x - NOSTRIL[0], y - NOSTRIL[1], z - NOSTRIL[2]
    # The opening follows the sloped bridge, with its upper end tipped outwards.
    t = (.70*v + .714*w)
    return oval(u - .30*t, t, .714*v - .70*w, (0,0,6) + NOSTRIL_RADII)


def smile(x, y, z):
    return SMILE_RISE*(x/111)**2 * np.exp(-((y-195)/35)**2-((z-219)/50)**2)


def upper_head(x, y, z):
    x = np.sqrt(x*x + 66*np.exp(-(x/19)**2))
    z = z - smile(x,y,z)
    ridge = np.exp(-((x-40)/31)**2 - ((y-69)/48)**2)
    lip = .00056*(y-98)**2 + 4*(x/110)**2 - 1.5
    lip = lip + .0025*np.minimum(60, np.maximum(y-132,0))**2 * np.clip((265-z)/38,0,1)
    lift = (19*ridge - 6*np.exp(-((y-148)/45)**2)) * np.clip((z-209)/47,0,1)
    muzzle = oval(x, y+4*ridge, z - lip - lift, SNOUT, 2.48)
    skull = oval(x, y, z, CRANIUM)
    tuck = .13*(z-214) - 17*np.exp(-((z-146)/50)**2)
    cheek = oval(x, y+tuck, z, CHEEK, 2.08)
    brow = oval(x, y + .23*(z-284) - .49*(x-53), z, BROW)
    crown = meld(skull, cheek, 23)
    crown = meld(crown, brow, 27)
    head = meld(muzzle, crown, 14)
    socket = oval(x, y-.60*(x-SOCKET[0]), z, SOCKET)
    head = hollow(head, socket, 8)
    return hollow(head, nare(x,y,z), 4.6)


def chin(x, y, z):
    z = z - smile(x,y,z)
    bend = 7*((y-168)/117)**2 + 6*(x/128)**2
    bend = bend + 27*np.exp(-((y-201)/43)**2)*(x/128)**2
    v = z - bend
    v = v + .39*np.maximum(v-LOWER_JAW[2], 0)
    return oval(x, y, v, LOWER_JAW, 2.25)


def make_head():
    head = sculpt('Head | smile, cheeks and brow', upper_head,
                  [(-155,155), (21,350), (128,364)], 2.15, 15000, 'hide')
    centers = np.array([p.center[:] for p in head.data.polygons]) / MM
    x, y, z = centers.T
    # Leave the rolled lip of each nostril green, darkening only its interior.
    depth = (y-NOSTRIL[1])*.714 - (z-NOSTRIL[2])*.70
    pits = (nare(abs(x), y, z) < 1.) & (depth > 14)
    set_roles(head, ['nostril' if pit else 'hide' for pit in pits])
    sculpt('Chin | lower jaw', chin, [(-134,134), (48,330), (104,246)], 4, 2150, 'jaw')


def section(y):
    """Cubic profiles with a round pole at either end."""
    ys = [s[0] for s in TRUNK]
    i = min(len(ys)-2, max(0, int(np.searchsorted(ys, y)) - 1))
    a, b = np.array(TRUNK[i]), np.array(TRUNK[i+1])
    prev, after = np.array(TRUNK[max(0, i-1)]), np.array(TRUNK[min(i+2, len(ys)-1)])
    dt = b[0] - a[0]
    u = (y-a[0])/dt
    m, n = dt*(b-prev)/(b[0]-prev[0]), dt*(after-a)/(after[0]-a[0])
    if i == 0:
        u = math.sqrt(max(0, u))
        m, n = np.array([0,58,48,-48,0,0]), n*2
    if i == len(ys)-2:
        u = 1-math.sqrt(max(0, 1-u))
        m, n = m*2, np.array([0,-10,-10,10,0,0])
    return (1-u)**2*((1+2*u)*a + u*m) + u**2*((3-2*u)*b - (1-u)*n)


def skin(y, angle):
    _, width, high, low, _, shift = section(y)
    return np.array([shift + width*math.sin(angle), y,
                     .5*(high+low) + .5*(high-low)*math.cos(angle)])


def normal_at(y, angle):
    cross = np.cross(skin(y, angle+.001)-skin(y, angle-.001),
                     skin(y+.01, angle)-skin(y-.01, angle))
    return unit(cross)


def make_trunk():
    stations = [152,156,161,168,178,190,203,216,229,243,258,273,288,303,318,333,
                348,360,370, *range(380,500,10), 502,515,529,543,557,571,585,599,
                613,627,641,655,669,683,697,711,725,738,750,761,771,780,788,795,
                800,804,806]
    # The rings have a fixed sample at the edge of the lighter underside.
    seam = 19
    half = seam + 12
    verts, normals, faces, roles = [], [], [], []
    index = {}

    def vertex(y, angle):
        verts.append(skin(y, angle))
        normals.append(normal_at(y, angle))
        return len(verts)-1

    def face(ids, side, role):
        faces.append(ids if side > 0 else ids[::-1])
        roles.append(role)

    for i,y in enumerate(stations):
        belly = section(y)[4]
        start = min(1.8, belly-0.10)
        angles = [start*k/(seam-1) for k in range(seam)] + list(np.linspace(belly,math.pi,13))
        for j in range(-half+1, half+1):
            index[i,j] = vertex(y, math.copysign(angles[abs(j)], j))
        index[i,-half] = index[i,half]
    # Lay the three spot outlines directly into the side wall. They are flush
    # face regions of the torso, with no decals or separate floating geometry.
    frames = [(410,490,7,13), (380,430,13,16), (430,480,14,18)]
    for side in (-1, 1):
        for i, y in enumerate(stations[:-1]):
            for j in range(half):
                if any(y0 <= y < y1 and a <= j < b for y0,y1,a,b in frames):
                    continue
                face([index[i,side*j], index[i,side*(j+1)], index[i+1,side*(j+1)],
                      index[i+1,side*j]], side, 'hide' if j < seam else 'belly')
        for (y0,y1,a,b),(yc,ac,ry,ra) in zip(frames, SPOTS):
            p, q = stations.index(y0), stations.index(y1)
            boundary = ([(p,j) for j in range(a,b)] + [(i,b) for i in range(p,q)] +
                        [(q,j) for j in range(b,a,-1)] + [(i,a) for i in range(q,p,-1)])
            previous = [index[i,side*j] for i,j in boundary]
            for scale in (1., .64, .32):
                ring = []
                for i,j in boundary:
                    t = math.atan2((j*.1-ac)/ra, (stations[i]-yc)/ry)
                    ring.append(vertex(yc+scale*ry*math.cos(t), side*(ac+scale*ra*math.sin(t))))
                for k in range(len(ring)):
                    face([previous[k-1], previous[k], ring[k], ring[k-1]], side,
                         'hide' if scale == 1 else 'spot')
                previous = ring
            center = vertex(yc, side*ac)
            for k in range(len(ring)):
                face([ring[k-1],ring[k],center], side, 'spot')
    for i, idx, direction in [(0,0,-1),(len(stations)-1,-1,1)]:
        verts.append(skin(TRUNK[idx][0], 0))
        normals.append((0,direction,0))
        for j in range(-half,half):
            face([index[i,j],index[i,j+1],len(verts)-1], direction,
                 'hide' if -seam <= j < seam else 'belly')
    # Discard the unused rectangular samples inside each inlaid outline.
    keep = sorted(set(v for f in faces for v in f))
    ids = {v:i for i,v in enumerate(keep)}
    mesh_part('Torso | chest to tail', [verts[i] for i in keep],
              [[ids[v] for v in f] for f in faces], roles, [normals[i] for i in keep])


def lathe(name, rings, sides, shape, role, reverse=False):
    """Join rings in increasing meridian order. Single points cap both ends."""
    pts, faces, roles = [], [], []
    for i, r in enumerate(rings):
        count = 1 if i in (0, len(rings)-1) else sides
        new = []
        for k in range(count):
            new.append(len(pts))
            pts.append(shape(r, TAU*k/sides))
        if i:
            for k in range(sides):
                a, b = (prev[k-1],prev[k]) if len(prev)>1 else (prev[0],prev[0])
                c, d = (new[k],new[k-1]) if len(new)>1 else (new[0],new[0])
                f = list(dict.fromkeys([a,b,c,d]))
                faces.append(f[::-1] if reverse else f)
                roles.append(role(i) if callable(role) else role)
        prev = new
    return mesh_part(name, pts, faces, roles)


def make_scutes():
    dome = [(0,-.40),(.96,-.16),(1,.10),(.96,.37),(.83,.64),
            (.62,.84),(.33,.96),(0,1.)]
    for s, label in [(-1,'R'), (1,'L')]:
        for i, (y, length, width, high, angle) in enumerate(SCUTES):
            y += s * (1.6 * math.sin(i*2.8) + 1.)
            angle *= s * (1 + .035*math.sin(i*2 + s))
            base = skin(y, angle)
            up = normal_at(y, angle)
            back = unit(skin(y+1, angle) - skin(y-1, angle))
            across = np.cross(back, up)
            def scute(row, t):
                r, h = row
                along = r * math.sin(t) + .09*h
                return (base + back * (along*length) + across * (r*math.cos(t)*width)
                        + up * (high*(h - .055*r*r)))
            lathe(f'Scute {label} {i+1:02}', dome, 20 if i < 7 else 16, scute, 'scute')


def make_eyes_and_teeth():
    for side, label in [(-1,'R'), (1,'L')]:
        reflect = np.array([side, 1, 1])
        gaze = unit(np.array([-.13,-1.,.10]))
        right = unit(np.cross([0.,0.,1.], gaze))
        up = np.cross(gaze, right)
        # The pupil is a small convex inset with its own rim on the eyeball.
        # Model its boundary as part of the same surface so color can follow it.
        cap = math.asin(PUPIL_RADIUS/EYE_RADII[0])
        edge = math.cos(cap)
        meridian = [math.pi,2.73,2.40,2.15] + list(np.linspace(1.98, cap+.057, 11))
        rings = [(math.sin(t), math.cos(t)) for t in meridian]
        rings.extend([(math.sin(cap)*r, edge + h*(1+PUPIL_RISE/EYE_RADII[1]-edge)) for r,h in
                      [(1.058,-.038), (1,-.15),(1.004,.18),(.965,.38),(.88,.57),
                       (.74,.75),(.53,.89),(.28,.97),(0,1)]])
        def eye(row, t):
            r, d = row
            pos = r*(right*math.cos(t) + up*math.sin(t)) + gaze*d
            pos[1] += .48*pos[0]
            return (np.array(EYE_CENTER) + np.array(EYE_RADII)*pos)*reflect
        lathe('Eye ' + label, rings, 40, eye,
              lambda i: 'sclera' if i <= len(meridian)+1 else 'pupil', reverse=side < 0)

        def tooth(row, t):
            r,h = row
            v = np.array([TOOTH_RADIUS*r*math.cos(t)-1.4*h,
                          TOOTH_RADIUS*r*.93*math.sin(t)+.6*h, -h*TOOTH_HEIGHT])
            return (np.array(TOOTH_CENTER) + v)*reflect
        lathe('Milk tooth ' + label, [(0,1),(.32,.97),(.53,.87),(.7,.71),(.84,.49),
              (.96,.21),(1,-.04),(.89,-.26),(0,-.4)], 24, tooth, 'tooth', reverse=side<0)


def link(x,y,z,a,b):
    dx, dy, dz, dr = (j-i for i,j in zip(a,b))
    x, y, z = x-a[0], y-a[1], z-a[2]
    t = np.clip((x*dx + y*dy + z*dz)/(dx*dx + dy*dy + dz*dz), 0, 1)
    return np.sqrt((x-dx*t)**2+(y-dy*t)**2+(z-dz*t)**2) - (a[3]+dr*t)


def make_legs():
    for front, path, pad in [(True, FRONT_ARM, FRONT_FOOT), (False, HIND_LEG, HIND_FOOT)]:
        px, py = pad[:2]
        turn = FOOT_TURNS[0 if front else 1]
        c, s = math.cos(turn), math.sin(turn)
        def paw(x,y,z):
            arm = meld(link(x,y,z,*path[:2]), link(x,y,z,*path[1:]), 10)
            u = (x-px)*c + (y-py)*s
            v = (y-py)*c - (x-px)*s
            arm = meld(arm, oval(x,y,z,pad,2.25), 14)
            toes = 1000.
            for k in (-1,0,1):
                d = k * DIGIT_SPACING
                offset = 4.*abs(k)
                toe = oval(u*(1 if front else .965) + (v+33)*k*.055, v,
                           z - .13*(v+38), (d,-38+offset,14.5, DIGIT_RADIUS,27,20), 2.2)
                toes = meld(toes, toe, 2.6)
            joined = meld(arm, toes, 3.5)
            return -meld(-joined, z, 6.)
        name = 'Foreleg' if front else 'Hind leg'
        leg = sculpt(name+' L', paw, [(43,232), (py-91,py+91), (-6,169)], 2.2, 3400, 'hide')
        mesh = leg.data
        points = np.array([v.co[:] for v in mesh.vertices]) / MM
        points[:,2] -= points[:,2].min()
        mesh.vertices.foreach_set('co', np.asarray(points*MM, dtype=np.float32).ravel())
        mesh.update()
        flip = np.array([-1,1,1])
        normals = np.zeros_like(points)
        for loop in mesh.loops:
            normals[loop.vertex_index] = mesh.corner_normals[loop.index].vector[:]
        mesh_part(name+' R', points*flip, [p.vertices[:][::-1] for p in mesh.polygons],
                  'hide', normals*flip)


def color_model():
    """Give all parts the same material. UV0 addresses the center of a role."""
    width, height = len(ROLES), len(SCHEMES)
    mat = bpy.data.materials.new('Alligator | clay')
    mat['palette'] = json.dumps({'roles': ROLES, 'schemes': list(SCHEMES)})
    tree = mat.node_tree
    bsdf = tree.nodes.get('Principled BSDF')

    def palette(name, rows, space, position):
        # Blender byte images store the bottom row first. The GLB starts at the top.
        img = bpy.data.images.new(name, width, height, alpha=False, float_buffer=False)
        img.colorspace_settings.name = space
        pixels = np.array(rows[::-1], dtype=np.float32) / 255
        img.pixels.foreach_set(pixels.ravel())
        img.update()
        img.pack()
        tex = tree.nodes.new('ShaderNodeTexImage')
        tex.image = img
        tex.interpolation = 'Closest'
        tex.extension = 'EXTEND'
        tex.location = position
        return tex.outputs['Color']

    colors = [[(*bytes.fromhex(row[role][1:]), 255) for role in ROLES]
              for row in SCHEMES.values()]
    base = palette('Alligator colors', colors, 'sRGB', (-660, 380))
    tree.links.new(base, bsdf.inputs['Base Color'])

    # Keep the clay matte and let the bead-like pupils reflect the environment.
    # glTF packs roughness in green and metallic in blue on the same UV grid.
    finish = [(255, round(255 * ROUGHNESS.get(role, CLAY_ROUGHNESS)), 0, 255)
              for role in ROLES]
    data = palette('Alligator finish', [finish] * height, 'Non-Color', (-660, 40))
    split = tree.nodes.new('ShaderNodeSeparateColor')
    split.location = (-340, 40)
    tree.links.new(data, split.inputs['Color'])
    tree.links.new(split.outputs['Green'], bsdf.inputs['Roughness'])
    tree.links.new(split.outputs['Blue'], bsdf.inputs['Metallic'])

    for part in bpy.context.scene.objects:
        mesh = part.data
        mesh.materials.append(mat)
        roles = mesh.attributes['role'].data
        uv = np.empty((len(mesh.loops), 2), dtype=np.float32)
        uv[:, 1] = 1 - .5 / height
        for face in mesh.polygons:
            uv[face.loop_start:face.loop_start+face.loop_total, 0] = (
                roles[face.index].value + .5) / width
        mesh.uv_layers.new(name='Palette', do_init=False).uv.foreach_set('vector', uv.ravel())


def surface_info(parts):
    """Find deeply buried faces and the signed distance to adjoining pieces."""
    info = {}
    for obj in parts:
        mesh = obj.data
        pos = np.array([v.co[:] for v in mesh.vertices], np.float32)
        tree = BVHTree.FromPolygons(pos.tolist(), [p.vertices[:] for p in mesh.polygons])
        info[obj] = pos, tree, pos.min(0), pos.max(0)
    for obj in parts:
        mesh = obj.data
        pos = info[obj][0]
        near = np.full(len(pos), .024, np.float32)
        for other, (_, tree, lo, hi) in info.items():
            if other == obj:
                continue
            for i in np.flatnonzero(((pos >= lo-.024) & (pos <= hi+.024)).all(1)):
                v = mesh.vertices[int(i)].co
                point, n, _, dist = tree.find_nearest(v)
                near[i] = min(near[i], math.copysign(dist, (v-point).dot(n)))
        role = mesh.attributes['role'].data
        keep = [ROLES[role[p.index].value] not in ('pupil', 'nostril') and
                any(near[i] > -.002 for i in p.vertices) for p in mesh.polygons]
        tris = [t for t in mesh.loop_triangles if keep[t.polygon_index]]
        loops = np.array([t.loops[:] for t in tris])
        ids = np.array([t.vertices[:] for t in tris], np.uint32)
        swatch = np.asarray([role[t.polygon_index].value for t in tris], np.float32)
        yield obj, pos, near, loops, ids, swatch


def layout(parts):
    records = list(surface_info(parts))
    atlas = xatlas.Atlas()
    for obj, pos, near, loops, ids, swatch in records:
        atlas.add_mesh(pos, ids)
    charts = xatlas.ChartOptions()
    charts.normal_deviation_weight = 4
    pack = xatlas.PackOptions()
    pack.padding = PADDING
    pack.texels_per_unit = TEXELS_PER_METER
    tile, guard = 2048, PADDING+2
    pack.resolution = tile - 2*guard
    atlas.generate(charts, pack)
    n = (atlas.atlas_count-1).bit_length()
    columns = 1 << ((n+1)//2)
    size = np.array([columns, 1 << (n//2)]) * tile
    print('Detail atlas', *size, 'islands', atlas.chart_count, flush=True)
    yield size
    for j, (obj, pos, near, loops, ids, swatch) in enumerate(records):
        remap, indices, uv = atlas[j]
        assert np.array_equal(remap[indices], ids)
        pages, _ = atlas.get_mesh_vertex_assignment(j)
        offsets = np.stack((pages % columns, pages // columns), axis=1)*tile
        pixels = guard + uv * [atlas.width,atlas.height] + offsets
        tc = relax_uv(pixels, indices, pos[remap])
        assign_uv(obj, loops, tc, size)
        fields = np.empty((*ids.shape,6),np.float32)
        fields[:,:,:4] = np.column_stack((pos,near))[ids]
        fields[:,:,4] = swatch[:,None]
        # Fade the contrast across the edge where the two clays were pressed
        # together. Include a small shoulder for bilinear filtering.
        pale = np.isin(swatch,[ROLES.index('belly'), ROLES.index('jaw')])
        edge = np.full(len(pos), CREAM_EDGE, np.float32)
        edge[ids[pale]] = 0
        fields[:,:,5] = edge[ids]
        yield obj, fields, tc


def relax_uv(pixels, indices, xyz):
    """Even out local edge stretch. Stay within one texel of the chart."""
    uv = pixels.copy()
    edges = np.roll(indices, 1, 1)
    lengths = np.linalg.norm(xyz[indices]-xyz[edges],axis=2)
    for _ in range(5):
        vector = uv[indices] - uv[edges]
        density = np.linalg.norm(vector,axis=2)/lengths
        strained = density.max(1) > 1.21*density.min(1)
        if not np.any(strained):
            break
        ratio = density[strained]
        delta = (ratio.mean(1,keepdims=True)/ratio-1)[:,:,None]*vector[strained]
        move = np.zeros_like(uv)
        np.add.at(move, indices[strained], delta)
        np.add.at(move, edges[strained], -delta)
        uv += .08*move
        uv = np.clip(uv,pixels-.8,pixels+.8)
    return uv[indices]


def assign_uv(obj, loops, tc, size):
    """Copy the atlas to UV1, leaving all unpainted loops on a neutral texel."""
    mesh = obj.data
    coords = np.full((len(mesh.loops),2), 3.5)
    coords[loops] = tc
    # If a chart cuts a quad diagonally, expose its existing export triangles
    # as separate UV corners. Preserve the tessellation and all vertex data.
    split = np.any(coords[loops] != tc, axis=(1,2))
    if split.any():
        cuts = set(loops[split].ravel())
        uv0 = np.array([u.vector[:] for u in mesh.uv_layers[0].uv])
        normals = np.array([n.vector[:] for n in mesh.corner_normals])
        verts = np.array([v.co[:] for v in mesh.vertices])
        corners = np.array([l.vertex_index for l in mesh.loops])
        roles = mesh.attributes['role'].data
        faces, paint, indices, tags = [], [], [], []
        pairs = {tuple(ls): uv for ls,uv in zip(loops,tc)}
        pieces = {}
        for t in mesh.loop_triangles:
            pieces.setdefault(t.polygon_index, []).append(tuple(t.loops))
        for p in mesh.polygons:
            old = tuple(p.loop_indices)
            tiles = pieces[p.index] if cuts.intersection(old) else (old,)
            for ls in tiles:
                faces.append(corners[list(ls)].tolist())
                paint.extend(pairs.get(ls, coords[list(ls)]))
                indices.extend(ls)
                tags.append(ROLES[roles[p.index].value])
        mesh.clear_geometry()
        mesh.from_pydata(verts.tolist(), [], faces)
        mesh.update()
        mesh.polygons.foreach_set('use_smooth', np.ones(len(faces),dtype=bool))
        mesh.normals_split_custom_set(normals[indices].tolist())
        set_roles(obj, tags)
        palette = mesh.uv_layers.get('Palette') or mesh.uv_layers.new(name='Palette')
        palette.uv.foreach_set('vector', uv0[indices].astype(np.float32).ravel())
        coords = np.asarray(paint)
    coords /= size
    coords[:,1] = 1 - coords[:,1]
    mesh.uv_layers.new(name='Clay impressions', do_init=False).uv.foreach_set(
        'vector', coords.astype(np.float32).ravel())
    mesh.uv_layers.active_index = 0
    mesh.uv_layers[0].active_render = True


def samples(data, tc):
    """Interpolate model position and joint distances at texel centers."""
    low = np.floor(tc.min(1)).astype(int)
    span = np.ceil(tc.max(1)).astype(int)-low
    # Batch triangles with similar bounding boxes.
    buckets = np.ceil(np.log2(span)).astype(int)
    for w,h in np.unique(buckets, axis=0):
        group = np.flatnonzero((buckets == (w,h)).all(1))
        grid = np.indices((2**w, 2**h)).reshape(2,-1)
        step = max(1, 350000 // grid.shape[1])
        for i in range(0,len(group),step):
            ids = group[i:i+step]
            a,b,c = tc[ids].transpose(1,0,2)
            bx,by = (b-a).T[:, :, None]
            cx,cy = (c-a).T[:, :, None]
            x,y = (low[ids]-a+.5).T[:,:,None] + grid[:,None,:]
            det = bx*cy-by*cx
            s, t = (x*cy-y*cx)/det, (bx*y-by*x)/det
            j,k = np.where((s>=0) & (t>=0) & (s+t<=1))
            tri = ids[j]
            xx,yy = low[tri].T + grid[:,k]
            u,v = s[j,k], t[j,k]
            values = np.einsum('ni,nij->nj', np.stack([1-u-v,u,v],1), data[tri])
            yield xx,yy,values.astype(np.float32)


def noise(pos, scale, seed):
    """Smooth seeded 3D value noise on a rotated lattice."""
    # Each octave has its own lattice orientation, independent of the UV charts.
    rng = np.random.default_rng(seed)
    rot = np.linalg.qr(rng.standard_normal((3,3)))[0]
    q = np.einsum('ij,kj->ki', (rot/scale).astype(np.float32), pos)
    index = np.floor(q).astype(np.int32)
    t = q - index.astype(np.float32)
    u,v,w = (t*t*(3-2*t)).T
    x,y,z = index.astype(np.uint32).T
    a,b,c = np.uint32([73856093,19349663,83492791])
    base = x*a + y*b + z*c + np.uint32(seed*353)
    def wave(h):
        h = (h ^ (h >> 16)) * np.uint32(0x7feb352d)
        h = (h ^ (h >> 15)) * np.uint32(0x846ca68b)
        return ((h ^ (h >> 16)).astype(np.float32) * (1./2147483648.)) - 1.
    def row(h):
        return (1-u)*wave(h) + u*wave(h+a)
    def plane(h):
        return (1-v)*row(h) + v*row(h+b)
    return (1-w)*plane(base) + w*plane(base+c)


def smooth(x):
    a = np.clip(x,0,1)
    return a*a*(3-2*a)


def fingerprint_pads(obj, data, kind):
    """Scatter separate fingertip impressions over the actual clay pieces."""
    rng = np.random.default_rng(PRINT_SEED + zlib.crc32(obj.name.encode()))
    p = data[:,:,:3]
    centers = p.mean(1)
    normals = unit(np.cross(p[:,1]-p[:,0],p[:,2]-p[:,0]))
    # Lay the broadest swipes across the nose and cheek by hand, then
    # continue over the part with well-spaced, randomly tilted impressions.
    guides = []
    if kind == 'Head':
        for sign in (1,-1):
            guides.extend([(sign*.063,.042,.235), (sign*.126,.208,.235),
                           (sign*.086,.205,.316), (sign*.090,.127,.269)])
        guides += [(0,.03,.220), (.006,.137,.26)]
    chosen = []
    dist = np.full(len(centers), np.inf)
    priority = rng.uniform(.86,1.13,len(centers))
    while True:
        if guides:
            i = np.argmin(np.sum((centers-guides.pop(0))**2,axis=1))
        elif not chosen:
            i = rng.integers(len(centers))
        else:
            i = np.argmax(dist*priority)
            if dist[i]*priority[i] < PRINT_RADIUS**2:
                break
        chosen.append(i)
        dist = np.minimum(dist, ((centers-centers[i])**2).sum(1))
    n = len(chosen)
    origin = centers[chosen]
    normal = normals[chosen]
    tangent = unit(np.cross(normal, [0,0,1.]) + rng.normal(0,.09,(n,3)))
    down = unit(np.cross(normal, tangent))
    angle = rng.uniform(-1.55,1.55,(n,1))
    if kind in ('Foreleg','Hind'):
        angle[origin[:,2]>.037] *= .19
    if kind in ('Torso','Chin'):
        angle *= .67
    if kind == 'Head':
        angle[:10,0] = [.73,-.58,.58,.27,-.63,.4,-.59,-1.,.34,.4]
    across = tangent*np.cos(angle) + down*np.sin(angle)
    along = np.cross(normal,across)
    radius = PRINT_RADIUS*rng.uniform(.59,1.76,n)*rng.choice([-1,1],n)
    if kind == 'Head':
        radius[:4] = [.051,-.035,.047,-.030]
    shape = np.stack([radius, rng.uniform(.80,1.11,n), rng.uniform(-.22,.22,n),
                      rng.uniform(.87,1.13,n)/PRINT_PITCH, rng.uniform(.77,1.20,n)],1)
    return cKDTree(origin), origin, across.astype('f'), along.astype('f'), shape.astype('f')


def fingerprints(pos, pads, kind):
    tree, center, across, along, shape = pads
    # Slightly stagger the edges of nearby dabs. Blend ridges only where
    # one finger lift runs over the next impression.
    shift = np.stack([noise(pos,.014,PRINT_SEED+i) for i in range(3)],1)
    k = min(3,len(center))
    d, nearby = tree.query(pos + .006*shift, k=list(range(1,k+1)))
    d = d.astype('f')
    weights = smooth(1-(d-d[:,:1])/.012)
    warp = sum(amount*noise(pos,length,PRINT_SEED+5+i)
               for i,(length,amount) in enumerate(PRINT_WARP))
    result = np.zeros(len(pos), np.float32)
    for column in range(k):
        mask = weights[:,column] > 0
        ids = nearby[mask,column]
        rel = pos[mask]-center[ids]
        u = np.einsum('ij,ij->i', rel, across[ids])
        v = np.einsum('ij,ij->i', rel, along[ids])
        radius, aspect, skew, frequency, pressure = shape[ids].T
        r = np.hypot(u*aspect, v+radius+u*skew)
        phase = TAU*frequency*(r + warp[mask])
        relief = np.sin(phase) + .27*np.sin(2*phase+.47)
        # Small crumbs pulled along each ridge, clustered into uneven streaks.
        field = np.stack((u, r + warp[mask], v),1)/np.array(SMEAR_SCALES,'f')
        streak = noise(field,1,SMEAR_SEED)
        relief = relief*PRINT_STRENGTH + SMEAR_STRENGTH*streak
        result[mask] += weights[mask,column]*relief*pressure
    contact = smooth(.60 + .77*noise(pos,.020,PRINT_SEED+9)
                     + .54*noise(pos,.0048,PRINT_SEED+10))
    return result/weights.sum(1) * (.28+.72*contact) * PRINT_BY_PART[kind]


def pressed_line(distance, width):
    # The narrow cut of a tool, with the small roll it pushes up to one side.
    t = distance * (TEXELS_PER_METER/width)
    return .53*np.exp(-((t-1.4)*.83)**2) - np.exp(-t*t)


def pinch_marks(pos, kind):
    """Short tooling creases where the clay was squeezed into shape."""
    x,y,z = pos.T
    seam = noise(pos,PINCH_SCALE,PINCH_SEED)
    skips = smooth(.5 + noise(pos,PINCH_SCALE*.62,PINCH_SEED+1))
    wobble = seam*.0015 + noise(pos,PINCH_SCALE*.26,PINCH_SEED+2)*.0006
    if kind == 'Head':
        # Pressure between the brows and a softer seam on the nape.
        bridge = smooth((y-.109)/.026)*smooth((.212-y)/.026)*smooth((z-.245)/.012)
        nape = smooth((y-.302)/.025)*smooth((z-.225)/.032)
        dist = x+.004*np.sin(y*94) + .005*seam
        line = bridge*pressed_line(dist+wobble,PINCH_WIDTH)
        line += .61*nape*pressed_line(dist-wobble,PINCH_WIDTH*1.6)
    else:
        # Follow the base of each toe in the turned, mirrored local paw.
        front = kind == 'Foreleg'
        base = FRONT_FOOT if front else HIND_FOOT
        a = FOOT_TURNS[0 if front else 1]
        dx,dy = abs(x)-base[0]*MM,y-base[1]*MM
        u = dx*math.cos(a)+dy*math.sin(a)
        v = dy*math.cos(a)-dx*math.sin(a)
        arc = (u+MM*DIGIT_SPACING/2) % (MM*DIGIT_SPACING) - MM*DIGIT_SPACING/2
        line = pressed_line(v+.037-21*arc**2+wobble,PINCH_WIDTH)
        line *= smooth((.046-abs(u))/.011)*smooth((z-.022)/.008)
    return PINCH_STRENGTH*skips*line


def paint_clay(pos, near, role, edge, kind, prints):
    x,y,z = pos.T
    grain = sum(a*noise(pos,length,CLAY_SEED+i)
                for i,(length,a) in enumerate(zip(CLAY_SCALES,CLAY_AMOUNTS)))
    pores = smooth((noise(pos,PORE_SCALE,PORE_SEED)-.56)*3.5)
    grain -= PORE_STRENGTH*pores
    # A few shallow, broken tool drags in the spaces between fingerprints.
    stroke = noise(pos,DRAG_SCALE,DRAG_SEED)*DRAG_SCALE
    stroke += .00175*noise(pos,.0037,DRAG_SEED+1)
    broken = smooth(2.9*(noise(pos,.016,DRAG_SEED+2)-.13))
    scratch = pressed_line(stroke,DRAG_WIDTH)*broken*DRAG_STRENGTH
    # Torn, raised flecks left by lifting a fingertip from the tacky surface.
    field = noise(pos,FLECK_SCALE,FLECK_SEED)
    threshold = smooth(3.4*(noise(pos,FLECK_SCALE*3,FLECK_SEED+1)+.07))
    flakes = -pressed_line((field-.59)*FLECK_SCALE,FLECK_WIDTH*.56)*threshold
    grain += scratch + FLECK_STRENGTH*flakes
    green = smooth((edge-1.5/TEXELS_PER_METER)/(CREAM_EDGE-1.5/TEXELS_PER_METER))
    grain *= CREAM_GRAIN + (1-CREAM_GRAIN)*green
    ink = fingerprints(pos,prints,kind)
    ink *= CREAM_PRINT + (1-CREAM_PRINT)*green
    # A second pass of the thumb smooths out patches of the original ridges.
    rub = noise(pos,RUB_SCALE,RUB_SEED) + .28*noise(pos,RUB_SCALE*.29,RUB_SEED+1)
    if kind in ('Foreleg','Hind'):
        rub += .29*smooth((.045-z)/.017)
    elif kind == 'Head':
        rub += .19*smooth((.152-y)/.084)
    worn = RUB_STRENGTH*smooth((rub-.19)/.56)
    ink *= 1-worn
    grain *= 1-.23*worn
    if kind == 'Torso':
        grain[role==ROLES.index('spot')] *= SCUTE_GRAIN
    if kind == 'Scute':
        grain *= SCUTE_GRAIN
    if kind == 'Milk':
        grain *= TOOTH_GRAIN
    elif kind == 'Eye':
        grain *= EYE_GRAIN
    amount = grain + ink
    if kind in ('Head','Foreleg','Hind'):
        amount += pinch_marks(pos,kind)
    if kind == 'Torso':
        # Soft arcs impressed in the cream belly, tapering away down the tail.
        dy = .0022*noise(pos,.026,FOLD_SEED) + .0005*noise(pos,.005,FOLD_SEED+1)
        folds = np.zeros_like(x)
        for i, station in enumerate(FOLD_STATIONS):
            delta = (y - station - 1.28*x*x + dy) * (1+max(0,3-i)*.21)
            folds += pressed_line(delta,FOLD_WIDTH)
        ventral = smooth((.143-z)/.04)*smooth((.114-abs(x))/.048)*smooth((.53-y)/.24)
        amount += folds*ventral*FOLD_STRENGTH
    if kind in ('Foreleg','Hind'):
        # A thumb pushed the paw up against the rounded end of the leg.
        pad = FRONT_FOOT if kind == 'Foreleg' else HIND_FOOT
        bend = abs(x)-MM*pad[0]
        dist = z-WRIST_HEIGHT + 4*bend**2 + .13*(y-MM*pad[1])
        dist += .0018*noise(pos,.011,WRIST_SEED)
        amount += (WRIST_STRENGTH*pressed_line(dist,WRIST_WIDTH)
                   * smooth(.45+noise(pos,.018,WRIST_SEED+1)))
    # Local compression at joins, varying slightly with the irregular clay.
    tool = noise(pos,.008, PRESS_SEED)
    contact = near+.0013*tool
    if kind == 'Chin':
        lip = upper_head(x/MM, y/MM, z/MM)*MM
        contact = np.minimum(contact, lip+.00095*tool)
        amount -= LIP_STRENGTH*np.exp(-(lip*TEXELS_PER_METER/LIP_WIDTH)**2)
    amount += PRESS_STRENGTH * pressed_line(contact,PRESS_WIDTH) * (.83+.38*tool)
    if kind == 'Head':
        depth = (y-MM*NOSTRIL[1])*.714 - (z-MM*NOSTRIL[2])*.70
        aperture = nare(abs(x)/MM,y/MM,z/MM)*MM
        amount -= PRESS_STRENGTH*smooth((depth-.004)/.010)*smooth((.004-aperture)/.004)
    # Limit the light side before any channel clips on pale clay.
    amount = np.minimum(amount, CREAM_MAX_GAIN+.48*green)
    if kind in ('Eye','Milk'):
        amount = np.minimum(-.004, amount-.012)
    return amount.clip(-.57,.54)


def write_detail(image):
    """Plain single-channel PNG with no color interpretation."""
    def chunk(tag, block):
        return (struct.pack('>I',len(block)) + tag + block +
                struct.pack('>I',zlib.crc32(tag + block)))
    h,w = image.shape
    rows = np.pad(image, ((0,0),(1,0))).tobytes()
    (ROOT/DETAIL).write_bytes(b'\x89PNG\r\n\x1a\n' +
        chunk(b'IHDR',struct.pack('>IIBBBBB', w,h,8,0,0,0,0)) +
        chunk(b'IDAT',zlib.compress(rows, 6)) + chunk(b'IEND',b''))


def paint_detail(offset):
    parts = list(bpy.context.scene.objects)
    parts[0].data.materials[0]['detail'] = DETAIL
    tiles = layout(parts)
    image = np.zeros(next(tiles)[::-1], dtype=np.uint8)
    for obj, data, tc in tiles:
        data[:,:,:3] += offset
        kind = obj.name.split()[0]
        cloud = np.concatenate([np.column_stack((x,y,v)).astype(np.float32)
                                for x,y,v in samples(data,tc)])
        if not len(cloud):
            continue
        print('Painting', obj.name, len(cloud), flush=True)
        prints = fingerprint_pads(obj, data, kind)
        for start in range(0,len(cloud),180000):
            points = cloud[start:start+180000]
            x,y = points[:,:2].astype(int).T
            amount = paint_clay(points[:,2:5].copy(), points[:,5], points[:,6],
                                points[:,7], kind, prints)
            image[y,x] = np.rint(127.5*(1+amount)).clip(1,255).astype(np.uint8)
    # Dilate the nearest painted pixel outwards, without mixing adjacent islands.
    dist, idx = distance_transform_edt(image == 0, return_indices=True)
    fringe = (dist > 0) & (dist <= PADDING)
    image[fringe] = image[idx[0][fringe],idx[1][fringe]]
    image[image == 0] = 128
    write_detail(image)


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.scene.unit_settings.system = 'METRIC'
    make_trunk()
    make_head()
    make_eyes_and_teeth()
    make_scutes()
    make_legs()
    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='DESELECT')
    # Place all mesh origins at the common ground center. In glTF the nose faces +Z.
    lo = np.min([list(obj.bound_box) for obj in bpy.context.scene.objects], axis=(0,1))
    hi = np.max([list(obj.bound_box) for obj in bpy.context.scene.objects], axis=(0,1))
    offset = (lo+hi)*.5
    offset[2] = lo[2]
    for part in bpy.context.scene.objects:
        verts = np.array([v.co[:] for v in part.data.vertices])
        part.data.vertices.foreach_set('co', np.asarray(verts-offset,dtype=np.float32).ravel())
        part.data.update()
    color_model()
    paint_detail(offset)
    bpy.context.scene.view_settings.view_transform = 'Standard'


def export_glb(path):
    bpy.ops.export_scene.gltf(filepath=str(path), export_format='GLB',
                              export_yup=True, export_normals=True, export_materials='EXPORT',
                              export_texcoords=True, export_image_format='AUTO',
                              export_extras=True, export_animations=False)
    # Blender exports Closest as NEAREST_MIPMAP_NEAREST. Force plain NEAREST
    # so even a viewer generating mipmaps never averages adjacent swatches.
    # Both enums are four digits, preserving the JSON length and binary offsets.
    with path.open('r+b') as glb:
        glb.seek(12)
        size = int.from_bytes(glb.read(4), 'little')
        assert glb.read(4) == b'JSON'
        data = re.sub(rb'("minFilter"\s*:\s*)9984', rb'\g<1>9728', glb.read(size))
        assert all(s['minFilter'] == s['magFilter'] == 9728 for s in json.loads(data)['samplers'])
        glb.seek(20)
        glb.write(data)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--blend', type=Path, help='Also save the editable scene')
    args = cli.parse_args()
    build()
    if args.blend:
        bpy.context.preferences.filepaths.save_version = 0
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))
    export_glb(ROOT/'model.glb')
