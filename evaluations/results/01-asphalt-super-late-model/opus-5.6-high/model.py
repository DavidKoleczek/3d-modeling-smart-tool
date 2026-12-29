# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.2.*"]
# ///
"""Asphalt super late model stock car, real size, with interior, chassis and window net.

    uv run --script model.py [--blend scene.blend]

Blender axes: the nose points to -Y (glTF +Z), up is +Z, the driver's side (car's left) is +X.
The origin is on the ground, midway along the car.

Lengthwise and height tables are in side elevation grid units (`a` runs from nose to tail, `b` up
from the ground), one unit being U meters, so they read straight off a side elevation. `at(x, a, z)`
places a point from an x in meters, a station `a`, and a height in meters.

Every face records its role (ROLES) in the face attribute "role"; each object lists its roles in the
"roles" custom property. The face attribute "part" counts through the names in the object's "parts"
custom property, which only the saved .blend has. PAINT gives each role a palette role, and paint_livery() then
paints the sponsor on, cutting faces where a color changes.

The build_ functions file the parts in PARTS; rig() makes the objects and the skeleton from them, and
describes how the car moves.

paint_detail() then unrolls the parts onto a second UV set and paints model-detail.png from the finished
geometry: grayscale amounts, mid gray for none, that a renderer multiplies the base color by twice. How
much of each kind of mark there is stands under "Surface detail" below the livery.
"""

import argparse
import itertools
import math
import struct
import sys
import zlib
from collections import defaultdict
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector
from mathutils.geometry import delaunay_2d_cdt, tessellate_polygon
from mathutils.bvhtree import BVHTree
from mathutils.kdtree import KDTree

# ------------------------------------------------------------------------------------------------
# Dimensions
# ------------------------------------------------------------------------------------------------
WHEELBASE = 2.667            # 105 in
FRONT_AXLE_A, REAR_AXLE_A = 218.0, 727.0
U = WHEELBASE / (REAR_AXLE_A - FRONT_AXLE_A)   # meters in one elevation unit
MID_A = 500.5                # station at the origin

TIRE_RADIUS = 0.343          # 27 in tall race slick
TIRE_WIDTH = 0.280           # section width of a 10 in slick
RIM_RADIUS = 0.1905          # 15 in wheel
TRACK_HALF = 0.800           # wheel center to car center
PANEL = 0.004                # body panel thickness
GLASS = 0.003

# Lower body, side elevation: (a, b)
TOP_LINE = [(20, 60), (37, 78), (47, 87), (57, 96), (70, 104.5), (80, 109.5), (110, 122.5),
            (150, 135), (183, 141), (210, 143.8), (250, 145), (290, 145.2), (336, 145.7),
            (400, 149), (500, 151), (600, 153.2), (700, 156), (800, 158.5), (835, 160.5),
            (870, 161.8), (900, 164), (945, 168), (990, 172)]
# Nose and tail profiles on the centerline: (b, a)
NOSE_LINE = [(0, 19.5), (17, 19), (28, 21.5), (45, 30), (56, 35.8), (61, 38.6), (70, 38.3), (78, 36.2), (110, 34)]
TAIL_LINE = [(40, 984.5), (68, 982), (88, 979.8), (102, 977.6), (107, 975), (113, 966.5),
             (125, 957), (140, 950.5), (158, 946.5), (168, 945), (185, 943.5)]
# Half width in meters by station (columns) and height b (rows)
SIDE_A = [30, 100, 150, 290, 371, 500, 620, 660, 800, 900, 985]
SIDE_B = [8, 28, 60, 78, 90, 110, 135, 152]
SIDE_X = [
    [.965, .970, .975, .975, .975, .975, .975, .975, .970, .960, .940],
    [.950, .955, .965, .975, .975, .975, .975, .975, .970, .960, .940],
    [.925, .932, .947, .972, .972, .972, .972, .970, .965, .950, .932],
    [.925, .932, .947, .968, .966, .966, .966, .965, .960, .945, .926],
    [.930, .940, .955, .958, .952, .950, .952, .955, .950, .935, .914],
    [.930, .945, .960, .956, .950, .948, .952, .957, .950, .930, .905],
    [.920, .935, .955, .955, .952, .950, .955, .957, .945, .920, .892],
    [.910, .925, .945, .945, .945, .942, .945, .947, .930, .902, .872],
]
SHOULDER_BLEND = [(30, .008), (60, .010), (90, .018), (125, .055), (180, .10), (371, .095),
                  (620, .095), (800, .085), (900, .055), (945, .030), (990, .025)]
NOSE_SWEEP, NOSE_POWER, NOSE_W = 131.0, 2.6, 1.04    # plan curve of the nose
TAIL_SWEEP, TAIL_POWER, TAIL_W = 46.0, 4.0, 0.98     # plan curve of the tail
FAN_FRONT_A, FAN_REAR_A = 150.0, 812.0               # where the wrap round nose and tail begins

FRONT_ARCH = dict(a=220.0, b=66.0, ra=70.0, rb=67.5, foot_a=(152.5, 289.5), foot_b=(9.0, 7.5))
REAR_ARCH = dict(a=729.5, b=66.0, ra=70.5, rb=67.5, foot_a=(658.5, 802.5), foot_b=(11.0, 53.0))
JACK_NOTCH = (533.0, 590.0, 17.0)     # cutout in the rocker, from a to a, up to b
LIP_HEIGHT = 10.5                     # valance strip along the bottom of the nose
ROCKER_TOP = 31.0                     # rocker panel line
# Panels set into or standing proud of the body, in meters along its surface normal
RELIEF = {"headlight": -0.016, "taillight": -0.010, "grille_panel": -0.022, "valance": 0.006,
          "rocker": 0.005}
SEAMS = dict(nose=119.0, door_front=371.0, door_rear=620.0, tail=917.0)
HOOD_HALF, HOOD_FRONT = 0.66, 76.0
DECK_HALF = 0.70

# Greenhouse
ROOF_LINE = [(280, 116), (336, 145.7), (395, 176.5), (453, 206), (472, 211.5), (500, 216.5),
             (530, 220), (565, 221.3), (600, 221), (650, 218), (697, 211.5), (750, 198),
             (800, 180), (835, 164), (890, 138)]
GH_HALF = [(330, .74), (400, .775), (500, .80), (620, .80), (700, .782), (770, .742), (835, .685),
           (900, .63)]
GH_TUMBLE = 0.17                      # how far the sides lean in up to the roof
GH_BLEND = 0.070
SCREEN_SWEEP_F, SCREEN_SWEEP_R, ROOF_CROWN = 22.0, 12.0, 0.030
DOOR_WINDOW = [(403, 152.6), (430, 164), (460, 180), (480, 189), (510, 197), (540, 201), (575, 203),
               (608, 203), (603, 156.4)]
QUARTER_WINDOW = [(632, 157.6), (632, 203), (660, 200.5), (690, 192.5), (715, 181), (732, 170),
                  (730, 160.2)]
VENT_A = 456.0                        # back edge of the vent pane in the door window
WINDSHIELD_TOP, BACKLIGHT = 452.0, (702.0, 824.0)
PILLAR = 0.042

# Spoiler
SPOILER_HALF, SPOILER_HEIGHT, SPOILER_BOW = 0.76, 0.165, 18.0
SPOILER_A = 946.0

# Interior; the driver sits on the left
DRIVER_X = 0.36
WHEEL_CENTER = (DRIVER_X, 463.0, 0.700)
WHEEL_R, WHEEL_TILT = 0.190, 22.0
FLOOR_Z, DECK_Z, TRAY_Z = 0.120, 0.420, 0.752
FIREWALL_A, BULKHEAD_A = 366.0, 642.0
CAGE_R = 0.0222                       # 1.75 in tube
HOOP_A, HALO_FRONT_A, HALO_X, HALO_Z = 622.0, 497.0, 0.530, 1.068
COWL_POST = (0.700, 389.0, 0.755)

# Window net: corners at the top and bottom rods (x, z), and its front and back stations
NET_TOP, NET_BOTTOM = (0.605, 1.035), (0.752, 0.722)
NET_A = (516.0, 606.0)
NET_COLUMNS, NET_ROWS = 8, 7
NET_STRAP_V, NET_STRAP_H, NET_THICK = 0.025, 0.020, 0.0030

# Rig: how far each control goes, from the pose the car is built in. Everything that steers reaches
# full lock together, so the steering's controls set to the same share of their ranges stay in step.
KINGPIN_LOW = (TRACK_HALF - .130, FRONT_AXLE_A, TIRE_RADIUS - .150)     # ball joints of the left upright
KINGPIN_HIGH = (TRACK_HALF - .165, FRONT_AXLE_A, TIRE_RADIUS + .165)
FRONT_TRAVEL = (-0.070, 0.040)        # meters, down and up
REAR_TRAVEL = (-0.070, 0.035)
REAR_ROLL = 3.0                       # degrees, either way
STEER_LOCK, STEER_RATIO = 18.0, 10.0  # degrees at the front wheels; turns of the steering wheel to one of theirs
RACK_THROW = 20 * U * math.sin(math.radians(STEER_LOCK))
NET_SHIFT = 0.030                     # the net slides forward this far, to clear the window's back edge
# where the net folds as it opens: how far up from its bottom rod, from 0 to 1, and by how many degrees
NET_FOLDS = [(0.0, 31.5), (0.292, 50.5), (0.393, 53.0), (0.708, 21.0), (0.894, 19.5)]
NET_FOLD_BLEND = 0.05                 # how far each side of a fold the net bends
NET_SAG = -38.0                       # the net is taller than the window, so it leans in before it falls out
# The net dropping open, clear of the latch and the window's edges all the way: for each control, its value at
# shares of the clip's length
NET_DROP_NAME, NET_DROP_SECONDS = "Window_Net_Drop", 1.5
NET_DROP = {"net_slide": [(0, 0), (.30, NET_SHIFT)],
            "net_fold_1": [(0, 0), (.30, NET_SAG), (.70, NET_SAG), (1, NET_FOLDS[0][1])],
            "net_fold_2": [(.35, 0), (.70, NET_FOLDS[1][1])],
            "net_fold_3": [(0, 0), (.45, NET_FOLDS[2][1])],
            "net_fold_4": [(.05, 0), (.40, NET_FOLDS[3][1])],
            "net_fold_5": [(.10, 0), (.35, NET_FOLDS[4][1])]}

ROLES = [
    "body", "valance", "rocker", "headlight", "taillight", "grille_panel", "grille_bar", "duct",
    "radiator", "glass", "window_trim", "spoiler_blade", "spoiler_mount", "hood_pin", "fuel_filler",
    "tire", "wheel", "lug_nut", "hub", "brake_rotor", "brake_caliper", "suspension", "spring",
    "chassis", "cage", "cage_padding", "sheet_metal", "dash", "gauge_bezel", "gauge_face", "switch",
    "seat_shell", "seat_pad", "belt", "belt_hardware", "steering_wheel", "steering_hub", "pedal",
    "shifter", "mirror", "fire_bottle", "radio", "net_webbing", "net_rod", "engine", "exhaust",
    "drivetrain", "fuel_cell",
]
ROLE_INDEX = {name: i for i, name in enumerate(ROLES)}

# ------------------------------------------------------------------------------------------------
# Color
# ------------------------------------------------------------------------------------------------
# The palette: its roles, in the order of its columns, and each scheme's colors, one row a scheme.
# Colors are sRGB, as a fully lit face shows them.
PALETTE_ROLES = ["paint", "paint_light", "paint_dark", "trim", "glass", "lamp", "red", "rubber", "wheel", "steel",
                 "dark_metal", "aluminum", "frame", "upholstery", "accent", "gauge"]
SCHEMES = {
    "claude": {
        "paint": "#D97757",         # clay, the livery's main color
        "paint_light": "#F0EEE6",   # ivory: hood, numbers, lettering, stripe
        "paint_dark": "#262624",    # slate: lower sweep, valance, rockers, spoiler, lettering on ivory
        "trim": "#3A3937",          # unpainted panel backs, panel edges, ducts, grilles
        "glass": "#4A5A66",
        "lamp": "#E6EDF0",
        "red": "#C32F2B",
        "rubber": "#2E2D2C",
        "wheel": "#F0EEE6",
        "steel": "#A3A6A8",
        "dark_metal": "#5B5E60",
        "aluminum": "#C2C5C6",
        "frame": "#B9B3A6",
        "upholstery": "#34343A",
        "accent": "#6A9BCC",        # belts and springs
        "gauge": "#F7F5EF",
    },
}
SCHEME = "claude"                   # the row the model shows
SWATCH = 8                          # pixels along a swatch's sides

# The palette role each face role takes, before the livery is painted on
PAINT = {
    "body": "paint", "valance": "paint_dark", "rocker": "paint_dark", "headlight": "lamp", "taillight": "red",
    "grille_panel": "trim", "grille_bar": "trim", "duct": "trim", "radiator": "aluminum", "glass": "glass",
    "window_trim": "trim", "spoiler_blade": "paint_dark", "spoiler_mount": "steel", "hood_pin": "steel",
    "fuel_filler": "steel", "tire": "rubber", "wheel": "wheel", "lug_nut": "accent", "hub": "steel",
    "brake_rotor": "steel", "brake_caliper": "red", "suspension": "dark_metal", "spring": "accent",
    "chassis": "frame", "cage": "frame", "cage_padding": "upholstery", "sheet_metal": "aluminum",
    "dash": "upholstery", "gauge_bezel": "steel", "gauge_face": "gauge", "switch": "red",
    "seat_shell": "aluminum", "seat_pad": "upholstery", "belt": "accent", "belt_hardware": "steel",
    "steering_wheel": "upholstery", "steering_hub": "steel", "pedal": "steel", "shifter": "steel",
    "mirror": "trim", "fire_bottle": "red", "radio": "trim", "net_webbing": "upholstery", "net_rod": "steel",
    "engine": "dark_metal", "exhaust": "steel", "drivetrain": "dark_metal", "fuel_cell": "dark_metal",
}

# Livery: the race number, and who drives it
NUMBER, DRIVER = "56", "OPUS 5.6"
# The slate sweep along the lower body: its top edge as (station, height in meters), from the front
# wheel round to the middle of the tail, and the ivory stripe above it, as (station, thickness)
SWEEP = [(286, .185), (380, .197), (500, .228), (600, .278), (665, .325), (800, .490), (860, .560), (930, .610),
         (1000, .628), (1090, .630)]
STRIPE = [(286, .012), (600, .024), (800, .034), (1090, .034)]
# The rays of the spark, clockwise from the top: (degrees, length)
SPARK = [(4, 1.0), (33, .93), (61, 1.0), (93, .94), (119, .98), (147, .92), (176, 1.0), (208, .95), (238, 1.0),
         (268, .93), (299, .99), (330, .94)]

# ------------------------------------------------------------------------------------------------
# Surface detail: a car partway through a race night
# ------------------------------------------------------------------------------------------------
DETAIL_FILE = "model-detail.png"    # grayscale amounts a renderer multiplies the base color by twice; mid gray is none
DETAIL_DENSITY = 448                # texels in a meter of surface: about one a pixel in the closest views of the car
DETAIL_PAD = 5                      # texels painted past an island's edges
DETAIL_SMALLEST = 6                 # islands narrower than this many texels are left neutral
# How bright what lands on the car is, where its colors are 0 to 1 in linear light. A mark is an amount, 0 to 1, of
# its tone over the color under it, so grime darkens clay and ivory but lightens slate, as it does on a real car.
TONES = {"rubber": .012, "grime": .060, "dust": .200, "soot": .006, "oil": .016, "bare": .750, "steel": .330}
# Never drawn on: small bright things, and what is lit
DETAIL_NONE = {"gauge_bezel", "gauge_face", "switch", "hood_pin", "lug_nut", "window_trim", "net_rod",
               "belt_hardware", "shifter", "radio", "mirror"}

# Each kind of mark. Sizes are in meters and lines' widths in texels; strengths are the amounts laid down.
SEAM = dict(line=2.2, strength=.88, halo=.030, halo_strength=.34, seed=11)      # where body panels meet
EDGE = dict(line=2.6, bright=.10, shade=.045, shade_strength=.30, seed=12)      # rubbed edges, and grime along them
FASTENER = dict(radius=.0080, spacing=.135, inset=.024, strength=.62, smear=.055, smear_strength=.30, seed=13)
RIVET = dict(radius=.0062, spacing=.105, inset=.016, strength=.45)              # along the interior's sheet metal
FILM = dict(all=.085, low=.50, low_from=.70, pale=.16, wake=.40, seed=21)               # dust and grime over the whole body
SPRAY = dict(strength=.95, reach=.75, height=.66, seed=22)                      # rubber thrown back by the tires
STREAK = dict(across=.013, along=.50, strength=.20, seed=23)                    # grime drawn back by the air
PELT = dict(count=2600, size=(.0010, .0050), strength=.75, chips=260, chip_size=(.0010, .0030), seed=24)
RUB = dict(strength=.62, width=.050, seed=31)                                   # rings left by other cars' tires
# (side, station, height, radius, from and to in degrees round from the back, share of full strength)
RUBS = [(-1, 601, .335, .245, 30, 215, 1.0), (-1, 330, .420, .230, -60, 75, .55), (1, 905, .500, .205, 60, 200, .60)]
SCRAPE = dict(strength=.72, seed=32)                                            # light brushes with the wall and others
# (side, from and to station, from and to height, strokes, longest)
SCRAPES = [(-1, 835, 972, .555, .690, 46, .42), (-1, 118, 150, .300, .520, 16, .16), (1, 60, 118, .260, .420, 12, .13),
           (-1, 372, 640, .135, .215, 22, .34), (1, 372, 640, .120, .190, 12, .30)]
BUMPER = dict(strength=.52, seed=33)                                            # nose to tail contact, at both ends
SOOT = dict(strength=1.0, reach=1.05, rise=.46, seed=41)                         # behind the tailpipes, on the right
FUEL = dict(strength=.60, seed=42)                                              # spilled under the filler at a stop
HANDS = dict(strength=.24, size=.085, seed=43)                                  # hood pins, filler, window sill
SCREEN = dict(film=.30, wiped=.07, arcs=.11, specks=420, seed=51)               # the windshield, wiped by hand
TREAD = dict(scrub=.62, grain=.55, pickup=200, seed=61)                         # tires, scrubbed in and warm
SIDEWALL = dict(rings=.60, dust=.30, scuff=.55, chalk=.95, seed=62)
BRAKE_DUST = dict(front=.40, rear=.25, streaks=.65, lug=.50, seed=63)
ROTOR = dict(grooves=.40, heat=.30, seed=64)
GEAR = dict(grime=.55, blotch=.13, nook=.85, scrape=.60, seed=71)               # chassis, suspension and engine
PIPE_HEAT = dict(strength=.55, seed=72)
METAL = dict(stain=.16, nook=.80, boots=.70, scuffs=110, under=.55, seed=81)    # the interior's sheet metal
CAGE = dict(wear=.24, nook=.60, scuffs=90, seed=82)
CLOTH = dict(weave=.22, stitch=.75, wear=.10, dust=.045, seed=83)               # seat, belts and net
CABIN = dict(dust=.055, wear=.10, nook=.55, seed=84)                            # dash, wheel and controls

# Letter outlines in thousandths of an em, x and y in turn: (advance, loops). The serif letters are
# Source Serif Semibold and the sans ones Inter, both under the SIL Open Font License.
SERIF = {
    "C": (627, ["398 37 313 55 244 109 199 201 182 331 187 401 221 513 248 554 319 609 404 627 492 605 516 481 585 481 "
                "581 631 484 669 386 680 316 674 252 656 193 627 142 588 100 538 68 478 48 410 41 332 48 254 67 185 "
                "97 125 138 75 188 36 246 7 312 -11 412 -16 494 -4 589 33 593 182 525 182 501 60"]),
    "c": (500, ["296 445 332 441 348 364 366 328 397 312 440 317 467 355 431 433 353 482 285 493 189 476 110 426 "
                "55 346 40 295 40 181 74 88 137 23 222 -10 306 -12 366 4 436 56 467 110 437 132 398 92 330 66 279 68 "
                "224 92 185 140 164 209 172 338 185 371 222 419"]),
    "l": (310, ["23 688 23 649 96 639 94 54 26 41 26 0 286 0 286 41 218 54 220 724 205 733"]),
    "a": (520, ["415 -12 475 2 518 51 495 71 474 52 454 50 433 73 429 357 409 426 368 470 304 491 181 484 117 457 "
                "93 438 61 390 53 361 71 328 109 316 142 325 164 355 184 441 247 444 281 432 302 405 313 298 168 253 "
                "73 198 40 135 41 83 60 36 119 -6 194 -13 249 5 316 63 350 8",
                "155 133 165 175 200 212 313 258 313 99 254 64 211 60 167 87"]),
    "u": (595, ["568 0 568 41 507 54 510 476 497 487 326 464 326 427 389 413 386 126 329 85 272 69 231 81 208 123 "
                "209 476 197 487 22 466 22 427 87 413 85 120 104 51 139 8 189 -12 265 -8 331 22 389 78 397 -9"]),
    "d": (580, ["165 237 175 320 186 352 220 398 263 420 299 422 342 409 375 385 375 98 355 80 323 63 287 57 238 68 "
                "217 82 174 158",
                "561 0 561 41 496 52 500 724 485 733 302 688 302 649 380 639 380 432 323 478 273 492 211 488 133 453 "
                "75 386 54 342 41 291 41 180 70 89 94 53 158 3 196 -10 281 -10 334 12 379 53 387 -11"]),
    "e": (515, ["273 445 308 437 347 401 360 363 356 307 318 285 165 284 178 359 204 409 237 437",
                "280 493 189 475 111 425 57 344 37 237 54 132 102 53 177 3 273 -14 338 -6 393 16 438 53 473 102 "
                "444 128 404 92 355 70 314 65 256 76 209 108 192 132 164 237 470 237 476 284 462 374 422 438 360 479"]),
    "i": (307, ["158 586 211 606 233 657 211 709 158 729 104 709 82 657 104 606",
                "280 41 219 53 221 483 205 493 25 430 25 392 96 383 98 54 32 41 32 0 280 0"]),
    ".": (300, ["150 -14 207 9 230 65 207 123 150 147 93 123 70 65 93 9"]),
}
SANS = {
    "A": (726, ["3 0 256 728 469 728 722 0 541 0 496 149 226 149 180 0", "266 278 457 278 363 590"]),
    "N": (729, ["51 0 51 728 221 728 450 361 540 201 521 158 515 728 678 728 678 0 507 0 296 338 177 547 206 563 213 0"]),
    "T": (640, ["21 588 21 728 619 728 619 588 402 588 402 0 239 0 239 588"]),
    "H": (720, ["51 0 51 728 213 728 213 440 507 440 507 728 669 728 669 0 507 0 507 301 213 301 213 0"]),
    "R": (654, ["51 0 51 728 386 726 458 711 518 682 583 614 612 538 611 433 582 359 514 293 490 280 634 0 461 0 "
                "337 248 213 248 213 0", "213 377 378 383 429 412 455 462 449 530 407 576 353 592 213 593"]),
    "O": (747, ["374 -12 303 -5 238 14 178 45 127 88 85 142 54 207 34 280 28 363 34 447 54 521 85 585 127 639 178 682 "
                "238 714 303 733 374 739 444 733 510 714 569 682 620 639 662 585 693 521 713 447 719 363 713 280 "
                "693 206 662 142 620 88 569 45 510 14 444 -5",
                "374 131 447 147 505 192 542 265 555 363 542 462 505 536 447 581 374 596 300 581 242 536 205 462 "
                "192 363 205 265 242 192 300 147"]),
    "P": (635, ["51 0 51 728 383 726 455 711 515 682 580 614 608 538 608 432 571 343 500 280 419 250 213 243 213 0",
                "213 379 375 384 426 412 452 462 445 529 404 575 350 591 213 592"]),
    "I": (264, ["51 0 51 728 213 728 213 0"]),
    "C": (727, ["376 -12 304 -5 238 14 178 45 127 88 85 142 54 207 34 280 28 363 34 447 53 521 85 586 127 640 178 682 "
                "238 714 304 733 376 739 497 720 595 665 665 579 700 467 536 467 519 515 492 554 448 583 401 595 "
                "350 595 300 580 233 523 198 430 195 312 226 215 288 153 350 133 428 138 465 154 500 184 536 260 "
                "700 260 665 148 595 62 496 7"]),
    "U": (705, ["352 -12 266 -3 176 31 108 87 70 147 50 235 49 728 208 728 213 230 231 188 261 156 302 135 352 128 "
                "402 135 443 156 473 188 492 229 496 728 655 728 654 235 634 146 597 87 529 31 438 -3"]),
    "S": (660, ["333 -12 206 5 112 54 53 133 34 239 190 239 198 197 218 163 250 138 293 124 396 129 435 148 456 171 "
                "465 217 440 257 387 283 236 318 149 351 89 399 51 478 56 578 75 620 113 667 166 704 214 723 329 739 "
                "444 723 532 676 588 602 610 503 458 503 447 546 420 579 380 600 322 607 268 596 230 571 212 535 "
                "218 495 269 457 467 407 549 369 606 309 627 218 607 122 549 49 456 4"]),
    "5": (645, ["322 -11 213 5 128 54 70 129 46 226 199 226 213 175 247 136 298 116 348 116 398 139 431 183 443 233 "
                "434 294 393 351 325 372 247 353 220 330 204 300 56 300 78 728 553 728 553 597 221 597 209 438 "
                "256 472 312 490 378 492 447 474 498 445 548 396 577 344 594 285 588 175 570 128 533 73 481 31 434 8"]),
    "6": (645, ["326 -10 268 -6 198 14 153 39 104 83 69 140 54 188 55 299 74 357 114 433 315 728 488 728 260 400 "
                "226 400 265 445 323 471 409 470 483 445 540 399 579 336 595 257 591 187 561 110 495 39 418 2",
                "322 115 370 124 408 150 434 190 443 239 434 288 408 328 370 354 322 363 274 354 236 328 210 288 "
                "201 239 210 190 236 150 274 124"]),
    ".": (269, ["54 0 54 160 216 160 216 0"]),
    " ": (260, []),
}


def Y(a):
    return (np.asarray(a, float) - MID_A) * U if np.ndim(a) else (a - MID_A) * U


def A(y):
    return y / U + MID_A


def at(x, a, z):
    return np.array([x, Y(a), z], float)


# ------------------------------------------------------------------------------------------------
# Curves and tables
# ------------------------------------------------------------------------------------------------
def pchip(xs, ys, q):
    """Monotone cubic through the points, straight beyond the ends."""
    xs, ys, q = np.asarray(xs, float), np.asarray(ys, float), np.asarray(q, float)
    h, d = np.diff(xs), np.diff(ys) / np.diff(xs)
    m = np.zeros_like(ys)
    m[0], m[-1] = d[0], d[-1]
    for i in range(1, len(xs) - 1):
        if d[i - 1] * d[i] > 0:
            w1, w2 = 2 * h[i] + h[i - 1], h[i] + 2 * h[i - 1]
            m[i] = (w1 + w2) / (w1 / d[i - 1] + w2 / d[i])
    i = np.clip(np.searchsorted(xs, q) - 1, 0, len(xs) - 2)
    t = (q - xs[i]) / h[i]
    out = ((1 + 2 * t) * (1 - t) ** 2 * ys[i] + t * (1 - t) ** 2 * h[i] * m[i]
           + t * t * (3 - 2 * t) * ys[i + 1] + t * t * (t - 1) * h[i] * m[i + 1])
    out = np.where(q < xs[0], ys[0] + m[0] * (q - xs[0]), out)
    return np.where(q > xs[-1], ys[-1] + m[-1] * (q - xs[-1]), out)


def gauss(sigma):
    r = np.arange(-int(4 * sigma) - 1, int(4 * sigma) + 2)
    k = np.exp(-0.5 * (r / sigma) ** 2)
    return k / k.sum()


class Curve:
    """A table of (x, y) as a smooth function; sigma is the smoothing in x units."""

    def __init__(self, pts, sigma=4.0, step=0.5):
        xs, ys = zip(*pts)
        pad = 5 * sigma + 40
        self.q = np.arange(xs[0] - pad, xs[-1] + pad, step)
        v = pchip(xs, ys, self.q)
        k = gauss(sigma / step)
        n = len(k) // 2
        self.v = v.copy()
        self.v[n:-n] = np.convolve(v, k, "valid")

    def __call__(self, x):
        return np.interp(x, self.q, self.v)


class Table2:
    """Rows and columns as a smooth surface, held as a fine grid."""

    def __init__(self, cols, rows, vals, sigma_c=16.0, sigma_r=2.6):
        self.c = np.arange(cols[0] - 40, cols[-1] + 41, 1.0)
        self.r = np.arange(rows[0] - 20, rows[-1] + 41, 0.5)
        m = np.array([pchip(cols, row, np.clip(self.c, cols[0], cols[-1])) for row in vals])
        g = np.array([pchip(rows, m[:, j], np.clip(self.r, rows[0], rows[-1]))
                      for j in range(m.shape[1])]).T
        for axis, s in ((0, sigma_r / 0.5), (1, sigma_c)):
            k = gauss(s)
            n = len(k) // 2
            p = np.pad(g, [(n, n) if ax == axis else (0, 0) for ax in (0, 1)], mode="edge")
            g = np.apply_along_axis(lambda row: np.convolve(row, k, "valid"), axis, p)
        self.g = g

    def __call__(self, c, r):
        fc = np.clip(np.asarray(c, float) - self.c[0], 0, len(self.c) - 1.001)
        fr = np.clip((np.asarray(r, float) - self.r[0]) / 0.5, 0, len(self.r) - 1.001)
        i, j = fr.astype(int), fc.astype(int)
        u, v = fr - i, fc - j
        g = self.g
        return ((g[i, j] * (1 - v) + g[i, j + 1] * v) * (1 - u)
                + (g[i + 1, j] * (1 - v) + g[i + 1, j + 1] * v) * u)


def smax(a, b, k):
    h = np.maximum(k - np.abs(a - b), 0) / k
    return np.maximum(a, b) + h * h * k * 0.25


def smoothstep(x, lo, hi):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


# ------------------------------------------------------------------------------------------------
# Body surfaces, as functions that are zero on the surface and negative inside
# ------------------------------------------------------------------------------------------------
top_line, nose_line, tail_line = Curve(TOP_LINE, 5), Curve(NOSE_LINE, 0.9, .25), Curve(TAIL_LINE, 1.6)
side_table = Table2(SIDE_A, SIDE_B, SIDE_X)
shoulder_blend = Curve(SHOULDER_BLEND, 8)
roof_line, gh_half = Curve(ROOF_LINE, 6), Curve(GH_HALF, 10)


def nose_sweep(ax):
    t = np.clip(ax / NOSE_W, 0, 0.9995)
    return NOSE_SWEEP * (1 - (1 - t ** NOSE_POWER) ** (1 / NOSE_POWER))


def nose_fade(a):
    return 1 - smoothstep(a, 105, 235)


def body_top(ax, a):
    """Height of the hood, fender and deck surface before its edges are rounded."""
    z = top_line(a - nose_sweep(ax) * nose_fade(a)) * U
    z = z - 0.010 * (ax / 0.9) ** 2
    hood = smoothstep(a, 125, 215) * (1 - smoothstep(a, 330, 430))
    z = z + hood * (0.013 * np.exp(-((ax - 0.80) / 0.11) ** 2)
                    - 0.009 * np.exp(-((ax - 0.60) / 0.09) ** 2))
    deck = smoothstep(a, 800, 880)
    return z - deck * 0.010 * (1 - smoothstep(ax, 0.60, 0.80))


def body_f(x, y, z):
    ax, a, b = np.abs(x), A(y), z / U
    top = (z - body_top(ax, a)) * 0.85
    front = (nose_line(b) + nose_sweep(ax) - a) * U
    side = ax - side_table(a, b)
    t = np.clip(ax / TAIL_W, 0, 0.9995)
    tail_in = TAIL_SWEEP * (1 - (1 - t ** TAIL_POWER) ** (1 / TAIL_POWER))
    rear = (a - (tail_line(b) - tail_in)) * U
    f = smax(front, side, 0.10)
    f = smax(f, rear, 0.075)
    return smax(f, top, shoulder_blend(a))


def gh_f(x, y, z):
    ax, a, b = np.abs(x), A(y), z / U
    s = (ax / 0.75) ** 2
    back = smoothstep(a, 480, 650)
    ztop = roof_line(a - SCREEN_SWEEP_F * s * (1 - back) + SCREEN_SWEEP_R * s * back) * U
    ztop = ztop - ROOF_CROWN * (ax / 0.6) ** 2
    t = np.maximum((b - 146) / 70, 0)
    side = ax - (gh_half(a) - GH_TUMBLE * t ** 1.25)
    return smax((z - ztop) * 0.88, side * 0.9, GH_BLEND)


def normals_of(f, p, h=0.004):
    g = np.stack([f(p[:, 0] + dx, p[:, 1] + dy, p[:, 2] + dz)
                  - f(p[:, 0] - dx, p[:, 1] - dy, p[:, 2] - dz)
                  for dx, dy, dz in ((h, 0, 0), (0, h, 0), (0, 0, h))], axis=1)
    return g / np.linalg.norm(g, axis=1, keepdims=True)


def cast(f, outer, inner, steps=64):
    """Where the lines from outer points toward inner points first enter f < 0."""
    outer, inner = np.atleast_2d(outer).astype(float), np.atleast_2d(inner).astype(float)
    ev = lambda t: f(*(outer + (inner - outer) * t[:, None]).T)
    lo, hi = np.zeros(len(outer)), np.full(len(outer), np.nan)
    for t in np.linspace(0, 1, steps):
        tt = np.full(len(outer), t)
        inside = (ev(tt) < 0) & np.isnan(hi)
        hi[inside] = t
        lo[np.isnan(hi)] = t
    ok = ~np.isnan(hi)
    hi = np.where(ok, hi, 1.0)
    for _ in range(42):
        m = 0.5 * (lo + hi)
        inside = ev(m) < 0
        hi, lo = np.where(inside, m, hi), np.where(inside, lo, m)
    p = outer + (inner - outer) * hi[:, None]
    return p, ok


# The belt wraps the body side round nose and tail: s is y along the sides and turns with the
# angle round a fan at each end; z is height.
FAN_R = 0.9
S_FRONT = Y(FAN_FRONT_A) - FAN_R * math.pi / 2
S_REAR = Y(FAN_REAR_A) + FAN_R * math.pi / 2


def belt(s, z):
    s, z = np.broadcast_arrays(np.asarray(s, float), np.asarray(z, float))
    s, z = s.ravel(), z.ravel()
    yf, yr = Y(FAN_FRONT_A), Y(FAN_REAR_A)
    oy = np.clip(s, yf, yr)
    ang = np.where(s < yf, (s - yf) / FAN_R, np.where(s > yr, (s - yr) / FAN_R, 0.0))
    d = np.stack([np.cos(ang), np.sin(ang), np.zeros_like(ang)], 1)
    d[np.abs(d) < 1e-9] = 0
    o = np.stack([np.zeros_like(oy), oy, z], 1)
    p, ok = cast(body_f, o + d * 1.5, o + d * 0.35, 48)
    return p, ok


def belt_s_at_x(x, z, rear):
    """The s on the nose or tail where the belt passes a given x at height z."""
    lo = np.full(len(x), S_REAR if rear else S_FRONT)
    hi = np.full(len(x), Y(FAN_REAR_A if rear else FAN_FRONT_A))
    for _ in range(26):
        m = 0.5 * (lo + hi)
        p, _ = belt(m, z)
        less = p[:, 0] < x
        lo, hi = np.where(less, m, lo), np.where(less, hi, m)
    return 0.5 * (lo + hi)


def drop(f, x, y, z_hi=1.3, z_lo=0.30):
    """Height of a surface straight above (x, y)."""
    x, y = np.broadcast_arrays(np.asarray(x, float), np.asarray(y, float))
    x, y = x.ravel(), y.ravel()
    p, _ = cast(f, np.stack([x, y, np.full_like(x, z_hi)], 1),
                np.stack([x, y, np.full_like(x, z_lo)], 1), 60)
    return p


# ------------------------------------------------------------------------------------------------
# Meshing trimmed surfaces
# ------------------------------------------------------------------------------------------------
def inside(poly, pts):
    """Which points are inside a closed polygon."""
    poly, pts = np.asarray(poly, float), np.asarray(pts, float)
    x, y = pts[:, 0], pts[:, 1]
    c = np.zeros(len(pts), bool)
    x0, y0 = poly[:, 0], poly[:, 1]
    x1, y1 = np.roll(x0, -1), np.roll(y0, -1)
    for a0, b0, a1, b1 in zip(x0, y0, x1, y1):
        if b0 == b1:
            continue
        cross = (b0 > y) != (b1 > y)
        c ^= cross & (x < (a1 - a0) * (y - b0) / (b1 - b0) + a0)
    return c


def dist_to_lines(pts, lines):
    best = np.full(len(pts), 1e9)
    for line, closed in lines:
        p = np.asarray(line, float)
        q = np.roll(p, -1, 0) if closed else p[1:]
        p = p if closed else p[:-1]
        for a, b in zip(p, q):
            ab = b - a
            t = np.clip(((pts - a) @ ab) / max(ab @ ab, 1e-18), 0, 1)
            best = np.minimum(best, np.linalg.norm(pts - a - t[:, None] * ab, axis=1))
    return best


def round_poly(pts, r, n=5):
    """A closed polygon with its corners rounded; r is one radius or one a corner."""
    pts = [np.asarray(p, float) for p in pts]
    rs = r if isinstance(r, (list, tuple)) else [r] * len(pts)
    out = []
    for i, p in enumerate(pts):
        out += fillet(pts[i - 1], p, pts[(i + 1) % len(pts)], rs[i], n)
    return np.array(out)


def fillet(a, p, b, r, n):
    u, v = a - p, b - p
    lu, lv = np.linalg.norm(u), np.linalg.norm(v)
    u, v = u / lu, v / lv
    ang = math.acos(float(np.clip(u @ v, -1, 1)))
    if r <= 0 or ang > math.pi - 0.02:
        return [p]
    t = min(r / math.tan(ang / 2), 0.47 * lu, 0.47 * lv)
    p0, p1 = p + u * t, p + v * t
    if n == 1:
        return [p0, p1]
    r = t * math.tan(ang / 2)
    c = p + (u + v) / np.linalg.norm(u + v) * (r / math.sin(ang / 2))
    e0, e1 = p0 - c, p1 - c
    w = math.pi - ang
    return [c + (e0 * math.sin(w * (1 - k / n)) + e1 * math.sin(w * k / n)) / math.sin(w)
            for k in range(n + 1)]


def densify(line, step, closed=False):
    line = np.asarray(line, float)
    ends = np.roll(line, -1, 0) if closed else line[1:]
    out = []
    for a, b in zip(line, ends):
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / step)))
        out += [a + (b - a) * k / n for k in range(n)]
    if not closed:
        out.append(line[-1])
    return np.array(out)


def triangulate(outer, lines, rows, grid, gap):
    """Triangles over the region in a closed outline, with lines kept as edges.

    rows are points placed first, then grid points at least `gap` from everything before them.
    """
    keep = [(outer, True)] + lines
    pts = np.zeros((0, 2))
    for cand, g in rows + [(grid, gap)]:
        cand = np.asarray(cand, float)
        cand = cand[inside(outer, cand)]
        cand = cand[dist_to_lines(cand, keep) > g * 0.55]
        for start in range(0, len(cand), 400):
            chunk = cand[start:start + 400]
            if len(pts):
                d = np.linalg.norm(chunk[:, None] - pts[None], axis=2).min(1)
                chunk = chunk[d > g * 0.62]
            pts = np.vstack([pts, chunk])
    coords, edges = [Vector(p) for p in pts], []
    for line, closed in keep:
        base, n = len(coords), len(line)
        coords += [Vector(p) for p in line]
        edges += [(base + i, base + i + 1) for i in range(n - 1)]
        if closed:
            edges.append((base + n - 1, base))
    v, _, f, *_ = delaunay_2d_cdt(coords, edges, [], 0, 1e-6, False)
    v, f = np.array([tuple(p) for p in v]), np.array(f)
    c = v[f].mean(1)
    e1, e2 = v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]]
    area = np.abs(e1[:, 0] * e2[:, 1] - e1[:, 1] * e2[:, 0])
    f = f[inside(outer, c) & (area > 1e-9)]
    used, inv = np.unique(f, return_inverse=True)
    return v[used], inv.reshape(f.shape)


class Sheet:
    """A thin surface: points, their normals, triangles, and a tag for each triangle."""

    def __init__(self, v, n, f, tags):
        self.v, self.n, self.f, self.tags = v, n, np.asarray(f), np.asarray(tags, object)
        a, b, c = (v[self.f[:, i]] for i in range(3))
        flip = np.einsum("ij,ij->i", np.cross(b - a, c - a), n[self.f].mean(1)) < 0
        self.f[flip] = self.f[flip][:, ::-1]

    def joined(self, other):
        return Sheet(np.vstack([self.v, other.v]), np.vstack([self.n, other.n]),
                     np.vstack([self.f, other.f + len(self.v)]),
                     np.concatenate([self.tags, other.tags]))

    def mirrored(self):
        m = np.array([-1, 1, 1])
        return Sheet(self.v * m, self.n * m, self.f[:, ::-1].copy(), self.tags)

    def welded(self, tol=2e-5):
        tree = KDTree(len(self.v))
        for i, p in enumerate(self.v):
            tree.insert(p, i)
        tree.balance()
        to = np.full(len(self.v), -1)
        for i, p in enumerate(self.v):
            if to[i] < 0:
                for _, j, _ in tree.find_range(p, tol):
                    if to[j] < 0:
                        to[j] = i
        f = to[self.f]
        good = (f[:, 0] != f[:, 1]) & (f[:, 1] != f[:, 2]) & (f[:, 2] != f[:, 0])
        return Sheet(self.v, self.n, f[good], self.tags[good])

    def picked(self, mask):
        return Sheet(self.v, self.n, self.f[mask].copy(), self.tags[mask])

    def solid(self, front, back):
        """Faces, corner normals and tags of the sheet between two offsets along its normals."""
        nv = len(self.v)
        v = np.vstack([self.v + self.n * front, self.v + self.n * back])
        faces, norms, tags = [], [], []
        count, owner = {}, {}
        for t, (i, j, k) in enumerate(self.f):
            faces += [(i, j, k), (k + nv, j + nv, i + nv)]
            norms += [[self.n[i], self.n[j], self.n[k]], [-self.n[k], -self.n[j], -self.n[i]]]
            tags += [self.tags[t]] * 2
            for e in ((i, j), (j, k), (k, i)):
                key = (min(e), max(e))
                count[key] = count.get(key, 0) + 1
                owner[key] = (e, t)
        for key, c in count.items():
            if c == 1:
                (i, j), t = owner[key]
                quad = (j, i, i + nv, j + nv)
                n = np.cross(v[i] - v[j], v[i + nv] - v[j])
                n = n / (np.linalg.norm(n) + 1e-12)
                faces.append(quad)
                norms.append([n] * 4)
                tags.append(self.tags[t])
        return v, faces, norms, tags

    def walls(self, depth):
        """The sides of a recess: from the edge of the sheet to its offset, facing into the recess."""
        nv = len(self.v)
        v = np.vstack([self.v, self.v + self.n * depth])
        seen = {}
        for t, (i, j, k) in enumerate(self.f):
            for e in ((i, j), (j, k), (k, i)):
                seen.setdefault((min(e), max(e)), []).append((e, t))
        faces, norms, tags = [], [], []
        for users in seen.values():
            if len(users) == 1:
                (i, j), t = users[0]
                n = np.cross(v[j] - v[i], v[i + nv] - v[i]) * -1
                q = (i, i + nv, j + nv, j)
                p = v[list(q)]
                if np.cross(p[1] - p[0], p[2] - p[0]) @ n < 0:
                    n = -n
                # the inside of the region lies left of its edges, seen from outside
                into = np.cross(self.n[i], v[j] - v[i])
                if n @ into < 0:
                    q, n = q[::-1], -n
                faces.append(q)
                norms.append([n / (np.linalg.norm(n) + 1e-12)] * 4)
                tags.append(self.tags[t])
        return v, faces, norms, tags


def grid_sheet(p, tag, closed_u=False):
    """A sheet over a grid of points p[i][j], its normals averaged from its faces."""
    p = np.asarray(p, float)
    m, n = p.shape[:2]
    v = p.reshape(-1, 3)
    f = []
    for i in range(m if closed_u else m - 1):
        for j in range(n - 1):
            a, b = i * n + j, ((i + 1) % m) * n + j
            f += [(a, b, b + 1), (a, b + 1, a + 1)]
    f = np.array(f)
    fn = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
    vn = np.zeros_like(v)
    for k in range(3):
        np.add.at(vn, f[:, k], fn)
    vn /= np.linalg.norm(vn, axis=1, keepdims=True) + 1e-15
    return Sheet(v, vn, f, [tag] * len(f))


# ------------------------------------------------------------------------------------------------
# Parts and simple solids
# ------------------------------------------------------------------------------------------------
PARTS = {}          # every part built, by name, for rig() to make objects of


class Part:
    """A piece of the car, gathered from solids, each with a role."""

    def __init__(self, name, origin=(0, 0, 0)):
        self.name, self.origin = name, np.array(origin, float)
        self.v, self.f, self.n, self.r, self.count = [], [], [], [], 0
        self.c, self.fresh = [], []         # the palette role of each face, and the faces last cut
        self.w = []         # for each vertex, the bones it follows: {bone: weight}
        self.names, self.p = [name], []     # the parts gathered here, and which one each face is from
        self.u = []         # how each face unrolls for its detail: (strip, corners in meters), or None

    def add(self, piece, role, mirror=False, angle=40, follow=None):
        """follow: a function from a point to the bones it follows; on a mirrored copy, left bones
        become right ones."""
        v, f = np.asarray(piece[0], float), piece[1]
        n = piece[2] if len(piece) > 2 else corner_normals(v, f, angle)
        roles = piece[3] if len(piece) > 3 else [role] * len(f)
        w = [follow(p) for p in v] if follow else None
        flat = getattr(piece, "flat", None)
        self._put(v, f, n, roles, w, flat=new_strips(flat))
        if mirror:
            m = np.array([-1.0, 1, 1])
            self._put(v * m, [tuple(q)[::-1] for q in f],
                      [[c * m for c in q][::-1] for q in n], roles,
                      w and [{b.replace("_FL", "_FR"): x for b, x in q.items()} for q in w],
                      flat=new_strips(flat, turned=True))
        return self

    def _put(self, v, f, n, roles, weights=None, colors=None, flat=None):
        self.v.append(v)
        self.f += [tuple(int(i) + self.count for i in q) for q in f]
        self.n += [list(q) for q in n]
        self.r += list(roles)
        self.c += colors or [PAINT[r] for r in roles]
        self.w += weights or [{}] * len(v)
        self.p += [0] * len(f)
        self.u += flat or [None] * len(f)
        self.count += len(v)

    def join(self, other):
        """Takes in all of another part."""
        base = len(self.names)
        self.names += other.names
        self._put(np.vstack(other.v), other.f, other.n, other.r, other.w, other.c, other.u)
        self.p[-len(other.f):] = [base + i for i in other.p]
        return self

    def split(self, picked, flat, loops):
        """Cuts triangles along outlines, given every vertex's place on the plane the outlines are on."""
        v = np.vstack(self.v)
        ids = sorted({k for i in picked for k in self.f[i]})
        to = {k: i for i, k in enumerate(ids)}
        coords, edges = [Vector(flat[k]) for k in ids], []
        for loop in loops:
            base, n = len(coords), len(loop)
            coords += [Vector(q) for q in loop]
            edges += [(base + i, base + (i + 1) % n) for i in range(n)]
        turned = lambda a, b, c: (b - a)[0] * (c - a)[1] < (b - a)[1] * (c - a)[0]
        faces = [tuple(to[k] for k in (q[::-1] if turned(*(flat[k] for k in q)) else q))     # it wants them all one way
                 for q in (self.f[i] for i in picked)]
        cv, _, cf, was_v, _, was_f = delaunay_2d_cdt(coords, edges, faces, 0, 1e-6, True)
        cv = np.array([tuple(q) for q in cv])
        index, new, on_edge = {}, [], {}
        for i, was in enumerate(was_v):
            own = [k for k in was if k < len(ids)]
            if own:
                index[i] = ids[own[0]]
        pieces = {}
        for q, was in zip(cf, was_f):
            for t in was:
                pieces.setdefault(t, []).append(q)
        gone = []
        for t, i in enumerate(picked):
            corners, normals = self.f[i], np.array(self.n[i])
            a, b, c = (flat[k] for k in corners)
            m = np.linalg.inv(np.stack([b - a, c - a], 1))
            flip = np.linalg.det(m) < 0
            made = []
            for q in pieces.get(t, []):
                w = m @ (cv[list(q)].mean(0) - a)
                if min(1 - w.sum(), *w) < 0:             # it is another triangle's
                    continue
                rows, norms = [], []
                for k in q[::-1] if flip else q:
                    w = m @ (cv[k] - a)
                    w = np.clip([1 - w.sum(), *w], 0, 1)
                    if k not in index:
                        index[k] = self.count + len(new)
                        new.append(w @ v[list(corners)])
                    for e in range(3):                  # it is on this side of the triangle
                        if w[e] < 1e-4 and index[k] >= self.count:
                            x, y = corners[(e + 1) % 3], corners[(e + 2) % 3]
                            on_edge.setdefault((min(x, y), max(x, y)), {})[index[k]] = None
                    rows.append(index[k])
                    norms.append(unit(w @ normals))
                made.append((tuple(rows), norms))
            gone.append((i, made))
        for i, made in gone:
            if not made:
                continue
            (self.f[i], self.n[i]), rest = made[0], made[1:]
            self.fresh.append(i)
            for q, norms in rest:
                self.fresh.append(len(self.f))
                self.f.append(q)
                self.n.append(norms)
                for each in (self.r, self.c, self.p, self.u):
                    each.append(each[i])
        if new:
            self.v.append(np.array(new))
            self.w += [{}] * len(new)
            self.count += len(new)
        # the faces beside the cut ones take the points on the sides they share
        v, mine = np.vstack(self.v), set(self.fresh)
        for i, q in enumerate(list(self.f)):
            split = [(min(e), max(e)) in on_edge for e in zip(q, q[1:] + q[:1])]
            if i in mine or not any(split):
                continue
            if len(q) == 3 and sum(split) == 1:         # start from the corner across from them
                j = (split.index(True) + 2) % 3
                q, self.n[i] = q[j:] + q[:j], list(self.n[i][j:]) + list(self.n[i][:j])
            face, norms = [], []
            for j, (x, y) in enumerate(zip(q, q[1:] + q[:1])):
                face.append(x)
                norms.append(self.n[i][j])
                span = v[y] - v[x]
                extra = sorted(((v[k] - v[x]) @ span / (span @ span), k) for k in on_edge.get((min(x, y), max(x, y)), ()))
                for share, k in extra:
                    face.append(k)
                    norms.append(unit(np.asarray(self.n[i][j]) * (1 - share)
                                      + np.asarray(self.n[i][(j + 1) % len(q)]) * share))
            if len(q) > 3 or sum(split) > 1:
                self.f[i], self.n[i] = tuple(face), norms
                continue
            # a triangle stays triangles, so later artwork can cut it too
            fan = [((face[0], face[j], face[j + 1]), [norms[0], norms[j], norms[j + 1]])
                   for j in range(1, len(face) - 1)]
            self.f[i], self.n[i] = fan[0]
            for tri, corners in fan[1:]:
                self.f.append(tri)
                self.n.append(corners)
                for each in (self.r, self.c, self.p, self.u):
                    each.append(each[i])

    def drop(self, gone):
        """Takes out faces, by number."""
        gone = set(gone)
        for each in ("f", "n", "r", "c", "p", "u"):
            setattr(self, each, [q for i, q in enumerate(getattr(self, each)) if i not in gone])

    def mirrored(self, name):
        """The same part on the other side of the car."""
        m = np.array([-1.0, 1, 1])
        part = Part(name, self.origin * m)
        part._put(np.vstack(self.v) * m, [q[::-1] for q in self.f], [[c * m for c in q][::-1] for q in self.n],
                  self.r, None, self.c, new_strips(self.u, turned=True))
        return part

    def build(self):
        PARTS[self.name] = self

    def to_object(self):
        v = np.vstack(self.v)
        used = np.unique(np.concatenate([np.array(q) for q in self.f]))
        to = np.full(len(v), -1)
        to[used] = np.arange(len(used))
        me = bpy.data.meshes.new(self.name)
        me.from_pydata((v[used] - self.origin).tolist(), [], [[int(to[i]) for i in q] for q in self.f])
        me.polygons.foreach_set("use_smooth", [True] * len(me.polygons))
        role = me.attributes.new("role", "INT", "FACE")
        role.data.foreach_set("value", [ROLE_INDEX[r] for r in self.r])
        part = me.attributes.new("part", "INT", "FACE")
        part.data.foreach_set("value", self.p)
        uv = me.uv_layers.new(name="palette")
        uv.data.foreach_set("uv", [x for q, c in zip(self.f, self.c) for x in swatch_uv(c) * len(q)])
        me.materials.append(bpy.data.materials["Palette"])
        me.normals_split_custom_set([tuple(c) for q in self.n for c in q])
        ob = bpy.data.objects.new(self.name, me)
        ob.location = self.origin
        ob["roles"] = ", ".join(sorted(set(self.r), key=ROLE_INDEX.get))
        bpy.context.scene.collection.objects.link(ob)
        for i, k in enumerate(used):
            for bone, weight in self.w[k].items():
                if weight > 1e-4:
                    group = ob.vertex_groups.get(bone) or ob.vertex_groups.new(name=bone)
                    group.add([i], weight, "REPLACE")
        return ob


class Piece(tuple):
    """Points and faces, with how each face unrolls flat: (strip, its corners in meters)."""
    flat = None


STRIPS = itertools.count()


def new_strips(flat, turned=False):
    """The same strips under numbers of their own, for one more copy of a piece."""
    if flat is None:
        return None
    number = defaultdict(lambda: next(STRIPS))
    return [q and (number[q[0]], q[1][::-1] if turned else q[1]) for q in flat]


def corner_normals(v, f, angle):
    """Normals for shading smooth across edges flatter than an angle, sharp across the rest."""
    fn = []
    for q in f:
        p = v[list(q)]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        if len(q) == 4:
            n = n + np.cross(p[2] - p[0], p[3] - p[0])
        fn.append(n)
    fn = np.array(fn)
    size = np.linalg.norm(fn, axis=1, keepdims=True) + 1e-18
    unit = fn / size
    around = {}
    for i, q in enumerate(f):
        for c in q:
            around.setdefault(int(c), []).append(i)
    lim = math.cos(math.radians(angle))
    out = []
    for i, q in enumerate(f):
        row = []
        for c in q:
            near = np.array(around[int(c)])
            near = near[unit[near] @ unit[i] > lim]
            s = fn[near].sum(0) if len(near) else unit[i]
            row.append(s / (np.linalg.norm(s) + 1e-18))
        out.append(row)
    return out


def outward(v, f, flat=None):
    """Turns a closed or nearly closed piece right side out."""
    v = np.asarray(v, float)
    c = v.mean(0)
    vol = 0.0
    for q in f:
        p = v[list(q)] - c
        for k in range(1, len(q) - 1):
            vol += p[0] @ np.cross(p[k], p[k + 1])
    piece = Piece((v, [tuple(q)[::-1] if vol < 0 else tuple(q) for q in f]))
    piece.flat = flat and [(k, q[::-1] if vol < 0 else q) for k, q in flat]
    return piece


def unit(v):
    v = np.asarray(v, float)
    return v / np.linalg.norm(v)


def frame(axis, hint=(0, 0, 1)):
    """Two unit vectors square to an axis."""
    axis = unit(axis)
    h = np.asarray(hint, float)
    if abs(unit(h) @ axis) > 0.95:
        h = np.array([1.0, 0, 0]) if abs(axis[0]) < 0.9 else np.array([0, 1.0, 0])
    u = unit(np.cross(h, axis))
    return u, np.cross(axis, u)


def bend(pts, r=0.10, n=4):
    """A path with its corners bent to a radius."""
    pts = [np.asarray(p, float) for p in pts]
    out = [pts[0]]
    for a, p, b in zip(pts, pts[1:], pts[2:]):
        out += fillet(a, p, b, r, n)
    return out + [pts[-1]]


def tube(pts, r, sides=10, caps=False, closed=False):
    pts = [np.asarray(p, float) for p in pts]
    rs = r if isinstance(r, (list, tuple, np.ndarray)) else [r] * len(pts)
    n = len(pts)
    v, f, u = [], [], None
    for i, p in enumerate(pts):
        if closed:
            t = unit(pts[(i + 1) % n] - pts[i - 1])
        else:
            t = unit((unit(pts[min(i + 1, n - 1)] - p) if i < n - 1 else 0)
                     + (unit(p - pts[i - 1]) if i else 0))
        if u is None:
            u, w = frame(t)
        else:
            u = unit(u - t * (u @ t))
            w = np.cross(t, u)
        for k in range(sides):
            q = 2 * math.pi * k / sides
            v.append(p + (u * math.cos(q) + w * math.sin(q)) * rs[i])
    flat, side, run = [], 2 * max(rs) * math.sin(math.pi / sides), 0.0       # its sides unroll into one strip
    for i in range(n if closed else n - 1):
        j = (i + 1) % n
        far = run + float(np.linalg.norm(pts[j] - pts[i]))
        for k in range(sides):
            k2 = (k + 1) % sides
            f.append((i * sides + k, i * sides + k2, j * sides + k2, j * sides + k))
            flat.append((0, [(run, k * side), (run, k * side + side), (far, k * side + side), (far, k * side)]))
        run = far
    if caps and not closed:
        f += [tuple(range(sides))[::-1], tuple(range((n - 1) * sides, n * sides))]
        for end, r_, way in ((1, rs[0], -1), (2, rs[-1], 1)):
            flat.append((end, [(r_ * math.cos(2 * math.pi * k / sides), r_ * math.sin(2 * math.pi * k / sides))
                               for k in range(sides)][::way]))
    return outward(v, f, flat)


def rod(a, b, r, sides=8, caps=True):
    return tube([a, b], r, sides, caps)


def lathe(profile, center, axis, sides=24, closed=False, hint=(0, 0, 1)):
    """Turns (radius, along) points round an axis."""
    axis = unit(axis)
    u, w = frame(axis, hint)
    v, f, rings = [], [], []
    for r, h in profile:
        if r < 1e-6:
            rings.append([len(v)] * sides)
            v.append(np.asarray(center) + axis * h)
        else:
            rings.append(list(range(len(v), len(v) + sides)))
            for k in range(sides):
                q = 2 * math.pi * k / sides
                v.append(np.asarray(center) + axis * h + (u * math.cos(q) + w * math.sin(q)) * r)
    # runs of its profile that face sideways unroll into a strip, and those that face along the axis lie flat
    m, flat = len(rings), []
    spans = [(np.array(profile[i]), np.array(profile[(i + 1) % m])) for i in range(m if closed else m - 1)]
    kinds = [np.sign(b[0] - a[0]) if abs(b[0] - a[0]) >= .95 * abs(b[1] - a[1]) else 0 for a, b in spans]
    strip = np.cumsum([i > 0 and kinds[i] != kinds[i - 1] for i in range(len(kinds))])
    wide = [max(max(a[0], b[0]) for (a, b), s in zip(spans, strip) if s == t) for t in strip]
    run = 0.0
    for i, (p, o) in enumerate(spans):
        a, b = rings[i], rings[(i + 1) % m]
        far = run + float(np.linalg.norm(o - p))
        for k in range(sides):
            k2 = (k + 1) % sides
            if kinds[i]:
                spot = lambda r, j: (r * math.cos(2 * math.pi * j / sides), r * math.sin(2 * math.pi * j / sides))
                spots = [spot(p[0], k), spot(p[0], k + 1), spot(o[0], k + 1), spot(o[0], k)]
            else:
                step = 2 * math.pi * wide[i] / sides
                spots = [(k * step, run), (k * step + step, run), (k * step + step, far), (k * step, far)]
            q, corners = [], []
            for c, s in zip((a[k], a[k2], b[k2], b[k]), spots):
                if c not in q:
                    q.append(c)
                    corners.append(s)
            if len(q) > 2:
                f.append(tuple(q))
                flat.append((int(strip[i]), corners))
        run = far
    return outward(v, f, flat)


def box(center, size, axes=None, bevel=0.0):
    """A box, its edges cut back by a bevel, along axes (three unit vectors) if given."""
    c, h = np.asarray(center, float), np.asarray(size, float) / 2
    ax = np.eye(3) if axes is None else np.asarray(axes, float)
    if bevel <= 0:
        v = [c + np.array(s) * h @ ax for s in
             [(-1, -1, -1), (1, -1, -1), (1, 1, -1), (-1, 1, -1), (-1, -1, 1), (1, -1, 1),
              (1, 1, 1), (-1, 1, 1)]]
        return outward(v, [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6),
                           (3, 0, 4, 7)])
    b = min(bevel, h.min() * 0.95)
    v, idx = [], {}
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                for k in range(3):
                    p = np.array([sx, sy, sz]) * (h - b)
                    p[k] = (sx, sy, sz)[k] * h[k]
                    idx[sx, sy, sz, k] = len(v)
                    v.append(c + p @ ax)
    f = []
    sg = lambda k, s, i, a, j, d: tuple(
        idx[tuple(s if q == k else a if q == i else d for q in range(3)) + (k,)] for _ in (0,))[0]
    for k in range(3):
        i, j = (k + 1) % 3, (k + 2) % 3
        for s in (-1, 1):
            q = [sg(k, s, i, a, j, d) for a, d in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            f.append(tuple(q if s > 0 else q[::-1]))
        for a in (-1, 1):
            for d in (-1, 1):
                lo, hi = [0, 0, 0], [0, 0, 0]
                lo[k], hi[k], lo[i], hi[i], lo[j], hi[j] = -1, 1, a, a, d, d
                q = [idx[(*lo, i)], idx[(*hi, i)], idx[(*hi, j)], idx[(*lo, j)]]
                f.append(tuple(q if a * d < 0 else q[::-1]))
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (-1, 1):
                q = [idx[sx, sy, sz, k] for k in range(3)]
                f.append(tuple(q if sx * sy * sz > 0 else q[::-1]))
    v = np.array(v)
    good = []
    for q in f:
        p = v[list(q)]
        n = np.cross(p[1] - p[0], p[2] - p[0])
        good.append(q if n @ (p.mean(0) - c) > 0 else q[::-1])
    return v, good


def strap(pts, normals, width, thick, caps=True):
    """A flat band along a path, its broad side facing the normals."""
    pts = [np.asarray(p, float) for p in pts]
    n = len(pts)
    v, f = [], []
    for i, p in enumerate(pts):
        t = unit(pts[min(i + 1, n - 1)] - pts[max(i - 1, 0)])
        m = np.asarray(normals[i] if np.ndim(normals) == 2 else normals, float)
        m = unit(m - t * (m @ t))
        w = np.cross(t, m)
        v += [p + w * width / 2 * a + m * thick / 2 * b for a, b in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
    flat, run = [], 0.0
    around = [0, width, width + thick, 2 * width + thick, 2 * (width + thick)]
    for i in range(n - 1):
        far = run + float(np.linalg.norm(pts[i + 1] - pts[i]))
        for k in range(4):
            k2 = (k + 1) % 4
            f.append((4 * i + k, 4 * i + k2, 4 * i + 4 + k2, 4 * i + 4 + k))
            flat.append((0, [(run, around[k]), (run, around[k + 1]), (far, around[k + 1]), (far, around[k])]))
        run = far
    if caps:
        f += [(3, 2, 1, 0), (4 * n - 4, 4 * n - 3, 4 * n - 2, 4 * n - 1)]
        end = [(0, 0), (width, 0), (width, thick), (0, thick)]
        flat += [(1, end[::-1]), (2, end)]
    return outward(v, f, flat)


def plate(corners, thick):
    """A flat panel over a polygon, given its corners in order."""
    p = np.asarray(corners, float)
    n = unit(sum((np.cross(p[i] - p[0], p[i + 1] - p[0]) for i in range(1, len(p) - 1)),
                 np.zeros(3)))
    m = len(p)
    v = np.vstack([p + n * thick / 2, p - n * thick / 2])
    f = [tuple(range(m)), tuple(range(m, 2 * m))[::-1]]
    f += [(i, i + m, (i + 1) % m + m, (i + 1) % m) for i in range(m)]
    return outward(v, f)


def helix(a, b, r, wire, turns, per=12, sides=5):
    a, b = np.asarray(a, float), np.asarray(b, float)
    u, w = frame(b - a)
    n = int(turns * per)
    return tube([a + (b - a) * k / n + (u * math.cos(2 * math.pi * k / per)
                                       + w * math.sin(2 * math.pi * k / per)) * r
                 for k in range(n + 1)], wire, sides, True)


# ------------------------------------------------------------------------------------------------
# Lower body
# ------------------------------------------------------------------------------------------------
def arch_outline(arch, n=30):
    """A wheel opening from its front foot, over the tire, to its back foot, as (a, b)."""
    out = [(arch["foot_a"][0], arch["foot_b"][0]), (arch["foot_a"][0] - 1.0, 30.0)]
    if arch["foot_b"][0] > 25:
        out.pop()
    for k in range(n + 1):
        q = math.pi * (1 - k / n)
        c, s = math.cos(q), math.sin(q)
        out.append((arch["a"] + arch["ra"] * math.copysign(abs(c) ** 0.92, c),
                    arch["b"] + arch["rb"] * abs(s) ** 0.92))
    if arch["foot_b"][1] < 25:
        out.append((arch["foot_a"][1] + 0.5, 30.0))
    out.append((arch["foot_a"][1], arch["foot_b"][1]))
    return out


def shoulder_line():
    """Where the body turns from its sides to its top, all round: s, and points on the body."""
    s = np.concatenate([np.linspace(S_FRONT, Y(FAN_FRONT_A), 34)[:-1],
                        np.linspace(Y(FAN_FRONT_A), Y(FAN_REAR_A), 74)[:-1],
                        np.linspace(Y(FAN_REAR_A), S_REAR, 30)])
    for a in SEAMS.values():
        if a < FAN_FRONT_A or a > FAN_REAR_A:
            continue
        s[np.argmin(np.abs(s - Y(a)))] = Y(a)
    levels = np.arange(66.0, 178.0, 1.0) * U
    ss, zz = np.meshgrid(s, levels, indexing="ij")
    p, ok = belt(ss, zz)
    nz = np.where(ok, normals_of(body_f, p)[:, 2], 9.0).reshape(ss.shape)
    zs = []
    for row, sv in zip(nz, s):
        i = np.nonzero(row < 0.58)[0].max()
        lo, hi = levels[i], levels[min(i + 1, len(levels) - 1)]
        for _ in range(16):
            m = 0.5 * (lo + hi)
            q, good = belt(sv, m)
            if good[0] and normals_of(body_f, q)[0, 2] < 0.58:
                lo = m
            else:
                hi = m
        zs.append(lo)
    zs = np.array(zs)
    k = np.array([1, 2, 1]) / 4       # settles the search without moving the ends
    zs[1:-1] = np.minimum(np.convolve(zs, k, "valid"), zs[1:-1] + 0.001)
    p, _ = belt(s, zs)
    return s, zs, p


def nose_a(x, a_eff):
    """Station of a point on the hood or nose at x, from its station on the centerline."""
    a = a_eff
    for _ in range(12):
        a = a_eff + float(nose_sweep(abs(x))) * float(nose_fade(a))
    return a


def build_body(gh_base):
    s_sh, z_sh, p_sh = shoulder_line()
    zc = lambda q: np.interp(q, s_sh, z_sh)
    # The seam between nose and fender lies on the fan: find its s from its station
    front_y = p_sh[:, 1]
    i_nose = int(np.argmin(np.abs(np.where(s_sh < Y(FAN_FRONT_A), front_y, 9) - Y(SEAMS["nose"]))))
    s_nose = s_sh[i_nose]
    i_tail = int(np.argmin(np.abs(np.where(s_sh > Y(FAN_REAR_A), front_y, 99) - Y(SEAMS["tail"]))))
    s_tail = s_sh[i_tail]

    # Bottom edge of the belt from the nose center to the tail center, as (s, z)
    bottom = [(q, (16.8 - 7.6 * smoothstep(q, S_FRONT, Y(152))) * U)
              for q in np.linspace(S_FRONT, Y(FRONT_ARCH["foot_a"][0]), 26)[:-1]]
    bottom += [(Y(a), b * U) for a, b in arch_outline(FRONT_ARCH)]
    n0, n1, nb = JACK_NOTCH
    rocker = densify([(289.5, 7.5), (n0, 9.6), (n0 + 4, nb), (n1 - 4, nb), (n1, 10.2), (658.5, 11)],
                     12)[1:-1]
    bottom += [(Y(a), b * U) for a, b in rocker]
    bottom += [(Y(a), b * U) for a, b in arch_outline(REAR_ARCH)]
    bottom += [(q, (53.0 + 14.0 * (1 - (1 - min((q - Y(802.5)) / (S_REAR - Y(802.5)) / .66, 1)) ** 1.5)) * U)
               for q in np.linspace(Y(802.5), S_REAR, 30)[1:]]
    gz = np.array([13, 20, 28, 38, 48, 57, 63, 70, 77, 81, 85, 89, 94, 100, 104, 107, 110, 114,
                   119, 126, 133, 140, 147, 154, 160]) * U

    def center(low, high):
        """Heights up the centerline that line up with the rows of points beside it."""
        return [z for z in gz if low + .012 < z < high - .058] + [high - .045, high - .024, high - .010]

    outer = np.array(bottom + [(S_REAR, z) for z in center(bottom[-1][1], z_sh[-1])]
                     + list(zip(s_sh, z_sh))[::-1]
                     + [(S_FRONT, z) for z in center(bottom[0][1], z_sh[0])[::-1]])

    def on_front(poly, rear=False):
        x, z = np.array(poly).T
        return np.stack([belt_s_at_x(x, z, rear), z], 1)

    grille = densify(round_poly([(0.0, 0.155), (0.40, 0.155), (0.43, 0.292), (0.0, 0.302)],
                                [0, 0.03, 0.03, 0]), 0.035, True)
    grille = on_front(grille)
    grille[grille[:, 0] < S_FRONT + 0.002, 0] = S_FRONT
    duct_c, duct_r = (0.60, 0.235), 0.045
    duct = on_front([(duct_c[0] + duct_r * math.cos(q), duct_c[1] + duct_r * math.sin(q))
                     for q in np.linspace(0, 2 * math.pi, 19)[:-1]])
    lamp = on_front(densify(round_poly([(0.40, 0.715), (0.80, 0.700), (0.845, 0.755), (0.80, 0.815),
                                        (0.44, 0.825)], 0.03, 4), 0.04, True), True)
    lip = np.array([(q, (16.8 - 7.6 * smoothstep(q, S_FRONT, Y(152)) + LIP_HEIGHT) * U)
                    for q in np.linspace(S_FRONT, Y(151.6), 26)])
    rocker_line = np.array([(Y(a), ROCKER_TOP * U) for a in np.linspace(289.9, 658.0, 30)])

    def seam(q, z0):
        return np.array([(q, z) for z in np.linspace(z0, float(zc(q)), 9)])

    seams = [seam(s_nose, float(np.interp(s_nose, [p[0] for p in bottom[:25]],
                                          [p[1] for p in bottom[:25]]))),
             seam(Y(371), 7.95 * U), seam(Y(620), 10.55 * U),
             seam(s_tail, float(np.interp(s_tail, [p[0] for p in bottom[-29:]],
                                          [p[1] for p in bottom[-29:]])))]
    lines = [(grille, True), (duct, True), (lamp, True), (lip, False), (rocker_line, False)]
    lines += [(q, False) for q in seams]
    rows = [(np.stack([s_sh, z_sh - d], 1), g) for d, g in ((0.010, .012), (0.024, .018), (0.045, .025))]
    gs = np.concatenate([np.linspace(S_FRONT, Y(150), 32), np.arange(Y(150) + .05, Y(812), .072),
                         Y(FAN_REAR_A) + FAN_R * np.radians([0, 5, 10, 15, 20, 25, 29, 32, 34.5, 37, 39, 41,
                                                             43, 45, 48, 52, 57, 63, 69, 76, 83, 90])])
    grid = np.stack(np.meshgrid(gs, gz), -1).reshape(-1, 2)
    grid = grid[grid[:, 1] < zc(grid[:, 0]) - 0.058]      # the rows above follow the shoulder
    v2, f = triangulate(outer, lines, rows, grid, 0.020)
    p, ok = belt(v2[:, 0], v2[:, 1])
    assert ok.all(), "belt missed the body"
    p[np.abs(v2[:, 0] - S_FRONT) < 1e-6, 0] = 0
    p[np.abs(v2[:, 0] - S_REAR) < 1e-6, 0] = 0
    c = v2[f].mean(1)
    tags = np.full(len(f), "", object)
    s, z = c.T
    panel = np.select([s < s_nose, s < Y(371), s < Y(620), s < s_tail],
                      ["Nose", "Fender", "Door", "Quarter"], "Tail")
    role = np.full(len(f), "body", object)
    role[inside(lamp, c)] = "taillight"
    role[(s < Y(152)) & (z < np.interp(s, lip[:, 0], lip[:, 1]))] = "valance"
    role[(s > Y(285)) & (s < Y(662)) & (z < ROCKER_TOP * U)] = "rocker"
    tags = np.array([(a, b) for a, b in zip(panel, role)] + [None], object)[:-1]
    open_ = inside(grille, c) | inside(duct, c)
    side = Sheet(p, normals_of(body_f, p), f[~open_], tags[~open_])

    # Hood, fender tops and deck, seen in plan as (x, y)
    sh2 = p_sh[:, :2].copy()
    sh2[0, 0] = sh2[-1, 0] = 0
    hole = gh_base
    y_tail, y_nose = sh2[-1, 1], sh2[0, 1]     # the centerline shares the rows along the shoulder
    back = [y_tail - .010, y_tail - .024, y_tail - .045, *np.linspace(y_tail - .09, hole[-1, 1], 9)[:-1]]
    ahead = [*np.linspace(hole[0, 1], y_nose + .09, 21)[1:], y_nose + .045, y_nose + .024, y_nose + .010]
    outer = np.vstack([sh2, [(0, y) for y in back], hole[::-1], [(0, y) for y in ahead]])
    lights = round_poly([(40, 45.5), (50, 56), (68, 65), (80, 68), (86.2, 67), (84.5, 57), (77, 47.5),
                         (66, 43.5), (50, 42)], [1.5, 12, 30, 12, 1.2, 14, 14, 30, 6], 5)
    lights = np.array([(x / 100, Y(nose_a(x / 100, a))) for x, a in densify(lights, 4.0, True)])
    upper = np.array([(x, Y(nose_a(x, a))) for x, a in
                      [(0, 43.5), (.08, 43.5), (.16, 43.5), (.24, 43.5), (.30, 44), (.325, 46),
                       (.325, 50), (.31, 56), (.29, 59), (.24, 61), (.16, 62), (.08, 62.5), (0, 62.5)]])
    hood_front = [(x, Y(nose_a(x, HOOD_FRONT - 10 * (x / HOOD_HALF) ** 4)))
                  for x in np.linspace(0, HOOD_HALF, 14)]
    corner = hood_front[-1]
    cowl_y = np.interp(HOOD_HALF, *hole_front(hole))
    hood = np.array(hood_front + [(HOOD_HALF, y) for y in np.linspace(corner[1], cowl_y, 24)[1:]])
    fender = np.linspace(corner, sh2[i_nose], 7)
    cross = []
    for q in (Y(371), Y(620)):
        i = int(np.argmin(np.abs(s_sh - q)))
        x_in = hole_side(hole, q)
        cross.append(np.linspace((x_in, q), sh2[i], 5))
    deck_y = hole[-1, 1] + 0.02
    tail_y = Y(SEAMS["tail"])
    deck = np.array([(x, tail_y) for x in np.linspace(0, DECK_HALF, 11)])
    tail = np.linspace((DECK_HALF, tail_y), sh2[i_tail], 5)
    lines = [(lights, True), (upper, True), (hood, False), (fender, False), (deck, False),
             (tail, False)] + [(q, False) for q in cross]
    inn = np.stack([normals_of(body_f, p_sh)[:, 0], normals_of(body_f, p_sh)[:, 1]], 1)
    inn /= np.linalg.norm(inn, axis=1, keepdims=True)
    rows = [(sh2 - inn * d, g) for d, g in ((0.010, .012), (0.024, .018), (0.045, .025))]
    gx = np.array([0, .07, .14, .21, .28, .35, .42, .49, .55, .60, .65, .70, .74, .78, .82, .86, .90])
    ga = np.concatenate([np.arange(41, 120, 6.0), np.arange(122, 340, 9.0), np.arange(350, 850, 13),
                         np.arange(850, 948, 9.0)])
    grid = np.array([(x, Y(nose_a(x, a))) for a in ga for x in gx])
    grid = grid[dist_to_lines(grid, [(sh2, False)]) > 0.058]
    v2, f = triangulate(outer, lines, rows, grid, 0.040)
    p = drop(body_f, v2[:, 0], v2[:, 1])
    p[np.abs(p[:, 0]) < 1e-6, 0] = 0
    tree = KDTree(len(p_sh))
    for i, q in enumerate(p_sh):
        tree.insert((q[0], q[1], 0), i)
    tree.balance()
    for i, q in enumerate(v2):
        _, j, d = tree.find((q[0], q[1], 0))
        if d < 2e-5:
            p[i] = p_sh[j]
    p_mask = np.abs(p[:, 0]) < 1e-5
    p[p_mask, 0] = 0
    c = v2[f].mean(1)
    x, y = c.T
    in_hood = inside(np.vstack([hood, [(0, cowl_y + 1.0)]]), c) & (y < Y(420))
    split = np.interp(x, [0, corner[0], 1.0], [corner[1], corner[1], corner[1]])
    line_y = np.interp(x, [fender[0, 0], fender[-1, 0]], [fender[0, 1], fender[-1, 1]])
    front = np.where(x < HOOD_HALF, ~in_hood & (y < split + 0.12), y < line_y)
    rear_y = np.interp(x, [DECK_HALF, tail[-1, 0]], [tail_y, tail[-1, 1]])
    panel = np.select([in_hood, front, y > rear_y, y < Y(371), y < Y(620)],
                      ["Hood", "Nose", "Tail", "Fender", "Door"], "Quarter")
    panel = np.where((panel == "Quarter") & (y > deck_y - 0.12) & (x < DECK_HALF), "Decklid", panel)
    role = np.full(len(f), "body", object)
    role[inside(lights, c)] = "headlight"
    role[inside(upper, c)] = "grille_panel"
    tags = np.array([(a, b) for a, b in zip(panel, role)] + [None], object)[:-1]
    top = Sheet(p, normals_of(body_f, p), f, tags)

    whole = side.joined(top)
    whole = whole.joined(whole.mirrored()).welded(3e-5)
    pieces = [whole.picked(np.array([t[1] == "body" for t in whole.tags])).solid(0, -PANEL)]
    for role, d in RELIEF.items():
        piece = whole.picked(np.array([t[1] == role for t in whole.tags]))
        pieces.append(piece.solid(d, min(d, 0) - PANEL))
        if d < 0:
            pieces.append(piece.walls(d))
    for name in ("Nose", "Hood", "Fender", "Door", "Quarter", "Decklid", "Tail"):
        sides = [("", None)] if name in ("Nose", "Hood", "Decklid", "Tail") else [("_L", 1), ("_R", -1)]
        for suffix, sign in sides:
            part = Part(f"Body_{name}{suffix}")
            for v, faces, norms, tags in pieces:
                pick = [i for i, t in enumerate(tags) if t[0] == name
                        and (sign is None or v[list(faces[i])][:, 0].mean() * sign > 0)]
                if pick:
                    part._put(v, [faces[i] for i in pick], [norms[i] for i in pick], [tags[i][1] for i in pick])
            part.build()

    build_front_openings(grille, duct)
    build_fuel_filler()


def hole_front(hole):
    """x and y of the front edge of the cockpit opening, x rising."""
    i = int(np.argmax(hole[:, 0] > 0.70))
    return hole[:i + 1, 0], hole[:i + 1, 1]


def hole_side(hole, y):
    m = hole[:, 0] > 0.60
    return float(np.interp(y, hole[m][:, 1], hole[m][:, 0]))


def build_front_openings(grille, duct):
    """The grille bars, the duct behind them, the radiator, and the brake duct hoses."""
    part = Part("Front_Grille")
    p, _ = belt(grille[:, 0], grille[:, 1])
    ring = [q for q in p if q[0] > 0.004]
    top = [q for q in ring if q[2] > 0.235]
    low = [q for q in ring if q[2] <= 0.235]
    ring = sorted(low, key=lambda q: q[0]) + sorted(top, key=lambda q: -q[0])
    ring = ring + [q * [-1, 1, 1] for q in ring[::-1]]
    ring = np.array(ring) + [0, 0.004, 0]
    core_y, core = Y(92), []
    for q in ring:
        core.append((np.clip(q[0], -0.36, 0.36), core_y + (q[2] - 0.16) * 0.5,
                     0.13 + (q[2] - 0.155) * 1.9))
    duct_sheet = grid_sheet(np.stack([ring, np.array(core)], 1), "duct", closed_u=True)
    v, f, n, t = duct_sheet.solid(0.0015, -0.0015)
    part.add((v, f, n, t), "duct")
    part.add(box((0, core_y + 0.10, 0.275), (0.78, 0.055, 0.34),
                 (unit((1, 0, 0)), unit((0, 1, 0.5)), unit((0, -0.5, 1))), 0.006), "radiator")

    def on_nose(x, z, back):
        s = belt_s_at_x(np.abs(np.atleast_1d(x)).astype(float), np.atleast_1d(z).astype(float), False)
        q, _ = belt(s, np.atleast_1d(z))
        q[:, 0] = np.where(np.atleast_1d(x) < 0, -q[:, 0], q[:, 0])
        q[:, 1] += back
        return q

    for x in np.linspace(-0.32, 0.32, 7):
        q = on_nose(np.full(4, x), np.linspace(0.150, 0.304, 4), 0.016)
        part.add(strap(q, (1, 0, 0), 0.020, 0.005), "grille_bar")
    for z in (0.190, 0.228, 0.266):
        q = on_nose(np.linspace(-0.424, 0.424, 15), np.full(15, z), 0.018)
        part.add(strap(q, (0, 0, 1), 0.012, 0.004), "grille_bar")
    c = on_nose(0.60, 0.235, 0.0)[0]
    d = unit((-0.25, 1.0, 0.1))
    part.add(lathe([(0.0452, -0.012), (0.0452, 0.14), (0.0425, 0.14), (0.0425, -0.006)], c, d, 18,
                   closed=True), "duct", mirror=True)
    part.build()

    # slats across the upper grille, and two lamps in each headlight
    part = Part("Upper_Grille")
    for a in (47.5, 53.0, 58.5):
        half = .305 if a < 55 else .275
        q = drop(body_f, np.linspace(-half, half, 9),
                 np.array([Y(nose_a(x, a)) for x in np.linspace(-half, half, 9)]))
        m = normals_of(body_f, q)
        part.add(strap(q - m * .011, m, .010, .012), "grille_bar")
    part.build()
    part = Part("Headlight_Lamps")
    for x, a, size in ((.575, 51.0, .034), (.715, 56.0, .040)):
        q = drop(body_f, x, Y(nose_a(x, a)))
        m = normals_of(body_f, q)[0]
        part.add(lathe([(size, -.018), (size, -.006), (size - .005, -.004), (size - .008, -.009),
                        (size * .45, -.005), (0, -.0035)], q[0], m, 18), "headlight", mirror=True)
    part.build()


def build_fuel_filler():
    part = Part("Fuel_Filler")
    p, _ = belt(Y(868), 0.700)
    n = normals_of(body_f, p)[0]
    part.add(lathe([(0.066, -0.004), (0.066, 0.003), (0.060, 0.0055), (0.050, 0.0055), (0.047, 0.002),
                    (0.022, 0.002), (0.020, 0.006), (0, 0.007)], p[0], n, 28), "fuel_filler")
    part.build()


# ------------------------------------------------------------------------------------------------
# Greenhouse
# ------------------------------------------------------------------------------------------------
def gh_side(y, z):
    y, z = np.broadcast_arrays(np.asarray(y, float), np.asarray(z, float))
    y, z = y.ravel(), z.ravel()
    return cast(gh_f, np.stack([np.full_like(y, 1.1), y, z], 1),
                np.stack([np.full_like(y, 0.02), y, z], 1), 70)


def seat_z(x, y):
    """Where the greenhouse meets the body: just under the body's top."""
    return drop(body_f, x, y)[:, 2] - 0.006


def greenhouse_lines():
    """The edge where its sides turn to its top, and the line it sits on the body along."""
    ys = Y(np.arange(345.0, 880.0, 2.0))
    levels = np.arange(142.0, 222.0, 1.0) * U
    yy, zz = np.meshgrid(ys, levels, indexing="ij")
    p, ok = gh_side(yy, zz)
    nz = np.where(ok, normals_of(gh_f, p)[:, 2], 9.0).reshape(yy.shape)
    edge = []
    for i, y in enumerate(ys):
        low = np.nonzero(nz[i] < 0.70)[0]
        if not len(low):
            edge.append(0)
            continue
        lo, hi = levels[low.max()], levels[min(low.max() + 1, len(levels) - 1)]
        for _ in range(14):
            m = 0.5 * (lo + hi)
            q, good = gh_side(y, m)
            if good[0] and normals_of(gh_f, q)[0, 2] < 0.70:
                lo = m
            else:
                hi = m
        edge.append(lo)
    edge = np.array(edge)
    base = seat_z(gh_half(A(ys)), ys)
    good = np.nonzero(edge > base + 0.004)[0]
    a, b = good[0], good[-1]

    def crossing(i, j):
        d0, d1 = edge[i] - base[i], edge[j] - base[j]
        t = d0 / (d0 - d1) if edge[i] > 0 else 0.9
        return ys[i] + (ys[j] - ys[i]) * t

    y0, y1 = crossing(a - 1, a), crossing(b + 1, b)
    yq = np.concatenate([[y0], np.linspace(max(ys[a], y0 + .008), min(ys[b], y1 - .008), 56), [y1]])
    zq = np.interp(yq, ys[a:b + 1], edge[a:b + 1])
    zq[0], zq[-1] = np.interp([y0, y1], ys, base)
    return yq, zq, ys, base


def build_greenhouse():
    yq, zq, ys, base = greenhouse_lines()
    p_edge, _ = gh_side(yq, zq)
    floor = lambda y: np.interp(y, ys, base)
    # sides, as (y, z)
    yb = np.linspace(yq[-1], yq[0], 50)[1:-1]
    outer = np.vstack([np.stack([yq, zq], 1), np.stack([yb, floor(yb)], 1)])
    to = lambda poly, r: densify(round_poly([(Y(a), b * U) for a, b in poly], r, 4), 0.035, True)
    window = to(eased(DOOR_WINDOW[:-1]) + DOOR_WINDOW[-1:], [.012] + [0] * 15 + [.025, .015])
    quarter = to(QUARTER_WINDOW[:1] + eased(QUARTER_WINDOW[1:-1]) + QUARTER_WINDOW[-1:],
                 [.012, .025] + [0] * 15 + [.03, .03])
    vent = np.array([(Y(VENT_A), z) for z in np.linspace(*vent_span(window, Y(VENT_A)), 6)])
    rows = [(np.stack([yq, zq - d], 1), g) for d, g in ((0.010, .012), (0.024, .018))]
    grid = np.stack(np.meshgrid(np.arange(yq[0], yq[-1], .045), np.arange(145, 216, 6.5) * U),
                    -1).reshape(-1, 2)
    v2, f = triangulate(outer, [(window, True), (quarter, True), (vent, False)], rows, grid, 0.034)
    p, ok = gh_side(v2[:, 0], v2[:, 1])
    c = v2[f].mean(1)
    tag = np.full(len(f), "shell", object)
    in_w = inside(window, c)
    tag[in_w] = "open"
    tag[in_w & (c[:, 0] < Y(VENT_A))] = "vent"
    tag[inside(quarter, c)] = "quarter"
    side = Sheet(p, normals_of(gh_f, p), f, tag)

    # roof, windshield and backlight, as (x, y)
    xs_f = np.linspace(p_edge[0, 0], 0, 18)[1:]
    xs_r = np.linspace(p_edge[-1, 0], 0, 16)[1:]

    def base_y(x, out_a, in_a):
        lo, hi = np.full(len(x), Y(out_a)), np.full(len(x), Y(in_a))
        for _ in range(40):
            m = 0.5 * (lo + hi)
            z = seat_z(x, m)
            ins = gh_f(x, m, z) < 0
            hi, lo = np.where(ins, m, hi), np.where(ins, lo, m)
        return 0.5 * (lo + hi)

    yf, yr = base_y(xs_f, 290.0, 440.0), base_y(xs_r, 900.0, 740.0)
    front, rear = np.stack([xs_f, yf], 1), np.stack([xs_r, yr], 1)
    outer = np.vstack([p_edge[:, :2], rear, [(0, y) for y in np.linspace(yr[-1], yf[-1], 60)[1:-1]],
                       front[::-1]])
    edge_x = lambda y: np.interp(y, p_edge[:, 1], p_edge[:, 0])

    def screen(y_low, y_high, x_low_max, front_side):
        """A windshield or backlight outline: near the body, up the pillar, and across the roof."""
        n = 13
        low_x = np.linspace(0, x_low_max, 15)
        src = front[::-1] if front_side else rear[::-1]
        off = 0.016 if front_side else -0.030
        low = [(x, np.interp(x, src[:, 0], src[:, 1]) + off * (1 + 0.8 * x)) for x in low_x]
        bow = SCREEN_SWEEP_F if front_side else -SCREEN_SWEEP_R
        y_top = lambda x: y_high + bow * U * 1.25 * (x / 0.75) ** 2
        x_hi = 0.5
        for _ in range(20):
            x_hi = edge_x(y_top(x_hi)) - PILLAR
        pillar = [(edge_x(y) - PILLAR, y) for y in np.linspace(low[-1][1], y_top(x_hi), n)]
        high = [(x, y_top(x)) for x in np.linspace(x_hi, 0, 12)]
        pts = low[:-1] + pillar + high[1:]
        return np.array(pts)

    y_guess = lambda src, x: np.interp(x, src[:, 0], src[:, 1])
    xf = 0.6
    for _ in range(30):
        xf = edge_x(y_guess(front[::-1], xf) + 0.016 * (1 + .8 * xf)) - PILLAR
    xr = 0.6
    for _ in range(30):
        xr = edge_x(y_guess(rear[::-1], xr) - 0.030 * (1 + .8 * xr)) - PILLAR
    shield = screen(None, Y(WINDSHIELD_TOP), xf, True)
    light = screen(None, Y(BACKLIGHT[0]), xr, False)
    n_e = normals_of(gh_f, p_edge)[:, :2]
    n_e /= np.linalg.norm(n_e, axis=1, keepdims=True)
    rows = [(p_edge[:, :2] - n_e * d, g) for d, g in ((0.010, .012), (0.024, .016), (0.045, .026), (0.075, .04))]
    grid = np.stack(np.meshgrid(np.arange(0, .8, .085), np.arange(yf.min(), yr.max(), .062)),
                    -1).reshape(-1, 2)
    v2, f = triangulate(outer, [(shield, True), (light, True)], rows, grid, 0.048)
    p = drop(gh_f, v2[:, 0], v2[:, 1])
    p[np.abs(p[:, 0]) < 1e-6, 0] = 0
    for i, q in enumerate(v2):
        d = np.abs(p_edge[:, :2] - q).max(1)
        if d.min() < 2e-5:
            p[i] = p_edge[d.argmin()]
    c = v2[f].mean(1)
    tag = np.full(len(f), "shell", object)
    tag[inside(shield, c)] = "shield"
    tag[inside(light, c)] = "light"
    top = Sheet(p, normals_of(gh_f, p), f, tag)

    whole = side.joined(top)
    whole = whole.joined(whole.mirrored()).welded(3e-5)
    shell = whole.picked(whole.tags == "shell")
    v, faces, norms, _ = shell.solid(0, -PANEL)
    Part("Body_Greenhouse").add((v, faces, norms), "body").build()
    for tagname, name in (("shield", "Glass_Windshield"), ("light", "Glass_Backlight"),
                          ("quarter", "Glass_Quarter"), ("vent", "Glass_Vent")):
        pane = whole.picked(whole.tags == tagname)
        v, faces, norms, _ = pane.solid(-0.0010, -0.0010 - GLASS)
        if name in ("Glass_Quarter", "Glass_Vent"):
            for suffix, sign in (("_L", 1), ("_R", -1)):
                part = Part(name + suffix)
                pick = [i for i in range(len(faces)) if v[list(faces[i])][:, 0].mean() * sign > 0]
                part._put(v, [faces[i] for i in pick], [norms[i] for i in pick], ["glass"] * len(pick))
                part.build()
        else:
            Part(name).add((v, faces, norms), "glass").build()

    trim = Part("Window_Braces")
    z0, z1 = vent_span(window, Y(VENT_A))
    post, _ = gh_side(np.full(4, Y(VENT_A)), np.linspace(z0 - .004, z1 + .004, 4))
    trim.add(strap(post - [0.006, 0, 0], (1, 0, 0), 0.016, 0.006), "window_trim", mirror=True)
    for x, a0, a1, w in ((0.0, 344, 460, .022), (0.27, 347, 462, .022), (0.24, 692, 822, .025)):
        q = drop(gh_f, np.full(9, x), Y(np.linspace(a0, a1, 9)))
        n = normals_of(gh_f, q)
        trim.add(strap(q - n * 0.0085, n, w, 0.005), "window_trim", mirror=x > 0)
    trim.build()

    side_y = np.linspace(yq[0], yq[-1], 60)[1:-1]
    side_p, _ = gh_side(side_y, floor(side_y) + 0.0005)
    outline = np.vstack([front[::-1], p_edge[:1, :2], side_p[:, :2], p_edge[-1:, :2], rear])
    return opening(outline, 0.020)


def eased(pts, n=17):
    """A smooth line through the points of a window's upper edge."""
    line = Curve(pts, 5)
    return [(a, float(line(a))) for a in np.linspace(pts[0][0], pts[-1][0], n)]


def vent_span(window, y):
    zs = []
    for p, q in zip(window, np.roll(window, -1, 0)):
        if (p[0] - y) * (q[0] - y) < 0:
            zs.append(p[1] + (q[1] - p[1]) * (y - p[0]) / (q[0] - p[0]))
    return min(zs), max(zs)


def opening(outline, inset):
    """The cockpit opening in the body: the greenhouse's base line moved inward."""
    t = np.gradient(outline, axis=0)
    t /= np.linalg.norm(t, axis=1, keepdims=True)
    n = np.stack([-t[:, 1], t[:, 0]], 1)
    out = outline + n * inset
    if out[:, 0].max() > outline[:, 0].max():
        out = outline - n * inset
    out[0], out[-1] = (0, out[0, 1]), (0, out[-1, 1])
    out[:, 0] = np.maximum(out[:, 0], 0)
    keep = [out[0]]
    for q in out[1:-1]:
        if np.linalg.norm(q - keep[-1]) > 0.02:
            keep.append(q)
    return np.array(keep + [out[-1]])


# ------------------------------------------------------------------------------------------------
# Exterior details
# ------------------------------------------------------------------------------------------------
def build_spoiler():
    part = Part("Spoiler_Mount")
    blade = Part("Spoiler_Blade")
    lean = 0.10
    xs = np.linspace(-SPOILER_HALF, SPOILER_HALF, 23)
    ys = Y(SPOILER_A - SPOILER_BOW * (xs / SPOILER_HALF) ** 2)
    foot = drop(body_f, xs, ys - 0.006)
    foot[:, 1] = ys
    rows = [[p + np.array([0, lean * h, h]) for p in foot] for h in (0.006, 0.07, SPOILER_HEIGHT)]
    v, f, n, _ = grid_sheet(rows, "b").solid(0.0025, -0.0025)
    blade.add((v, f, n), "spoiler_blade")
    blade.build()
    n = np.gradient(foot, axis=0)
    n = np.stack([-n[:, 1], n[:, 0], n[:, 2] * 0], 1)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    part.add(strap(foot + [0, 0.0065, 0.024], n, 0.050, 0.004), "spoiler_mount")
    part.add(strap(foot + [0, -0.008, 0.004], (0, 0, 1), 0.030, 0.004), "spoiler_mount")
    for x in (0.045, 0.36, 0.68):
        y = float(np.interp(x, xs, ys))
        z = float(np.interp(x, xs, foot[:, 2]))
        head = np.array([x, y + lean * 0.135 + 0.010, z + 0.135])
        tail, _ = belt(belt_s_at_x(np.array([x]), np.array([0.745]), True), 0.745)
        low = tail[0] + [0, 0.026, 0]
        part.add(rod(head, low, 0.0042, 7), "spoiler_mount", mirror=True)
        part.add(rod(head + (low - head) * .35, head + (low - head) * .72, 0.0075, 7), "spoiler_mount", mirror=True)
        part.add(box(low - [0, 0.013, 0], (0.018, 0.030, 0.026), bevel=0.003), "spoiler_mount", mirror=True)
        part.add(box(head - [0, 0.004, 0], (0.018, 0.014, 0.018), bevel=0.003), "spoiler_mount", mirror=True)
        part.add(strap([(x, y + 0.012, z + 0.052), (x, y + 0.012, z + 0.006), (x, low[1] - 0.020, low[2])],
                       (1, 0, 0), 0.016, 0.004), "spoiler_mount", mirror=True)
    part.build()


def build_hood_pins():
    part = Part("Hood_Pins")
    for x, a in ((0.12, 82), (0.38, 83), (0.60, 88), (0.56, 322)):
        p = drop(body_f, x, Y(nose_a(x, a)))[0]
        n = normals_of(body_f, p[None])[0]
        part.add(lathe([(0.017, 0.0), (0.017, 0.002), (0.0055, 0.0025), (0.0055, 0.020), (0, 0.022)], p, n, 10),
                 "hood_pin", mirror=True)
        c = p + n * 0.013
        u = unit(np.cross(n, (0, 1, 0)))
        w = np.cross(n, u)
        loop = [c + u * (0.016 + 0.016 * math.cos(q)) + w * 0.010 * math.sin(q)
                for q in np.linspace(0, 2 * math.pi, 8)[:-1]]
        part.add(tube(loop, 0.0018, 3, closed=True), "hood_pin", mirror=True)
    part.build()


# ------------------------------------------------------------------------------------------------
# Wheels and running gear
# ------------------------------------------------------------------------------------------------
def tire_profile():
    """(radius, along the axle) round the section of a race slick, from bead to bead."""
    w, r = TIRE_WIDTH / 2, TIRE_RADIUS
    half = [(RIM_RADIUS + 0.004, w - 0.024), (RIM_RADIUS + 0.018, w - 0.010), (0.232, w - 0.001),
            (0.262, w), (0.290, w - 0.004), (0.312, w - 0.011), (0.3275, w - 0.019), (0.3365, w - 0.029),
            (0.3410, w - 0.043), (0.3426, w - 0.070), (r, 0.030)]
    return half + [(a, -b) for a, b in half[::-1]]


def wheel_disc(c, out, sides=48):
    """The pressed center of the wheel, with five rounded windows, dished toward the hub."""
    rim, hub = 0.171, 0.036
    circle = lambda r, n, o=0: np.array([(r * math.cos(o + 2 * math.pi * k / n),
                                          r * math.sin(o + 2 * math.pi * k / n)) for k in range(n)])
    depth = Curve([(30, .030), (55, .030), (74, .027), (84, .018), (100, .010), (140, .004),
                   (156, .010), (172, .020), (190, .030)], 3.5)
    lines = [(circle(hub, 20), True)]
    holes = []
    for k in range(5):
        m = math.pi / 2 + 2 * math.pi * (k + 0.5) / 5
        d = 0.40
        pts = ([(0.103, m + q) for q in np.linspace(-d * .82, d * .82, 5)]
               + [(0.144, m + q) for q in np.linspace(d, -d, 7)])
        pts = [np.array([r * math.cos(q), r * math.sin(q)]) for r, q in pts]
        rad = [.012, 0, 0, 0, .012, .014, 0, 0, 0, 0, 0, .014]
        holes.append(round_poly(pts, rad, 3))
        lines.append((holes[-1], True))
    grid = np.vstack([circle(r, n, o) for r, n, o in
                      ((.055, 20, 0), (.074, 25, .1), (.084, 30, 0), (.094, 30, .1), (.124, 40, 0),
                       (.156, 40, 0))])
    v2, f = triangulate(circle(rim, sides), lines, [], grid, 0.013)
    cen = v2[f].mean(1)
    keep = ~inside(lines[0][0], cen)
    for h in holes:
        keep &= ~inside(h, cen)
    r = np.linalg.norm(v2, axis=1)
    slope = (depth(r * 1000 + 1) - depth(r * 1000 - 1)) / 0.002
    p = np.stack([out * depth(r * 1000), v2[:, 0], v2[:, 1]], 1)
    n = np.stack([np.full(len(r), out * 1.0), -slope * v2[:, 0] / r, -slope * v2[:, 1] / r], 1)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    v, faces, norms, _ = Sheet(p + c, n, f[keep], ["wheel"] * int(keep.sum())).solid(0, -0.006)
    return v, faces, norms


def build_wheel(name, side, axle_a):
    c = np.array([side * TRACK_HALF, Y(axle_a), TIRE_RADIUS])
    out = np.array([side, 0, 0], float)
    Part(f"Tire_{name}", c).add(lathe(tire_profile(), c, out, 60), "tire").build()
    wheel = Part(f"Wheel_{name}", c)
    w = 0.127
    barrel = [(0.2045, w + .002), (0.2065, w - .003), (0.193, w - .012),
              (0.190, w - .045), (0.176, w - .062), (0.176, -w + .050), (0.190, -w + .030),
              (0.206, -w), (0.200, -w - .002), (0.183, -w + .020), (0.171, -w + .046),
              (0.171, w - .064), (0.184, w - .047), (0.187, w - .012), (0.196, w - .001)]
    wheel.add(lathe(barrel, c, out, 48, closed=True), "wheel", angle=35)
    wheel.add(wheel_disc(c, side), "wheel")
    for k in range(5):
        q = math.pi / 2 + 2 * math.pi * k / 5
        p = c + np.array([side * 0.0285, 0.0635 * math.cos(q), 0.0635 * math.sin(q)])
        wheel.add(lathe([(0.0125, 0), (0.0125, 0.020), (0.010, 0.023), (0.007, 0.023), (0.007, 0.016),
                         (0, 0.016)], p, out, 6), "lug_nut")
    wheel.add(lathe([(0.0355, -0.02), (0.0355, 0.040), (0.033, 0.043), (0.028, 0.043), (0.026, 0.060),
                     (0.022, 0.064), (0, 0.065)], c, out, 20), "hub")
    wheel.build()


def build_brake(name, side, axle_a, front):
    c = np.array([side * TRACK_HALF, Y(axle_a), TIRE_RADIUS])
    inn = np.array([-side, 0, 0], float)
    part = Part(f"Rotor_{name}", c)
    part.add(lathe([(0.075, .045), (0.150, .045), (0.150, .054), (0.075, .054)], c, inn, 36, closed=True),
             "brake_rotor")
    part.add(lathe([(0.075, .060), (0.150, .060), (0.150, .069), (0.075, .069)], c, inn, 36, closed=True),
             "brake_rotor")
    part.add(lathe([(0.078, .044), (0.078, .072), (0.045, .080), (0.045, .150), (0.030, .150)], c, inn, 20),
             "hub")
    part.build()
    part = Part(f"Caliper_{name}", c)
    ang = math.radians(20 if front else 160)
    d = np.array([0, math.cos(ang), math.sin(ang)])
    t = np.array([0, -math.sin(ang), math.cos(ang)])
    part.add(box(c + inn * 0.057 + d * 0.128, (0.110, 0.070, 0.150), (inn, d, t), 0.014), "brake_caliper")
    part.build()


# ------------------------------------------------------------------------------------------------
# Chassis
# ------------------------------------------------------------------------------------------------
def build_chassis():
    part = Part("Chassis_Frame")
    rail = lambda pts, w=.050, h=.076: strap(bend(pts, .10, 3), (0, 0, 1), w, h)
    part.add(rail([at(.36, 78, .165), at(.36, 305, .165), at(.70, 380, .125), at(.70, 640, .125),
                   at(.52, 668, .30), at(.47, 700, .455), at(.47, 760, .455), at(.42, 800, .36),
                   at(.42, 885, .36)]), "chassis", mirror=True)
    for a, x, z in ((80, .36, .165), (250, .36, .150), (388, .70, .125), (520, .70, .125),
                    (636, .70, .125), (800, .42, .36), (884, .42, .36)):
        part.add(strap([at(-x, a, z), at(x, a, z)], (0, 0, 1), .045, .055), "chassis")
    r = 0.019
    for pts in ([(.36, 82, .19), (.36, 82, .37), (.40, 110, .50), (.47, 215, .60), (.68, 385, .665)],
                [(.36, 165, .19), (.44, 172, .565)], [(.36, 268, .19), (.49, 262, .620)],
                [(.44, 172, .56), (.36, 268, .20)], [(.50, 262, .615), (.69, 385, .16)],
                [(.42, 804, .38), (.42, 800, .56), (.42, 885, .56), (.42, 885, .38)]):
        part.add(tube(bend([at(*p) for p in pts], .08, 3), r, 8), "chassis", mirror=True)
    for a, x, z in ((82, .36, .37), (172, .44, .565), (885, .42, .56), (800, .42, .56)):
        part.add(tube([at(-x, a, z), at(x, a, z)], r, 8), "chassis")
    # bumper bars inside nose and tail
    part.add(tube(bend([at(-.62, 103, .33), at(-.40, 60, .33), at(.40, 60, .33), at(.62, 103, .33)], .12),
                  r, 8, True), "chassis")
    part.add(tube([at(.36, 60, .33), at(.36, 80, .33)], r, 8), "chassis", mirror=True)
    part.add(tube(bend([at(-.70, 918, .34), at(-.55, 962, .34), at(.55, 962, .34), at(.70, 918, .34)], .12),
                  r, 8, True), "chassis")
    part.add(tube([at(.42, 885, .36), at(.42, 960, .34)], r, 8), "chassis", mirror=True)
    # guard under the fuel cell
    part.add(tube(bend([at(.42, 802, .34), at(.40, 806, .10), at(.40, 852, .15), at(.42, 880, .35)], .05, 3),
                  r, 8), "chassis", mirror=True)
    part.add(tube([at(-.40, 852, .15), at(.40, 852, .15)], r, 8), "chassis")
    part.add(tube([at(-.40, 806, .10), at(.40, 806, .10)], r, 8), "chassis")
    part.build()

    cell = Part("Fuel_Cell")
    cell.add(box(at(0, 830, .265), (.64, .235, .215), bevel=.015), "fuel_cell")
    cell.add(lathe([(.075, 0), (.075, .012), (.045, .012), (.045, .035), (0, .035)], at(0, 830, .372),
                   (0, 0, 1), 18), "fuel_cell")
    cell.build()


def between(a, b, start, end):
    """Bones for a link from a to b: each end follows its mount, and what is between is shared out
    along it, so the link stays straight and spans its mounts wherever they go."""
    a, d = np.asarray(a, float), np.asarray(b, float) - np.asarray(a, float)

    def follow(p):
        t = min(max((p - a) @ d / (d @ d), 0), 1)
        out = {bone: w * (1 - t) for bone, w in start.items()}
        for bone, w in end.items():
            out[bone] = out.get(bone, 0) + w * t
        return out
    return follow


def coilover(part, low, high, mount, r=.034):
    """mount: the bones its lower end follows; its upper end stays with the chassis."""
    low, high = np.asarray(low, float), np.asarray(high, float)
    d = high - low
    how = dict(mirror=True, follow=between(low, high, mount, {"chassis": 1}))
    part.add(rod(low, low + d * .62, r * .62, 10), "suspension", **how)
    part.add(rod(low + d * .55, high, .009, 6), "suspension", **how)
    part.add(helix(low + d * .22, low + d * .92, r, .0058, 7, 10, 5), "spring", **how)
    for t in (.20, .93):
        part.add(lathe([(0.012, 0), (r + .006, 0), (r + .006, .006), (.012, .006)], low + d * t, d, 12,
                       closed=True), "suspension", **how)


def build_suspension():
    a, z = FRONT_AXLE_A, TIRE_RADIUS
    hub_x = KINGPIN_LOW[0]
    ball_low, ball_up = at(*KINGPIN_LOW), at(*KINGPIN_HIGH)
    tie_end = at(hub_x, a - 20, .225)
    # what turns with the front wheel
    part = Part("Knuckle_FL")
    part.add(tube([ball_low, at(hub_x + .015, a, z), ball_up], [.020, .034, .018], 8, True), "suspension")
    part.add(rod(at(hub_x, a, z), at(TRACK_HALF - .045, a, z), .030, 10), "suspension")
    part.add(rod(tie_end, at(hub_x, a, z - .08), .014, 6), "suspension")
    part.build()
    part.mirrored("Knuckle_FR").build()

    part = Part("Links_Front")
    wheel, frame_ = {"travel_FL": 1}, {"chassis": 1}
    for da in (-22, 30):
        for ball, inner, r in ((ball_low, at(.37, a + da, .165), .016), (ball_up, at(.44, a + da * .7, .455), .011)):
            part.add(rod(ball, inner, r, 8), "suspension", mirror=True, follow=between(ball, inner, wheel, frame_))
    low = at(.56, a + 2, .215)
    out = (low[0] - .37) / (hub_x - .37)            # how far out along the lower arm it stands
    coilover(part, low, at(.46, a + 2, .610), {"travel_FL": out, "chassis": 1 - out})
    # each tie rod reaches into the rack's housing, far enough to stay in it at full lock
    rack = a - 24
    inner = at(.29, rack, .205)
    inner = inner + unit(inner - tie_end) * .045
    part.add(rod(inner, tie_end, .010, 6), "suspension", mirror=True,
             follow=between(inner, tie_end, {"rack": 1}, {"steer_FL": 1}))
    # the ends of the anti-roll bar ride on the lower arms

    def bar(p):
        w = (.60 - .37) / (hub_x - .37) * min(max((A(p[1]) - a + 72) / 80, 0), 1)
        return {"travel_FL" if p[0] > 0 else "travel_FR": w, "chassis": 1 - w}
    part.add(tube(bend([at(-.60, a + 8, .150), at(-.52, a - 72, .130), at(.52, a - 72, .130),
                        at(.60, a + 8, .150)], .07, 4), .016, 8, True), "suspension", follow=bar)
    part.build()

    fixed = Part("Suspension_Mounts")
    fixed.add(rod(at(-.30, rack, .205), at(.30, rack, .205), .024, 10), "suspension")

    part, links = Part("Axle_Housing"), Part("Links_Rear")
    a = REAR_AXLE_A
    part.add(rod(at(-TRACK_HALF + .05, a, z), at(TRACK_HALF - .05, a, z), .038, 12), "suspension")
    prof = [(.03, -.13), (.075, -.125), (.12, -.085), (.135, -.03), (.135, .03), (.12, .085), (.075, .125),
            (.03, .13)]
    part.add(lathe(prof, at(0, a, z), (1, 0, 0), 20), "drivetrain")
    part.add(box(at(0, a + 27, z - .01), (.17, .06, .21), bevel=.02), "drivetrain")
    part.add(lathe([(.09, 0), (.062, .10), (.045, .16)], at(0, a - 18, z), (0, -1, 0), 14), "drivetrain")
    axle = {"axle_roll": 1}

    def link(p, q, r, sides, mirror):
        links.add(rod(p, q, r, sides), "suspension", mirror=mirror, follow=between(p, q, axle, {"chassis": 1}))
    for x, zz, a1, z1 in ((.55, z - .11, 636, .19), (.50, z + .11, 660, .40)):
        link(at(x, a, zz), at(x + .06, a1, z1), .014, 8, True)
        part.add(rod(at(x, a, zz), at(x, a, z), .020, 6), "suspension", mirror=True)
    # the panhard bar holds the axle at its left end
    link(at(.44, a + 24, z - .03), at(-.42, a + 24, z + .02), .014, 8, False)
    coilover(links, at(.56, a + 10, .235), at(.50, a + 14, .640), axle)
    fixed.add(tube([at(-.55, a + 14, .640), at(.55, a + 14, .640)], .019, 8, True), "chassis")
    # driveshaft, from the transmission to the axle
    p, q = at(0, 432, .30), at(0, 700, .34)
    links.add(rod(p, q, .035, 12), "drivetrain", follow=between(p, q, {"chassis": 1}, axle))
    for made in (part, links, fixed):
        made.build()


def build_driveline():
    part = Part("Engine")
    part.add(box(at(0, 282, .33), (.30, .50, .30), bevel=.02), "engine")
    part.add(box(at(0, 288, .150), (.27, .44, .09), bevel=.02), "engine")
    for s in (1, -1):
        up, out = unit((s * .7, 0, .72)), unit((s * .72, 0, -.7))
        part.add(box(at(s * .185, 282, .475), (.15, .48, .13), (out, (0, 1, 0), up), .012), "engine")
        part.add(box(at(s * .245, 282, .545), (.11, .46, .07), (out, (0, 1, 0), up), .018), "engine")
        for k, a in enumerate(np.linspace(246, 318, 4)):
            head = at(s * .275, a, .445)
            pipe = bend([head, at(s * (.40 + .008 * k), a + 6, .40), at(s * (.41 + .012 * k), a + 22, .22),
                         at(s * .43, 347 + 1.0 * k, .172 + .012 * (k % 2))], .07, 3)
            part.add(tube(pipe, .022, 8), "exhaust")
        part.add(tube([at(s * .43, 346, .176), at(s * .43, 352, .150), at(s * .43, 366, .076)],
                      [.043, .043, .034], 12), "exhaust")
    part.add(box(at(0, 282, .565), (.22, .40, .08), bevel=.02), "engine")
    part.add(lathe([(0, .10), (.17, .10), (.178, .09), (.178, .02), (.17, .01), (0, .01)], at(0, 285, .605),
                   (0, 0, 1), 28), "engine")
    part.add(lathe([(.0, .0), (.085, .0), (.085, .04), (0, .04)], at(0, 236, .30), (0, -1, 0), 20), "engine")
    part.add(lathe([(.0, .0), (.055, .0), (.055, .04), (0, .04)], at(0, 236, .47), (0, -1, 0), 16), "engine")
    part.build()

    ex = Part("Exhaust")
    path_l = bend([at(.43, 364, .076), at(.42, 430, .076), at(-.40, 520, .076), at(-.55, 545, .076),
                   at(-.90, 578, .076)], .12, 4)
    path_r = bend([at(-.43, 364, .076), at(-.55, 430, .076), at(-.57, 500, .076), at(-.90, 551, .076)], .12, 4)
    for path in (path_l, path_r):
        ex.add(tube(path, .032, 12), "exhaust")
        d = unit(path[-1] - path[-2])
        ex.add(tube([path[-1], path[-1] - d * .08], .029, 12), "exhaust")
    ex.build()

    tr = Part("Transmission")
    tr.add(lathe([(.17, 0), (.165, .06), (.11, .17), (.095, .18), (.095, .44), (.06, .47), (.045, .56),
                  (.0, .56)], at(0, 330, .30), (0, 1, 0), 16), "drivetrain")
    tr.build()


# ------------------------------------------------------------------------------------------------
# Roll cage and interior sheet metal
# ------------------------------------------------------------------------------------------------
def build_cage():
    part = Part("Roll_Cage")
    r = CAGE_R
    cx, ca, cz = COWL_POST
    hx, hz = HALO_X, HALO_Z
    base = .15
    # main hoop, halo and windshield posts
    part.add(tube(bend([at(.70, HOOP_A, base), at(.70, HOOP_A, .73), at(hx, HOOP_A, hz),
                        at(-hx, HOOP_A, hz), at(-.70, HOOP_A, .73), at(-.70, HOOP_A, base)], .13, 5), r),
             "cage")
    post = bend([at(cx, ca, base), at(cx, ca, cz), at(hx, HALO_FRONT_A, hz - .004),
                 at(hx, HOOP_A, hz)], .12, 5)
    part.add(tube(post, r), "cage", mirror=True)
    bar = lambda *p, rr=r, m=False, n=10: part.add(tube(bend([at(*q) for q in p], .12, 4), rr, n),
                                                   "cage", mirror=m)
    bar((-hx, HALO_FRONT_A + 4, hz), (hx, HALO_FRONT_A + 4, hz))
    bar((-cx, ca, .690), (cx, ca, .690))
    bar((0, HALO_FRONT_A + 4, hz), (0, ca, .690), rr=.016, n=8)
    bar((-hx, HALO_FRONT_A + 4, hz), (hx, HOOP_A, hz), rr=.019)
    # behind the driver
    bar((-.70, HOOP_A, .715), (.70, HOOP_A, .715))
    bar((-.70, HOOP_A, .715), (.10, HOOP_A, hz), rr=.019)
    bar((.70, HOOP_A, .16), (-.70, HOOP_A, .70), rr=.019)
    bar((hx - .02, HOOP_A, hz - .005), (.47, 762, .50), (.45, 800, .40), m=True)
    bar((hx - .06, HOOP_A + 2, .720), (.47, 745, .55), rr=.016, m=True, n=8)
    bar((-.47, 745, .57), (.47, 745, .57), rr=.016, n=8)
    # door bars bow out toward the doors
    for i, z in enumerate((.235, .365, .495, .615)):
        bar((cx, ca, z), (.865, 440, z), (.865, 572, z), (.70, HOOP_A, z))
        if i % 3 != 1:
            bar((-cx, ca, z), (-.80, 450, z), (-.80, 562, z), (-.70, HOOP_A, z))
    for a in (455, 508, 560):
        bar((.865, a, .235), (.865, a, .615), rr=.016, n=8)
    bar((-.70, ca, .24), (-.80, 508, .61), rr=.016, n=8)
    bar((-.80, 508, .61), (-.70, HOOP_A, .24), rr=.016, n=8)
    # steering column brace and kick bars
    bar((.60, ca, .690), (.625, 338, .640), rr=.016, m=True, n=8)
    # padding near the driver's head
    for pts in ([(hx, 530, hz), (hx, 612, hz)], [(hx - .05, HOOP_A, hz), (.10, HOOP_A, hz)]):
        q = [at(*p) for p in pts]
        part.add(tube(q, .036, 10, True), "cage_padding")
    part.build()


def build_sheet_metal():
    part = Part("Interior_Sheet_Metal")
    t = .003
    wall_x = .110
    F, D, T = FLOOR_Z, DECK_Z, TRAY_Z
    part.add(plate([at(-.965, FIREWALL_A, F), at(.965, FIREWALL_A, F), at(.965, BULKHEAD_A, F),
                    at(-.965, BULKHEAD_A, F)], t), "sheet_metal")
    # raised deck and tunnel wall on the passenger side
    part.add(plate([at(-.79, 402, D), at(wall_x, 402, D), at(wall_x, BULKHEAD_A - 2, D),
                    at(-.79, BULKHEAD_A - 2, D)], t), "sheet_metal")
    part.add(plate([at(wall_x, FIREWALL_A, F), at(wall_x, BULKHEAD_A, F), at(wall_x, BULKHEAD_A, D),
                    at(wall_x, 402, D), at(wall_x, FIREWALL_A, .60)], t), "sheet_metal")
    part.add(plate([at(-.79, 402, D), at(wall_x, 402, D), at(wall_x, FIREWALL_A, .60),
                    at(-.79, FIREWALL_A, .60)], t), "sheet_metal")
    part.add(plate([at(-.79, 402, F), at(-.79, BULKHEAD_A, F), at(-.79, BULKHEAD_A, D), at(-.79, 402, D)], t),
             "sheet_metal")
    # firewall, and the cowl panel back to the dash
    part.add(plate([at(-.94, FIREWALL_A, F), at(.94, FIREWALL_A, F), at(.93, FIREWALL_A, .62),
                    at(.86, FIREWALL_A, .735), at(-.86, FIREWALL_A, .735), at(-.93, FIREWALL_A, .62)], t), "sheet_metal")
    # bulkhead behind the seat, up to the tray under the back window
    part.add(plate([at(-.90, BULKHEAD_A, F), at(.90, BULKHEAD_A, F), at(.90, BULKHEAD_A + 8, .55),
                    at(.90, BULKHEAD_A + 14, T), at(-.90, BULKHEAD_A + 14, T), at(-.90, BULKHEAD_A + 8, .55)],
                   t), "sheet_metal")
    part.add(plate([at(-.88, BULKHEAD_A + 14, T), at(.88, BULKHEAD_A + 14, T), at(.86, 760, T + .012),
                    at(.76, 846, T + .036), at(-.76, 846, T + .036), at(-.86, 760, T + .012)], t),
             "sheet_metal")
    # panels between the wheels and the engine bay, and between the wheels and the tail
    part.add(plate([at(.62, 150, .53), at(.64, 260, .50), at(.66, FIREWALL_A, .50), at(.66, FIREWALL_A, .735),
                    at(.64, 260, .735), at(.62, 190, .715), at(.62, 150, .655)], t), "sheet_metal", mirror=True)
    part.add(plate([at(.63, BULKHEAD_A + 12, .52), at(.63, 815, .52), at(.63, 815, T + .020),
                    at(.63, BULKHEAD_A + 14, T)], t), "sheet_metal", mirror=True)
    # ribs that stiffen the deck
    for a in (455, 500, 545, 590):
        part.add(strap([at(-.76, a, D + .003), at(.08, a, D + .003)], (0, 0, 1), .030, .008), "sheet_metal")
    part.build()


def build_dash(hole):
    part = Part("Dashboard")
    a0, z0, z1 = 424.0, .545, .742
    tilt = 7.0
    face_n = unit((0, (z1 - z0), tilt * U))
    top = [at(-.76, a0, z1), at(.76, a0, z1)]
    part.add(plate([at(-.76, a0 + tilt, z0), at(.76, a0 + tilt, z0), top[1], top[0]], .004), "dash")
    # the top runs forward under the cowl, below the windshield's edge
    fx, fy = hole_front(hole)
    xs = np.linspace(-.76, .76, 25)
    front = np.stack([xs, np.interp(np.abs(xs), fx, fy) - .035, 0 * xs], 1)
    front[:, 2] = drop(body_f, front[:, 0], front[:, 1])[:, 2] - PANEL - .004
    back = np.array([at(x, a0, z1) for x in xs])
    v, f, n, _ = grid_sheet(np.stack([front, back * .7 + front * .3 + [0, 0, .003], back], 1), "dash").solid(
        .0015, -.0015)
    part.add((v, f, n), "dash")
    part.add(plate([at(-.76, a0 + tilt, z0), at(.76, a0 + tilt, z0), at(.76, a0 + tilt - 12, z0 + .008),
                    at(-.76, a0 + tilt - 12, z0 + .008)], .003), "dash")

    def on_face(x, z, off=0.0):
        a = a0 + tilt * (z1 - z) / (z1 - z0)
        return at(x, a, z) + face_n * (off + .002)

    def gauge(x, z, r):
        p = on_face(x, z)
        part.add(lathe([(r, -.001), (r, .014), (r - .003, .017), (r - .007, .017), (r - .009, .010)], p, face_n,
                       24), "gauge_bezel")
        part.add(lathe([(r - .008, .009), (0, .009)], p, face_n, 24), "gauge_face")

    # tachometer and digital dash ahead of the driver, small gauges running to the right
    gauge(DRIVER_X + .005, .668, .062)
    for x in (.215, .125, .035, -.055):
        gauge(x, .690, .034)
    for x in (.170, .080):
        gauge(x, .604, .030)
    gauge(DRIVER_X + .150, .690, .034)
    ax = ((1, 0, 0), face_n, np.cross((1.0, 0, 0), face_n))
    part.add(box(on_face(-.28, .650, .006), (.26, .012, .125), ax, .003), "dash")
    for i in range(6):
        p = on_face(-.38 + .04 * i, .685, .012)
        part.add(rod(p, p + face_n * .012 + [0, 0, .010], .0036, 6), "switch")
        part.add(lathe([(.008, 0), (.008, .004), (.004, .004)], p, face_n, 8), "switch")
    for x, r in ((-.36, .014), (-.29, .014), (-.22, .011)):
        part.add(lathe([(r, 0), (r, .010), (r * .8, .014), (0, .014)], on_face(x, .622, .012), face_n, 12),
                 "switch")
    part.build()


# ------------------------------------------------------------------------------------------------
# Driver's controls
# ------------------------------------------------------------------------------------------------
def build_steering():
    tilt = math.radians(WHEEL_TILT)
    axis = np.array([0, math.cos(tilt), math.sin(tilt)])       # toward the driver
    c = at(*WHEEL_CENTER)
    u, w = np.array([1.0, 0, 0]), np.cross(axis, (1.0, 0, 0))
    part = Part("Steering_Wheel", c)
    ring = [c + (u * math.cos(q) + w * math.sin(q)) * WHEEL_R for q in np.linspace(0, 2 * math.pi, 45)[:-1]]
    part.add(tube(ring, .0145, 10, closed=True), "steering_wheel")
    hub = c - axis * .045
    for deg in (0, 90, 180):
        q = math.radians(deg)
        d = u * math.cos(q) + w * math.sin(q)
        part.add(strap([hub + d * .030, hub + d * .075, c + d * .130 - axis * .012, c + d * (WHEEL_R - .004)],
                       axis, .034, .005), "steering_hub")
    part.add(lathe([(.046, 0), (.046, .008), (.036, .014), (0, .016)], hub - axis * .004, axis, 20),
             "steering_hub")
    part.add(lathe([(.030, 0), (.030, .040), (.036, .042), (.036, .056), (.028, .058)], hub - axis * .060, axis,
                   16), "steering_hub")
    part.build()
    col = Part("Steering_Column")
    end = at(DRIVER_X, FIREWALL_A - 4, WHEEL_CENTER[2] - (WHEEL_CENTER[1] - FIREWALL_A) * U * math.tan(tilt) - .012)
    col.add(rod(hub - axis * .055, end, .016, 10), "steering_hub")
    col.add(box(at(DRIVER_X, 412, c[2] - (463 - 412) * U * math.tan(tilt) - .01), (.07, .05, .06), bevel=.008),
            "steering_hub")
    col.build()


def build_controls():
    part = Part("Pedals")
    for x, w, h, z in ((.22, .060, .165, .285), (.36, .085, .070, .300), (.50, .080, .070, .300)):
        face = unit((0, 1, .45))
        up = np.cross((1.0, 0, 0), face)
        c = at(x, 386, z)
        part.add(box(c, (w, .008, h), ((1, 0, 0), face, up), .002), "pedal")
        if x > .3:
            part.add(tube(bend([c - face * .004, at(x, 380, z + .12), at(x, 372, .52)], .05, 3), .009, 7), "pedal")
        else:
            part.add(tube([c - face * .004, at(x, 374, z - .03), at(x, 370, .46)], .008, 7), "pedal")
    part.add(box(at(.62, 384, .24), (.09, .006, .20), ((1, 0, 0), unit((0, 1, .5)), unit((0, -.5, 1))), .002),
             "pedal")
    part.build()

    sh = Part("Shifter")
    sh.add(box(at(-.035, 474, DECK_Z + .020), (.10, .20, .040), bevel=.010), "shifter")
    sh.add(tube([at(-.035, 474, DECK_Z + .03), at(-.02, 482, .56), at(.005, 486, .655)], .0085, 8), "shifter")
    k = at(.007, 486.3, .668)
    sh.add(lathe([(.010, -.024), (.021, -.012), (.025, .003), (.020, .017), (.010, .024), (0, .025)], k,
                 (0.1, .05, 1), 14), "shifter")
    sh.build()

    m = Part("Rearview_Mirror")
    m.add(box(at(.10, HALO_FRONT_A + 14, hz_mirror()), (.50, .022, .060), ((1, 0, 0), unit((0, 1, -.18)),
                                                                   unit((0, .18, 1))), .008), "mirror")
    for x in (-.06, .26):
        m.add(rod(at(x, HALO_FRONT_A + 12, hz_mirror() + .02), at(x, HALO_FRONT_A + 4, HALO_Z - .01), .005, 6),
              "mirror")
    m.build()

    f = Part("Fire_Bottle")
    z = DECK_Z + .085
    prof = [(0, 0), (.045, .004), (.068, .022), (.072, .045), (.072, .300), (.060, .335), (.030, .355),
            (.018, .360), (.018, .385), (0, .385)]
    f.add(lathe(prof, at(-.62, 596, z), (1, 0, 0), 20), "fire_bottle")
    for x in (-.55, -.36):
        f.add(strap([at(x, 596, z) + np.array([0, .075 * math.cos(q), .075 * math.sin(q)])
                     for q in np.linspace(-.6, math.pi + .6, 13)],
                    [[0, math.cos(q), math.sin(q)] for q in np.linspace(-.6, math.pi + .6, 13)], .022, .003),
              "belt_hardware")
        f.add(box(at(x, 596, DECK_Z + .010), (.030, .15, .018)), "belt_hardware")
    f.build()

    b = Part("Radio_And_Ignition")
    b.add(box(at(-.20, 548, DECK_Z + .040), (.17, .15, .062), bevel=.006), "radio")
    b.add(rod(at(-.13, 560, DECK_Z + .06), at(-.13, 560, DECK_Z + .11), .004, 6), "radio")
    b.add(box(at(-.52, 432, DECK_Z + .045), (.22, .10, .075), bevel=.006), "radio")
    b.add(box(at(-.26, 436, DECK_Z + .040), (.12, .09, .065), bevel=.006), "radio")
    b.build()


def hz_mirror():
    return HALO_Z - .070


# ------------------------------------------------------------------------------------------------
# Containment seat and belts
# ------------------------------------------------------------------------------------------------
SEAT_SPINE = [(492, .335), (520, .285), (545, .235), (560, .215), (573, .240), (580, .330), (585, .46),
              (590, .60), (595, .74), (599, .85), (602, .95), (604, 1.005)]
# along the spine from 0 to 1: half width, and how far the sides stand up
SEAT_HALF = [(0, .200), (.18, .200), (.33, .205), (.45, .200), (.62, .215), (.72, .245), (.78, .240),
             (.845, .165), (.90, .150), (1, .150)]
SEAT_WALL = [(0, .085), (.15, .120), (.30, .185), (.45, .190), (.60, .165), (.72, .185), (.79, .140),
             (.86, .200), (.93, .225), (1, .165)]


class Seat:
    def __init__(self):
        p = np.array([(Y(a), z) for a, z in SEAT_SPINE])
        d = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))])
        self.length = d[-1]
        d = d / d[-1] * 100
        self.y, self.z = (Curve(list(zip(d, p[:, k])), 2.5, .25) for k in (0, 1))
        self.half = Curve([(100 * a, b) for a, b in SEAT_HALF], 1.8, .25)
        self.wall = Curve([(100 * a, b) for a, b in SEAT_WALL], 1.8, .25)

    def point(self, t, q, d):
        """A point at t along the seat, q across it and d off its surface toward the driver."""
        s = np.clip(t * 100, 0, 100)
        ty = float(self.y(s + 17) - self.y(s - 17))      # averaged, so the sides do not fold at the hip
        tz = float(self.z(s + 17) - self.z(s - 17))
        n = math.hypot(ty, tz)
        return np.array([DRIVER_X + q, float(self.y(s)) - tz / n * d, float(self.z(s)) + ty / n * d])

    def normal(self, t):
        return unit(self.point(t, 0, 1) - self.point(t, 0, 0))

    def section(self, t, r=.055, inset=0.0, reach=1.0):
        w, h = float(self.half(t * 100)) - inset, float(self.wall(t * 100)) * reach
        r = min(r, h * .8)
        half = [(w + .012, h), (w + .008, h * .75), (w + .003, h * .5 + r * .5)]
        half += [(w - r + r * math.cos(q), r - r * math.sin(q)) for q in np.linspace(0, math.pi / 2, 5)]
        half += [(w * .45, 0)]
        return half + [(0, 0)] + [(-a, b) for a, b in half[::-1]]


def build_seat():
    seat = Seat()
    part = Part("Seat")
    ts = np.concatenate([np.linspace(0, .28, 7), np.linspace(.33, .50, 7), np.linspace(.55, .70, 4),
                         np.linspace(.73, .88, 9), np.linspace(.91, 1, 4)])
    rows = [[seat.point(t, q, d) for q, d in seat.section(t)] for t in ts]
    sheet = grid_sheet(rows, "seat_shell")
    v, f, n, _ = sheet.solid(0.0025, -0.0025)
    part.add((v, f, n), "seat_shell")
    # rolled edge round the shell
    rim = [r[0] for r in rows] + rows[-1][1:-1] + [r[-1] for r in rows[::-1]] + rows[0][1:-1][::-1]
    part.add(tube(rim, .0065, 6, closed=True), "seat_shell")
    # upholstery: seat and back in one, the ribs, and a pad each side of the head
    pad = Part("Seat_Padding")
    for t0, t1, count, reach in ((.03, .775, 26, .72), (.835, .975, 8, .80)):
        rows = [[seat.point(t, q, d + .016) for q, d in seat.section(t, .05, .018, reach)]
                for t in np.linspace(t0, t1, count)]
        sheet = grid_sheet(rows, "seat_pad")
        up = np.einsum("ij,ij->i", sheet.n, np.repeat([seat.normal(t) for t in np.linspace(t0, t1, count)],
                                                    len(rows[0]), 0)).mean() > 0
        v, f, n, _ = sheet.solid(.008, -.013) if up else sheet.solid(.013, -.008)
        pad.add((v, f, n), "seat_pad")
    pad.build()
    # mounts down to the floor and back to the cage
    for s in (1, -1):
        x = s * .17
        part.add(rod(seat.point(.12, x, -.004), at(DRIVER_X + x, 512, FLOOR_Z), .012, 8), "seat_shell")
        part.add(rod(seat.point(.38, x, -.004), at(DRIVER_X + x, 566, FLOOR_Z), .012, 8), "seat_shell")
        part.add(rod(seat.point(.70, x, -.004), at(DRIVER_X + x, HOOP_A, .715), .012, 8), "seat_shell")
    part.build()

    belt_part = Part("Harness")
    lift = .033
    buckle_t, buckle_d = .300, .085
    bc = seat.point(buckle_t, 0, buckle_d)
    bn = unit(seat.normal(buckle_t) + np.array([0, -.35, 0]))
    for s in (1, -1):
        q = s * .085
        path = [at(DRIVER_X + q * .9, HOOP_A - 5, .735), seat.point(.735, q, .005)]
        norm = [np.array([0, 0, 1.0]), unit(seat.normal(.735) + [0, 0, .8])]
        for t in np.linspace(.71, .50, 6):
            path.append(seat.point(t, q * (1 - (.71 - t) * 1.6), lift))
            norm.append(seat.normal(t))
        path += [seat.point(.40, q * .55, .085), bc + [s * .026, 0, .030]]
        norm += [seat.normal(.40), bn]
        belt_part.add(strap(path, norm, .050, .0028), "belt")
        lap = [seat.point(.40, s * .168, .052), seat.point(.375, s * .150, .074), seat.point(.345, s * .110, .092),
               bc + [s * .035, 0, 0]]
        wall = np.array([-s, 0, .35])
        v, f = strap(lap, [unit(wall), unit(wall + bn), unit(wall * .3 + bn), bn], .050, .0028)
        # it twists, which turns the left one inside out
        belt_part.add((v, [q[::-1] for q in f] if s > 0 else f), "belt")
        belt_part.add(box(seat.point(.55, q * .744, lift + .004), (.058, .008, .038),
                          ((1, 0, 0), seat.normal(.55), np.cross((1.0, 0, 0), seat.normal(.55))), .002),
                      "belt_hardware")
    belt_part.add(strap([bc - [0, 0, .008], seat.point(.22, 0, .055), seat.point(.165, 0, .030)],
                        [bn, seat.normal(.22), seat.normal(.165)], .044, .0028), "belt")
    belt_part.add(lathe([(.034, -.006), (.034, .012), (.028, .017), (.014, .017), (.012, .021), (0, .021)], bc, bn,
                        18), "belt_hardware")
    belt_part.build()


# ------------------------------------------------------------------------------------------------
# Window net on the driver's side
# ------------------------------------------------------------------------------------------------
def build_window_net():
    (xt, zt), (xb, zb) = NET_TOP, NET_BOTTOM
    a0, a1 = NET_A
    down = np.array([xb - xt, 0, zb - zt])
    out = unit(np.array([-down[2], 0, down[0]]))
    if out[0] < 0:
        out = -out

    def on_net(u, v, off=0.0):
        """u from the front edge to the back, v from the top rod to the bottom; it bows out a little."""
        bow = .010 * math.sin(math.pi * min(max(v, 0), 1)) * math.sin(math.pi * min(max(u, 0), 1))
        return np.array([xt, Y(a0 + (a1 - a0) * u), zt]) + down * v + out * (bow + off)

    def folds(p):
        """The part of the net between two folds follows the bone there, and shares it near a fold."""
        t = 1 - float((p - on_net(0, 0)) @ down / (down @ down))
        reach = [1.0] + [smoothstep(t, s - NET_FOLD_BLEND, s + NET_FOLD_BLEND) for s, _ in NET_FOLDS[1:]] + [0.0]
        return {f"net_fold_{i + 1}": float(reach[i] - reach[i + 1]) for i in range(len(NET_FOLDS))}

    net = Part("Window_Net")
    us = [i / (NET_COLUMNS - 1) for i in range(NET_COLUMNS)]
    vs = [(j + .55) / (NET_ROWS + .1) for j in range(NET_ROWS)]
    half = NET_THICK / 2 + .0002
    # each strap passes over one crossing and under the next
    for i, u in enumerate(us):
        path = [on_net(u, 0)]
        for j, v in enumerate(vs):
            path.append(on_net(u, v, half * (1 if (i + j) % 2 else -1)))
        path.append(on_net(u, 1))
        net.add(strap(refine(path), out, NET_STRAP_V, NET_THICK), "net_webbing", follow=folds)
        for v in (0, 1):                      # sewn loops round the rods
            p = on_net(u, v)
            net.add(rod(p - [0, NET_STRAP_V / 2, 0], p + [0, NET_STRAP_V / 2, 0], .0088, 10), "net_webbing",
                    follow=folds)
    e = .011 / ((a1 - a0) * U)
    for j, v in enumerate(vs):
        path = [on_net(-e, v, half)] if j % 2 else [on_net(-e, v, -half)]
        for i, u in enumerate(us):
            path.append(on_net(u, v, half * (-1 if (i + j) % 2 else 1)))
        path.append(on_net(1 + e, v, path_sign(j, len(us)) * half))
        net.add(strap(refine(path), out, NET_STRAP_H, NET_THICK), "net_webbing", follow=folds)

    rods = Part("Window_Net_Mount")
    e = .045 / ((a1 - a0) * U)
    top0, top1, low0, low1 = on_net(-e, 0), on_net(1 + e * .5, 0), on_net(-e, 1), on_net(1 + e * .5, 1)
    # the top rod comes out of the latch and falls with the net
    net.add(rod(top0, top1, .0055, 10), "net_rod", follow=folds)
    net.build()
    rods.add(rod(low0, low1, .0055, 10), "net_rod")
    # brackets to the halo bar, the hoop and the top door bar
    rods.add(rod(top1, (HALO_X, top1[1], HALO_Z), .007, 8), "net_rod")
    rods.add(rod(low1, at(.70, HOOP_A, low1[2]), .007, 8), "net_rod")
    rods.add(tube([low0, (.80, low0[1], .690), (.865, low0[1], .615)], .007, 8), "net_rod")
    # quick release latch at the top front corner
    rods.add(box(top0 + [0, .004, 0], (.022, .046, .026), bevel=.004), "net_rod")
    rods.add(rod(top0, (HALO_X, top0[1], HALO_Z), .007, 8), "net_rod")
    rods.add(rod(top0 + [.004, -.010, -.008], top0 + [.010, -.018, -.040], .0045, 6), "net_rod")
    rods.build()


def path_sign(j, n):
    return -1 if (n - 1 + j) % 2 == 0 else 1


def refine(path):
    """Halfway points between crossings, so the straps change sides over a short run."""
    out = [path[0]]
    for a, b in zip(path, path[1:]):
        out += [a + (b - a) * .30, a + (b - a) * .70, b]
    return out


# ------------------------------------------------------------------------------------------------
# Livery
# ------------------------------------------------------------------------------------------------
def winding(loops, pts):
    """How many times loops go round each point; a point is in the artwork where that is not 0."""
    x, y = pts[:, 0], pts[:, 1]
    out = np.zeros(len(pts), int)
    for p in loops:
        for (x0, y0), (x1, y1) in zip(p, np.roll(p, -1, 0)):
            if y0 != y1:
                hit = ((y0 > y) != (y1 > y)) & (x < (x1 - x0) * (y - y0) / (y1 - y0) + x0)
                out += np.where(hit, 1 if y1 > y0 else -1, 0)
    return out


def simplified(loop, tol):
    """A closed outline without the points that stand less than tol off it."""
    def thin(p):
        ab = p[-1] - p[0]
        d = np.abs(ab[0] * (p[:, 1] - p[0, 1]) - ab[1] * (p[:, 0] - p[0, 0])) / max(np.linalg.norm(ab), 1e-12)
        i = int(np.argmax(d))
        return p[[0, -1]] if d[i] < tol else np.vstack([thin(p[:i + 1])[:-1], thin(p[i:])])
    far = int(np.argmax(np.linalg.norm(loop - loop[0], axis=1)))
    return np.vstack([thin(loop[:far + 1])[:-1], thin(np.vstack([loop[far:], loop[:1]]))[:-1]])


def text(font, words, em, space=0.0, slant=0.0, tol=0.0015):
    """Lettering as loops in meters, centered on x = 0, with its baseline at 0."""
    out, x = [], 0.0
    for ch in words:
        advance, loops = font[ch]
        for q in loops:
            p = np.array(q.split(), float).reshape(-1, 2) / 1000
            p[:, 0] += x + p[:, 1] * slant
            out.append(simplified(p * em, tol))
        x += advance / 1000 + space
    return [p - [(x - space) * em / 2, 0] for p in out]


def rounder(loops):
    """Outlines with a point more on each short side of their curves, for lettering seen large."""
    out = []
    for p in loops:
        side = np.roll(p, -1, 0) - p
        size = np.linalg.norm(side, axis=1)
        way = side / size[:, None]
        before = np.roll(way, 1, 0)
        turn = np.degrees(np.arccos(np.clip((way * before).sum(1), -1, 1)))
        lean = unit_rows(way + before)                  # the curve's direction at each point
        q = []
        for i in range(len(p)):
            j = (i + 1) % len(p)
            q.append(p[i])
            if max(turn[i], turn[j]) < 42 and min(turn[i], turn[j]) > 5 and size[i] < .25 * np.ptp(p[:, 1]):
                q.append((p[i] + p[j]) / 2 + (lean[i] - lean[j]) * size[i] / 8)
        out.append(np.array(q))
    return out


def spark(r, half=.070, tip=.092):
    """The starburst: blunt rays, a little wider toward their ends."""
    rays = []
    for deg, length in SPARK:
        q = math.radians(deg)
        d, s = np.array([math.sin(q), math.cos(q)]), np.array([math.cos(q), -math.sin(q)])
        rays.append((d, s, length))
    out = []
    for (d, s, length), (d2, s2, _) in zip(rays, rays[1:] + rays[:1]):
        out += [d * (length - .05) - s * tip, d * length - s * tip * .35, d * length + s * tip * .45,
                d * (length - .06) + s * tip]
        t = np.linalg.solve(np.stack([d, -d2], 1), -s2 * half - s * half)     # where two rays part
        out.append(d * t[0] + s * half)
    return [np.array(out) * r]


def placed(loops, at_, right, up):
    """Loops moved to a place on a view, given which way is right and up there."""
    return [np.asarray(at_, float) + p[:, :1] * np.array(right, float) + p[:, 1:] * np.array(up, float)
            for p in loops]


def sheet_normal(name, p):
    """Which way is out of the car at points on its panels."""
    return normals_of(gh_f if name.startswith(("Body_Greenhouse", "Glass")) else body_f, p)


def view_of(view, p):
    """Points on a view, and which way it is seen from: `left` and `right` unwrap a side round to the
    middle of nose and tail as (s, z), `top` is (x, y) and `rear` (x, z)."""
    x, y, z = p.T
    if view == "top":
        return np.stack([x, y], 1), np.tile([0, 0, 1.0], (len(p), 1))
    if view == "rear":
        return np.stack([x, z], 1), np.tile([0, 1.0, 0], (len(p), 1))
    side = 1 if view == "left" else -1
    y0 = np.clip(y, Y(FAN_FRONT_A), Y(FAN_REAR_A))
    turn = np.arctan2(y - y0, np.maximum(x * side, 0))
    return (np.stack([y0 + FAN_R * turn, z], 1),
            np.stack([side * np.cos(turn), np.sin(turn), np.zeros(len(p))], 1))


def paint_on(names, view, layers, over=("body",)):
    """Paints artwork on parts as seen in a view, cutting their faces where a color changes.

    layers: (loops, palette role) from the bottom up. Only outer faces with a role in `over` take it. The
    cuts lie in the faces they split, so the surface does not move.
    """
    loops = [q for art, _ in layers for q in art]
    ends = np.vstack([np.stack([q, np.roll(q, -1, 0)], 1) for q in loops])      # every edge of the artwork
    for name in names:
        part = PARTS[name]
        v = np.vstack(part.v)
        flat, toward = view_of(view, v)
        tris = [i for i, q in enumerate(part.f) if len(q) == 3 and part.r[i] in over]
        f = np.array([part.f[i] for i in tris])
        n = np.cross(v[f[:, 1]] - v[f[:, 0]], v[f[:, 2]] - v[f[:, 0]])
        n = unit_rows(n)
        c = v[f].mean(1)
        ok = (np.einsum("ij,ij->i", n, toward[f[:, 0]]) > .15) & (np.einsum("ij,ij->i", n, sheet_normal(name, c)) > .5)
        if view in ("left", "right"):
            ok &= (v[f][:, :, 0] * (1 if view == "left" else -1)).min(1) > -1e-6
        tris, f = [i for i, k in zip(tris, ok) if k], f[ok]
        if not len(f):
            continue
        # the triangles an edge of the artwork passes through
        p = flat[f]
        cut = np.zeros(len(f), bool)
        for a, b in ends:
            near = np.nonzero(((p.max(1) > np.minimum(a, b) - 1e-9) & (p.min(1) < np.maximum(a, b) + 1e-9)).all(1))[0]
            across = np.array([-(b - a)[1], (b - a)[0]])
            d = (p[near] - a) @ across
            cut[near[(d.max(1) > 0) & (d.min(1) < 0)]] = True
        if cut.any():
            part.split([i for i, k in zip(tris, cut) if k], flat, loops)
        v = np.vstack(part.v)
        flat, _ = view_of(view, v)
        # a face cut in pieces keeps its place for the first, and the others are at the end
        mine = [i for i, k in zip(tris, cut) if not k] + part.fresh
        c = np.array([flat[list(part.f[i])].mean(0) for i in mine])
        for art, color in layers:
            for i in np.nonzero(winding(art, c))[0]:
                part.c[mine[i]] = color
        part.fresh = []


def paint_livery():
    """The sponsor's colors and marks. Everything not painted here has the color its role has in PAINT."""
    skin = [n for n in PARTS if n.startswith("Body_")]
    for name in skin:
        part = PARTS[name]
        v = np.vstack(part.v)
        c = np.array([v[list(q)].mean(0) for q in part.f])
        n = np.array([np.cross(v[q[1]] - v[q[0]], v[q[2]] - v[q[0]]) for q in part.f])
        n = unit_rows(n)
        out = np.einsum("ij,ij->i", n, sheet_normal(name, c)) > .5
        for i, role in enumerate(part.r):
            if not out[i] or role == "headlight":      # backs and edges of the panels, and the lamps' housing
                part.c[i] = "trim"
            elif name == "Body_Hood":
                part.c[i] = "paint_light"

    # sides: the sweep and its stripe, the number, the sponsor and the driver
    q = np.linspace(SWEEP[0][0], SWEEP[-1][0], 40)
    s = np.append(Y(q[:-1]), S_REAR + .05)
    low = pchip(*zip(*SWEEP), q)
    high = low + pchip(*zip(*STRIPE), q)
    band = lambda lo, hi: [np.vstack([np.stack([s, lo], 1), np.stack([s, hi], 1)[::-1]])]
    for view, way in (("left", 1), ("right", -1)):
        put = lambda art, a, z: placed(art, (Y(a), z), (way, 0), (0, 1))
        number, sponsor = text(SANS, NUMBER, .56, -.02, .12), text(SERIF, "Claude", .335, .0)
        paint_on(["Body_Fender_L", "Body_Door_L", "Body_Quarter_L", "Body_Tail"] if way > 0 else
                 ["Body_Fender_R", "Body_Door_R", "Body_Quarter_R", "Body_Tail"], view, [
            (band(low, high), "paint_light"),
            (band(low * 0, low), "paint_dark"),
            (put([p + [.016, -.014] for p in number], 366, .285), "paint_dark"),
            (put(rounder(number), 366, .285), "paint_light"),
            (put(sponsor, 540, .360), "paint_light"),
            (put(text(SANS, DRIVER, .058, .04), 548, .672), "paint_dark"),
            (put(text(SANS, "ANTHROPIC", .098, .06), 868, .425), "paint_light")])
        paint_on(["Body_Greenhouse"], view, [(put(spark(.066), 772, .905), "paint_light")])

    # hood, read from ahead of the car; roof number, read from its right side
    paint_on(["Body_Hood"], "top", [(placed(spark(.25), (0, Y(262)), (1, 0), (0, 1)), "paint"),
                                    (placed(text(SERIF, "Claude", .34), (0, Y(128)), (1, 0), (0, 1)), "paint_dark")])
    paint_on(["Body_Greenhouse"], "top", [
        (placed(rounder(text(SANS, NUMBER, .84, -.02, .12)), (-.31, Y(580)), (0, -1), (1, 0)), "paint_light")])
    # banner across the top of the windshield, bowed as its edge is
    bow = lambda x: SCREEN_SWEEP_F * U * 1.25 * (x / 0.75) ** 2
    x = np.linspace(-.8, .8, 17)
    edge = Y(WINDSHIELD_TOP) + bow(x)
    banner = [np.vstack([np.stack([x, edge + .05], 1), np.stack([x, edge - .150], 1)[::-1]])]
    letters = [p + np.stack([0 * p[:, 0], bow(p[:, 0]) + Y(WINDSHIELD_TOP) - .117], 1)
               for p in text(SANS, "ANTHROPIC", .112, .16)]
    paint_on(["Glass_Windshield"], "top", [(banner, "paint_dark"), (letters, "paint_light")], ("glass",))
    # tail, read from behind
    paint_on(["Body_Tail"], "rear", [(placed(text(SERIF, "claude.ai", .215), (0, .428), (-1, 0), (0, 1)),
                                     "paint_light")])


def palette_material():
    """The one material, whose base color is the palette, sampled without blending."""
    wide, tall = SWATCH * len(PALETTE_ROLES), SWATCH * len(SCHEMES)
    px = np.ones((tall, wide, 4), np.float32)
    for row, colors in enumerate(SCHEMES.values()):
        for col, role in enumerate(PALETTE_ROLES):
            code = colors[role].lstrip("#")
            top = tall - SWATCH * row                    # an image's rows go up from its bottom in Blender
            px[top - SWATCH:top, SWATCH * col:SWATCH * (col + 1), :3] = [int(code[k:k + 2], 16) / 255
                                                                         for k in (0, 2, 4)]
    image = bpy.data.images.new("palette", wide, tall)
    image.colorspace_settings.name = "sRGB"
    image.pixels.foreach_set(px.ravel())
    image.file_format = "PNG"
    image.pack()
    mat = bpy.data.materials.new("Palette")
    mat.use_nodes = True
    mat.use_backface_culling = True
    nodes = mat.node_tree
    shader = nodes.nodes["Principled BSDF"]
    shader.inputs["Metallic"].default_value = 0
    shader.inputs["Roughness"].default_value = .42
    tex = nodes.nodes.new("ShaderNodeTexImage")
    tex.image, tex.interpolation, tex.extension = image, "Closest", "EXTEND"
    nodes.links.new(tex.outputs["Color"], shader.inputs["Base Color"])
    mat["palette"] = {"roles": PALETTE_ROLES, "schemes": list(SCHEMES)}
    mat["detail"] = DETAIL_FILE
    return mat


def swatch_uv(role):
    """The center of a role's swatch in the scheme shown."""
    return ((PALETTE_ROLES.index(role) + .5) / len(PALETTE_ROLES), 1 - (list(SCHEMES).index(SCHEME) + .5) / len(SCHEMES))


def thin_backs(part, off=0.0012, longest=0.30):
    """Takes out points on the back of a body panel, inside the car, where what is left stays within `off` of
    where it was. The panel's outside, its edges and its shading are left alone."""
    v = np.vstack(part.v)
    solid = gh_f if part.name == "Body_Greenhouse" else body_f

    def stray(p):
        """How far points are from the back of the panel."""
        h = .002
        g = np.stack([solid(*(p + d).T) - solid(*(p - d).T) for d in np.eye(3) * h], 1) / (2 * h)
        return np.abs(solid(*p.T) / np.linalg.norm(g, axis=1) + PANEL)

    c = np.array([v[list(q)].mean(0) for q in part.f])
    n = unit_rows(np.array([np.cross(v[q[1]] - v[q[0]], v[q[2]] - v[q[0]]) for q in part.f]))
    back = np.einsum("ij,ij->i", n, sheet_normal(part.name, c)) < -.5
    faces, held, around, normal = {}, set(), {}, {}
    for i, q in enumerate(part.f):
        if back[i] and len(q) == 3 and part.r[i] == "body":
            faces[i] = q
            for k, m in zip(q, part.n[i]):
                around.setdefault(k, set()).add(i)
                normal[k] = m
        else:
            held.update(q)
    for _ in range(3):
        for k in sorted(around):
            mine = around[k]
            if k in held or not 3 <= len(mine) <= 9:
                continue
            after = {}                                  # the points round this one, each to the next
            for i in mine:
                q = faces[i]
                j = q.index(k)
                after[q[(j + 1) % 3]] = q[(j + 2) % 3]
            ring = [min(after)]
            while len(ring) < len(after) and after.get(ring[-1]) is not None:
                ring.append(after[ring[-1]])
            if len(ring) != len(mine) or after.get(ring[-1]) != ring[0] or len(set(ring)) != len(ring):
                continue
            m, best, found = normal[k], .005, None      # the thinnest triangle allowed, in meters
            for turn in range(len(ring)):
                r = ring[turn:] + ring[:turn]
                fan = [(r[0], r[j], r[j + 1]) for j in range(1, len(r) - 1)]
                p = v[np.array(fan)]
                area = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0]) @ m
                sides = np.linalg.norm(p - np.roll(p, 1, 1), axis=2).max(1)
                thin = (area / sides).min()
                if thin <= best or sides.max() > longest:
                    continue
                if any(around[r[0]] & around[r[j]] for j in range(2, len(r) - 1)):
                    continue                            # already joined elsewhere
                spots = np.vstack([p.mean(1), (p + np.roll(p, 1, 1)).reshape(-1, 3) / 2])
                if stray(spots).max() < off:
                    best, found = thin, fan
            if not found:
                continue
            spare = sorted(mine)
            for i in spare:
                for j in faces.pop(i):
                    around[j].discard(i)
            for i, q in zip(spare, found):
                faces[i] = q
                for j in q:
                    around[j].add(i)
    gone = [i for i, q in enumerate(part.f) if back[i] and len(q) == 3 and part.r[i] == "body" and i not in faces]
    for i, q in faces.items():
        part.f[i], part.n[i] = q, [normal[k] for k in q]
    part.drop(gone)


def unit_rows(n):
    return n / (np.linalg.norm(n, axis=1, keepdims=True) + 1e-18)


SEE_THROUGH = {"glass", "spoiler_blade", "net_webbing"}


def sealed_faces(part, reach=0.30, count=2400):
    """Faces shut in by the others of a part that moves as one, such as the rim's under the tire: nothing gets
    out of them as far as `reach`, not even into the cabin. Glass shuts nothing in. Turns faces round that were
    made facing into the solid they are on."""
    v = np.vstack(part.v)
    tree = BVHTree.FromPolygons(v.tolist(), [q for q, r in zip(part.f, part.r) if r not in SEE_THROUGH])
    k = np.arange(count) + .5
    up, turn = 1 - 2 * k / count, math.pi * (1 + 5 ** .5) * k
    rays = np.stack([np.cos(turn) * np.sqrt(1 - up * up), np.sin(turn) * np.sqrt(1 - up * up), up], 1)
    rays = rays[np.random.default_rng(1).permutation(count)]

    solid = [i for i, r in enumerate(part.r) if r not in SEE_THROUGH]

    def shut(i, starts, ways):
        """Whether each ray, from the starts by turns, meets something other than the face it is from, which
        a twisted face can."""
        for j, d in enumerate(ways):
            _, _, hit, _ = tree.ray_cast(starts[j % len(starts)], Vector(d), reach)
            yield hit is not None and solid[hit] != i

    out = []
    for i, q in enumerate(part.f):
        p = v[list(q)]
        n = unit(np.cross(p, np.roll(p, -1, 0)).sum(0) + 1e-18)        # holds for a face with a notch in it too
        spots = []
        for t in tessellate_polygon([[Vector(a) for a in p]]) if len(q) > 4 else [(0, 1, 2), (0, 2, len(q) - 1)]:
            tri = p[list(t)]
            spots += [tri.mean(0), *(tri.mean(0) + (tri - tri.mean(0)) * .85)]
        ways = rays[rays @ n > .02]
        if not all(shut(i, [Vector(s + n * 2e-4) for s in spots], ways)):
            continue
        if np.mean(list(shut(i, [Vector(s - n * 2e-4) for s in spots], -ways[:400]))) < .97:
            # its back is in the open, so it was made facing the wrong way
            part.f[i], part.n[i] = q[::-1], [-np.asarray(m) for m in part.n[i][::-1]]
            part.u[i] = part.u[i] and (part.u[i][0], part.u[i][1][::-1])
        else:
            out.append(i)
    return out


# ------------------------------------------------------------------------------------------------
# Rig
# ------------------------------------------------------------------------------------------------
def motion(kind, axis, reach=None):
    """A motion declaration. The axis is given in Blender's axes and written in glTF's: every bone but
    the net's rests square to the car, and the net's lean only round the axis they fold on, so an
    axis is the same in its parent's space as in the car's."""
    x, y, z = unit(axis)
    out = {"kind": kind, "axis": [round(float(c), 5) + 0.0 for c in (x, z, -y)]}
    if reach:
        out["range"] = [round(float(r), 4) for r in reach]
    return out


def rig():
    """Makes the objects from the parts built, on the skeleton that carries them.

    root
      chassis              everything on the springs; moving it dives and rolls the body on its wheels
        rack               slides the inner ends of the tie rods
        net_slide          the net along its bottom rod
          net_fold_1..n    the net, from its bottom rod up
        Car_Body, Steering_Wheel
      travel_FL, _FR       a front wheel up and down
        steer_FL, _FR      round the ball joints
          Upright_*, Wheel_*
      axle_travel          the rear axle up and down
        axle_roll          one rear wheel up, the other down
          Rear_Axle, Wheel_RL, Wheel_RR

    Links between two of these are skinned to both, so they need no controls of their own.
    """
    up = np.array([0, 0, 1.0])
    bones = {}                       # name: (head, tail, parent, motion)
    bones["root"] = (np.zeros(3), up * .3, None, None)
    bones["chassis"] = (at(0, MID_A, .125), at(0, MID_A, .425), "root", None)
    low, high = at(*KINGPIN_LOW), at(*KINGPIN_HIGH)
    pin = low + (high - low) * (TIRE_RADIUS - low[2]) / (high[2] - low[2])      # level with the hub
    lock = (-STEER_LOCK, STEER_LOCK)
    for name, side in (("FL", 1), ("FR", -1)):
        m = np.array([side, 1, 1])
        hub = at(side * TRACK_HALF, FRONT_AXLE_A, TIRE_RADIUS)
        bones[f"travel_{name}"] = (hub, hub + up * .12, "root", motion("slide", up, FRONT_TRAVEL))
        bones[f"steer_{name}"] = (pin * m, pin * m + up * .12, f"travel_{name}",
                                  motion("hinge", (high - low) * m, lock))
    rack = at(0, FRONT_AXLE_A - 24, .205)
    bones["rack"] = (rack, rack + up * .1, "chassis", motion("slide", (1, 0, 0), (-RACK_THROW, RACK_THROW)))
    axle = at(0, REAR_AXLE_A, TIRE_RADIUS)
    bones["axle_travel"] = (axle, axle + up * .25, "root", motion("slide", up, REAR_TRAVEL))
    bones["axle_roll"] = (axle, axle + up * .18, "axle_travel",
                          motion("hinge", (0, -1, 0), (-REAR_ROLL, REAR_ROLL)))
    middle = sum(NET_A) / 2
    ends = [at(p[0], middle, p[1]) for p in (NET_BOTTOM, NET_TOP)]
    bones["net_slide"] = (ends[0], ends[0] + up * .06, "chassis", motion("slide", (0, -1, 0), (0, NET_SHIFT)))
    parent = "net_slide"
    for i, (s, turn) in enumerate(NET_FOLDS):
        t = NET_FOLDS[i + 1][0] if i + 1 < len(NET_FOLDS) else 1.0
        bones[f"net_fold_{i + 1}"] = (ends[0] + (ends[1] - ends[0]) * s, ends[0] + (ends[1] - ends[0]) * t,
                                      parent, motion("hinge", (0, 1, 0), (0 if i else NET_SAG, turn)))
        parent = f"net_fold_{i + 1}"

    scene = bpy.context.scene.collection
    root = bpy.data.objects.new("Asphalt_Super_Late_Model", None)
    data = bpy.data.armatures.new("Rig")
    arm = bpy.data.objects.new("Rig", data)
    for ob in (root, arm):
        scene.objects.link(ob)
    arm.parent = root
    bpy.context.view_layer.objects.active = arm
    bpy.ops.object.mode_set(mode="EDIT")
    for name, (head, tail, parent, _) in bones.items():
        bone = data.edit_bones.new(name)
        bone.head, bone.tail = head, tail
        bone.align_roll((0, -1, 0))              # so an upright bone's axes are glTF's own
        bone.parent = data.edit_bones[parent] if parent else None
    bpy.ops.object.mode_set(mode="OBJECT")
    for name, (_, _, _, moves) in bones.items():
        if moves:
            data.bones[name]["motion"] = moves

    # parts that move as one, about their pivots: name: (origin, parts, bone, motion)
    groups = {}
    for name in ("FL", "FR", "RL", "RR"):
        front = name[0] == "F"
        hub = PARTS[f"Wheel_{name}"].origin
        groups[f"Wheel_{name}"] = (hub, [f"Wheel_{name}", f"Tire_{name}", f"Rotor_{name}"],
                                   f"steer_{name}" if front else "axle_roll", motion("spin", (1, 0, 0)))
        if front:
            groups[f"Upright_{name}"] = (bones[f"steer_{name}"][0], [f"Knuckle_{name}", f"Caliper_{name}"],
                                         f"steer_{name}", None)
    groups["Rear_Axle"] = (axle, ["Axle_Housing", "Caliper_RL", "Caliper_RR"], "axle_roll", None)
    tilt = math.radians(WHEEL_TILT)
    turn = STEER_LOCK * STEER_RATIO
    groups["Steering_Wheel"] = (at(*WHEEL_CENTER), ["Steering_Wheel"], "chassis",
                                motion("hinge", (0, math.cos(tilt), math.sin(tilt)), (-turn, turn)))
    skinned = ("Links_Front", "Links_Rear", "Window_Net")
    used = {p for g in groups.values() for p in g[1]} | set(skinned)
    groups = {"Car_Body": (np.zeros(3), [p for p in PARTS if p not in used], "chassis", None)} | groups

    names, skins = {}, []
    for name, (origin, parts, bone, moves) in groups.items():
        whole = Part(name, origin)
        for p in parts:
            whole.join(PARTS[p])
        whole.drop(sealed_faces(whole))
        names[name] = whole.names
        ob = whole.to_object()
        skins.append((whole, ob))
        ob.parent, ob.parent_type, ob.parent_bone = arm, "BONE", bone
        # a child of a bone sits at the bone's tail, so take that back out
        ob.matrix_parent_inverse = (data.bones[bone].matrix_local
                                    @ Matrix.Translation((0, data.bones[bone].length, 0))).inverted()
        if moves:
            ob["motion"] = moves
    for name in skinned:
        names[name] = PARTS[name].names
        ob = PARTS[name].to_object()
        skins.append((PARTS[name], ob))
        ob.parent = arm
        ob.modifiers.new("Rig", "ARMATURE").object = arm
    net_drop(arm)
    return names, skins


def net_drop(arm):
    """The clip of the net dropping open. It moves only the net's bones, and starts from the built pose."""
    scene = bpy.context.scene
    scene.render.fps = 30
    frames = NET_DROP_SECONDS * scene.render.fps
    scene.frame_start, scene.frame_end = 0, round(frames)
    for name, keys in NET_DROP.items():
        bone = arm.pose.bones[name]
        bone.rotation_mode = "XYZ"
        for share, value in keys:
            # a bone's own Z is the car's forward, which the net slides along and folds round
            if name == "net_slide":
                bone.location[2] = value
                bone.keyframe_insert("location", index=2, frame=share * frames)
            else:
                bone.rotation_euler[2] = -math.radians(value)
                bone.keyframe_insert("rotation_euler", index=2, frame=share * frames)
    arm.animation_data.action.name = NET_DROP_NAME
    scene.frame_set(0)


# ------------------------------------------------------------------------------------------------
# Surface detail: unrolling the parts
# ------------------------------------------------------------------------------------------------
class Faces:
    """Every face of the finished car in one set of arrays, in the car's space, and where each lands on
    the detail texture."""

    def __init__(self, skins):
        self.skins = skins
        self.v, self.f, self.part, self.role, self.color, self.flat, self.obj = [], [], [], [], [], [], []
        loops, tris, tri_face, norms = 0, [], [], []
        base = 0
        for i, (whole, ob) in enumerate(skins):
            v = np.vstack(whole.v)
            ob.data.calc_loop_triangles()
            n = len(ob.data.loop_triangles)
            t, q = np.empty(n * 3, np.int64), np.empty(n, np.int64)
            ob.data.loop_triangles.foreach_get("loops", t)
            ob.data.loop_triangles.foreach_get("polygon_index", q)
            tris.append(t.reshape(-1, 3) + loops)
            tri_face.append(q + len(self.f))
            self.v.append(v)
            self.f += [tuple(k + base for k in f) for f in whole.f]
            self.part += [whole.names[k] for k in whole.p]
            self.role += whole.r
            self.color += whole.c
            self.flat += whole.u
            self.obj += [i] * len(whole.f)
            norms += [c for f in whole.n for c in f]
            loops += sum(len(f) for f in whole.f)
            base += len(v)
        self.v = np.vstack(self.v)
        self.tri, self.tri_face = np.vstack(tris), np.concatenate(tri_face)
        self.size = np.array([len(f) for f in self.f])
        self.first = np.concatenate([[0], np.cumsum(self.size)[:-1]])            # each face's first corner
        self.at = np.concatenate([np.array(f) for f in self.f])                 # the point at each corner
        self.of = np.repeat(np.arange(len(self.f)), self.size)                  # and the face it is of
        self.normal = unit_rows(np.array(norms, float))
        p = self.v[self.at]
        after = np.arange(len(self.at)) + 1
        after[self.first + self.size - 1] = self.first
        self.after = after
        area = np.zeros((len(self.f), 3))
        np.add.at(area, self.of, np.cross(p, p[after]) / 2)
        self.area, self.facing = np.linalg.norm(area, axis=1), unit_rows(area)
        self.center = np.zeros((len(self.f), 3))
        np.add.at(self.center, self.of, p)
        self.center /= self.size[:, None]
        self.part, self.role = np.array(self.part, object), np.array(self.role, object)
        self.uv = np.full((len(self.at), 2), np.nan)            # each corner on the texture, in texels
        self.island = np.full(len(self.f), -1)


def joined(count, pairs):
    """The lowest number in the group each of `count` things is in, given which touch."""
    to = list(range(count))

    def root(i):
        while to[i] != i:
            to[i] = to[to[i]]
            i = to[i]
        return i
    for i, j in pairs:
        i, j = root(i), root(j)
        if i != j:
            to[max(i, j)] = min(i, j)
    return np.array([root(i) for i in range(count)])


def outer_side(s):
    """Which faces of the body's panels and glass are on the outside of the car."""
    out = np.zeros(len(s.f), bool)
    names = np.array([n.startswith(("Body_", "Glass_")) for n in s.part])
    for name in sorted(set(s.part[names])):
        i = np.nonzero(s.part == name)[0]
        out[i] = np.einsum("ij,ij->i", s.facing[i], sheet_normal(name, s.center[i])) > .5
    return names, out


def in_view(s, faces, count=140, least=2):
    """Which faces can be seen from outside the car, or from in its cabin: the glass and roof hide nothing."""
    solid = [i for i, r in enumerate(s.role) if r not in SEE_THROUGH and s.part[i] != "Body_Greenhouse"]
    tree = BVHTree.FromPolygons(s.v.tolist(), [s.f[i] for i in solid])
    k = np.arange(count) + .5
    up, turn = 1 - 2 * k / count, math.pi * (1 + 5 ** .5) * k
    rays = np.stack([np.cos(turn) * np.sqrt(1 - up * up), np.sin(turn) * np.sqrt(1 - up * up), up], 1)
    rays = rays[np.random.default_rng(1).permutation(count)]
    tris = defaultdict(list)
    for t, i in zip(s.tri, s.tri_face):
        tris[i].append(s.v[s.at[t]])
    out = []
    for i in faces:
        n, spots = s.facing[i], []
        for t in tris[i]:
            spots.append(t.mean(0))
            if s.area[i] > .02:                     # look from more places on a big face
                spots += [t.mean(0) * .4 + t[j] * .6 for j in range(3)]
        ways = [Vector(d) for d in rays[rays @ n > .05]]
        seen = 0
        for p in spots:
            start = Vector(p + n * 1e-3)
            free = 0
            for d in ways:
                if tree.ray_cast(start, d)[0] is None:
                    free += 1
                    if free >= least:
                        break
            if free >= least:
                seen = 1
                break
        out.append(bool(seen))
    return np.array(out)


def unrolled(s):
    """Gives the faces that take detail an island each, flat and at one scale. Tubes, straps and turned parts
    come with their strips; the rest is parted where it is sharp and flattened."""
    skin, outer = outer_side(s)
    wanted = np.array([r not in DETAIL_NONE for r in s.role]) & (s.area > 1e-9)
    wanted &= (~skin & (s.role != "headlight")) | (skin & outer)
    inner = np.nonzero(wanted & ~skin)[0]
    seen = skin.copy()
    seen[inner] = in_view(s, inner)
    numbers = {}
    loose = []
    for i in np.nonzero(wanted)[0]:
        if s.flat[i] is None:
            loose.append(i)
        else:
            s.island[i] = numbers.setdefault(s.flat[i][0], len(numbers))
            s.uv[s.first[i]:s.first[i] + s.size[i]] = s.flat[i][1]

    # part the rest: body panels where they turn from the top to the sides, and anything else at its sharp edges
    loose = np.array(loose)
    place = np.full(len(s.f), -1)
    place[loose] = np.arange(len(loose))
    m = np.array([sheet_normal(n, s.center[i][None])[0] if skin[i] else s.facing[i]
                  for i, n in zip(loose, s.part[loose])])
    turn = np.zeros(len(loose), int)
    for k, name in enumerate(s.part[loose]):
        if name in ("Body_Nose", "Body_Tail"):
            turn[k] = m[k, 2] > .62
        elif name == "Body_Greenhouse":
            turn[k] = 0 if abs(m[k, 0]) < .72 else np.sign(m[k, 0])
    edges, pairs = {}, []
    for k, i in enumerate(loose):
        q = s.f[i]
        for a, b in zip(q, q[1:] + q[:1]):
            for j in edges.setdefault((min(a, b), max(a, b)), []):
                o = loose[j]
                if s.part[i] == s.part[o] and s.role[i] == s.role[o] and turn[k] == turn[j] and (
                        skin[i] or s.facing[i] @ s.facing[o] > .77):
                    pairs.append((j, k))
            edges[min(a, b), max(a, b)].append(k)
    group = joined(len(loose), pairs)
    # where cutting the livery left one face doubled over another, only the larger can lie flat
    used, spare = set(), np.zeros(len(loose), bool)
    for k in np.argsort(-s.area[loose], kind="stable"):
        q = s.f[loose[k]]
        sides = {(group[k], *e) for e in zip(q, q[1:] + q[:1])}
        spare[k] = bool(sides & used)
        used |= set() if spare[k] else sides
    s.island[loose[spare]] = -1
    loose, group = loose[~spare], group[~spare]
    points, faces = {}, []
    for k, i in enumerate(loose):
        faces.append([points.setdefault((group[k], p), len(points)) for p in s.f[i]])
    me = bpy.data.meshes.new("unroll")
    me.from_pydata([s.v[p].tolist() for _, p in points], [], faces)
    me.uv_layers.new(name="unroll")
    ob = bpy.data.objects.new("unroll", me)
    bpy.context.scene.collection.objects.link(ob)
    bpy.ops.object.select_all(action="DESELECT")
    bpy.context.view_layer.objects.active = ob
    ob.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.object.mode_set(mode="OBJECT")
    # no one way flattens every panel, with the thin slivers the lettering cuts in them, so keep the best of three
    sizes = s.size[loose]
    of, after = np.repeat(np.arange(len(loose)), sizes), np.arange(sizes.sum()) + 1
    first = np.concatenate([[0], np.cumsum(sizes)[:-1]])
    after[first + sizes - 1] = first
    uv, least = np.zeros((len(of), 2)), np.full(len(loose), np.inf)
    for way in ("MINIMUM_STRETCH", "CONFORMAL", "ANGLE_BASED"):
        bpy.ops.object.mode_set(mode="EDIT")
        bpy.ops.uv.unwrap(method=way, fill_holes=True, correct_aspect=False, margin=0, iterations=30)
        bpy.ops.object.mode_set(mode="OBJECT")
        q = np.empty(len(of) * 2, np.float32)
        me.uv_layers["unroll"].uv.foreach_get("vector", q)
        q = q.reshape(-1, 2).astype(float)
        flat = np.bincount(of, q[:, 0] * q[after, 1] - q[:, 1] * q[after, 0]) / 2
        solid = np.bincount(group, s.area[loose])
        scale = solid / np.where(np.abs(whole := np.bincount(group, flat)) < 1e-12, np.nan, whole)
        off = np.abs(np.nan_to_num(flat * scale[group], nan=9e9) - s.area[loose])      # folds count twice over
        off = (np.bincount(group, off) / np.maximum(solid, 1e-12))[group]
        better = off < least - 1e-6
        least = np.where(better, off, least)
        uv[better[of]] = q[better[of]]
    big = np.where(solid[group] > .02, least, 0)
    print(f"detail: flattened within {100 * big.max():.0f}% at worst, on {s.part[loose[int(big.argmax())]]}")
    if big.max() > .6:
        raise SystemExit("a panel did not flatten")
    spot = 0
    bpy.data.objects.remove(ob)
    bpy.data.meshes.remove(me)
    for k, i in enumerate(loose):
        s.uv[s.first[i]:s.first[i] + s.size[i]] = uv[spot:spot + s.size[i]]
        spot += s.size[i]
        s.island[i] = len(numbers) + group[k]
    # an island nobody can see any of stays neutral
    on = s.island >= 0
    shown = np.bincount(s.island[on], s.area[on] * seen[on]) / np.maximum(np.bincount(s.island[on], s.area[on]), 1e-12)
    s.island[on] = np.where(shown[s.island[on]] > .04, s.island[on], -1)
    s.uv[s.island[s.of] < 0] = np.nan
    on = s.island >= 0
    _, s.island[on] = np.unique(s.island[on], return_inverse=True)

    # bring every island to one scale, and turn it to lie along its longer side
    count = s.island.max() + 1
    a, b = s.uv, s.uv[s.after]
    flat = np.zeros(len(s.f))
    np.add.at(flat, s.of, np.nan_to_num(a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]) / 2)
    on = s.island >= 0
    solid = np.bincount(s.island[on], s.area[on], count)
    size = np.sqrt(solid / np.maximum(np.bincount(s.island[on], np.abs(flat[on]), count), 1e-15))
    corner_island = s.island[s.of]
    order = np.argsort(corner_island, kind="stable")
    order = order[corner_island[order] >= 0]
    for c in np.split(order, np.nonzero(np.diff(corner_island[order]))[0] + 1):
        k = corner_island[c[0]]
        p = s.uv[c]
        if s.flat[s.of[c[0]]] is None:
            p = p * size[k]
            turns = np.radians(np.arange(0, 90, 2.0))
            best = min(turns, key=lambda q: np.ptp(p @ [math.cos(q), math.sin(q)]) * np.ptp(p @ [-math.sin(q), math.cos(q)]))
            p = np.stack([p @ [math.cos(best), math.sin(best)], p @ [-math.sin(best), math.cos(best)]], 1)
        if np.ptp(p[:, 0]) < np.ptp(p[:, 1]):
            p = np.stack([p[:, 1], -p[:, 0]], 1)
        s.uv[c] = (p - p.min(0)) * DETAIL_DENSITY
        # what is too narrow to show a mark stays neutral, but for the body, where a gap would show
        if min(solid[k] * DETAIL_DENSITY ** 2 / max(np.ptp(s.uv[c][:, 0]), 1e-9), np.ptp(s.uv[c][:, 1])) < DETAIL_SMALLEST \
                and not skin[s.of[c[0]]]:
            s.uv[c] = np.nan
            s.island[s.of[c]] = -1
    on = s.island >= 0
    _, s.island[on] = np.unique(s.island[on], return_inverse=True)


def packed(s, cell=8):
    """Lays the islands out on the smallest texture of power of two sides that holds them, its first corner
    kept neutral: biggest first, each in the lowest place that is free, either way up. Returns its width and
    height."""
    tris = s.tri[s.island[s.tri_face] >= 0]
    own = s.island[s.of[tris[:, 0]]]
    order = np.argsort(own, kind="stable")
    shapes = []                                     # the cells of a coarse grid each island needs
    for t in np.split(tris[order], np.nonzero(np.diff(own[order]))[0] + 1):
        q = s.uv[t] + DETAIL_PAD
        wide, tall = np.ceil((q.max((0, 1)) + DETAIL_PAD) / cell).astype(int)
        shape, half = np.zeros((tall, wide), bool), cell / 2 + DETAIL_PAD
        for c in q:
            (c0, r0), (c1, r1) = ((c.min(0) - DETAIL_PAD) // cell).astype(int), ((c.max(0) + DETAIL_PAD) // cell).astype(int) + 1
            x, y = (np.arange(c0, c1) + .5) * cell, ((np.arange(r0, r1) + .5) * cell)[:, None]
            e, g = c[1] - c[0], c[2] - c[0]
            way = 1 if e[0] * g[1] > e[1] * g[0] else -1
            on = np.ones((r1 - r0, c1 - c0), bool)
            for (ax, ay), (bx, by) in zip(c, np.roll(c, -1, 0)):
                on &= way * ((bx - ax) * (y - ay) - (by - ay) * (x - ax)) > -half * (abs(bx - ax) + abs(by - ay))
            shape[r0:r1, c0:c1] |= on[:tall - r0, :wide - c0]
        shapes.append(shape)
    need = sum(q.sum() for q in shapes)
    for width, height in ((1024, 1024), (2048, 1024), (2048, 2048), (4096, 2048), (4096, 4096), (8192, 4096), (8192, 8192)):
        rows, cols = height // cell, width // cell
        if need > .97 * rows * cols or max(q.shape[1] for q in shapes) > cols:
            continue
        taken, spots = np.zeros((rows, cols)), {}
        taken[:2, :2] = 1                           # the neutral patch
        for i in sorted(range(len(shapes)), key=lambda i: (-shapes[i].sum(), i)):
            seen, best = np.fft.rfft2(taken), None
            for turned, q in enumerate((shapes[i], shapes[i].T[:, ::-1])):
                if q.shape[0] > rows or q.shape[1] > cols:
                    continue
                hits = np.fft.irfft2(seen * np.conj(np.fft.rfft2(q, (rows, cols))), (rows, cols))
                free = hits[:rows - q.shape[0] + 1, :cols - q.shape[1] + 1] < .5
                y, x = divmod(int(free.argmax()), free.shape[1])
                if free[y, x] and (best is None or y + q.shape[0] < best[0]):
                    best = y + q.shape[0], y, x, turned, q
            if best is None:
                break
            _, y, x, turned, q = best
            taken[y:y + q.shape[0], x:x + q.shape[1]] += q
            spots[i] = x, y, turned, shapes[i].shape[0]
        if len(spots) == len(shapes):
            break
    else:
        raise SystemExit("the detail does not fit a texture; lower DETAIL_DENSITY")
    on = s.island[s.of] >= 0
    x, y, turned, tall = np.array([spots[i] for i in s.island[s.of[on]]]).T
    q = s.uv[on] + DETAIL_PAD
    s.uv[on] = np.where(turned[:, None] > 0, np.stack([tall * cell - q[:, 1], q[:, 0]], 1), q) + np.stack([x, y], 1) * cell
    s.uv[~on] = 5
    print(f"detail: {len(shapes)} islands, {width} x {height}, {100 * need / rows / cols:.0f}% taken")
    return width, height


def covered(s, width, height):
    """The triangle at each texel, or -1: the one its center is in, or for a few texels past an island's edges
    the one it is nearest."""
    index = np.full((height, width), -1, np.int32)
    for t in np.nonzero(s.island[s.tri_face] >= 0)[0]:
        (x0, y0), (x1, y1), (x2, y2) = s.uv[s.tri[t]]
        c0, c1 = int(math.floor(min(x0, x1, x2))), int(math.ceil(max(x0, x1, x2)))
        r0, r1 = int(math.floor(min(y0, y1, y2))), int(math.ceil(max(y0, y1, y2)))
        det = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
        if abs(det) < 1e-9:
            continue
        x, y = np.arange(c0, c1) + .5 - x0, (np.arange(r0, r1) + .5 - y0)[:, None]
        u = ((y2 - y0) * x - (x2 - x0) * y) / det
        w = ((x1 - x0) * y - (y1 - y0) * x) / det
        window = index[r0:r1, c0:c1]
        window[(u >= -1e-6) & (w >= -1e-6) & (u + w <= 1 + 1e-6)] = t
    for k in range(DETAIL_PAD):
        now = index.copy()
        for axis, step in ((0, 1), (0, -1), (1, 1), (1, -1)):
            near = np.roll(now, step, axis)
            index = np.where((index < 0) & (near >= 0), near, index)
    return index


# ------------------------------------------------------------------------------------------------
# Surface detail: what the marks are laid out by
# ------------------------------------------------------------------------------------------------
class Noise:
    """Smooth noise through space, the same every time for a seed."""

    def __init__(self, seed):
        rng = np.random.default_rng(seed)
        self.g, self.o = rng.random((40, 40, 40), np.float32), rng.random(3) * 40
        self.turn = np.linalg.qr(rng.normal(size=(3, 3)))[0]        # off the car's axes, so its grid does not show

    def __call__(self, p, size):
        """From 0 to 1 at each point, changing over `size` meters, which may differ along x, y and z."""
        out = np.empty(len(p), np.float32)
        size = np.broadcast_to(np.asarray(size, float), 3)
        for k in range(0, len(p), 400000):
            q = p[k:k + 400000] / size @ self.turn + self.o
            i = np.floor(q)
            f = (q - i).astype(np.float32)
            f = f * f * (3 - 2 * f)
            i = i.astype(np.int64) % 40
            j = (i + 1) % 40
            x, y, z = f.T
            g, row = self.g, lambda a, b: self.g[i[:, 0], a, b] * (1 - x) + self.g[j[:, 0], a, b] * x
            out[k:k + 400000] = ((row(i[:, 1], i[:, 2]) * (1 - y) + row(j[:, 1], i[:, 2]) * y) * (1 - z)
                                 + (row(i[:, 1], j[:, 2]) * (1 - y) + row(j[:, 1], j[:, 2]) * y) * z)
        return out

    def rough(self, p, size, octaves=4):
        """Blotches with ragged edges, spread to reach most of 0 to 1."""
        size = np.asarray(size, float)
        total = sum(self(p + k * 7.3, size / 2 ** k) * .55 ** k for k in range(octaves))
        total /= sum(.55 ** k for k in range(octaves))
        return np.clip((total - .5) * 1.9 + .5, 0, 1)


class Skin:
    """Some of the texels, with where each is on the car, and the color the marks bring it to."""

    def __init__(self, p, n, light, fields):
        self.p, self.n, self.light, self.fields = p, n, light, fields
        self.v = np.ones(len(p), np.float32)
        self.cells = None

    def __getattr__(self, name):
        return self.fields[name]

    def pick(self, mask):
        i = np.nonzero(mask)[0]
        part = Skin(self.p[i], self.n[i], self.light[i], {k: q[i] for k, q in self.fields.items()})
        part.v, part.i = self.v[i], i
        return part

    def back(self, part):
        self.v[part.i] = part.v

    def lay(self, tone, amount, at_=slice(None)):
        """Covers a share of the surface, 0 to 1, with something of a tone."""
        goal = TONES[tone] / self.light[at_]
        self.v[at_] += np.clip(amount, 0, 1) * (goal - self.v[at_])

    def find(self, c, r):
        """The texels within r of a point, and how far each is from it."""
        size = .06
        if self.cells is None:
            self.low = self.p.min(0) - size
            k = ((self.p - self.low) / size).astype(np.int64)
            self.span = k.max(0) + 2
            key = (k[:, 2] * self.span[1] + k[:, 1]) * self.span[0] + k[:, 0]
            self.order = np.argsort(key, kind="stable")
            self.cells = key[self.order]
        lo = np.clip(((c - r - self.low) / size).astype(np.int64), 0, self.span - 1)
        hi = np.clip(((c + r - self.low) / size).astype(np.int64), 0, self.span - 1)
        base = [(z * self.span[1] + y) * self.span[0] for z in range(lo[2], hi[2] + 1) for y in range(lo[1], hi[1] + 1)]
        starts = np.searchsorted(self.cells, np.array(base) + lo[0])
        ends = np.searchsorted(self.cells, np.array(base) + hi[0], "right")
        i = np.concatenate([self.order[a:b] for a, b in zip(starts, ends)])
        d = self.p[i] - c
        near = np.einsum("ij,ij->i", d, d) < r * r
        return i[near], d[near]

    def dot(self, c, n, r, tone, amount, soft=.35):
        i, d = self.find(c, r * 1.3)
        d = np.linalg.norm(d - np.outer(d @ n, n), axis=1)
        self.lay(tone, amount * (1 - smoothstep(d, r * (1 - soft), r * (1 + soft * .5))) * (self.n[i] @ n > .4), i)

    def scatter(self, rng, count, weight):
        """Texels picked at random, more often where the weight is more."""
        total = np.cumsum(np.maximum(weight, 0), dtype=float)
        return np.searchsorted(total, rng.random(count) * total[-1]).clip(0, len(self.p) - 1)

    def fleck(self, i, way, r, tone, amount):
        """A small ragged spot, drawn out a little one way."""
        c, n = self.p[i].astype(float), self.n[i].astype(float)
        way = unit(way - n * (way @ n) + 1e-9)
        j, d = self.find(c, r * 2 + .003)
        d = d - np.outer(d @ n, n)
        along = d @ way
        off = d @ np.cross(n, way)
        q = np.arctan2(off, along)
        lump = 1 + .16 * np.sin(q * 2 + i % 7) + .14 * np.sin(q * 3 + i % 11)
        far = np.hypot(along / 1.7, off) / lump
        self.lay(tone, amount * (1 - smoothstep(far, r - .0011, r + .0011)) * (self.n[j] @ n > .4), j)

    def stroke(self, i, way, length, width, tone, amount):
        """A thin mark from a texel along the surface, fading toward its ends."""
        c, n = self.p[i].astype(float), self.n[i].astype(float)
        way = unit(way - n * (way @ n) + 1e-9)
        j, d = self.find(c, length / 2 + width)
        d = d - np.outer(d @ n, n)
        along = d @ way
        off = np.linalg.norm(d - np.outer(along, way), axis=1)
        k = np.clip(1 - (2 * along / length) ** 2, 0, 1)
        self.lay(tone, amount * k ** .7 * (1 - smoothstep(off, width * .25, width * .75)) * (self.n[j] @ n > .4), j)


def nooks(s, index, width, height, reach=.075, count=18, cell=6):
    """How shut in the car's body is by its own parts close by, 0 to 1, for a grid of cells of the texture.
    Glass counts, since dirt gathers against it."""
    body = np.nonzero(np.array(s.obj) == next(i for i, (w, _) in enumerate(s.skins) if w.name == "Car_Body"))[0]
    tree = BVHTree.FromPolygons(s.v.tolist(), [s.f[i] for i in body])
    k = np.arange(count) + .5
    out, turn = np.sqrt(k / count), math.pi * (1 + 5 ** .5) * k
    rays = np.stack([out * np.cos(turn), out * np.sin(turn), np.sqrt(1 - out ** 2)], 1)
    grid = index[:height // cell * cell, :width // cell * cell].reshape(height // cell, cell, -1, cell)
    grid = grid.transpose(0, 2, 1, 3).reshape(height // cell, width // cell, -1)
    mine = np.zeros(len(s.tri) + 1, bool)
    mine[:-1] = np.isin(s.tri_face, body)
    ok = mine[grid]
    at_ = ok.argmax(2)
    rows, cols = np.nonzero(ok.any(2))
    j = at_[rows, cols]
    t = grid[rows, cols, j]
    p, n, _ = on_surface(s, t, cols * cell + j % cell + .5, rows * cell + j // cell + .5)
    value, weight = np.zeros(grid.shape[:2]), np.zeros(grid.shape[:2])
    weight[rows, cols] = 1
    face = unit_rows(s.facing[s.tri_face[t]].astype(float))
    u = unit_rows(np.cross(face, np.where(np.abs(face[:, :1]) < .8, [[1.0, 0, 0]], [[0, 1.0, 0]])))
    w = np.cross(face, u)
    for a, b, c, up, e1, e2 in zip(rows, cols, p + face * 1.5e-3, face, u, w):
        ways, start = rays @ np.array([e1, e2, up]), Vector(c)
        value[a, b] = sum(1 - q[3] / reach for q in (tree.ray_cast(start, d, reach) for d in ways.tolist())
                          if q[0] is not None) / count
    for each in (value, weight):                    # settle the few rays each cell had
        soft = sum(np.roll(each, (i, j), (0, 1)) for i in (-1, 0, 1) for j in (-1, 0, 1))
        each[:] = soft
    return np.where(weight > 0, value / np.maximum(weight, 1), 0) , weight, cell


def on_surface(s, t, x, y):
    """The place and normal at points of the texture, given the triangle each is on, or just past, and
    how far along and across it is on a part that unrolls into a strip."""
    q = s.uv[s.tri[t]]
    a, b, d = q[:, 0], q[:, 1] - q[:, 0], q[:, 2] - q[:, 0]
    det = b[:, 0] * d[:, 1] - d[:, 0] * b[:, 1]
    det = np.where(np.abs(det) < 1e-9, 1e-9, det)
    x, y = x - a[:, 0], y - a[:, 1]
    u, w = (d[:, 1] * x - d[:, 0] * y) / det, (b[:, 0] * y - b[:, 1] * x) / det
    k = np.clip(np.stack([1 - u - w, u, w], 1), -3, 4)
    k /= k.sum(1, keepdims=True)
    p, strip = (np.einsum("ij,ijk->ik", k, q) for q in (s.v[s.at[s.tri[t]]], s.strip[s.tri[t]]))
    k = np.clip(k, 0, 1)
    return p.astype(np.float32), unit_rows(np.einsum("ij,ijk->ik", k, s.normal[s.tri[t]])).astype(np.float32), strip


class Rims:
    """The true edges of the flattened faces: which lie beside another panel, and what runs along them."""

    def __init__(self, s, near=.009):
        loose = np.array([f is None for f in s.flat]) & (s.island >= 0)
        users = {}
        skin = np.array([n.startswith(("Body_", "Glass_")) for n in s.part])
        for i in np.nonzero(loose)[0]:
            q = s.f[i]
            for k, (a, b) in enumerate(zip(q, q[1:] + q[:1])):
                # the body parts where it turns to its top, which is no edge
                users.setdefault((min(a, b), max(a, b), s.part[i], s.role[i], -1 if skin[i] else s.island[i]),
                                 []).append((i, k))
        ones = [u[0] for u in users.values() if len(u) == 1]
        color = np.array(s.color)
        both = [u[0] for u in users.values() if len(u) > 1 and len({color[i] for i, _ in u}) > 1]
        both += [u[1] for u in users.values() if len(u) > 1 and len({color[i] for i, _ in u}) > 1]
        self.colors = np.arange(len(ones), len(ones) + len(both))       # where the livery changes color
        ones += both
        self.face = np.array([i for i, _ in ones])
        corner = np.array([s.first[i] + k for i, k in ones])
        self.a, self.b = s.v[s.at[corner]], s.v[s.at[s.after[corner]]]
        self.uv = np.stack([s.uv[corner], s.uv[s.after[corner]]], 1)
        self.normal = s.facing[self.face]
        self.into = np.cross(self.normal, unit_rows(self.b - self.a))
        self.part, self.role = s.part[self.face], s.role[self.face]
        self.beside = np.full(len(ones), "", object)            # the panel on the other side of the edge
        body = np.nonzero([p.startswith("Body_") for p in self.part])[0]
        body = body[body < len(ones) - len(both)]
        self.beside[self.colors] = "color"
        mid = (self.a + self.b) / 2
        ab = self.b[body] - self.a[body]
        for i in body:
            t = np.clip(np.einsum("ij,ij->i", mid[i] - self.a[body], ab) / np.einsum("ij,ij->i", ab, ab), 0, 1)
            d = np.linalg.norm(mid[i] - self.a[body] - t[:, None] * ab, axis=1)
            d[(self.part[body] == self.part[i]) & (self.role[body] == self.role[i])] = 9
            j = int(d.argmin())
            if d[j] < near and self.normal[body[j]] @ self.normal[i] > .6:
                self.beside[i] = self.part[body[j]] if self.role[body[j]] == "body" else self.role[body[j]]

    def distance(self, s, index, picked, reach=26):
        """How many texels each texel is from the edges picked, within its own island."""
        out = np.full(index.shape, 99.0, np.float32)
        for (p, q), i in zip(self.uv[picked], s.island[self.face[picked]]):
            c0, r0 = np.maximum(np.floor(np.minimum(p, q)).astype(int) - reach, 0)
            c1, r1 = np.ceil(np.maximum(p, q)).astype(int) + reach
            window = index[r0:r1, c0:c1]
            x, y = np.arange(c0, c0 + window.shape[1]) + .5 - p[0], (np.arange(r0, r0 + window.shape[0]) + .5 - p[1])[:, None]
            dx, dy = q - p
            t = np.clip((x * dx + y * dy) / max(dx * dx + dy * dy, 1e-12), 0, 1)
            d = np.hypot(x - t * dx, y - t * dy)
            d[(window < 0) | (s.island[s.tri_face[window]] != i)] = 99
            out[r0:r1, c0:c1] = np.minimum(out[r0:r1, c0:c1], d)
        return out

    def along(self, picked, spacing, inset):
        """Points evenly along the edges picked, set in from them: (place, normal)."""
        key = lambda p: tuple(np.round(p, 4))
        left, starts = {}, {}
        for i in picked:
            left.setdefault(key(self.a[i]), []).append(i)
            starts[key(self.b[i])] = 1
        out = []
        for i in sorted(picked, key=lambda i: key(self.a[i]) in starts):         # open runs from their ends first
            run = []
            while i is not None and i in left.get(key(self.a[i]), ()):
                left[key(self.a[i])].remove(i)
                run.append(i)
                i = next(iter(left.get(key(self.b[i]), ())), None)
            if not run:
                continue
            size = np.linalg.norm(self.b[run] - self.a[run], axis=1)
            total = size.sum()
            if total < spacing * .6:
                continue
            n = max(1, round(total / spacing))
            ends = np.cumsum(size)
            for at_ in (np.arange(n) + .5) * total / n:
                k = min(int(np.searchsorted(ends, at_)), len(run) - 1)
                j, t = run[k], 1 - (ends[k] - at_) / size[k]
                out.append((self.a[j] + (self.b[j] - self.a[j]) * t + self.into[j] * inset, self.normal[j]))
        return out


# ------------------------------------------------------------------------------------------------
# Surface detail: the marks
# ------------------------------------------------------------------------------------------------
BACK = np.array([0, 1.0, 0])            # the way the air and the track go past


def edge_marks(t, m=EDGE):
    """Outer edges rubbed bright here and there, with grime along them."""
    ragged = Noise(m["seed"]).rough(t.p, .05, 3)
    t.lay("grime", m["shade_strength"] * (1 - smoothstep(t.edge / DETAIL_DENSITY, 0, m["shade"])) * (.3 + ragged))
    t.lay("bare", m["bright"] * (1 - smoothstep(t.edge, m["line"] * .5, m["line"])) * smoothstep(ragged, .30, .62))


def fasteners(t, spots, m=FASTENER):
    """Quarter turn fasteners: a steel head in a dark ring, with grime drawn back from it."""
    rng = np.random.default_rng(m["seed"])
    for c, n in spots:
        if "smear" in m and abs(n[1]) < .8:
            i, d = t.find(c, m["smear"])
            along, off = d[:, 1], np.hypot(d[:, 0] * (1 - abs(n[0])), d[:, 2] * (1 - abs(n[2]) * .9))
            t.lay("grime", rng.uniform(.4, 1) * m["smear_strength"] * (along > 0) * (1 - along / m["smear"])
                  * (1 - smoothstep(off, m["radius"] * .5, m["radius"] * 1.2)) * (t.n[i] @ n > .4), i)
        t.dot(c, n, m["radius"] * 1.35, "rubber", m["strength"])
        t.dot(c, n, m["radius"] * .72, "steel", min(1, m["strength"] * 1.25))


DECK_SEAMS = [{"Body_Decklid", f"Body_Quarter_{q}"} for q in "LR"]      # painted straight, which the faces are not
DECK_FRONT = 829.0                      # where the decklid's sides start, beside the back window


def paint_panels(t, rims):
    """The outside of the body."""
    x, y, z = t.p.T.astype(np.float32)
    a, side = A(y), np.where(x > 0, 1, -1)
    deck = (t.n[:, 2] > .6) & (a > DECK_FRONT) & (a < SEAMS["tail"]) & (np.abs(np.abs(x) - DECK_HALF) < .05)
    t.fields["seam"] = np.where(deck, np.minimum(t.seam, np.abs(np.abs(x) - DECK_HALF) * DETAIL_DENSITY), t.seam)
    flank, ahead = smoothstep(np.abs(t.n[:, 0]), .25, .6), np.clip(-t.n[:, 1], 0, 1)
    behind, up = np.clip(t.n[:, 1], 0, 1), np.clip(t.n[:, 2], 0, 1)

    # a film of dust over everything, thicker low down and in the wake
    m = FILM
    blotch = Noise(m["seed"]).rough(t.p, .32, 5)
    low = 1 - smoothstep(z, .08, m["low_from"])
    t.lay("grime", (m["all"] * (.35 + 1.3 * blotch) + m["low"] * low ** 1.5 * (.35 + .9 * blotch)
                    + m["wake"] * smoothstep(behind, .3, .8) * (1 - smoothstep(z, .45, .85)) * (.3 + blotch)))
    m = STREAK
    lines = Noise(m["seed"])
    lines = .6 * lines(t.p, (m["across"], m["along"], m["across"])) + .4 * lines(t.p + 3, np.array(
        (m["across"], m["along"], m["across"])) * (.45, .6, .45))
    t.lay("grime", m["strength"] * smoothstep(lines, .52, .85) * (.35 + .65 * low) * (1 - ahead))
    t.lay("dust", FILM["pale"] * low * smoothstep(lines, .40, .75) * (.3 + blotch))

    # rubber and grit off the tires, up the panels behind them
    m = SPRAY
    spatter = Noise(m["seed"])
    grit, thrown = spatter.rough(t.p, .035, 3), spatter.rough(t.p + 5, (.02, .16, .02), 3)
    for arch in (FRONT_ARCH, REAR_ARCH):
        after = (a - arch["a"] - arch["ra"] * .55) * U
        fan = np.where(after > 0, np.exp(-np.maximum(after, 0) / m["reach"]), 0) * smoothstep(after, 0, .09)
        tall = m["height"] * (1 - .32 * smoothstep(after, .1, 1.2))
        fan = fan * (1 - smoothstep(z, tall * .45, tall * 1.15)) * flank
        t.lay("rubber", m["strength"] * fan * (.16 + .84 * smoothstep(.55 * grit + .45 * thrown, .36, .72)))

    # soot up the rocker and back along the door from the tailpipes
    m = SOOT
    puff = Noise(m["seed"]).rough(t.p, (.06, .22, .06), 4)
    for out in (551, 578):
        after = (a - out) * U + .10
        shape = smoothstep(after, 0, .13) * np.exp(-np.maximum(after, 0) / m["reach"])
        shape = shape * np.exp(-((z - .076) / (m["rise"] * (.55 + .5 * np.clip(after, 0, 1)))) ** 2) * (x < 0) * flank
        t.lay("soot", m["strength"] * shape * (.45 + .75 * puff))

    # seams, edges and fasteners
    m = SEAM
    ragged = Noise(m["seed"]).rough(t.p, .08, 4)
    t.lay("grime", .6 * np.clip(t.nook * 1.5, 0, 1) * (.4 + .8 * ragged))
    t.lay("grime", m["halo_strength"] * (1 - smoothstep(t.seam / DETAIL_DENSITY, 0, m["halo"])) * (.2 + ragged))
    edge_marks(t)
    t.lay("rubber", m["strength"] * (1 - smoothstep(t.seam, m["line"] * .35, m["line"])))
    pick = lambda name, *others: [i for i in range(len(rims.part)) if rims.part[i].startswith(name)
                                  and rims.role[i] == "body" and rims.beside[i].startswith(others)]
    spots = []
    for name, *others in (("Body_Door", "Body_Fender", "Body_Quarter"), ("Body_Nose", "Body_Fender"),
                          ("Body_Tail", "Body_Quarter"), ("Body_Decklid", "Body_Tail")):
        for one in sorted({p for p in rims.part if p.startswith(name)}):
            for other in others:
                spots += rims.along(pick(one, other), FASTENER["spacing"], FASTENER["inset"])
    for px in (DECK_HALF - FASTENER["inset"], FASTENER["inset"] - DECK_HALF):
        spots += [(q, normals_of(body_f, q[None])[0]) for q in drop(body_f, np.full(4, px), Y(np.linspace(837, 910, 4)))]
    for one in ("Body_Door_L", "Body_Door_R"):          # the bolts that hold the rockers on
        spots += rims.along(pick(one, "rocker"), FASTENER["spacing"] * 2, FASTENER["inset"])
    fasteners(t, spots)

    # hands: grubby where the crew lift, push and fill, and where the driver climbs in
    m = HANDS
    smudge = Noise(m["seed"]).rough(t.p, .030, 3)
    spots = [(drop(body_f, px, Y(nose_a(abs(px), pa)))[0], m["size"]) for px, pa in
             [(q * k, w) for q, w in ((.12, 82), (.38, 83), (.60, 88), (.56, 322)) for k in (1, -1)]]
    spots += [(at(px, 838, .925), .11) for px in (-.45, .45)]
    filler, _ = belt(Y(868), .700)
    spots += [(filler[0], .15), (gh_side(Y(520), .80)[0][0], .16), (gh_side(Y(575), .80)[0][0], .14),
              (gh_side(Y(500), 1.075)[0][0], .12)]
    for c, r in spots:
        i, d = t.find(np.asarray(c, float), r)
        d = np.linalg.norm(d, axis=1) / r
        t.lay("oil", m["strength"] * (1 - smoothstep(d, .25, 1)) * smoothstep(smudge[i], .36, .64), i)

    # fuel run down from the filler, dried at its edges
    m = FUEL
    i, d = t.find(filler[0] - [0, 0, .20], .30)
    wander = (Noise(m["seed"])(t.p[i] * [0, 0, 1], .07) - .5) * .022
    for off, wide, end in ((.012, .015, .37), (-.026, .008, .25), (.040, .006, .17)):
        across = np.abs(d[:, 1] - off - wander)
        fall = filler[0][2] - .06 - t.p[i][:, 2]
        run = smoothstep(fall, 0, .02) * (1 - smoothstep(fall, end * .6, end)) * (t.n[i][:, 0] > .4)
        rim = 1 - smoothstep(np.abs(across - wide), 0, .005)
        t.lay("oil", m["strength"] * run * np.maximum(.55 * (across < wide), rim), i)

    # contact: rings from other cars' tires, brushes with the wall, and noses against tails
    m = RUB
    drag = Noise(m["seed"])
    for s_, sa, sz, r, q0, q1, share in RUBS:
        i = np.nonzero((side == s_) & (np.hypot(y - Y(sa), z - sz) < r + m["width"]) & (np.abs(t.n[:, 0]) > .5))[0]
        dy, dz = y[i] - Y(sa), z[i] - sz
        q, rr = np.degrees(np.arctan2(dz, dy)), np.hypot(dy, dz)
        q = (q - q0) % 360
        arc = smoothstep(q, 0, 40) * (1 - smoothstep(q, q1 - q0 - 55, q1 - q0))
        ring = np.stack([rr / .0065, np.radians(q) * r / .10, 0 * q], 1)
        skid = .55 * drag(ring, 1) + .45 * drag(ring * [.4, 1, 1] + 9, 1)
        band = 1 - smoothstep(np.abs(rr - r), m["width"] * .30, m["width"] * .62)
        t.lay("rubber", share * m["strength"] * arc * band * smoothstep(skid, .28, .62), i)
    m = SCRAPE
    rng = np.random.default_rng(m["seed"])
    for s_, a0, a1, z0, z1, count, longest in SCRAPES:
        area = (side == s_) & (a > a0) & (a < a1) & (z > z0) & (z < z1) & (np.abs(t.n[:, 0]) > .2)
        i = np.nonzero(area)[0]
        # they gather round a few heights, as one touch leaves several
        rows = z0 + (z1 - z0) * rng.random(4)
        if not len(i):
            print("nothing to scrape at", s_, a0, a1)
            continue
        weight = sum(np.exp(-((z[i] - q) / .014) ** 2) for q in rows) + .08
        for j in i[np.searchsorted(np.cumsum(weight), rng.random(count) * weight.sum()).clip(0, len(i) - 1)]:
            light = rng.random() < .45
            t.stroke(j, BACK + [0, 0, rng.normal(0, .035)], longest * rng.uniform(.25, 1), rng.uniform(.004, .010),
                     "bare" if light else "rubber", m["strength"] * rng.uniform(.35, 1) * (.55 if light else 1))
    m = BUMPER
    worn = Noise(m["seed"])
    worn = .5 * worn.rough(t.p, (.16, .16, .025), 3) + .5 * worn.rough(t.p + 4, (.05, .05, .008), 2)
    for mask, height in ((smoothstep(ahead, .55, .85), .415), (smoothstep(behind, .6, .85), .50)):
        t.lay("rubber", m["strength"] * mask * np.exp(-((z - height) / .055) ** 2) * (1 - smoothstep(np.abs(x), .35, .75))
              * smoothstep(worn, .42, .70))

    # what the front runs into: bits of rubber stuck on, and chips
    m = PELT
    rng = np.random.default_rng(m["seed"])
    hit = np.clip(ahead * 1.2 - .10, 0, 1) + .016 * up * (y < 0) + .30 * np.exp(-np.maximum(
        (a - 290) * U, 0) / .35) * flank * (z < .55) * (a > 290) + .16 * np.exp(-np.maximum((a - 800) * U, 0) / .3) * (a > 800) * flank
    low_, high = m["size"]
    for i in t.scatter(rng, m["count"], hit):           # mostly specks, and a few big ones
        t.fleck(i, BACK + rng.normal(0, .3, 3), low_ + (high - low_) * rng.random() ** 7, "rubber",
                m["strength"] * rng.uniform(.3, 1))
    low_, high = m["chip_size"]
    for i in t.scatter(rng, m["chips"], np.where(t.light < .5, hit * (1.2 - z), 0)):
        t.fleck(i, rng.normal(0, 1, 3), low_ + (high - low_) * rng.random() ** 3, "bare",
                rng.uniform(.08, .32) if t.light[i] > .1 else rng.uniform(.03, .08))


def paint_glass(t, rims):
    """The windshield wiped by hand, and the rest with the night's dust on it."""
    m = SCREEN
    x, y, z = t.p.T.astype(np.float32)
    dirt = Noise(m["seed"])
    blotch = dirt.rough(t.p, .22, 5)
    screen = (y < Y(470)) & (t.n[:, 1] < -.2) & (np.abs(t.n[:, 0]) < .75)
    # an arm's sweeps from either side of the car
    wiped, arcs = np.zeros(len(x), np.float32), np.zeros(len(x), np.float32)
    for s_ in (1, -1):
        r = np.hypot(x - s_ * .78, (y - Y(375)) * 1.35)
        ring = np.stack([r / .011, np.arctan2(y - Y(375), x - s_ * .78) * 1.2, 0 * r + s_], 1)
        mine = smoothstep(r, .10, .22) * (1 - smoothstep(r + .10 * (blotch - .5), .74, .84))
        wiped = np.maximum(wiped, mine)
        arcs = np.maximum(arcs, mine * smoothstep(dirt(ring, 1), .55, .9))
    film = np.where(screen, m["film"] * (1 - wiped) + m["wiped"] * wiped + m["arcs"] * arcs, m["film"] * .55)
    t.lay("dust", film * (.45 + .95 * blotch))
    lines = dirt(t.p + 2, (.012, .5, .5))
    t.lay("dust", .10 * smoothstep(lines, .55, .9) * ~screen)
    t.lay("grime", .55 * (1 - smoothstep(t.edge / DETAIL_DENSITY, 0, .035)) * (.4 + .8 * blotch))
    t.lay("rubber", .8 * (1 - smoothstep(t.edge, 1.3, 3.0)))
    panes = [i for i in range(len(rims.part)) if rims.part[i] in ("Glass_Windshield", "Glass_Backlight")
             and not rims.beside[i]]
    fasteners(t, rims.along(panes, FASTENER["spacing"], .017), {k: q for k, q in FASTENER.items() if k != "smear"})
    rng = np.random.default_rng(m["seed"])
    for i in t.scatter(rng, m["specks"], np.where(screen, 1.0, .10)):
        t.fleck(i, BACK + rng.normal(0, .25, 3), .0011 + .0045 * rng.random() ** 4, *(
            ("rubber", rng.uniform(.4, .9)) if rng.random() < .7 else ("dust", rng.uniform(.4, .9))))


def paint_spoiler(t, rims):
    """The spoiler: dusty, streaked, its edges rubbed pale."""
    dirt = Noise(FILM["seed"] + 5)
    t.lay("grime", .30 * (.2 + dirt.rough(t.p, (.10, .10, .05), 4)) + .22 * smoothstep(dirt(t.p, (.012, .2, .09)), .5, .9))
    t.lay("dust", .05 * dirt.rough(t.p + 4, .25, 3))
    t.lay("grime", .6 * t.nook)
    edge_marks(t)
    rng = np.random.default_rng(FILM["seed"])
    for i in t.scatter(rng, 160, np.where(np.abs(t.n[:, 1]) > .5, 1.0, .05)):
        t.fleck(i, np.array([.1, 0, 1]), .0012 + .004 * rng.random() ** 3, "rubber", rng.uniform(.3, .9))


# strokes of the letters chalked on the tires, on a grid one high
CHALK = {"L": [[(0, 1), (0, 0), (.60, 0)]], "F": [[(0, 0), (0, 1), (.62, 1)], [(0, .52), (.48, .52)]],
         "R": [[(0, 0), (0, 1), (.40, 1), (.58, .87), (.58, .63), (.40, .50), (0, .50)], [(.28, .50), (.62, 0)]]}


def about_axle(p):
    """Which wheel a point is on, how far out along its axle and from it, and its angle round it."""
    side, front = np.where(p[:, 0] > 0, 1, -1), p[:, 1] < 0
    y, z = p[:, 1] - np.where(front, Y(FRONT_AXLE_A), Y(REAR_AXLE_A)), p[:, 2] - TIRE_RADIUS
    return side, front, (p[:, 0] - side * TRACK_HALF) * side, np.hypot(y, z), np.arctan2(z, y), y, z


def paint_tires(t, rims):
    side, front, out, r, turn, y, z = about_axle(t.p)
    around = np.stack([out, np.cos(turn) * TIRE_RADIUS + side, np.sin(turn) * TIRE_RADIUS + 3 * front], 1)
    m = TREAD
    wear = Noise(m["seed"])
    tread = smoothstep(r, .322, .334)
    bands = .5 * wear(around, (.007, .30, .30)) + .5 * wear(around + 3, (.020, .22, .22))
    # rubbed gray where it runs on the track, more toward the inside edge, which leans on it
    flat = 1 - smoothstep(np.abs(out + .012), .070, .122)
    patchy = wear.rough(around, .045, 4)
    t.lay("grime", tread * flat * m["scrub"] * (.25 + .60 * bands + .55 * patchy))
    ridges = wear(around + 8, (.040, .0075, .0075))
    t.lay("rubber", tread * m["grain"] * smoothstep(np.abs(out), .045, .110) * smoothstep(ridges, .52, .75))
    for at_ in (-.072, 0, .072):                    # holes that show how much tread is left
        for k in range(8):
            q = 2 * math.pi * (k + (.5 if at_ == 0 else 0)) / 8
            d = np.hypot(out - at_, ((turn - q + math.pi) % (2 * math.pi) - math.pi) * r)
            t.lay("soot", .85 * tread * (1 - smoothstep(d, .0045, .0075)))

    m = SIDEWALL
    rough = Noise(m["seed"])
    wall = (1 - tread) * (r > .19)
    t.lay("grime", wall * m["dust"] * (.25 + rough.rough(around + r[:, None], .09, 4)) * (1 - .5 * smoothstep(r, .22, .32)))
    for ring, width in ((.2115, 2.2), (.2270, 1.8), (.2985, 1.8), (.3130, 2.2)):
        t.lay("soot", wall * m["rings"] * (1 - smoothstep(np.abs(r - ring) * DETAIL_DENSITY, width * .5, width)))
    # the shoulder is scuffed, most on the right side, where the car leans
    scuff = smoothstep(r, .285, .322) * (1 - smoothstep(r, .330, .338)) * np.where((side < 0) & (out > 0), 1, .45)
    t.lay("dust", .20 * m["scuff"] * scuff * smoothstep(.5 * rough(around, (.03, .05, .05)) + .5 * rough(
        around * [1, 1, 1] + r[:, None] * 40, (1, .16, .16)), .42, .75))
    # the crew's marks: which corner each tire is for, twice round its outer wall
    for s_, f_, word in ((1, 1, "LF"), (-1, 1, "RF"), (1, 0, "LR"), (-1, 0, "RR")):
        for q in (math.pi / 2, -math.pi / 2):
            i = np.nonzero((side == s_) & (front == bool(f_)) & (out > .10) & (np.abs(r - .263) < .034)
                           & (np.abs((turn - q + math.pi) % (2 * math.pi) - math.pi) < .30))[0]
            across = ((turn[i] - q + math.pi) % (2 * math.pi) - math.pi) * -.263 * s_
            h, dist = .040, np.full(len(i), 9.0)
            for k, ch in enumerate(word):
                lines = [(np.array(line) * [h * .85, h] + [(-.046, .010)[k], .243], False) for line in CHALK[ch]]
                dist = np.minimum(dist, dist_to_lines(np.stack([across, r[i]], 1), lines))
            grit = rough.rough(t.p[i], .006, 2)
            t.lay("bare", .10 * m["chalk"] * (1 - smoothstep(dist, .0024, .0050)) * (.45 + .55 * smoothstep(grit, .20, .50)), i)
    rng = np.random.default_rng(TREAD["seed"])
    for i in t.scatter(rng, TREAD["pickup"] * 4, tread * smoothstep(np.abs(out), .06, .115)):
        # rubber picked up off the track, at the shoulders
        t.fleck(i, rng.normal(0, 1, 3), .0015 + .0055 * rng.random() ** 3, *(
            ("soot", rng.uniform(.4, .9)) if rng.random() < .6 else ("grime", rng.uniform(.4, .8))))


def paint_rims(t, rims):
    """Brake dust, thickest inside the front wheels, thrown outward."""
    side, front, out, r, turn, y, z = about_axle(t.p)
    m = BRAKE_DUST
    dust = Noise(m["seed"])
    base = np.where(front, m["front"], m["rear"])
    ring = np.stack([r / .16 + out / .05, np.cos(turn) / .055 + side * 5, np.sin(turn) / .055 + front * 9], 1)
    rays = .6 * dust(ring, 1) + .4 * dust(ring * [1, 2.3, 2.3], 1)
    blotch = dust.rough(t.p, .05, 4)
    inside = 1 - smoothstep(out, .02, .10)          # down in the barrel
    disc = 1 - smoothstep(r, .150, .178)
    t.lay("grime", base * (.18 + .55 * blotch + .75 * inside * (.5 + blotch)))
    t.lay("grime", base * m["streaks"] * smoothstep(rays, .45, .80) * (.35 + disc))
    # packed round the windows and in the corners of the rim
    t.lay("grime", 1.3 * base * (1 - smoothstep(t.edge / DETAIL_DENSITY, 0, .020)) * (.3 + blotch))
    t.lay("grime", 1.4 * base * np.exp(-((r - .172) / .007) ** 2) * (out < .09) * (.4 + blotch))
    t.lay("oil", 1.2 * base * np.exp(-((r - .038) / .007) ** 2) * (.4 + blotch))
    for k in range(5):                              # rubbed dark by the wheel gun's socket
        q = math.pi / 2 + 2 * math.pi * k / 5
        d = np.hypot(y - .0635 * math.cos(q), z - .0635 * math.sin(q))
        t.lay("oil", m["lug"] * (out < .05) * (1 - smoothstep(np.abs(d - .0165), .002, .0065)) * (.4 + .9 * blotch))
    # knocks round the lip
    rng = np.random.default_rng(m["seed"])
    for i in t.scatter(rng, 90, (r > .196) * (out > .10) * np.where(side < 0, 1, .35)):
        way = np.array([0, -math.sin(turn[i]), math.cos(turn[i])])
        t.stroke(i, way, rng.uniform(.008, .035), rng.uniform(.004, .006), "oil", rng.uniform(.3, .75))


def paint_brakes(t, rims):
    side, front, out, r, turn, y, z = about_axle(t.p)
    m = ROTOR
    marks = Noise(m["seed"])
    face = (np.abs(t.n[:, 0]) > .7) & (r < .151)
    ring = np.stack([r / .0055, np.cos(turn) * 1.5 + side, np.sin(turn) * 1.5], 1)
    t.lay("oil", m["grooves"] * face * smoothstep(marks(ring, 1), .45, .8) * smoothstep(r, .080, .088))
    t.lay("oil", m["heat"] * face * np.exp(-((r - .118) / .020) ** 2))
    t.lay("oil", .75 * face * (1 - smoothstep(r, .080, .086)) + .75 * ~face)
    t.lay("grime", .35 * marks.rough(t.p, .03, 3))


def paint_gear(t, rims):
    """Chassis, suspension, engine and drivetrain: oily, thick with grit underneath, clean nowhere."""
    m = GEAR
    x, y, z = t.p.T.astype(np.float32)
    grime = Noise(m["seed"])
    blotch, fine = grime.rough(t.p, .13, 5), grime.rough(t.p + 6, .022, 3)
    low = 1 - smoothstep(z, .10, .55)
    under = smoothstep(-t.n[:, 2], .2, .8)
    t.lay("grime", m["grime"] * (.10 + .30 * low + .35 * under * low) * (.3 + 1.1 * blotch))
    t.lay("oil", .60 * smoothstep(blotch, .50, .78) * (.5 + .5 * fine) * np.where(np.abs(x) < .45, 1, .5))
    t.v *= 1 + m["blotch"] * (fine - .5) * 2
    t.lay("oil", m["nook"] * np.clip(t.nook * 1.3, 0, 1) * (.5 + .6 * fine))
    t.lay("bare", .05 * (1 - smoothstep(t.edge, 1.5, 3.2)) * smoothstep(fine, .35, .6))
    rng = np.random.default_rng(m["seed"])
    # the frame's undersides drag on the track
    drag = (t.n[:, 2] < -.7) & (z < .135)
    for i in t.scatter(rng, 130, drag * 1.0) if drag.any() else ():
        t.stroke(i, BACK, rng.uniform(.05, .28), rng.uniform(.004, .009), "bare", m["scrape"] * rng.uniform(.2, .9))


def paint_radiator(t, rims):
    """Fins, clogged with rubber."""
    x, y, z = t.p.T.astype(np.float32)
    clog = Noise(GEAR["seed"] + 3).rough(t.p, .05, 4)
    fins = np.abs((x / .0085) % 1 - .5) * 2
    t.lay("rubber", (np.abs(t.n[:, 1]) > .5) * (.35 + .45 * smoothstep(fins, .25, .75)))
    t.lay("oil", .65 * smoothstep(clog, .45, .70))


def paint_pipes(t, rims):
    """The exhaust, browned by heat near the heads, sooted toward its ends."""
    m = PIPE_HEAT
    x, y, z = t.p.T.astype(np.float32)
    scale = Noise(m["seed"])
    blotch = scale.rough(t.p, .06, 4)
    t.lay("grime", m["strength"] * (.35 + .6 * blotch))
    t.lay("oil", .55 * np.exp(-np.maximum(np.abs(x) - .275, 0) / .05) * (y < Y(340)))
    t.lay("bare", .10 * smoothstep(scale(t.p + 5, .09), .6, .85))
    tip = np.where(y > Y(500), smoothstep(-x, .72, .90), 0)
    t.lay("soot", .85 * tip * (.55 + .6 * blotch))
    rng = np.random.default_rng(m["seed"])
    for i in t.scatter(rng, 60, (z < .055) * 1.0):
        t.stroke(i, BACK, rng.uniform(.03, .15), rng.uniform(.004, .008), "bare", rng.uniform(.15, .5))


def paint_sheet_metal(t, rims):
    """Bare aluminum: rivets at its edges, boot scuffs, grime in the corners, the track's dirt below."""
    m = METAL
    x, y, z = t.p.T.astype(np.float32)
    a = A(y)
    stain = Noise(m["seed"])
    blotch, fine = stain.rough(t.p, .20, 5), stain.rough(t.p + 4, .03, 3)
    t.lay("grime", m["stain"] * (.2 + 1.3 * blotch))
    t.v *= 1 + .07 * (stain(t.p, (.25, .006, .25)) - .5) * 2             # the way it was rolled
    t.lay("grime", m["nook"] * np.clip(t.nook * 1.2, 0, 1) * (.55 + .6 * fine))
    # outside the cabin: the engine bay's oily heat, the wheel wells, and the floor from below
    bay = ((a < FIREWALL_A + .5) & (t.n[:, 1] < -.5) | (a < FIREWALL_A - 2)) * 1.0
    under = ((z < FLOOR_Z + .004) & (t.n[:, 2] < -.5)) * 1.0
    t.lay("grime", bay * .45 * (.2 + blotch))
    lines = stain(t.p + 9, (.014, .5, .014))
    t.lay("grime", under * m["under"] * (.45 + .7 * blotch))
    t.lay("rubber", under * .5 * smoothstep(lines, .52, .85))
    # boots: by the pedals and where the driver steps in, over the floor in the driver's half
    floor = (t.n[:, 2] > .7) & (z < FLOOR_Z + .02)
    step = np.exp(-((x - .37) / .19) ** 2 - ((a - 412) * U / .17) ** 2) + .7 * np.exp(
        -((x - .72) / .12) ** 2 - ((a - 470) * U / .28) ** 2)
    t.lay("grime", floor * m["boots"] * step * (.35 + .9 * fine))
    edges = [i for i in range(len(rims.part)) if rims.role[i] == "sheet_metal"]
    fasteners(t, rims.along(edges, RIVET["spacing"], RIVET["inset"]), RIVET | {"seed": m["seed"]})
    rng = np.random.default_rng(m["seed"])
    for i in t.scatter(rng, m["scuffs"], floor * (step + .10)):
        t.stroke(i, np.array([rng.normal(0, .8), 1, 0]), rng.uniform(.03, .10), rng.uniform(.006, .018), *(
            ("rubber", rng.uniform(.15, .5)) if rng.random() < .75 else ("bare", rng.uniform(.3, .6))))
    for i in t.scatter(rng, 90, under + 1e-9):
        t.stroke(i, BACK, rng.uniform(.08, .40), rng.uniform(.004, .009), "bare", rng.uniform(.10, .45))


def paint_cage(t, rims):
    """Painted tube, rubbed through where the driver climbs over it, dirty in the joints."""
    m = CAGE
    x, y, z = t.p.T.astype(np.float32)
    a = A(y)
    wear = Noise(m["seed"])
    blotch, fine = wear.rough(t.p, .16, 4), wear.rough(t.p + 3, .02, 3)
    t.lay("grime", .13 * (.2 + 1.2 * blotch) + .22 * (1 - smoothstep(z, .15, .40)))
    t.lay("grime", m["nook"] * np.clip(t.nook * 1.2, 0, 1) * (.4 + .8 * fine))
    climb = np.exp(-((a - 508) * U / .36) ** 2) * (x > .60) * smoothstep(z, .40, .62) * (z < .70) + .5 * (
        x > .4) * (z > .95) * np.exp(-((a - 520) * U / .22) ** 2)
    t.lay("oil", m["wear"] * climb * smoothstep(fine, .38, .66))
    rng = np.random.default_rng(m["seed"])
    for i in t.scatter(rng, m["scuffs"], climb + .012):
        t.stroke(i, BACK + rng.normal(0, .5, 3), rng.uniform(.012, .07), rng.uniform(.004, .007), *(
            ("oil", rng.uniform(.3, .8)) if rng.random() < .7 else ("bare", rng.uniform(.4, .8))))


def paint_cloth(t, rims):
    """The seat, the belts and the net: stitched, creased and dusty, paler where they are rubbed."""
    m = CLOTH
    x, y, z = t.p.T.astype(np.float32)
    rub = Noise(m["seed"])
    blotch, fine = rub.rough(t.p, .09, 4), rub.rough(t.p + 2, .011, 2)
    pad, belts, net = (t.role == k for k in ("seat_pad", "belt", "net_webbing"))
    t.lay("dust", (pad * m["dust"] + net * m["dust"] * 1.1 + belts * .10) * (.15 + 1.1 * blotch))
    t.v *= 1 + (fine - .5) * m["weave"] * np.where(pad, 1.1, 1.0)
    # the pad's panels are sewn across every hand's breadth, and pucker at the seams
    back = np.abs(t.n[:, 1]) > np.abs(t.n[:, 2])
    run = np.where(back, z, y)
    gap = np.abs((run / .095 + .25) % 1 - .5) * .095
    t.lay("soot", pad * m["stitch"] * (1 - smoothstep(gap, .0020, .0042)))
    t.v *= 1 + pad * .30 * np.exp(-((gap - .011) / .006) ** 2)
    t.lay("dust", pad * m["wear"] * .5 * smoothstep(np.abs(x - DRIVER_X), .10, .17) * smoothstep(blotch, .35, .65))
    # webbing: fine ribs along it, and a row of stitches in from each edge
    long, across, wide = t.along, t.across, np.where(belts, .050, np.where(np.abs(t.n[:, 1]) > .9, .02, .025))
    known = (long >= 0) & (belts | net)
    broad = across % (wide + .003)
    t.v *= 1 + known * m["weave"] * .8 * np.sin(2 * math.pi * long / .0085)
    sewn = np.minimum(np.abs(broad - .006), np.abs(broad - wide + .006))
    t.lay("soot", known * belts * .45 * (1 - smoothstep(sewn, .0010, .0030)) * smoothstep(np.abs((long / .012) % 1 - .5), .1, .25))
    t.lay("grime", belts * .30 * smoothstep(blotch, .45, .75))


def paint_cabin(t, rims):
    """What the driver sees and holds."""
    m = CABIN
    x, y, z = t.p.T.astype(np.float32)
    use = Noise(m["seed"])
    blotch, fine = use.rough(t.p, .11, 4), use.rough(t.p + 2, .016, 3)
    dark = t.light < .1
    t.lay("dust", np.where(dark, m["dust"], .16) * (.15 + blotch) * (.35 + .9 * np.clip(t.n[:, 2], 0, 1)))
    t.lay("oil", m["nook"] * np.clip(t.nook * 1.2, 0, 1) * (.4 + .6 * fine))
    t.lay("oil", ~dark * .35 * smoothstep(blotch, .45, .75))
    # the wheel's grip, polished and gritty at ten and two
    grip = t.role == "steering_wheel"
    c = at(*WHEEL_CENTER)
    held = np.exp(-(((z - c[2] - .055) / .060) ** 2)) * smoothstep(np.abs(x - DRIVER_X), .10, .15)
    t.lay("dust", grip * m["wear"] * held * (.4 + fine))
    t.v *= 1 + grip * .22 * (use(t.p, .007) - .5) * 2
    t.lay("bare", .035 * (1 - smoothstep(t.edge, 1.4, 3.0)) * smoothstep(fine, .4, .65))
    rng = np.random.default_rng(m["seed"])
    for i in t.scatter(rng, 90, (t.role == "pedal") * 3.0 + (t.role == "steering_hub") * 1 + (t.role == "fire_bottle") * .5):
        t.stroke(i, rng.normal(0, 1, 3), rng.uniform(.010, .035), .005, *(
            ("oil", rng.uniform(.3, .8)) if rng.random() < .6 else ("bare", rng.uniform(.3, .7))))


PAINTERS = {
    paint_panels: ("body", "valance", "rocker", "headlight", "taillight", "grille_panel"),
    paint_glass: ("glass",),
    paint_spoiler: ("spoiler_blade", "spoiler_mount", "fuel_filler"),
    paint_tires: ("tire",),
    paint_rims: ("wheel", "hub"),
    paint_brakes: ("brake_rotor", "brake_caliper"),
    paint_gear: ("chassis", "suspension", "spring", "drivetrain", "fuel_cell", "engine", "duct", "grille_bar"),
    paint_radiator: ("radiator",),
    paint_pipes: ("exhaust",),
    paint_sheet_metal: ("sheet_metal",),
    paint_cage: ("cage", "cage_padding"),
    paint_cloth: ("seat_pad", "belt", "net_webbing"),
    paint_cabin: ("dash", "seat_shell", "steering_wheel", "steering_hub", "pedal", "fire_bottle"),
}


def save_gray(path, rows):
    """An 8 bit grayscale PNG with nothing in it about color."""
    rows = rows.astype(np.uint8)
    left = np.hstack([np.zeros((len(rows), 1), np.uint8), rows[:, :-1]])
    over = np.vstack([np.zeros((1, rows.shape[1]), np.uint8), rows[:-1]])
    corner = np.hstack([np.zeros((len(rows), 1), np.uint8), over[:, :-1]])
    a, b, c = (q.astype(np.int16) for q in (left, over, corner))
    pa, pb, pc = np.abs(b - c), np.abs(a - c), np.abs(a + b - 2 * c)
    paeth = np.where((pa <= pb) & (pa <= pc), a, np.where(pb <= pc, b, c)).astype(np.uint8)
    tries = [rows, rows - left, rows - over, rows - ((a + b) // 2).astype(np.uint8), rows - paeth]
    cost = np.stack([np.abs(q.astype(np.int8).astype(np.int16)).sum(1, dtype=np.int64) for q in tries])
    pick = cost.argmin(0)
    data = b"".join(bytes([k]) + tries[k][i].tobytes() for i, k in enumerate(pick))
    chunk = lambda kind, body: struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    head = struct.pack(">IIBBBBB", rows.shape[1], rows.shape[0], 8, 0, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(data, 9))
                     + chunk(b"IEND", b""))


def paint_detail(skins):
    """Unrolls the finished car onto a second UV set, and paints its marks on DETAIL_FILE."""
    s = Faces(skins)
    unrolled(s)
    s.strip = s.uv / DETAIL_DENSITY                 # along and across, on the parts that unroll into strips
    width, height = packed(s)
    spot = 0
    for whole, ob in skins:
        n = sum(len(f) for f in whole.f)
        uv = s.uv[spot:spot + n] / (width, height)
        ob.data.uv_layers.new(name="detail").uv.foreach_set("vector", np.stack([uv[:, 0], 1 - uv[:, 1]], 1).astype(np.float32).ravel())
        ob.data.uv_layers.active_index = 0
        spot += n
    index = covered(s, width, height)
    rims = Rims(s)
    edge = rims.distance(s, index, np.nonzero(rims.beside == "")[0])
    seam = rims.distance(s, index, [i for i in np.nonzero(rims.beside != "")[0] if rims.beside[i] != "color"
                                    and {rims.part[i], rims.beside[i]} not in DECK_SEAMS])
    border = rims.distance(s, index, rims.colors, 6)
    nook, weight, cell = nooks(s, index, width, height)

    linear = lambda c: c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4
    bright = {k: float(np.dot([linear(int(c[i:i + 2], 16) / 255) for i in (1, 3, 5)], (.2126, .7152, .0722)))
              for k, c in SCHEMES[SCHEME].items()}
    light = np.array([bright[c] for c in s.color], np.float32)
    flat = np.array([f is not None for f in s.flat])
    image = np.full((height, width), 128, np.uint8)
    ink = np.zeros(len(s.tri) + 1, np.int8)         # which painter each triangle is for
    names = {r: k + 1 for k, roles in enumerate(PAINTERS.values()) for r in roles}
    ink[:-1] = [names[s.role[f]] if s.island[f] >= 0 else 0 for f in s.tri_face]
    where = ink[index]
    for k, painter in enumerate(PAINTERS):
        rows, cols = np.nonzero(where == k + 1)
        t = index[rows, cols]
        face = s.tri_face[t]
        p, n, strip = on_surface(s, t, cols + .5, rows + .5)
        strip = np.where(flat[face][:, None], strip, -1)
        gr, gc = np.minimum(rows // cell, nook.shape[0] - 1), np.minimum(cols // cell, nook.shape[1] - 1)
        fields = dict(edge=edge[rows, cols], seam=seam[rows, cols], nook=smooth_grid(nook, weight, rows, cols, cell),
                      along=strip[:, 0].astype(np.float32), across=strip[:, 1].astype(np.float32), role=s.role[face])
        skin = Skin(p, n, light[face], fields)
        painter(skin, rims)
        v = np.maximum(skin.v, 0)
        # what lightens a dark color would light the pale one beside it, where they share a texel
        v = 1 + (v - 1) * np.where(v > 1, smoothstep(border[rows, cols], 1.0, 4.0), 1)
        v = np.where(v > 1.4, 1.4 + .6 * np.tanh((v - 1.4) / .6), v)      # ease into the most it can brighten
        image[rows, cols] = np.clip(np.rint(v * 127.5), 0, 255)
        print(f"{painter.__name__:20s}{len(p):9d} texels, {np.percentile(v, 1):.2f} to {np.percentile(v, 99):.2f}")
    # along the livery's edges both colors take the darker amount, or the pale one shows a bright rim
    least = image.copy()
    for i, j in itertools.product((-1, 0, 1), repeat=2):
        least = np.minimum(least, np.roll(image, (i, j), (0, 1)))
    image = np.where(border < 1.6, least, image)
    save_gray(Path(__file__).resolve().parent / DETAIL_FILE, image)


def smooth_grid(value, weight, rows, cols, cell):
    """A grid of cells read between their centers, from those that have a value."""
    y, x = (rows + .5) / cell - .5, (cols + .5) / cell - .5
    i, j = np.floor(y).astype(int), np.floor(x).astype(int)
    total, share = np.zeros(len(y)), np.zeros(len(y))
    for a in (0, 1):
        for b in (0, 1):
            r, c = np.clip(i + a, 0, value.shape[0] - 1), np.clip(j + b, 0, value.shape[1] - 1)
            w = np.abs(1 - a - (y - i)) * np.abs(1 - b - (x - j)) * (weight[r, c] > 0) + 1e-9
            total += w * value[r, c]
            share += w
    return (total / share).astype(np.float32)


# ------------------------------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blend", type=Path, help="also save the built scene here")
    args = ap.parse_args()
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.context.preferences.filepaths.save_version = 0

    hole = build_greenhouse()
    build_body(hole)
    build_spoiler()
    build_hood_pins()
    for name, side, a, front in (("FL", 1, FRONT_AXLE_A, True), ("FR", -1, FRONT_AXLE_A, True),
                                 ("RL", 1, REAR_AXLE_A, False), ("RR", -1, REAR_AXLE_A, False)):
        build_wheel(name, side, a)
        build_brake(name, side, a, front)
    build_chassis()
    build_suspension()
    build_driveline()
    build_cage()
    build_sheet_metal()
    build_dash(hole)
    build_steering()
    build_controls()
    build_seat()
    build_window_net()

    paint_livery()
    for name in PARTS:
        if name.startswith("Body_"):
            thin_backs(PARTS[name])
    palette_material()
    names, skins = rig()
    paint_detail(skins)
    total = 0
    for ob in bpy.context.scene.objects:
        if ob.type == "MESH":
            tris = sum(len(p.vertices) - 2 for p in ob.data.polygons)
            total += tris
            print(f"{ob.name:28s}{tris:7d}")
    print(f"{'triangles':28s}{total:7d}")
    out = Path(__file__).resolve().parent / "model.glb"
    bpy.ops.export_scene.gltf(filepath=str(out), export_format="GLB", export_yup=True, export_extras=True,
                              export_materials="EXPORT", export_texcoords=True, export_image_format="AUTO",
                              export_animations=True, export_animation_mode="ACTIONS",
                              export_optimize_animation_size=True,
                              export_optimize_animation_keep_anim_armature=False,
                              export_skins=True, export_influence_nb=4, export_def_bones=False,
                              export_rest_position_armature=True)
    if args.blend:
        for name, parts in names.items():        # what the "part" of each face counts through
            bpy.data.objects[name]["parts"] = parts
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))


if __name__ == "__main__":
    sys.exit(main())
