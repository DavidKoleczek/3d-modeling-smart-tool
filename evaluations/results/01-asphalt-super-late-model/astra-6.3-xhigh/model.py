# /// script
# requires-python = "==3.13.*"
# dependencies = ["bpy==5.2.*"]
# ///
"""Full-size short track Super Late Model. X across, -Y forward, Z up.
Measurements in metres. Reference envelope: ABC NextGen side and plan views,
Slinger 2024 Super Late Model rules p.26, and Five Star ABC NextGen catalog.
"""
import argparse
import json
import math
import struct
import zlib
from functools import lru_cache
from collections import defaultdict
from math import pi, tau, sin, cos, sqrt
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector as V, Matrix
from mathutils.kdtree import KDTree
from mathutils.geometry import delaunay_2d_cdt, barycentric_transform

HERE = Path(__file__).resolve().parent

# One sample per pixel in a ~2.45 m wide close-up at 1024 pixels.
# Distances in metres unless suffixed TX. Contrasts in linear 8-bit detail
# units relative to 128. Only stochastic marks need seeds.
DETAIL_FILE = 'model-detail.png'
TEXELS_PER_M = 416
GUTTER_TX = 7
SEAM_TX, SEAM_DEPTH, EDGE_LIGHT, JOIN_SHADOW = 2.8, 104, 74, 42
RIVET_RADIUS, RIVET_STEP, RIVET_LIGHT = .0075, .132, 119
PIN_RADIUS, CLIP_TX, PIN_LIGHT = .030, 2.8, 120
MESH_PITCH, MESH_TX, MESH_LIGHT = .023, 2.5, 107
LENS_PITCH, LENS_DEPTH = .014, 47
FILM_SEED, FILM_SCALE, FILM_FINE, FILM_STRENGTH = 1287, .112, .018, 28
GRIT_SEED, GRIT_SPACING, GRIT_RADIUS, GRIT_DEPTH = 435, .030, .0057, 115
MARBLE_SEED, MARBLE_SPACING, MARBLE_RADIUS, MARBLE_DEPTH = 711, .116, .012, 122
SPRAY_SEED, SPRAY_LENGTH, SPRAY_HEIGHT, SPRAY_STRENGTH = 8134, .505, .243, 55
SOOT_SEED, SOOT_LENGTH, SOOT_WIDTH, SOOT_DEPTH = 25, .34, .066, 107
RUB_SEED, RUB_RADIUS, RUB_BAND, RUB_STRENGTH = 3502, .264, .059, 82
SCUFF_SEED, SCUFF_LENGTH, SCUFF_TX, SCUFF_LIGHT = 3019, .088, 2.7, 82
GLASS_SEED, GLASS_SPACING, GLASS_DUST = 145, .069, 54
SLICK_SEED, SLICK_GRAIN, SLICK_TX, SLICK_CONTRAST = 5280, .057, 2.6, 67
BEAD_TX, BEAD_LIGHT, MOLD_HEIGHT, MOLD_LIGHT = 2.6, 74, .041, 105
CHALK_SEED, CHALK_WIDTH, CHALK_LIGHT = 947, .012, 121
BRAKE_SEED, BRAKE_SCALE, BRAKE_DUST = 293, .036, 69
WEB_SEED, WEB_TX, WEB_DEPTH = 167, 2.3, 57
GRIP_SEED, GRIP_SCALE, GRIP_LIGHT = 810, .019, 50
DIAL_TX, DIAL_DEPTH = 2.1, 114

# Keep track of the underlying panel through cutting, joining and rigging.
# These temporary polygon IDs are removed after the second unwrap.
SURFACES = [None]

# Left to right in the palette. Rows are in glTF order, starting at the top.
ROLES = ('Petrol', 'Jade', 'Mint', 'Number', 'Lettering', 'Glass', 'Carbon',
         'Rubber', 'Recess', 'Gunmetal', 'Alloy', 'Brass', 'Signal red', 'Lens')
CHATGPT_01 = {
    'Petrol':'#091927', 'Jade':'#00AF88', 'Mint':'#56FFCE',
    'Number':'#E3FF38', 'Lettering':'#F6FBFF', 'Glass':'#334E64',
    'Carbon':'#232F3B', 'Rubber':'#1B1D23', 'Recess':'#070B11',
    'Gunmetal':'#536372', 'Alloy':'#AEBFC8', 'Brass':'#FFAC39',
    'Signal red':'#F12939', 'Lens':'#D2F3FF',
}
SCHEMES = {'ChatGPT 01': CHATGPT_01}
DEFAULT_SCHEME = 'ChatGPT 01'

INCH = .0254
WHEELBASE = 105 * INCH
FRONT, REAR = -WHEELBASE / 2, WHEELBASE / 2
TRACK = 65.5 * INCH
TIRE_RADIUS, TIRE_WIDTH = .339, .290
RIM_RADIUS = 7.5 * INCH
ARCH = .393
CROWN = 47 * INCH
SILL = 33 * INCH
MAX_HALF_WIDTH = 39.75 * INCH
SPLITTER_Z = .034
COWL, BACKLIGHT = -.595, 1.948
ROOF_F, ROOF_R = .027, 1.11
POST, POST_END = .664, .813
SPOILER_BASE, SPOILER_WIDTH, SPOILER_H = REAR + 1.098, 64.5 * INCH, 6.5 * INCH
SEAT_X = -.365
CAGE_RADIUS = .022
PIPE_EXIT = .567
NET_BOTTOM, NET_TOP = .836, 1.080
NET_STRAP = .0254
NET_LOW_X, NET_HIGH_X = .802, .663
HUB_Z = TIRE_RADIUS-.006
KINGPIN = .682
COLUMN = V((0,1,.386)).normalized()
HANDWHEEL = V((-SEAT_X,-.093,.642))
GAUGES = [(0,.031,.063),(-.117,.034,.038),(-.208,.034,.038),
          (.119,.034,.038),(.206,.034,.038)]
ROOF_W = .683
ROOF_SAMPLES = [0,.125,.25,.375,.5,.625,.75,.83,.87,.89,.904,.915,.92,.936,.947,.95,.972,.986,1]
X, Y, Z = V((1,0,0)), V((0,1,0)), V((0,0,1))
SIDES = (-1,1)
side_name = {-1:'Left',1:'Right'}
# Section tables and cockpit layouts use transverse offsets measured positive
# towards the right seat. Blender -Y forward makes driver-left world +X.


def mix(a,b,f):
    return a*(1-f)+b*f


def steps(n):
    return [i/n for i in range(n+1)]


def curve(y, knots):
    """Slope-limited cubic through the body stations."""
    if y <= knots[0][0]:
        return knots[0][1]
    if y >= knots[-1][0]:
        return knots[-1][1]
    def slope(i):
        return (knots[i+1][1]-knots[i][1])/(knots[i+1][0]-knots[i][0])
    def tangent(i):
        if i == 0 or i == len(knots)-1:
            return slope(max(0,i-1))
        a,b = slope(i-1),slope(i)
        return 2*a*b/(a+b) if a*b>0 else 0
    i = next(j for j in range(len(knots)-1) if y <= knots[j+1][0])
    x,a = knots[i]
    dx = knots[i+1][0]-x
    t = (y-x)/dx
    return mix(a,knots[i+1][1],t*t*(3-2*t))+dx*t*(1-t)*mix(tangent(i),-tangent(i+1),t)


class Part:
    """One named component, with indexed per-face roles available in the blend.
    Coordinates shared within a smoothing group are welded.
    """
    def __init__(self,name,role):
        self.name,self.role = name,role
        self.verts,self.faces,self.info,self.ids = [],[],[],{}
        self.surfaces = []
        self.s = 1

    def face(self,pts,role=None,group='',reverse=False,zone=None):
        ids = []
        for x,y,z in pts:
            p = (round(-x*self.s,6),round(y,6),round(z,6))
            key = (p,group)
            if key not in self.ids:
                self.ids[key] = len(self.verts)
                self.verts.append(p)
            i = self.ids[key]
            if i not in ids:
                ids.append(i)
        if len(ids)<3:
            return
        if reverse != (self.s>0):
            ids.reverse()
        self.faces.append(ids)
        self.info.append((role or self.role,bool(group)))
        if self.name=='Pillars and window frame' and (role or self.role)=='Body':
            zone='pillar'
        if self.name=='Quarter windows':
            zone='quarter'
        if zone not in SURFACES:
            SURFACES.append(zone)
        self.surfaces.append(SURFACES.index(zone))

    def grid(self,rows,role=None,group='skin',reverse=False,loop=False,zone=None):
        for j,(a,b) in enumerate(zip(rows,rows[1:])):
            for i in range(len(a) if loop else len(a)-1):
                k = (i+1)%len(a)
                r = role(i,j) if callable(role) else role
                if r is not False:
                    self.face([a[i],a[k],b[k],b[i]],r,group,reverse,
                              zone(i,j) if callable(zone) else zone)

    def lining(self,offset,role='Inner skin'):
        # Offset the inner skin towards the cockpit. Useful for the inside view
        # in glTF viewers that cull the backs of the exterior panels.
        self.s=1
        for face,(label,smooth) in list(zip(self.faces,self.info)):
            if label in ('Window return','Glazing seal','Trim'):
                continue
            self.face([V(self.verts[i])+offset(V(self.verts[i])) for i in face],
                      role,'liner' if smooth else '',True)

    def finish(self):
        me = bpy.data.meshes.new(self.name)
        me.from_pydata(self.verts,[],self.faces)
        me.update()
        roles = list(dict.fromkeys(r for r,_ in self.info))
        index = me.attributes.new('face_role','INT','FACE')
        for i,(r,smooth) in enumerate(self.info):
            index.data[i].value = roles.index(r)
            me.polygons[i].use_smooth = smooth
        if any(self.surfaces):
            layer=me.attributes.new('paint_surface','INT','FACE')
            layer.data.foreach_set('value',self.surfaces)
        ob = bpy.data.objects.new(self.name,me)
        bpy.context.collection.objects.link(ob)
        ob['roles'] = json.dumps(roles)
        return ob

    def plate(self,outline,delta,role=None):
        a = list(map(V,outline))
        d = V(delta)
        normal = sum((v.cross(w) for v,w in zip(a,a[1:]+a[:1])),V())
        if normal.dot(d)<0:
            a.reverse()
        b = [p+d for p in a]
        self.grid([a,b],role,'',loop=True)
        self.face(a,role,reverse=True)
        self.face(b,role)

    def box(self,center,size,role=None,axes=(X,Y,Z),bevel=0):
        c = V(center)
        u,v,w = [V(axis).normalized()*length/2 for axis,length in zip(axes,size)]
        if not bevel:
            self.plate([c+u*i+v*j-w for i,j in [(-1,-1),(1,-1),(1,1),(-1,1)]],2*w,role)
            return
        # A cut on each edge and a triangular facet at each corner.
        vec = [u,v,w]
        inner = [a-a.normalized()*min(a.length*.8,bevel) for a in vec]
        def surface(pp):
            self.face([c+p for p in pp],role,reverse=(pp[1]-pp[0]).cross(pp[2]-pp[0]).dot(pp[0])<0)
        for i in range(3):
            j,k = (i+1)%3,(i+2)%3
            for s in SIDES:
                surface([vec[i]*s+inner[j]*l+inner[k]*m for l,m in [(-1,-1),(1,-1),(1,1),(-1,1)]])
                for t in SIDES:
                    a,b = vec[i]*s+inner[j]*t,inner[i]*s+vec[j]*t
                    surface([a-inner[k],b-inner[k],b+inner[k],a+inner[k]])
                    if i == 0:
                        for h in SIDES:
                            surface([a+inner[k]*h,b+inner[k]*h,inner[i]*s+inner[j]*t+vec[k]*h])

    def cushion(self,center,size,radius,role=None,axes=(X,Y,Z)):
        # Rolling-ball corners and straight runs along a padded extrusion.
        c=V(center)
        u,v,w=[V(ax).normalized() for ax in axes]
        a,b,h=[l/2-radius for l in size]
        rr=[]
        for side in SIDES:
            for k in range(4):
                phi = pi*(k/3-(1 if side<0 else 0))/2
                row=[]
                for i,(sx,sy) in enumerate([(1,1),(-1,1),(-1,-1),(1,-1)]):
                    for j in range(4):
                        angle = (i+j/3)*pi/2
                        row.append(c+u*(sx*a+radius*cos(phi)*cos(angle))
                                   +v*(sy*b+radius*cos(phi)*sin(angle))
                                   +w*(h*side+radius*sin(phi)))
                rr.append(row)
        self.grid(rr,role,'cushion',loop=True)
        self.face(rr[0][::4],role,'cushion',True)
        self.face(rr[-1][::4],role,'cushion')

    def beam(self,a,b,width,height=None,role=None,up=Z,bevel=0):
        a,b = V(a),V(b)
        d = (b-a).normalized()
        u = d.cross(up).normalized()
        if u.length < .1:
            u = d.cross(Y).normalized()
        self.box((a+b)/2,(width,(b-a).length,height or width),role,(u,d,u.cross(d)),bevel)

    def pipe(self,path,r,role=None,n=12,cap=True):
        path = list(map(V,path))
        rows = []
        for i,c in enumerate(path):
            d = ((path[min(i+1,len(path)-1)]-c).normalized()+(c-path[max(i-1,0)]).normalized()).normalized()
            if i == 0:
                u = d.orthogonal().normalized()
            v = d.cross(u).normalized()
            u = v.cross(d)
            rows.append([c+r*(u*cos(tau*k/n)+v*sin(tau*k/n)) for k in range(n)])
        self.grid(rows,role,'pipe',loop=True)
        if cap:
            self.face(rows[0],role,reverse=True)
            self.face(rows[-1],role)

    def rod(self,a,b,r,role=None,n=12,cap=True):
        self.pipe([a,b],r,role,n,cap)

    def spin(self,center,axis,profile,role=None,n=32,group='lathe',u=None,zone=None):
        """Revolve (radius, axial location) from rear to front."""
        c,d = V(center),V(axis).normalized()
        u = d.orthogonal().normalized() if u is None else u.normalized()
        v = d.cross(u)
        rows = [[c+d*l+r*(u*cos(tau*i/n)+v*sin(tau*i/n)) for i in range(n)] for r,l in profile]
        self.grid(rows,role,group,loop=True,zone=zone)

    def hoop(self,center,axis,r,t,role=None,n=48,m=8):
        self.spin(center,axis,[(r+t*cos(tau*j/m),t*sin(tau*j/m)) for j in range(m+1)],role,n)


def shell_ring(part,perimeter,levels,shift,roles,reverse=False):
    """Moulded return and recess. Perimeter is counterclockwise from outside."""
    rim = list(map(V,perimeter))
    c = sum(rim,V())/len(rim)
    rings = [[mix(p,c,f)+V(shift)*depth for p in rim] for f,depth in levels]
    for a,b,role in zip(rings,rings[1:],roles):
        part.grid([a,b],role,'',reverse,True)
    return rings[-1]


# Skin sections. ARCH is the horizontal radius at the tangent to the vertical legs.
Y0, Y1 = -2.035, 2.325
HOOD_START = -1.83
FENDER_TOP = [(Y0,.590),(-1.92,.636),(HOOD_START,.672),(-1.64,.732),
              (FRONT,.788),(-1.065,.810),(COWL,SILL),(.27,SILL),
              (POST_END,SILL),(1.56,.866),(BACKLIGHT,.872),(Y1,.874)]
SHOULDER = [(Y0,.954),(-1.935,.977),(-1.744,.991),(FRONT,MAX_HALF_WIDTH-.014),
            (-.965,.984),(COWL,.951),(.10,.945),(.67,.951),(.956,.984),
            (REAR,MAX_HALF_WIDTH-.014),(1.77,.989),(2.04,.975),(Y1,.942)]
CENTERLINE = [(Y0,.586),(HOOD_START,.652),(FRONT,.732),(-1.02,.781),(COWL,.842)]
FRONT_BOTTOM = .067
SIDE_FOOT = .148
TAIL_FOOT = .383
AXLE_Z = .316
TREAD_CUT = .409


def belt(y):
    return curve(y,FENDER_TOP)


def base_width(y):
    return curve(y,[(COWL,.864),(POST_END,.850),(BACKLIGHT,.835)])


def sheet(y):
    return curve(y,SHOULDER)


def foot(y):
    if y < FRONT:
        return FRONT_BOTTOM
    if y < REAR:
        return SIDE_FOOT
    return curve(y,[(REAR+ARCH,.178),(2.04,.237),(Y1,.318)])


def wall(y,z):
    low,high = foot(y),belt(y)-.039
    f = max(0,(high-z)/max(.1,high-low))
    bow = curve(y,[(Y0,0),(-1.84,.009),(FRONT,.006),(-.96,.005),
                   (COWL,.016),(.50,.019),(.93,.007),(REAR,.008),(1.72,.012),(Y1,0)])
    character = curve(y,[(1.70,0),(1.91,.029),(2.2,.032),(Y1,0)])
    return (sheet(y)-bow*f**1.55+.009*sin(pi*f)*min(1,(y-Y0)*6,(Y1-y)*6)
            -character*max(0,1-abs(z-.449)/.14))


def shoulder_line(y):
    h,w,a = belt(y),sheet(y),base_width(y)
    # Compact shoulder down to the vertical return.
    return [(mix(a,w,f),y,h+dz) for f,dz in [
        (0,0),(.23,.002),(.56,.002),(.77,0),(.90,-.005),(.97,-.015),(1,-.039)]]


def nose_path(x):
    return curve(x,[(0,0),(.31,.011),(.54,.042),(.68,.091),
                    (.8,.159),(.88,.23),(.928,.305),(.954,.384)])


def forebody(p):
    # Curved transverse rows wrap around the two front corners. Each recessed
    # portion has its own perimeter, reveal, and face roles.
    half = .954
    def front(x,z,relief=0):
        sweep = nose_path(x)
        drift = curve(z,[(.067,-.062),(.114,-.047),(.308,.012),(.354,0),
                         (.4,.014),(.50,.038),(.566,.079)])
        return (x,Y0-.384+sweep+(drift+relief)*(1-(x/half)**5),z)

    # Rows 2 to 4 surround the lower radiator and the brake air scoops.
    # Rows 7 to 9 form the upper mouth and the swept lamp graphics.
    def band(z,rad,duct1,duct2,rake=0,relief=0):
        xs = [0,.145,.285,.38,rad-.034,rad,duct1,duct1+.033,
              mix(duct1,duct2,.59),duct2-.029,duct2,.905,.938,half]
        return [front(x,z+rake*max(0,(x-.53)/.424)**1.35,relief) for x in xs]
    rows = [
        band(FRONT_BOTTOM,.622,.68,.834),
        band(.101,.616,.679,.834,0,-.006),
        band(.129,.605,.677,.816,.004),
        band(.218,.562,.647,.84,.005),
        band(.313,.510,.60,.861,-.008),
        band(.333,.5,.595,.862,-.006,-.006),
        band(.362,.485,.569,.864,-.003,-.012),
        band(.389,.48,.566,.845,.039,-.005),
        band(.439,.50,.547,.876,.057),
        band(.494,.461,.50,.884,.04),
        band(.519,.47,.50,.883,.032,.007)]
    def raised(j,i,dz):
        x,_,z = rows[j][i]
        rows[j][i] = front(x,z+dz)
    for j,i,dz in [(4,5,-.015),(4,6,-.016),(2,5,.008),(2,10,.006),
                   (4,10,-.012),(7,5,.016),(7,6,.009),(7,10,.026),
                   (9,5,-.006),(9,6,-.008),(9,9,.006),(9,10,.009)]:
        raised(j,i,dz)
    for j in (7,8,9):
        raised(j,3,-.008)
    apertures = [(0,5,2,4,.083,'Radiator screen'),(6,10,2,4,.057,'Brake duct'),
                 (0,5,7,9,.026,'Grille'),(6,10,7,9,.010,'Headlamp')]
    def skin(i,j):
        for l,h,b,t,depth,role in apertures:
            if l<=i<h and b<=j<t:
                return False
        return 'Air dam' if j==0 else 'Body'
    p.grid(rows,skin,'nose',zone='nose')
    for l,h,b,t,depth,role in apertures:
        # Inner panels map to the same grid as the openings.
        outer = [[V(v) for v in row[l:h+1]] for row in rows[b:t+1]]
        ctr = sum((v for row in outer for v in row),V())/sum(map(len,outer))
        if not l:
            ctr.x = 0
        def border(g):
            return g[0]+[row[-1] for row in g[1:-1]]+g[-1][::-1]+([row[0] for row in g[-2:0:-1]] if l else [])
        def inset(f,d):
            return [[mix(v,ctr,f)+V((-.46*d if l else 0,d,0)) for v in row] for row in outer]
        last = outer
        for f,d,r in [(.045,.002,'Body'),(.089,depth*.62,'Intake return' if b==2 else 'Trim'),
                      (.115,depth,role+' border')]:
            cur = inset(f,d)
            p.grid([border(last),border(cur)],r,'',loop=bool(l))
            last = cur
        p.grid(last,lambda i,j: 'Lamp reflector' if l and b==7 and i==3 else role,role,
               zone=role if role!='Brake duct' else None)
        if b==2 and not l:
            for i in range(4):
                mid = [mix(row[i],row[i+1],.5)-Y*.007 for row in last]
                p.beam(mid[0],mid[-1],.012,.018,'Radiator guard',Y,.002)
    return rows


def hood_row(y):
    a = base_width(y)
    fade = min(1,(y-Y0)/.40,(COWL-y)/.22)
    h = curve(y,CENTERLINE)
    end = belt(y)
    return [(a*t,y-.168*taper(y)*(1-t*t),
             mix(h,end,t*t)+dz*fade) for t,dz in zip(
        [0,.16,.32,.45,.51,.54,.565,.695,.72,.747,.864,.947,1],
        [.01,.009,.006,.003,-.001,-.007,-.022,-.025,-.024,-.014,.002,.006,0])]


def taper(y):
    return max(0,min(1,(y+1.17)/(.575)))**1.6


def build_front(p,rows,ys):
    # Roll over the brow into the hood, keeping a smooth edge at the crown.
    lip = list(map(V,rows[-1]))
    dst = list(map(V,hood_row(HOOD_START)+shoulder_line(HOOD_START)[1:]))
    # Bunch just the last few samples at the outer edge of the rounded nose.
    corr = [0,1,2,3,4,5,6,7,7.39,7.73,8,9,10,11,11.55,12,12.47,12.81,13]
    def select(k):
        j = min(12,int(k))
        return mix(lip[j],lip[j+1],k-j)
    start = [select(k) for k in corr]
    patches = [start]
    for f in [.053,.15,.32,.53,.75]:
        at = mix(Y0,HOOD_START,f)
        rr = []
        for i,(a,b) in enumerate(zip(start,dst)):
            v = mix(a,b,f)
            v.z += (.020+.015*sin(pi*i/18))*sin(pi*f)**.85
            if i>=12:
                u = (i-12)/6
                v.x += (sheet(at)-mix(sheet(Y0),sheet(HOOD_START),f))*u
                v.z = mix(v.z,shoulder_line(at)[i-12][2],u**3)
            rr.append(v)
        patches.append(rr)
    patches.append(dst)
    p.grid(patches,'Body','nose',zone='hood')
    p.grid([hood_row(y) for y in ys if HOOD_START<=y<=COWL],'Body','nose',zone='hood')
    return [row[-1] for row in rows]+[row[-1] for row in patches[1:]]


def splitter(rows):
    p = Part('Wraparound front valance','Wear strip')
    for s in SIDES:
        p.s = s
        edge = [V(v) for v in rows[0]]
        edge += [V((wall(y,foot(y)),y,foot(y))) for y in [-1.95,-1.86,FRONT-ARCH]]
        rows2 = []
        for offset,z in [(-.045,.067),(.012,.076),(.028,.07),(.034,.059),(.034,.036),
                         (.03,SPLITTER_Z),(-.047,SPLITTER_Z),(-.045,.067)]:
            row = []
            for v in edge:
                direction = V((min(1,(v.x/.97)**3),-max(0,min(1,(-v.y-1.85)/.38)),0)).normalized()
                row.append((v.x+direction.x*offset*.603,v.y+direction.y*offset,z))
            rows2.append(row)
        p.grid(rows2,group='',reverse=True,zone=lambda i,j:'splitter' if 1<=j<=4 else None)
        p.face([row[-1] for row in rows2[:-1]])
    p.finish()


def containment_seat():
    p=Part('Containment seat','Seat shell')
    pad=Part('Bolsters and head restraint','Seat pads')
    belt=Part('Six point harness','Harness')
    c=SEAT_X
    # Swept shell with hip and rib support, shoulder wings and halo.
    profile=[(-.026,.303,.172,.017),(.016,.283,.185,.06),(.169,.214,.196,.122),
             (.321,.21,.199,.132),(.387,.241,.193,.114),(.427,.337,.180,.112),
             (.458,.444,.180,.107),(.490,.543,.195,.115),(.514,.61,.223,.113),
             (.535,.667,.240,.179),(.545,.709,.228,.161),(.562,.736,.159,.028),
             (.592,.80,.159,.068),(.598,.828,.170,.211),(.615,.905,.171,.231),
             (.613,.926,.166,.204),(.604,.951,.149,.114)]
    rr=[]
    for i,(y,z,w,d) in enumerate(profile):
        row=[]
        for t,f in [(-1,1),(-.943,.28),(-.823,.046),(-.62,0),(0,0),
                    (.62,0),(.823,.046),(.943,.28),(1,1)]:
            tilt=max(0,min(1,(z-.227)/.138)) if i>3 else 0
            row.append(V((c+w*t,y-f*d*tilt,z+f*d*(1-tilt))))
        rr.append(row)
    outside=[[v+V((.005*(i-4)/4,.004,-.004)) for i,v in enumerate(row)] for row in rr]
    p.grid(rr,group='bucket')
    p.grid(outside,group='seat exterior',reverse=True)
    for index in [0,-1]:
        p.grid([rr[index],outside[index]],group='',reverse=index==0)
        p.grid([[row[index] for row in rows] for rows in (rr,outside)],group='',reverse=index<0)
    pad.cushion((c,.152,.28),(.35,.416,.082),.035,'Seat cushion',(X,V((0,1,-.21)),V((0,.21,1))))
    pad.cushion((c,.42,.478),(.315,.093,.47),.039,'Back cushion',(X,V((0,1,-.31)),V((0,.31,1))))
    pad.cushion((c,.555,.862),(.265,.091,.202),.038)
    for s in SIDES:
        p.box((c+s*.164,.185,.201),(.028,.417,.06),'Seat bracket',bevel=.007)
        p.box((c+s*.209,.218,.308),(.02,.377,.19),bevel=.009)
        p.beam((c+s*.166,.308,.253),(c+s*.143,.541,.757),.022,.023,'Seat bracket')
        pad.cushion((c+s*.178,.179,.339),(.068,.381,.119),.031)
        pad.cushion((c+s*.157,.377,.469),(.056,.166,.246),.024,axes=(X,V((0,1,-.21)),V((0,.21,1))))
        pad.cushion((c+s*.214,.419,.660),(.077,.222,.135),.035)
        pad.cushion((c+s*.157,.453,.875),(.068,.255,.169),.032)
        # Belts pass over the shoulder shelf, drape down to the lap buckle.
        route=[(.095,.702,.651),(.094,.56,.753),(.094,.455,.734),(.101,.412,.706),
               (.106,.387,.61),(.108,.348,.50),(.092,.308,.404),(.023,.198,.342)]
        line=[V((c+s*x,y,z)) for x,y,z in route]
        web=[]
        for i,v in enumerate(line):
            d=line[min(len(line)-1,i+1)]-line[max(0,i-1)]
            normal=d.cross(X).normalized()*.0025
            web.append([v+X*k*.032+normal*h for k,h in [(1,1),(-1,1),(-1,-1),(1,-1)]])
        belt.grid(web,group='',loop=True)
        belt.beam(line[4],mix(line[4],line[5],.55),.076,.015,'Harness adjuster',Y,.004)
        for f in [.06,.43]:
            pnt=mix(line[4],line[5],f)-Y*.009
            belt.rod(pnt-X*.033,pnt+X*.033,.005,'Harness roller',8)
        belt.beam(mix(line[4],line[5],.13)-Y*.009,mix(line[5],line[6],.36)-Y*.018,.052,.005,up=Y)
        belt.beam((c+s*.193,.271,.288),(c,.192,.345),.06,.009,up=Z)
        belt.beam((c+s*.051,.095,.324),(c,.192,.345),.032,.006,up=Z)
    belt.rod((c,.193,.335),(c,.193,.366),.038,'Cam lock',24)
    belt.rod((c,.193,.366),(c,.193,.371),.026,'Latch plate',20)
    belt.box((c,.186,.375),(.017,.058,.012),'Buckle',bevel=.004)
    for part in (p,pad,belt):
        part.finish()


def chassis():
    rails=Part('Perimeter chassis','Frame')
    m=Part('V8 and powertrain','Engine')
    axle=Part('Quick change and suspension','Suspension')
    fixed=Part('Steering shaft','Steering shaft')
    prop=Part('Propeller shaft','Propshaft')
    for s in SIDES:
        rails.s=axle.s=s
        for a,b in [((.702,.824,.138),(.702,-.742,.138)),((.702,-.742,.138),(.505,-1.06,.249)),
                    ((.505,-1.06,.249),(.505,-1.854,.308)),((.702,.824,.138),(.52,1.06,.481)),
                    ((.52,1.06,.481),(.52,1.626,.482)),((.52,1.626,.482),(.537,2.23,.29))]:
            rails.beam(a,b,.076,.094,bevel=.006)
        rails.pipe([(.505,-1.84,.306),(.602,-2.10,.334),(.745,-2.181,.339)],.023)
        rails.pipe([(.537,2.193,.295),(.572,2.293,.481),(.759,2.378,.521)],.024)
        rails.rod((.07,.415,.129),(.685,.021,.129),.021)
        rails.rod((.685,.021,.129),(.127,-.31,.129),.021)
        rails.rod((.52,1.48,.482),(.28,1.56,.17),.023)
        rails.rod((.52,1.49,.482),(.52,2.217,.525),.022)
        rails.rod((.52,2.218,.525),(.532,2.215,.295),.023)
        rails.rod((.505,-1.76,.306),(.495,-1.975,.459),.021)
        rails.rod((.52,-1.78,.297),(.494,-1.291,.573),.019)
        # Lower and upper control arms and trailing links.
        for f in SIDES:
            for h in [.216,.452]:
                axle.rod((.452,FRONT+.24*f,h+.014),(.723,FRONT,h),.017,'Wishbone',n=10)
        axle.rod((.577,REAR,.276),(.563,.594,.15),.019,'Trailing link')
        axle.rod((.297,REAR,.386),(.274,.753,.192),.018,'Trailing link')
        # Boxed pickup points on the rear crossmember.
        rails.box((.274,.803,.185),(.076,.136,.106),'Trailing link mount',bevel=.009)
        rails.box((.565,.599,.143),(.086,.101,.063),'Trailing link mount',bevel=.007)
        rails.beam((.565,.599,.143),(.705,.599,.143),.059,.062,'Trailing link mount')
        axle.rod((KINGPIN,FRONT,.203),(KINGPIN,FRONT,.466),.034,'Upright')
        axle.rod((.47,FRONT-.159,.257),(.707,FRONT-.125,.258),.016,'Tie rod')
        axle.rod((.685,FRONT-.125,.257),(.686,FRONT,.254),.018,'Steering arm')
        for y in [FRONT,REAR]:
            a,b=V((.617,y,.262)),V((.475,y+.054,.608))
            axle.rod(a,b,.013,'Damper shaft')
            axle.rod(a,mix(a,b,.55),.029,'Damper body',n=16)
            direction=(b-a).normalized()
            u=direction.cross(Y).normalized()
            v=direction.cross(u)
            spring=[mix(a,b,.27+.62*t)+(u*cos(11*pi*t)+v*sin(11*pi*t))*.044 for t in steps(77)]
            axle.pipe(spring,.007,'Coil spring',7)
            for h in [.254,.908]:
                mid=mix(a,b,h)
                axle.rod(mid-direction*.009,mid+direction*.009,.053,'Spring perch',16)
            rails.rod(b,(.495,y,.31 if y==FRONT else .48),.028)
            axle.rod(a,(.57,y,.218 if y==FRONT else .333),.019,'Damper mount')
        # Sump and exhaust clear the frame rails.
        m.s=s
        m.box((.198,-1.245,.421),(.225,.554,.264),'Cylinder head',(V((.82,0,-.57)),Y,V((.57,0,.82))),.033)
        m.box((.288,-1.245,.517),(.194,.479,.104),'Valve cover',(V((.82,0,-.57)),Y,V((.57,0,.82))),.021)
        for i in range(4):
            y=-1.432+i*.108
            m.pipe([(.291,y,.395),(.371,y,.355),(.389,y+.029,.246),(.365,y+.073,.174),
                    (.30+i*.033,-.829,.152)],.027,'Headers',10)
        m.pipe([(.346,-.861,.156),(.316,-.698,.146),(.303,-.476,.121),(.286,-.082,.119),
                (.286,.27,.119),(.31,.374,.116),(.38,.456,.112)],.043,'Exhaust',16)
        m.rod((.286,-.043,.125),(.286,.313,.125),.062,'Muffler',16)
        m.rod((.286,.297,.125),(.286,.311,.125),.065,'Exhaust band',20)
        m.rod((.286,-.041,.125),(.286,-.027,.125),.065,'Exhaust band',20)
    m.s=rails.s=axle.s=1
    for y,z,l in [(-1.76,.286,.508),(-.679,.142,.702),(.852,.14,.7),(2.161,.275,.539)]:
        rails.beam((-l,y,z),(l,y,z),.073,.077,bevel=.006)
    rails.pipe([(-.814,-2.132,.338),(-.695,-2.221,.34),(-.44,-2.301,.342),(0,-2.33,.342),
                (.44,-2.301,.342),(.695,-2.221,.34),(.814,-2.132,.338)],.023)
    rails.pipe([(-.833,2.31,.519),(-.746,2.385,.521),(-.56,2.436,.522),
                (.56,2.436,.522),(.746,2.385,.521),(.833,2.31,.519)],.025)
    m.box((0,-1.982,.355),(1.05,.071,.433),'Radiator',bevel=.018)
    m.rod((0,-1.956,.378),(0,-1.873,.378),.187,'Fan shroud',32)
    m.pipe([(.378,-1.966,.49),(.376,-1.871,.507),(.349,-1.809,.515),(.305,-1.778,.519),
            (.086,-1.734,.53),(.038,-1.693,.53),(.031,-1.47,.531)],.032,'Upper hose')
    m.pipe([(-.425,-1.96,.225),(-.406,-1.804,.208),(-.335,-1.75,.198),(-.174,-1.675,.261),
            (-.149,-1.495,.27)],.036,'Lower hose')
    for x,h,r in [(0,.29,.095),(0,.427,.072),(-.239,.433,.05),(.214,.317,.044)]:
        m.rod((x,-1.515,h),(x,-1.622,h),r,'Accessory',24)
        m.rod((x,-1.618,h),(x,-1.66,h),r*.87,'Pulley',24)
        m.rod((x,-1.658,h),(x,-1.675,h),r*.31,'Pulley boss',16)
    for x1,z1,x2,z2 in [(-.258,.398,-.035,.212),(-.004,.21,.217,.28),(.233,.349,.034,.481),
                         (0,.489,-.247,.475)]:
        m.beam((x1,-1.641,z1),(x2,-1.641,z2),.028,.007,'Drive belt',Y)
    m.box((0,-1.235,.346),(.393,.621,.394),'Block',bevel=.047)
    m.box((0,-1.228,.17),(.299,.441,.142),'Oil pan',bevel=.024)
    m.box((0,-1.255,.526),(.233,.387,.102),'Intake manifold',bevel=.031)
    m.box((0,-1.255,.596),(.182,.173,.078),'Carburetor',bevel=.014)
    m.spin((0,-1.255,.576),Z,[(0,0),(.187,0),(.194,.004),(.194,.014),(.182,.017),
           (.182,.092),(.19,.095),(.191,.103),(.181,.111),(.041,.124),(0,.124)],
           lambda i,j:'Air filter' if j==4 else 'Air cleaner',40)
    m.spin((0,-.955,.305),Y,[(.174,0),(.18,.09),(.121,.19),(.11,.329),(.098,.47),(.05,.575)],
           'Transmission',18)
    prop.rod((0,-.397,.305),(0,REAR,.319),.043,'Propshaft',20)
    axle.rod((-.755,REAR,.333),(.755,REAR,.333),.057,'Axle tubes',20)
    axle.rod((-.504,FRONT-.159,.257),(.504,FRONT-.159,.257),.031,'Steering rack',16)
    fixed.pipe([(-.365,-.683,.414),(-.397,-.813,.391),(-.433,-1.397,.316),(-.416,-1.492,.256)],
              .016,'Steering shaft')
    axle.spin((0,REAR,.333),Y,[(.053,-.207),(.087,-.18),(.125,-.126),(.169,-.062),
              (.175,.047),(.167,.093),(.139,.116),(.115,.191),(.119,.214),(0,.214)],'Differential',24)
    axle.rod((-.527,1.508,.42),(.606,1.495,.24),.018,'Panhard rod')
    m.box((0,1.853,.348),(.815,.489,.341),'Fuel cell',bevel=.036)
    for x in [-.28,.28]:
        rails.beam((x,1.564,.176),(x,2.142,.176),.055,.028,'Tank cradle')
        rails.beam((x,1.564,.165),(x,1.564,.51),.055,.027,'Tank cradle',Y)
        rails.beam((x,2.142,.165),(x,2.142,.297),.055,.027,'Tank cradle',Y)
    for part in (rails,m,axle,prop,fixed):
        part.finish()


def build():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bodywork()
    greenhouse()
    window_net()
    for s in SIDES:
        for y in [FRONT,REAR]:
            wheel(y,s)
    chassis()
    cockpit_tub()
    cage()
    containment_seat()
    controls()
    cut_livery()
    # Translate mesh data to leave every object in model space, origin centred
    # on the ground rectangle, even when a body overhang has been adjusted.
    obs=list(bpy.context.scene.objects)
    pts=[v.co for ob in obs for v in ob.data.vertices]
    off=V([-(min(p[i] for p in pts)+max(p[i] for p in pts))/2 for i in range(2)]+[-min(p.z for p in pts)])
    for ob in obs:
        ob.data.transform(Matrix.Translation(off))
    bpy.context.view_layer.update()
    rig,channels = rig_car(off)
    paint_car()
    detail_car(off)
    return rig,channels


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--blend',type=Path)
    args=parser.parse_args()
    rig,channels=build()
    if args.blend:
        bpy.context.preferences.filepaths.save_version=0
        # The editable copy keeps the live drivers. Give Blender the same
        # appearance as a viewer that implements the detail extension.
        objects=[o for o in bpy.context.scene.objects if o.type=='MESH']
        original=objects[0].data.materials[0]
        preview=detail_material(original,'Detail',pack=True)
        for o in objects:
            o.data.materials[0]=preview
        bpy.ops.wm.save_as_mainfile(filepath=str(args.blend.resolve()))
        for o in objects:
            o.data.materials[0]=original
        bpy.data.materials.remove(preview)
    export_clips(rig,channels)
    bpy.ops.export_scene.gltf(filepath=str(HERE/'model.glb'),export_format='GLB',
                             export_materials='EXPORT',export_extras=True,export_yup=True,
                             export_animation_mode='NLA_TRACKS',export_force_sampling=True,
                             export_optimize_animation_keep_anim_armature=False)
    # Blender exports Closest with NEAREST_MIPMAP_NEAREST for minification.
    # A palette must stay on level zero. Replace the equal-width GL enum in
    # the JSON chunk only, keeping every chunk length and binary offset intact.
    with (HERE/'model.glb').open('r+b') as glb:
        glb.seek(12)
        size,kind=struct.unpack('<I4s',glb.read(8))
        assert kind==b'JSON'
        header=glb.read(size).replace(b'"minFilter":9984',b'"minFilter":9728')
        for sampler in json.loads(header)['samplers']:
            assert sampler['minFilter']==sampler['magFilter']==9728
            assert sampler['wrapS']==sampler['wrapT']==33071
        glb.seek(20)
        glb.write(header)



def controls():
    p=Part('Dashboard and instruments','Dash')
    q=Part('Steering wheel','Steering')
    sleeve=Part('Steering column sleeve','Steering column')
    r=Part('Shifter and pedal box','Controls')
    c=SEAT_X
    p.box((0,-.539,.752),(1.57,.382,.092),bevel=.021)
    # Tilted instrument binnacle and separate gauge bezels.
    d = V((0,1,.20)).normalized()
    up = X.cross(d)
    a = V((c,-.354,.673))
    p.box(a,(.555,.070,.218),'Instrument panel',(X,d,up),.023)
    for i,(x,h,rad) in enumerate(GAUGES):
        v = a+x*X+up*h+d*.034
        p.spin(v,d,[(rad,0),(rad,.016),(rad*.945,.022),(rad*.856,.021),(rad*.829,.013)],
               'Gauge bezel',28)
        p.rod(v,v+d*.013,rad*.836,'Dial',28)
        tilt=[-.9,-.44,.23,.77,-.32][i]
        p.beam(v+d*.016,v+d*.016+(up*cos(tilt)+X*sin(tilt))*rad*.685,.004,.004,'Needle',d)
        p.rod(v+d*.013,v+d*.02,.006,'Pointer pivot',10)
    # Ignition and start switches on the centre panel.
    v=V((.078,-.346,.664))
    p.box(v,(.277,.047,.19),'Switch panel',(X,d,up),.016)
    for j in range(5):
        a=v+X*(j-2)*.046+d*.025
        p.rod(a+up*.04,a+up*.04+d*.015,.012,'Warning light',12)
        p.rod(a-up*.027,a-up*.027+d*.016,.014,'Switch base',8)
        p.rod(a-up*.027,a-up*.01+d*.033,.005,'Toggle',8)
    axis = COLUMN
    radial=X.cross(axis)
    wc=V((-HANDWHEEL.x,HANDWHEEL.y,HANDWHEEL.z))
    sleeve.rod(wc-axis*.65,wc,.019,'Steering column',18)
    q.rod(wc-axis*.118,wc-axis*.044,.039,'Quick release',24)
    q.rod(wc-axis*.063,wc-axis*.036,.046,'Lock collar',24)
    q.hoop(wc,axis,.162,.0175,'Grip',56,10)
    for a in (0,pi,1.5*pi):
        e=X*cos(a)+radial*sin(a)
        side=e.cross(axis)
        # Dished, pierced spokes connecting the hub to the circular grip.
        edge,hole=[],[]
        for i in range(16):
            phi=tau*i/16
            def spoke(l,t):
                return wc+e*l+axis*(.23*l-.044)-side*t
            ux,uy=cos(phi),sin(phi)
            scale=1/max(abs(ux),abs(uy))
            l=.093+.070*scale*ux
            edge.append(spoke(l,(.033-.098*l)*scale*uy))
            hole.append(spoke(.091+.037*ux,.011*uy))
        d0=axis*.007
        q.grid([edge,hole,[v-d0 for v in hole],[v-d0 for v in edge],edge],
               'Spoke','',loop=True)
    q.rod(wc-axis*.051,wc-axis*.022,.045,'Wheel boss',24)
    q.rod(wc-axis*.022,wc-axis*.014,.033,'Hub cover',24)
    # Rear-view mirror on header tube.
    p.cushion((-.19,.076,1.018),(.515,.034,.071),.016,'Mirror housing')
    p.box((-.19,.095,1.018),(.489,.007,.053),'Mirror',bevel=.003)
    for x in [-.349,-.022]:
        p.rod((x,.077,1.033),(x,.129,1.086),.009,'Mirror arm',10)
    for x,h in [(-.162,.293),(-.047,.288),(.068,.258)]:
        a=V((c+x,-.602,h))
        r.beam(a,a-Y*.063+Z*.235,.018,.017)
        r.box(a,(.065,.022,.101),'Pedal',(X,d,up),.008)
    r.box((c-.045,-.69,.531),(.331,.096,.073),'Pedal box',bevel=.008)
    a = V((.013,.029,.395))
    r.rod(a-Z*.03,a+Z*.012,.074,'Shift plate',24)
    r.spin(a,Z,[(.065,.012),(.067,.02),(.044,.027),(.055,.034),(.055,.038),
                 (.036,.044),(.043,.052),(.043,.056),(.021,.063),(.022,.071),(.012,.071)],'Shift boot',24)
    b=a+V((-.089,.089,.248))
    r.pipe([a+Z*.05,a+Z*.077,a+Z*.095-X*.005+Y*.005,b],.012,'Shift lever')
    r.spin(b,Z,[(.013,-.031),(.03,-.019),(.036,0),(.032,.019),(.019,.031),(0,.034)],'Shift knob',24)
    # Pull cable and ignition unit under the right side of the dash.
    v=V((.306,-.349,.714))
    p.box(v,(.123,.056,.113),'Pull plate',bevel=.012)
    p.rod(v+Y*.022,v+Y*.074,.013,'Pull ferrule')
    p.rod(v+Y*.074-X*.046,v+Y*.074+X*.046,.012,'Extinguisher pull')
    p.box((.503,-.681,.479),(.267,.091,.191),'Electronics tray',bevel=.01)
    p.box((.503,-.61,.479),(.225,.071,.159),'Ignition',bevel=.009)
    for i in range(3):
        x=.435+i*.071
        p.rod((x,-.61,.379),(x,-.61,.413),.015,'Connector',10)
        p.pipe([(x,-.61,.385),(x,-.6,.333),(x+.038,-.569,.311),
                (.584,-.576,.294+i*.012),(.654,-.656,.342+i*.012),(.654,-.695,.451)],.008,'Cable',8)
    p.pipe([v-Y*.022,(.262,-.469,.653),(.221,-.576,.502),(.277,-.562,.29),
            (.32,-.454,.251),(.322,.476,.259),(.37,.547,.324)],.006,'Pull cable',8)
    for part in (p,q,r,sleeve):
        part.finish()


def side_stations():
    ys = [HOOD_START,-1.78,COWL,-.88,-.81,-.71,-.49,-.32,-.06,.19,.44,
          .59,POST,POST_END,.87,.918,1.76,1.832,1.905,BACKLIGHT,2.04,2.13,2.22,2.29,Y1]
    for axle in [FRONT,REAR]:
        ys += [axle-ARCH*cos(pi*t) for t in steps(32)]
    return sorted(ys)


def arch_height(y):
    d = min(abs(y-axle) for axle in (FRONT,REAR))
    return AXLE_Z+TREAD_CUT*sqrt(max(0,1-(d/ARCH)**2)) if d<ARCH-1e-7 else AXLE_Z


def side_section(y):
    t = belt(y)-.039
    b = max(arch_height(y),foot(y))
    return [(wall(y,z),y,z) for z in [mix(b,t,f) for f in (0,.22,.44,.64,.80,.93,1)]]


def flanks(p,ys,front_edge):
    p.grid([shoulder_line(y) for y in ys],'Body','nose',zone='shoulder')
    p.grid([side_section(y) for y in ys],'Body','nose',True,zone='flank')
    # Vertical portion below the tangent to the arch.
    for a,b in [(HOOD_START,FRONT-ARCH),(FRONT+ARCH,REAR-ARCH),(REAR+ARCH,Y1)]:
        ll = []
        for y in ys:
            if a<=y<=b:
                ll.append([(wall(y,z),y,z) for z in [foot(y),max(AXLE_Z,foot(y))]])
        p.grid(ll,'Body','nose',True,zone='flank')
    # A ruled patch joins the raked nose surface to the forward wheel well.
    top = front_edge[-7:]
    corner = [V(v) for v in front_edge[:-6]]
    rr = []
    for ci,q in enumerate(top):
        y = q[1]
        f = (y-Y0)/(HOOD_START-Y0)
        row = []
        for j,v in enumerate(corner):
            z = mix(v.z,q[2],f*(v.z-FRONT_BOTTOM)/(corner[-1].z-FRONT_BOTTOM))
            row.append((wall(y,z),y,z))
        row[-1] = q
        rr.append(row)
    p.grid(rr,'Body','nose',True,zone='flank')
    for axle in (FRONT,REAR):
        arc = [V(side_section(y)[0]) for y in ys if axle-ARCH-1e-6<=y<=axle+ARCH+1e-6]
        for s in SIDES:
            y = axle+s*ARCH
            arc.insert(0 if s<0 else len(arc),V((wall(y,foot(y)),y,foot(y))))
        # Flared body opening with a rolled inside edge.
        ring = []
        for width,bump in [(.032,0),(.024,.003),(.014,.010),(.003,.011),(0,.006),(0,-.026)]:
            points = []
            for v in arc:
                rad = V((0,v.y-axle,max(0,v.z-AXLE_Z))).normalized()
                a = v+width*rad
                points.append((wall(a.y,a.z)+bump,a.y,a.z))
            ring.append(points)
        p.grid(ring,'Arch lip','lip',True,zone=lambda i,j:'lip' if j<4 else None)
        # Interior tub keeps daylight out of the cockpit and engine bay.
        liner = [(v.y,v.z) for v in arc]
        p.grid([[(x,y,z) for y,z in liner] for x in [.628,.954]],'Wheel tub','well')
        p.face([(.628,y,z) for y,z in liner],'Wheel tub',reverse=True)


def rockers():
    a,b = FRONT+ARCH+.006, REAR-ARCH-.006
    p = Part('Boxed rocker panels','Side skirt')
    for s in SIDES:
        p.s=s
        ys = [a,-.87,-.76,-.61,-.41,0,.19,.42,PIPE_EXIT-.088,PIPE_EXIT+.088,.70,.82,.89,b]
        def shape(y):
            w = wall(y,SIDE_FOOT)
            return [(w+x,y,z) for x,z in [(-.042,.151),(-.002,.154),(.005,.141),(.012,.081),
                          (.023,.073),(.023,.052),(-.01,.05),(-.047,.055),(-.042,.151)]]
        rr = [shape(y) for y in ys]
        p.grid(rr,lambda i,j: False if j==8 and i in (2,7) else ('Wear strip' if 3<=i<=5 else 'Side skirt'),'',
               zone=lambda i,j:'sill' if 1<=i<=4 else None)
        p.face(rr[0][:-1],reverse=True)
        p.face(rr[-1][:-1])
        # Real flattened side exit with a metal return through the rocker.
        mouth=[V(rr[j][i]) for i,j in [(3,8),(3,9),(2,9),(2,8)]]
        lip=shell_ring(p,mouth,[(0,0),(.05,.003),(.151,.002),(.18,-.005)],X,
                       ['Side skirt','Exhaust trim','Pipe wall'])
        def rect(x,y,z,w,h):
            return [V((x,y+k*w/2,z+l*h/2)) for k,l in [(-1,-1),(1,-1),(1,1),(-1,1)]]
        pipe=[lip,rect(.822,.567,.079,.155,.032),rect(.625,.558,.069,.16,.034),
              rect(.49,.516,.089,.151,.054),rect(.362,.44,.114,.112,.076)]
        p.grid(pipe,'Pipe wall','',loop=True)
        p.face(pipe[-1],'Pipe interior')
        outer=[[v+V((0,.004*k,.004*l)) for v,(k,l) in zip(row,[(-1,-1),(1,-1),(1,1),(-1,1)])] for row in pipe]
        p.grid(outer,'Exhaust','',True,True)
        p.grid([outer[-1],pipe[-1]],'Exhaust','',loop=True)
    p.finish()


def deck_row(y):
    f = (y-BACKLIGHT)/(Y1-BACKLIGHT)
    return [(base_width(y)*t,y+.047*(1-t*t)*(1-f),
             belt(y)+(.009-.001*f)*(1-t*t)) for t in steps(12)]


def aftbody(p,ys):
    p.grid([deck_row(y) for y in ys if y>=BACKLIGHT],'Body','nose',zone='deck')
    # Downturned composite tail, indented upper panel and bumper step.
    back = [V(v) for v in deck_row(Y1)+shoulder_line(Y1)[1:]]
    rows = []
    for z,reach,swell in [(TAIL_FOOT,.231,0),(.410,.250,.006),(.519,.252,.006),
                           (.558,.245,.003),(.607,.218,-.012),(.632,.169,-.023),
                           (.667,.162,-.026),(.684,.145,-.024),(.793,.141,-.020),
                           (.809,.157,-.018),(.853,.145,-.015),(.876,.111,-.01),
                           (.881,.067,-.004)]:
        row=[]
        for i,v in enumerate(back):
            x = v.x/.942
            # Travel around the corner accelerates through the last few samples.
            yaw = 1-.105*x*x-.43*x**15-.465*x**44
            width = .942*x+swell*x*(1-x**14)
            h = z+(min(z,.835)-z)*x**38
            if .65<z<.84:
                h += .009*sin(pi*x)
            if z==TAIL_FOOT:
                h -= (TAIL_FOOT-foot(Y1))*(1-yaw)
            inset = 0
            if .57<z<.82 and i<=5:
                inset = min(1,(z-.57)/.065,(.82-z)/.05)*.039
            if i in (6,13) and z in (.684,.793):
                h+=.009 if z<.70 else -.004
            if i>=14 and z in (.684,.793):
                inset-=.013*yaw
            row.append((width,Y1+reach*yaw-inset,h))
        rows.append(row)
    rows.append(back)
    def fascia(i,j):
        if j==7 and 6<=i<14:
            return 'Tail lamp' if i!=9 else 'Trim'
        if j in (6,8) and 6<=i<14:
            return 'Tail lamp surround'
        return 'Rear valance' if j<=1 else 'Body'
    p.grid(rows,fascia,'nose',True,zone=lambda i,j:'tail' if j<=10 else 'deck')
    lip = [V(v) for v in rows[0]]
    p.grid([lip,[v+V((-.008*v.x,-.04,.001)) for v in lip]],'Rear valance','')


def aero():
    p = Part('Rear spoiler and adjusters','Spoiler')
    foot_z = .881
    u = V((0,cos(math.radians(70)),sin(math.radians(70))))
    v = X.cross(u)
    for s in SIDES:
        p.s=s
        o=V((0,SPOILER_BASE,foot_z))
        p.box(o+X*SPOILER_WIDTH/4+u*SPOILER_H/2,(SPOILER_WIDTH/2,.006,SPOILER_H),
              'Spoiler blade',(X,v,u),.0015)
        p.box(o+X*SPOILER_WIDTH/4-Y*.021-Z*.004,(SPOILER_WIDTH/2,.056,.022),'Spoiler rail',bevel=.003)
        for x in [.085,.414,.776]:
            k=o+X*x
            p.rod(k-Y*.137-Z*.001,k+u*.125,.0055,'Stay',8)
            p.box(k-Y*.137-Z*.002,(.031,.040,.017),'Stay',bevel=.003)
            p.box(k+u*.091,(.018,.011,.111),'Stay',(X,v,u),.002)
    p.finish()


def bodywork():
    p=Part('Composite body shell','Body')
    ys=side_stations()
    for s in SIDES:
        p.s=s
        rows=forebody(p)
        line=build_front(p,rows,ys)
        flanks(p,ys,line)
        aftbody(p,ys)
    p.finish()
    splitter(rows)
    rockers()
    aero()


# Greenhouse. Side window apertures are open right through to the cockpit.


def roofline(y):
    return curve(y,[(ROOF_F,1.154),(.175,1.184),(.30,CROWN),(.574,1.198),(.865,1.187),(ROOF_R,1.152)])


def roof_point(t,y):
    travel = (y-ROOF_F)/(ROOF_R-ROOF_F)
    x = t*(ROOF_W+.012*sin(pi*travel))
    yy = y-(1-t*t)*mix(.112,-.046,travel)
    z = roofline(y)-.020*t*t-.031*t**24
    return V((x,yy,z))


def window_edge(u,rear=False):
    y = mix(BACKLIGHT,ROOF_R,u) if rear else mix(COWL,ROOF_F,u)
    z = mix(belt(y),roof_point(1,ROOF_R if rear else ROOF_F).z,u)
    bottom_width=base_width(BACKLIGHT if rear else COWL)
    return V((mix(bottom_width,ROOF_W,u)+.011*sin(u*pi),y,z))


def window_point(t,u,rear=False):
    a = window_edge(u,rear)
    b = roof_point(t,ROOF_R if rear else ROOF_F)
    c = roof_point(1,ROOF_R if rear else ROOF_F)
    if rear:
        base = V((base_width(BACKLIGHT)*t,BACKLIGHT+.047*(1-t*t),belt(BACKLIGHT)+.009*(1-t*t)))
    else:
        base = V((base_width(COWL)*t,COWL-.168*(1-t*t),mix(.842,SILL,t*t)))
    # Taper the side bow to zero at the centreline of the glass.
    return (a+mix(base-window_edge(0,rear),b-c,u)-X*(.011*sin(pi*u)*(1-t))+
            V((0,.007 if rear else -.011,.013))*(sin(pi*u)*(1-t*t)))


def glazing(rear):
    frame=Part(('Rear' if rear else 'Windshield')+' surround','Body')
    pane=Part('Rear window' if rear else 'Windshield','Polycarbonate')
    stays=Part(('Backlight' if rear else 'Windshield')+' supports','Window brace')
    ts = ROOF_SAMPLES
    cutoff=ts.index(.89 if rear else .92)
    us = [0,.046,.066,.108,.19,.32,.46,.62,.77,.845,.902,.929,.952,1]
    for s in SIDES:
        frame.s=pane.s=stays.s=s
        rows = []
        inside = V((0,-.33 if rear else .47,-.88))
        for j,u in enumerate(us):
            row=[]
            for i,t in enumerate(ts):
                f = (1 if i<=cutoff+1 and 2<=j<=11 else 0)
                row.append(window_point(t,u,rear)+inside*.009*f)
            rows.append(row)
        for j in range(len(us)-1):
            for i in range(len(ts)-1):
                a,b = rows[j],rows[j+1]
                part=frame
                role='Body'
                if 2<=j<11 and i<cutoff+1:
                    if i>=cutoff or j==2 or j==10:
                        role='Glazing seal'
                    else:
                        role='Polycarbonate'
                        part=pane
                elif 1<=j<=11 and i<cutoff+2:
                    role='Glazing bead'
                part.face([a[i],a[i+1],b[i+1],b[i]],role,'curve',rear,
                          ('backlight' if rear else 'windshield') if role in ('Body','Polycarbonate') else None)
        for t in ([0,.56] if s==1 else [.56]):
            path=[window_point(t,u,rear)+inside*.017 for u in us[1:-1]]
            stays.pipe(path,.008,n=8)
            for a,b in [(path[0],path[1]),(path[-2],path[-1])]:
                stays.beam(a,b,.031,.02,'Brace foot',inside)
    frame.lining(lambda v:V((0,-.004 if rear else .004,-.009)),'Window trim')
    for p in (pane,frame,stays):
        p.finish()


def side_point(y,f):
    # Trim the sail and A post to the compound arc of the roof.
    a = min(ROOF_R,max(ROOF_F,y))
    z = mix(belt(y),roof_point(1,a).z,f)
    x = mix(base_width(y),roof_point(1,a).x,f)+.011*sin(f*pi)
    return V((x,y,z))


def greenhouse():
    roof = Part('Crowned roof panel','Body')
    side = Part('Pillars and window frame','Body')
    quarter=Part('Quarter windows','Polycarbonate')
    for s in SIDES:
        side.s=quarter.s=roof.s=s
        roof.grid([[roof_point(t,y) for t in ROOF_SAMPLES] for y in
                   [ROOF_F,.074,.12,.175,.235,.30,.40,.54,.68,.83,.935,1.03,1.08,ROOF_R]],zone='roof')
        def flange(path,inward=.024,flip=True):
            side.grid([path,[v-X*inward for v in path]],'Window return','',flip)
        def strip(a,b):
            side.grid([a,b],'Body','pillar',True)
            flange(b)
        # Front leg of frame with radius into header and sill.
        fs = [0,.046,.066,.108,.19,.32,.46,.62,.77,.845,.902,.929,.952,1]
        a = [window_edge(u) for u in fs]
        af = [0,.047,.064,.107,.19,.32,.46,.62,.77,.836,.88,.903,.917,.923]
        ay = [-.436,-.46,-.458,-.444,-.399,-.32,-.233,-.132,-.04,.007,.051,.087,.121,.15]
        b = [side_point(y,f) for y,f in zip(ay,af)]
        side.grid([a,b],'Body','pillar',True)
        flange(b)
        left=[side_point(y,1) for y in [ROOF_F,.074,.12,.175,.235,.30,.40,.54,.59,.652,POST]]
        right=[side_point(y,f) for y,f in zip([.15,.168,.183,.208,.266,.33,.41,.51,.57,.597,.61],
                  [.923,.924,.926,.929,.93,.93,.93,.928,.922,.901,.858])]
        strip(left,right)
        side.grid([[side_point(y,1) for y in [POST,.744,POST_END]],
                   [side_point(.61,.858),side_point(.744,.858),side_point(.827,.858)]],
                  'Body','pillar',True)
        # Main post and separate curved quarterlight recess.
        post = [side_point(y,f) for y,f in [(.61,.858),(.612,.62),(.606,.19),(.599,.094),(.584,.063),(.532,.045)]]
        inner = [side_point(.827+.019*i/5,f) for i,f in enumerate([.858,.62,.19,.094,.063,.045])]
        side.grid([post,inner],'Body','pillar')
        flange(post)
        sill = [side_point(y,0) for y in [COWL,-.35,-.03,.23,.45,POST,.846]]
        ledge = [b[0],side_point(-.35,.039),side_point(-.03,.042),side_point(.23,.044),
                 side_point(.45,.045),post[-1],inner[-1]]
        side.grid([sill,ledge],'Body','pillar')
        flange(ledge,flip=False)
        # Quarter window: rounded triangular opening bounded by a long sail.
        contour = [(.846,.045),(.955,.065),(1.136,.118),(1.263,.173),(1.322,.228),
                   (1.364,.314),(1.382,.423),(1.374,.503),(1.345,.563),
                   (1.286,.622),(1.17,.731),(1.023,.832),(.918,.875),(.856,.881),(.827,.858)]
        rim = [side_point(y,f) for y,f in contour]
        surround = [side_point(y,0) for y in [.846,1.04,1.29,1.53,1.76]]+[
            window_edge(u,True) for u in [0,.19,.32,.46,.62,.77,.902,1]]+[
            side_point(.953,1),side_point(POST_END,1)]
        side.grid([surround,rim],'Body','pillar')
        rim.extend(inner[1:-1])
        glass = shell_ring(side,rim,[(0,0),(.057,.002),(.099,.008)],(-1,0,-.32),['Trim','Glazing seal'])
        mid = side_point(1.052,.463)-.009*X
        for a,bp in zip(glass,glass[1:]+glass[:1]):
            quarter.face([mid,a,bp],group='quarter')
    roof.lining(lambda v:V((0,0,-.012)),'Roof liner')
    side.lining(lambda v:V((-.014 if v.x>0 else .014,0,-.004)),'Window trim')
    for part in (roof,side,quarter):
        part.finish()
    glazing(False)
    glazing(True)


def window_net():
    """Nylon ribbon webbing with a small sag and alternating over and under weave."""
    n = Part('Driver window net','Ribbon webbing')
    q = Part('Window net mounts and release','Latch hardware')
    bar = Part('Net top bar','Retaining rod')
    lever = Part('Net catch','Release lever')
    band_points=[]
    columns,rows=10,5
    def center(u,v):
        y = mix(-.078+.163*v,.562,u)
        z = mix(NET_BOTTOM, NET_TOP,v)-.006*sin(pi*u)
        x = mix(-NET_LOW_X,-NET_HIGH_X,v)+.008*sin(u*pi)*sin(v*pi)
        return V((x,y,z))
    normal=V((-1,0,.535)).normalized()
    for vertical,count,cross in [(True,columns,rows),(False,rows,columns)]:
        for i in range(count):
            a=i/(count-1)
            path=[]
            for b in steps(2*(cross-1)):
                u,v = (a,b) if vertical else (b,a)
                wave=cos(pi*a*(count-1))*cos(pi*b*(cross-1))
                c = center(u,v)+normal*wave*(.00175 if vertical else -.00175)
                across = Y if vertical else V((.535,0,1)).normalized()
                w = NET_STRAP/2 if i not in (0,count-1) else .0165
                path.append([c+across*k*w+normal*h*.00145 for k,h in [(-1,1),(1,1),(1,-1),(-1,-1)]])
            n.grid(path,group='',loop=True,reverse=vertical,
                   zone=lambda k,j:('strapV' if vertical else 'strapH')+str(i) if k==0 else None)
            for j,row in enumerate(path):
                band_points.extend((pt,j if vertical else 2*i) for pt in row)
            n.face(path[0],reverse=not vertical)
            n.face(path[-1],reverse=vertical)
    for v in (0,1):
        path=[center(u,v) for u in steps(10)]
        # Divide the upper retaining rod under its collars. The short pins
        # stay in the latch sockets on the posts when the webbing drops.
        rod=bar if v else q
        if v:
            q.rod(path[0]-Y*.06,path[0]-Y*.011,.009,'Retaining rod',10)
            q.rod(path[-1]+Y*.011,path[-1]+Y*.073,.009,'Retaining rod',10)
        rod.pipe([path[0]-Y*(.011 if v else .06)]+path+[path[-1]+Y*(.011 if v else .073)],.009,'Retaining rod',10)
        for end in [path[0],path[-1]]:
            rod.rod(end-Y*.016,end+Y*.016,.015,'Collar')
        q.rod(path[-1]+Y*.058,(-.625,.665,1.089) if v else (-.718,.676,.782),.012)
        if v:
            q.box(path[0]-Y*.035,(.033,.064,.031),bevel=.005)
            q.rod(path[0]-Y*.035,(-.605,.087,1.074),.01)
            lever.beam(path[0]-Y*.054,path[0]+Y*.05-Z*.053,.017,.013,'Release lever',X,.004)
        else:
            q.beam(path[0],(-.823,-.21,.733),.026,.013)
    net=n.finish()
    rows=net.data.attributes.new('weave_row','INT','POINT')
    for (x,y,z),i in band_points:
        rows.data[n.ids[((round(-x,6),round(y,6),round(z,6)),'')]].value=i
    for part in (q,bar,lever):
        part.finish()


def wheel(axle,s):
    name = side_name[s]+(' front' if axle==FRONT else ' rear')
    p = Part(name+' slick','Rubber')
    q = Part(name+' wide five','Spun steel')
    brake = Part(name+' brake','Iron rotor')
    caliper = Part(name+' caliper','Caliper')
    p.s=q.s=brake.s=caliper.s=s
    c = V((TRACK/2,axle,HUB_Z))
    wr = RIM_RADIUS
    t = TIRE_WIDTH/2
    # Smooth racing slick, rolled shoulders and a narrow compressed contact patch.
    prof = [(wr+.005,-t+.018),(.216,-t+.014),(.242,-t+.005),(.272,-t),
            (.303,-t+.003)]+[(r,-a) for r,a in SLICK_PROFILE[::-1]]
    prof += [(r,-x) for r,x in prof[::-1]]
    tire=[]
    for r,l in prof:
        row=[]
        for i in range(80):
            a=tau*i/80
            v = c+X*l+(Y*cos(a)+Z*sin(a))*r
            if v.z<.068:
                v.x += math.copysign(.0035*(1-v.z/.068)**2,l)
                v.z = max(0,v.z)
            row.append(v)
        tire.append(row)
    p.grid(tire,lambda i,j:'Tread' if 7<=j<=13 else 'Sidewall','carcass',loop=True,
           zone=lambda i,j:'slick' if 5<=j<len(prof)-6 else 'sidewall')
    # Return around both spun beads and down into the drop centre.
    barrel=RIM_PROFILE+[(.181,.069),(.171,.057),(.170,.024),
            (.163,.010),(.162,-.033),(.18,-.051),(.184,-.069),(.185,-.125),
            (.192,-.135),(.201,-.136),(.202,-.129),(.193,-.123),(.191,-.073),
            (.19,.117),(.198,.127)]
    q.spin(c,X,barrel,lambda i,j:'Rim lip' if j<6 or j>13 else 'Barrel',70,
           zone=lambda i,j:'rim' if j<=5 else None)
    # Scalloped, stamped center. The five lobes land on the 10.25-inch bolt circle.
    n=80
    disk=[]
    for f,offset in [(0,.024),(.12,.030),(.46,.04),(.73,.043),(.94,.041),(1,.035),(1,.026),(.13,.017)]:
        rr=[]
        for i in range(n):
            a = tau*i/n+pi/2
            rmin=curve(abs(i%16-8),[(0,.155),(2,.154),(3,.150),(4,.14),(5,.115),(6,.105),(8,.102)])
            rr.append(c+X*offset+mix(.172,rmin,f)*(Y*cos(a)+Z*sin(a)))
        disk.append(rr)
    q.grid(disk,group='pressing',loop=True,zone=lambda i,j:'steel' if j<5 else None)
    q.spin(c,X,[(.047,-.049),(.061,-.018),(.059,.014),(.052,.041),(.042,.052),
                (.04,.083),(.037,.088),(.033,.090),(.032,.095),(0,.095)],'Hub',32)
    for i in range(5):
        a = tau*i/5+pi/2
        e = Y*cos(a)+Z*sin(a)
        h = X.cross(e)
        # Cast, ribbed star hub behind the wheel centre.
        base = [c+r*e+k*h-X*.009 for r,k in [
            (.042,-.032),(.126,-.024),(.145,-.016),(.149,0),(.145,.016),(.126,.024),(.042,.032)]]
        q.plate(base,X*.034,'Hub')
        q.beam(c+e*.043+X*.031,c+e*.108+X*.019,.014,.017,'Hub fin',X,.003)
        stud = c+e*(INCH*10.25/2)
        q.rod(stud+X*.04,stud+X*.048,.018,'Lug seat',12)
        q.rod(stud+X*.048,stud+X*.067,.014,'Lug nut',6)
        q.rod(stud+X*.067,stud+X*.078,.0078,'Wheel stud',8)
    brake.spin(c,X,[(.145,-.100),(.150,-.097),(.150,-.074),(.145,-.071),
                    (.084,-.071),(.068,-.049),(.035,-.049),(.035,-.100),(.145,-.100)],
               n=40,group='',zone=lambda i,j:'rotor' if j==3 else None)
    caliper.box(c+Y*.120-X*.089+Z*.026,(.085,.067,.158),'Caliper',bevel=.013)
    for part in (p,q,brake,caliper):
        part.finish()


def cage():
    p=Part('Safety cell','Roll cage')
    b=Part('Impact pads','Cage padding')
    r=CAGE_RADIUS
    for s in SIDES:
        p.s=b.s=s
        # Main hoop and matching roof perimeter.
        p.pipe([(.685,.735,.162),(.685,.735,.813),(.637,.722,1.011),
                (.62,.721,1.045),(.595,.72,1.069),(.56,.72,1.081),(0,.72,1.085)],r,cap=False)
        p.pipe([(.71,-.565,.16),(.710,-.565,.734),(.702,-.548,.787),(.69,-.501,.831),
                (.61,.038,1.063),(.6,.100,1.074),(.596,.72,1.07)],r,cap=False)
        p.rod((.592,.129,1.074),(0,.129,1.086),r,cap=False)
        p.rod((.71,-.538,.763),(0,-.538,.763),r,cap=False)
        p.rod((.685,.734,.749),(0,.734,.749),r,cap=False)
        p.rod((.597,.722,1.066),(.499,1.88,.314),r,cap=False)
        p.rod((.68,.735,.735),(.498,1.27,.408),r,cap=False)
        p.rod((.71,-.565,.716),(.516,-1.4,.43),r,cap=False)
        p.rod((.687,.72,.192),(.483,1.35,.454),r,cap=False)
        p.rod((.71,-.565,.155),(.503,-1.42,.39),r,cap=False)
        b.rod((.607,.098,1.071),(.598,.637,1.069),.036,n=14)
        b.rod((.674,-.388,.88),(.621,-.04,1.032),.033,n=14)
        if s==-1:
            for z in [.293,.445,.59,.729]:
                p.pipe([(.705,-.565,z),(.802,-.365,z),(.825,-.262,z),(.825,.486,z),
                        (.814,.58,z),(.686,.735,z)],r)
            for y in [-.203,.15,.456]:
                p.rod((.825,y,.183),(.825,y,.724),r,cap=False)
            b.rod((.825,-.249,.729),(.825,.464,.729),.038)
            p.box((.858,.119,.473),(.004,.849,.55),'Door plate')
        else:
            p.rod((.707,-.566,.2),(.686,.732,.747),r)
            p.rod((.707,-.566,.747),(.686,.732,.2),r)
            p.rod((.707,-.566,.67),(.686,.732,.67),r)
    p.s=1
    p.rod((-.608,.719,1.056),(.684,.735,.183),r)
    p.rod((-.564,.711,1.081),(.551,.14,1.075),r)
    p.rod((-.114,.142,1.084),(-.114,.718,1.084),r)
    p.rod((-.68,.694,.66),(.68,.694,.66),.019)
    p.rod((.18,.694,.66),(.392,.731,.375),.019)
    p.finish()
    b.finish()


def cockpit_tub():
    p=Part('Cockpit tub and transmission tunnel','Floor')
    p.box((0,.09,.159),(1.65,1.75,.022),bevel=.007)
    p.box((0,-.736,.481),(1.32,.026,.648),'Firewall',bevel=.008)
    for s in SIDES:
        p.s=s
        lower_edge = [window_point(t,.083)-Z*.021 for t in steps(20)]
        upper_dash = [V((.788*t,-.487,.789)) for t in steps(20)]
        p.grid([lower_edge,upper_dash],'Cowl')
    p.s=1
    p.box((0,.956,.467),(1.41,.032,.617),'Firewall',bevel=.009)
    # Folded suspension pockets close off the rear links behind the seat.
    for s in SIDES:
        p.s=s
        for x,y,w,h in [(.275,.706,.116,.319),(.57,.549,.112,.259)]:
            p.grid([[(x+d,y0,z0+dz) for d,dz in [
                      (-w/2,.163-z0),(-w/2,-.011),(-w/2+.011,0),(w/2-.011,0),
                      (w/2,-.011),(w/2,.163-z0)]]
                    for y0,z0 in [(y,.18),(y+.031,h-.06),(.966,h)]],'Link cover','')
    p.s=1
    p.box((0,1.414,.793),(1.61,1.027,.021),'Parcel shelf',bevel=.009)
    for x in [-.524,.524]:
        p.rod((x,1.87,.8),(x,1.87,.365),.018,'Shelf support')
    for s in SIDES:
        p.s=s
        p.box((.832,.044,.81),(.090,1.76,.039),'Top rail',bevel=.009)
        p.box((.792,-.595,.473),(.16,.33,.621),'Foot well',bevel=.014)
        p.box((.793,.828,.464),(.175,.258,.624),'Wheel tub',bevel=.018)
    p.s=1
    p.grid([[(x,y,.165+(f if i<7 else .84)*h) for i,(x,h) in enumerate([
            (-.108,0),(-.105,.15),(-.08,.205),(-.04,.237),(.156,.237),(.193,.215),(.234,.158),
            (.237,.096),(.337,.074),(.692,.073),(.723,0)])]
            for y,f in [(-.75,1.16),(-.414,1.1),(-.13,1),(.17,.903),(.39,.899),(.95,.923)]],
           'Tunnel','')
    # Fire suppression bottle, clamps, valve, and braided lines.
    a=V((.41,.29,.324))
    p.spin(a,Y,[(0,-.221),(.042,-.216),(.067,-.198),(.076,-.171),(.076,.171),
                (.068,.195),(.035,.221),(.023,.227),(.023,.246),(0,.246)],'Bottle',24)
    for j in [-1,1]:
        p.rod(a+Y*(.133*j-.014),a+Y*(.133*j+.014),.080,'Strap',24)
        p.box(a+Y*(.133*j)-Z*.082,(.164,.038,.038),'Strap')
    p.box(a+Y*.26,(.073,.046,.042),'Valve',bevel=.006)
    p.pipe([a+Y*.26+X*.032,a+Y*.283+X*.089,a+Y*.31+X*.14,(.576,.63,.303),(.568,.804,.269)],.008,'Fire line',8)
    p.finish()


# Animation rig. All assembly is done after the modelling pass. The original
# face roles remain addressable even after the fixed pieces have been joined.
def join_parts(name,objects):
    roles=[]
    for ob in objects:
        remap=[]
        for role in json.loads(ob['roles']):
            if role not in roles:
                roles.append(role)
            remap.append(roles.index(role))
        for item in ob.data.attributes['face_role'].data:
            item.value=remap[item.value]
    bpy.ops.object.select_all(action='DESELECT')
    for ob in objects:
        ob.select_set(True)
    bpy.context.view_layer.objects.active=out=objects[0]
    bpy.ops.object.join()
    out.name=out.data.name=name
    out['roles']=json.dumps(roles)
    return out


def pivot(ob,point,motion,arm=None,bone=None):
    ob.data.transform(Matrix.Translation(-point))
    ob['motion']=motion
    if arm:
        ob.parent=arm
        ob.parent_type='BONE'
        ob.parent_bone=bone
        # Cancel the bone's rest basis so a wheel starts at zero turns
        # in both Blender and glTF. Its local X remains the spindle axis.
        ob.matrix_parent_inverse=arm.data.bones[bone].matrix_local.to_3x3().inverted().to_4x4()
        bpy.context.view_layer.update()
    ob.matrix_world=Matrix.Translation(point)
    bpy.context.view_layer.update()
    return ob


def skin(ob,arm,weights):
    # Each entry is a list of (joint, weight) pairs. Keep a single fixed
    # bone for chassis-side eyes, the transmission yoke and the net anchor.
    assert len(weights)==len(ob.data.vertices)
    groups={}
    for i,row in enumerate(weights):
        assert 1<=len(row)<=4 and abs(sum(w for _,w in row)-1)<1e-5
        for name,w in row:
            if w>0:
                if name not in groups:
                    groups[name]=ob.vertex_groups.new(name=name)
                groups[name].add([i],w,'REPLACE')
    ob.parent=arm
    ob.modifiers.new('Articulation','ARMATURE').object=arm


def hinge(axis,lo,hi):
    return dict(kind='hinge',axis=axis,range=[lo,hi])


def slide(axis,lo,hi):
    return dict(kind='slide',axis=axis,range=[lo,hi])


TRAVEL=(-.040,.026)
HEAVE=(-.038,.024)
ROLL=1.0
LOCK=10
RATIO=12
UP=[0,1,0]
ACROSS=[1,0,0]
FORWARD=[0,0,1]
NET_REST=math.degrees(math.atan2(NET_HIGH_X-NET_LOW_X,NET_TOP-NET_BOTTOM))
# Absolute lean of successive bands, in degrees from upright, as the top
# bar comes out of its sockets, passes the sill, then settles under gravity.
NET_PATH=[
    (0,    [NET_REST]*8),
    (.10,  [NET_REST]*8),
    (.25,  [11,11,5,-3,-38,-59,-70,-80]),
    (.36,  [20,24,24,13,-19,-42,-68,-84]),
    (.49,  [20,50,55,54,31,7,-35,-76]),
    (.62,  [20,68,73,77,72,68,54,39]),
    (.73,  [20,76,87,91,91,98,101,108]),
    (.85,  [20,76,86,89,94,126,153,171]),
    (.94,  [20,74,94,98,108,148,175,183]),
    (1,    [20,74,94,98,108,149,175,180])]
NET_JOINTS=['Net heel','Net lower fold','Net inner sill','Net sill',
            'Net outer sill','Net drape','Net free edge','Net header']


def net_angles(i):
    return [(t,row[i]-(row[i-1] if i else NET_REST)) for t,row in NET_PATH]


def skeleton(off):
    data=bpy.data.armatures.new('Vehicle articulation')
    arm=bpy.data.objects.new('Car controls',data)
    bpy.context.collection.objects.link(arm)
    bpy.context.view_layer.objects.active=arm
    arm.select_set(True)
    data.display_type='STICK'
    bpy.ops.object.mode_set(mode='EDIT')
    motions={}
    def joint(name,point,parent=None,motion=None,length=.08):
        b=data.edit_bones.new(name)
        b.head=off+V(point)
        # This bone basis exports as identity. Local +Y is up and local
        # +Z points towards the nose, including for parented wheel nodes.
        b.tail=b.head+Z*length
        if parent:
            b.parent=data.edit_bones[parent]
        if motion:
            motions[name]=motion
    joint('Chassis mounts',(0,0,.15))
    for s in SIDES:
        corner=side_name[s]+' front'
        point=(-s*KINGPIN,FRONT,HUB_Z)
        joint(corner+' suspension',point,motion=slide(UP,*TRAVEL))
        joint(corner+' steering',point,corner+' suspension',hinge(UP,-LOCK,LOCK),.14)
    joint('Steering rack',(0,FRONT-.159,.257),motion=slide(ACROSS,-.023,.023))
    joint('Rear suspension',(0,REAR,HUB_Z),motion=slide(UP,*HEAVE))
    joint('Live axle',(0,REAR,HUB_Z),'Rear suspension',hinge(FORWARD,-ROLL,ROLL),.14)
    joint('Net release',(NET_HIGH_X,.085-.054,NET_TOP),motion=hinge(ACROSS,-65,0),length=.03)
    for i,name in enumerate(NET_JOINTS):
        angles=[a for t,a in net_angles(i)]
        point=(mix(NET_LOW_X,NET_HIGH_X,i/8),.24,mix(NET_BOTTOM,NET_TOP,i/8)-.003)
        joint(name,point,NET_JOINTS[i-1] if i else None,
              hinge([0,0,-1],math.floor(min(angles)),math.ceil(max(angles))),.025)
    bpy.ops.object.mode_set(mode='OBJECT')
    for name,motion in motions.items():
        data.bones[name]['motion']=motion
    for bone in arm.pose.bones:
        bone.rotation_mode='XYZ'
    return arm


def suspension_weights(ob,off):
    roles=json.loads(ob['roles'])
    labels=ob.data.attributes['face_role'].data
    verts=[None]*len(ob.data.vertices)
    for face in ob.data.polygons:
        for i in face.vertices:
            verts[i]=roles[labels[face.index].value]
    def weights(p,role):
        x,y,z=p
        corner=('Left' if x>0 else 'Right')+' front'
        pin=corner+' steering'
        spring=corner+' suspension' if y<0 else 'Live axle'
        def blend(moving,w,base='Chassis mounts'):
            w=min(1,max(0,w))
            return [(moving,w),(base,1-w)]
        if role=='Steering rack':
            return [('Steering rack',1)]
        if role=='Tie rod':
            return blend(pin,float(abs(x)>.58),'Steering rack')
        if role in ('Upright','Steering arm','Caliper'):
            return [(pin if y<0 else 'Live axle',1)]
        if role=='Wishbone':
            return blend(spring,float(abs(x)>.58))
        if role in ('Trailing link','Propshaft'):
            return blend('Live axle',float(y>1.0))
        if role=='Panhard rod':
            return blend('Live axle',float(x<0))
        if role in ('Axle tubes','Differential'):
            return [('Live axle',1)]
        # Lower front damper mount rides partway along its wishbone. Keep
        # each spring turn together by measuring along the inclined shock.
        a=V((.617,FRONT if y<0 else REAR,.262))
        d=V((-.142,.054,.346))
        h=(V((abs(x),y,z))-a).dot(d)/d.length_squared
        travel=(.57-.452)/(.723-.452) if y<0 else 1
        if role=='Coil spring':
            travel*=min(1,max(0,(.89-h)/.62))
        elif role in ('Spring perch','Damper shaft'):
            travel*=float(h<.6)
        else:
            assert role in ('Damper body','Damper mount'),role
        return blend(spring,travel)
    return [weights(v.co-off,r) for v,r in zip(ob.data.vertices,verts)]


def bind_net(arm):
    n,bar,catch=[bpy.data.objects[k] for k in ('Driver window net','Net top bar','Net catch')]
    # A ribbon across a fold shares the rotations on either side of that row.
    bands=[]
    for row in n.data.attributes['weave_row'].data:
        i=row.value
        bands.append([(NET_JOINTS[i-1],.5),(NET_JOINTS[i],.5)] if 0<i<8 else
                     [('Chassis mounts' if i==0 else NET_JOINTS[-1],1)])
    skin(n,arm,bands)
    skin(bar,arm,[[(NET_JOINTS[-1],1)]]*len(bar.data.vertices))
    skin(catch,arm,[[('Net release',1)]]*len(catch.data.vertices))
    join_parts('Driver window net',[n,bar,catch])


def rig_car(off):
    arm=skeleton(off)
    objects=bpy.data.objects
    wheels=[]
    linkage=[objects['Quick change and suspension'],objects['Propeller shaft']]
    for s in SIDES:
        for axle in (FRONT,REAR):
            name=side_name[s]+(' front' if axle==FRONT else ' rear')
            parts=[objects[name+' '+k] for k in ('slick','wide five','brake')]
            wheel=join_parts(name+' wheel',parts)
            hub=off+V((-s*TRACK/2,axle,HUB_Z))
            carrier=name+' steering' if axle==FRONT else 'Live axle'
            wheels.append(pivot(wheel,hub,dict(kind='spin',axis=ACROSS),arm,carrier))
            linkage.append(objects[name+' caliper'])
    gear=join_parts('Suspension and brakes',linkage)
    skin(gear,arm,suspension_weights(gear,off))
    bind_net(arm)
    hand=objects['Steering wheel']
    hand=pivot(hand,off+HANDWHEEL,hinge([0.,COLUMN.z,-COLUMN.y],-LOCK*RATIO,LOCK*RATIO))
    hand.rotation_mode='AXIS_ANGLE'
    hand.rotation_axis_angle=(0,*COLUMN)
    fixed=[o for o in bpy.context.scene.objects if o.type=='MESH' and not o.parent and o!=hand]
    # Keep an index for cutaway previews and later material assignment.
    for i,part in enumerate(fixed):
        tag=part.data.attributes.new('section','INT','FACE')
        for f in tag.data:
            f.value=i
    names=[ob.name for ob in fixed]
    body=join_parts('Body and chassis',fixed)
    # Remove coincident internal end caps at the centre of the two-piece
    # spoiler before indexing the triangle spans for each section.
    body.data.validate()
    sections={}
    for poly,tag in zip(body.data.polygons,body.data.attributes['section'].data):
        name=names[tag.value]
        sections[name]=sections.get(name,0)+len(poly.vertices)-2
    body['sections']=json.dumps(sections)
    # The armature object doubles as the vehicle root for world motion.
    body.parent=hand.parent=arm
    bpy.ops.object.select_all(action='DESELECT')
    bpy.context.view_layer.objects.active=arm
    arm.select_set(True)
    return arm,controls_for(arm,wheels,hand)


def controls_for(arm,wheels,hand):
    # One set of keyable channels in the armature's Custom Properties tab.
    # Use only simple expressions and native response curves, so opening
    # the blend never requires enabling auto-run scripts.
    bones=arm.pose.bones
    channels={}
    def control(key,lo,hi,description):
        arm[key]=0.
        arm.id_properties_ui(key).update(min=lo,max=hi,description=description,default=0.)
        channels[key]=[]
        return key
    def link(key,owner,path,index,expression='v',points=None):
        curve=owner.driver_add(path,index)
        driver=curve.driver
        var=driver.variables.new()
        var.name='v'
        var.targets[0].id=arm
        var.targets[0].data_path='["'+key+'"]'
        driver.type='SCRIPTED'
        driver.expression=expression
        if points:
            # Piecewise interpolation of the joint angles. Key times here
            # are fractions of the release travel, independent of frame rate.
            while curve.modifiers:
                curve.modifiers.remove(curve.modifiers[0])
            for t,angle in points:
                k=curve.keyframe_points.insert(t,math.radians(angle))
                k.interpolation='LINEAR'
            curve.update()
        channels[key].append((owner,path,index))

    steer=control('Steering',-LOCK,LOCK,'Inside wheel angle in degrees. Positive turns left.')
    link(steer,hand,'rotation_axis_angle',0,f'radians(v*{RATIO})')
    link(steer,bones['Steering rack'],'location',0,'.125*sin(radians(v))')
    for s in SIDES:
        corner=side_name[s]+' front'
        # Ackermann steering. The outside wheel follows the larger radius.
        ratio=s*TRACK/WHEELBASE
        link(steer,bones[corner+' steering'],'rotation_euler',1,
             f'atan(tan(radians(v))/(1+max(0,{ratio}*tan(radians(v)))))')
        key=control(corner+' travel',*TRAVEL,'Vertical hub displacement in metres. Positive compresses.')
        link(key,bones[corner+' suspension'],'location',1)
    heave=control('Rear travel',*HEAVE,'Vertical displacement of live axle in metres.')
    link(heave,bones['Rear suspension'],'location',1)
    roll=control('Rear articulation',-ROLL,ROLL,'Axle roll in degrees. Positive raises driver side.')
    link(roll,bones['Live axle'],'rotation_euler',2,'radians(v)')
    spin=control('Wheel turns',-100000.,100000.,'Forward revolutions. Add individual spin via local X rotation.')
    for wheel in wheels:
        link(spin,wheel,'delta_rotation_euler',0,'v*2*pi')
    drop=control('Net drop',0.,1.,'From latched to hanging outside the driver door.')
    link(drop,bones['Net release'],'rotation_euler',0,points=[(0,0),(.10,-65),(1,-65)])
    for i,name in enumerate(NET_JOINTS):
        link(drop,bones[name],'rotation_euler',2,points=[(t,-v) for t,v in net_angles(i)])
    bpy.context.view_layer.update()
    return channels


def export_clips(arm,channels):
    """Bake just the driven properties into independent, reusable glTF clips.

    The saved Blender scene keeps its interactive drivers and no active action.
    Each exported track starts at neutral. Net drop ends open for reverse play.
    """
    scene=bpy.context.scene
    samples={}
    for key,targets in channels.items():
        lo,hi=[arm.id_properties_ui(key).as_dict()[k] for k in ('min','max')]
        if key=='Net drop':
            sequence=steps(36)
        elif key=='Wheel turns':
            sequence=steps(24)
        else:
            sequence=[hi*sin(t*tau) if t<.5 else -lo*sin(t*tau) for t in steps(48)]
        rows=[]
        for value in sequence:
            arm[key]=value
            arm.update_tag()
            bpy.context.view_layer.update()
            rows.append([getattr(o,path)[i] for o,path,i in targets])
        samples[key]=rows
        arm[key]=0.
    arm.update_tag()
    bpy.context.view_layer.update()
    for targets in channels.values():
        for o,path,i in targets:
            o.driver_remove(path,i)
    for key,targets in channels.items():
        owners=set()
        for j,(o,path,i) in enumerate(targets):
            owners.add(o.id_data)
            if path=='delta_rotation_euler':
                o.delta_rotation_euler[i]=0
                path='rotation_euler'
            # Keep the bind orientation of meshes attached to +Z bones.
            rest=getattr(o,path)[i]
            for frame,row in enumerate(samples[key]):
                getattr(o,path)[i]=rest+row[j]
                o.keyframe_insert(data_path=path,index=i,frame=frame)
            getattr(o,path)[i]=rest
        for ob in owners:
            ad=ob.animation_data
            action=ad.action
            action.name=key+' | '+ob.name
            track=ad.nla_tracks.new()
            track.name=key
            track.strips.new(key,0,action)
            track.mute=True
            ad.action=None
    scene.frame_start=0
    scene.frame_end=48
    scene.frame_set(0)


# Flat artwork in panel coordinates, in metres. All outlines are closed.
def arc(cx,cy,rx,ry,a,b,n):
    angles=[math.radians(mix(a,b,t)) for t in steps(n)]
    return [(cx+rx*cos(t),cy+ry*sin(t)) for t in angles]


def blossom(n):
    # Six equal lobes around a regular hexagonal opening. All the negative
    # spaces are genuine cutouts, so the ground colour shows between strands.
    outside=[]
    gaps=[]
    for i in range(6):
        c,s=cos(i*pi/3),sin(i*pi/3)
        def rotate(poly):
            return [((x*c+y*s)/24,(y*c-x*s)/24) for x,y in poly]
        outside+=rotate(arc(-1.25,5.93,6.07,6.07,163.5,43.5,n)[:-1])
        gaps.append(rotate(arc(-1.25,5.93,4.5,4.5,180,50.4,n)+
                           [(-3.32,6.52),(-3.60,6.22),(-3.70,5.86),(-3.70,-.86),(-5.75,.33)]))
    return [outside,*gaps,arc(0,0,.125,.125,30,330,5)]


def glyphs():
    # Geometric sans outlines in cap-height units. Counter contours share the
    # same winding rule as the openings in the six-loop badge.
    c=(arc(.492,.5,.492,.516,23,337,26)+arc(.492,.5,.283,.333,345,15,24))
    g=(arc(.504,.5,.504,.516,25,360,28)+[(1.008,.566),(.503,.566),
       (.503,.394),(.795,.394)]+arc(.504,.5,.30,.333,342,16,24))
    h=[(0,0),(0,1),(.19,1),(.19,.65)]+arc(.401,.486,.261,.273,143,0,10)+[
       (.662,0),(.472,0)]+arc(.33,.425,.142,.169,0,180,11)+[(.188,0)]
    a=[(.482,.325),(.482,.243)]+arc(.309,.255,.174,.118,-4,-90,5)+[
       (.271,.137)]+arc(.27,.237,.092,.1,270,110,8)
    bowl=arc(.32,.535,.32,.223,167,0,13)+[(.64,.128),(.66,0),(.477,0),
         (.464,.079)]+arc(.25,.22,.25,.236,321,101,15)+[(.46,.49),(.46,.515)]+arc(
         .319,.511,.144,.104,0,159,9)
    t=[(.116,.946),(.304,.991),(.304,.74),(.471,.74),(.471,.585),(.304,.585),
       (.304,.237),(.314,.19),(.352,.163),(.47,.163),(.47,.003),(.35,-.01),
       (.255,.001),(.181,.034),(.136,.09),(.116,.184),(.116,.585),(.003,.585),(.003,.74),(.116,.74)]
    p=[(0,0),(0,1)]+arc(.408,.666,.358,.334,90,-90,16)+[(.201,.332),(.201,0)]
    hole=[(.201,.824)]+arc(.399,.667,.162,.157,90,-90,12)+[(.201,.510)]
    tee=[(0,1),(.813,1),(.813,.821),(.509,.821),(.509,0),(.305,0),(.305,.821),(0,.821)]
    o=[arc(.367,.37,.367,.387,0,345,23),arc(.367,.37,.175,.225,0,340,17)]
    d=[[(.707,1),(.707,0),(.529,0),(.529,.089)]+arc(.318,.37,.318,.387,-50,-310,18)+
       [(.518,.659),(.518,1)],arc(.36,.37,.178,.225,0,340,17)]
    e=arc(.355,.37,.355,.387,-22,-364,23)+[(.188,.344)]+arc(
       .365,.33,.178,.192,180,336,10)
    x=[(0,.74),(.215,.74),(.357,.515),(.5,.74),(.709,.74),(.47,.379),(.725,0),
       (.506,0),(.35,.243),(.195,0),(-.016,0),(.241,.375)]
    return dict(C=[c],h=[h],a=[bowl,a],t=[t],G=[g],P=[p,hole],T=[tee],
                o=o,d=d,e=[e,arc(.358,.442,.17,.165,0,180,9)],x=[x])


class Artwork:
    def __init__(self):
        self.layers=[]

    def add(self,color,*rings):
        self.layers.append((color,rings))

    def badge(self,color,x,y,size,n=8):
        self.add(color,*[[(x+a*size,y+b*size) for a,b in ring] for ring in blossom(n)])

    def word(self,word,color,x,y,width):
        alphabet=glyphs()
        pen=0
        letters=[]
        for ch in word:
            rings=alphabet[ch]
            pen-=min(a for ring in rings for a,b in ring)
            letters.append([[(pen+a,b-.5) for a,b in ring] for ring in rings])
            pen+=max(a for ring in rings for a,b in ring)+.072
        span=pen-.072
        def fit(ring):
            # Smaller lettering needs fewer segments on curves.
            result=[(x+width*(a/span-.5),y+width*b/span) for a,b in ring]
            while len(result)>4:
                def error(i):
                    a,b=result[i-1]
                    u,v=result[i]
                    c,d=result[(i+1)%len(result)]
                    return abs((u-a)*(d-b)-(v-b)*(c-a))/max(math.hypot(c-a,d-b),1.e-8)
                best=min(range(len(result)),key=error)
                if error(best)>.00175:
                    break
                result.pop(best)
            return result
        for rings in letters:
            self.add(color,*map(fit,rings))

    def number(self,x,y,height,lean=.21,outline=True):
        # Slanted, chamfered stock-car digits. Expand the outer contour and
        # shrink the counter equally for a consistent double keyline.
        def octagon(l,r,b,t,d):
            return [(l,b+d),(l,t-d),(l+d,t),(r-d,t),(r,t-d),(r,b+d),(r-d,b),(l+d,b)]
        def draw(color,k):
            zero=octagon(-.60-k,.096+k,-k,1+k,.14+.57*k)
            hole=octagon(-.362+k,-.143-k,.194+k,.806-k,.046-.57*k)
            one=[(.152-k,.638-k),(.152-k,.839+k*.5),(.383-k*.32,1+k),
                 (.591+k,1+k),(.591+k,-k),(.336-k,-k),(.336-k,.747-k*1.72)]
            def fit(poly):
                return [(x+height*(a+lean*(b-.5)),y+height*(b-.5)) for a,b in poly]
            self.add(color,fit(zero),*([fit(hole)] if k==0 else []))
            self.add(color,fit(one))
        if outline:
            self.add('Petrol',[(x+height*(a+lean*(b-.5)),y+height*(b-.5))
                               for a,b in [(.05,.056),(.40,.056),(.40,.806),(.05,.806)]])
            draw('Lettering',.061)
            draw('Petrol',.036)
        draw('Number',0)

    def color_at(self,x,y,default):
        for color,rings in reversed(self.layers):
            hit=False
            for ring in rings:
                a,b=ring[-1]
                for c,d in ring:
                    if (b>y)!=(d>y) and x<a+(y-b)*(c-a)/(d-b):
                        hit=not hit
                    a,b=c,d
            if hit:
                return color
        return default


def flank_art(s):
    a=Artwork()
    def stripe(color,*path):
        a.add(color,[(s*y,z) for y,z in path])
    # The long sweeps follow the direction of travel on both sides.
    # The number and wordmarks always read left to right.
    stripe('Jade',(-1.17,.10),(-1.17,.743),(-.527,.338),(.008,.145),(.56,.145),
           (.93,.292),(1.062,.444),(1.065,.103))
    stripe('Mint',(-1.133,.745),(-.583,.383),(-.991,.558))
    stripe('Number',(-1.21,.767),(-.819,.564),(-1.149,.692))
    stripe('Mint',(-.44,.145),(.4,.202),(.854,.324),(1.132,.663),(.922,.31),
           (.567,.149))
    stripe('Number',(.584,.268),(.851,.363),(1.106,.72),(.852,.407))
    stripe('Jade',(1.471,.702),(1.766,.8),(2.237,.808),(1.734,.68))
    stripe('Mint',(1.694,.691),(1.947,.779),(2.237,.808))
    stripe('Jade',(1.678,.423),(2.291,.536),(1.682,.117))
    stripe('Mint',(1.691,.394),(2.291,.536),(1.686,.264))
    stripe('Number',(1.696,.201),(2.091,.43),(1.7,.253))
    # The nose has its own short, ascending set of flashes.
    stripe('Jade',(-2.039,.099),(-1.54,.656),(-1.616,.073))
    stripe('Mint',(-2.028,.137),(-1.544,.716),(-1.567,.601))
    stripe('Number',(-1.944,.289),(-1.569,.749),(-1.573,.689))
    a.number(-s*.503,.492,.517)
    a.badge('Mint',s*.365,.649,.238,7)
    a.word('ChatGPT','Lettering',s*.365,.438,.875)
    a.word('Codex','Lettering',s*2.03,.61,.432)
    return a


def hood_art():
    a=Artwork()
    for s in SIDES:
        # Follow the moulded channels, reusing their exact edges through
        # the dense section stations above the front wheel opening.
        def rail(i,start,end):
            return [(round(x,6),round(y,6)) for v in side_stations() if start<=v<=end
                    for x,y,z in [hood_row(v)[i]]]
        def streak(color,path):
            a.add(color,[(s*x,y) for x,y in path])
        streak('Jade',[(.716,-2.064)]+rail(7,-1.60,-.81)+
               [(.841,-.609)]+rail(10,-1.71,-.81)[::-1])
        streak('Mint',[(.655,-2.117)]+rail(7,-1.69,-.81)+
               [(.689,-.76)]+rail(9,-1.77,-.81)[::-1])
        streak('Number',[(.483,-1.694)]+rail(5,-1.29,-.88)+
               [(.489,-.822)]+rail(6,-1.24,-.88)[::-1])
    a.badge('Lettering',0,-1.276,.795,11)
    a.word('ChatGPT','Lettering',0,-1.915,1.155)
    return a


def roof_art():
    # Forward towards the left in the view from the driver's grandstand.
    a=Artwork()
    for s in SIDES:
        a.add('Jade',[(.037,s*.592),(.951,s*.406),(1.104,s*.401),(1.086,s*.562)])
        a.add('Mint',[(.244,s*.586),(1.084,s*.523),(1.088,s*.571)])
    a.number(.527,0,.744,outline=False)
    return a


def lamp_art(s):
    a=Artwork()
    def lens(color,*path):
        a.add(color,[(s*x,z) for x,z in path])
    lens('Carbon',(.46,.37),(.93,.37),(.93,.6),(.46,.6))
    lens('Recess',(.517,.473),(.568,.416),(.84,.469),(.90,.56))
    lens('Lens',(.512,.485),(.574,.424),(.793,.455),(.752,.463),
         (.588,.448),(.566,.467),(.815,.505),(.839,.544))
    lens('Alloy',(.61,.464),(.781,.479),(.802,.516),(.602,.49))
    lens('Lens',(.643,.47),(.714,.478),(.735,.507),(.641,.497))
    lens('Brass',(.798,.456),(.882,.458),(.9,.554),(.837,.531))
    return a


def tail_art():
    a=Artwork()
    a.number(0,.733,.124,outline=False)
    for s in SIDES:
        for k in range(3):
            x=.136+k*.056
            a.add('Mint' if k==0 else 'Jade',[(s*u,z) for u,z in [
                (x,.691),(x+.038,.691),(x+.111,.777),(x+.072,.777)]])
    return a


def rear_lamp_art(s):
    a=Artwork()
    # Keep the red perimeter around a pair of swept dark insets.
    for start,end in ((.409,.598),(.708,.878)):
        a.add('Recess',[(s*x,z) for x,z in [
            (start+.015,.720),(end-.058,.720),(end-.009,.769),
            (start+.033,.769),(start+.002,.742),(end-.052,.742),
            (end-.064,.735),(start+.009,.735)]])
    return a


def valance_art(s):
    a=Artwork()
    a.add('Jade',[(s*x,z) for x,z in [
        (.387,.418),(.856,.507),(.793,.448),(.696,.416)]])
    a.add('Mint',[(s*x,z) for x,z in [
        (.517,.461),(.817,.515),(.690,.474)]])
    return a


def wing_art(brackets=False):
    a=Artwork()
    if brackets:
        a.add('Petrol',[(-.12,.86),(.12,.86),(.12,1.06),(-.12,1.06)])
    a.word('ChatGPT','Lettering',0,.96,.58)
    for s in SIDES:
        a.add('Jade',[(s*x,z) for x,z in [(.394,.912),(.83,1.022),(.83,.874),(.626,.874)]])
        a.add('Mint',[(s*x,z) for x,z in [(.53,.958),(.818,1.04),(.693,1.039)]])
    return a


def wing_panel(p,label):
    if label=='Spoiler blade' and p.normal.y>.9:
        return 'wing'
    # Wrap the wordmark over the two raised central mounting plates too.
    # Keep their projection separate from the underlying spoiler faces.
    if label=='Stay' and abs(p.center.x)<.11 and p.normal.y>.45:
        normal=V((0,sin(math.radians(70)),-cos(math.radians(70))))
        if (p.center-V((0,SPOILER_BASE,.881))).dot(normal)>.0035:
            return 'bracket'


def cut_panels(ob,panels,identify):
    """Split the original surface at the ink boundaries in each projection.

    Constrain the triangulation to every original triangle edge. Interpolating
    positions and split normals within that triangle keeps the curved panel's
    silhouette and shading, including across the new colour seams.
    """
    old=ob.data
    old.calc_loop_triangles()
    roles=json.loads(ob['roles'])
    labels=[roles[i.value] for i in old.attributes['face_role'].data]
    surfaces=([i.value for i in old.attributes['paint_surface'].data]
              if 'paint_surface' in old.attributes else [0]*len(labels))
    new_surfaces=[]
    points=[v.co.copy() for v in old.vertices]
    normals=[c.vector.copy() for c in old.corner_normals]
    groups=defaultdict(list)
    for tri in old.loop_triangles:
        i=tri.polygon_index
        group=identify(old.polygons[i],labels[i])
        if group is not None:
            groups[group].append(tri)
    replaced=defaultdict(list)
    for group,triangles in groups.items():
        project,art=panels[group]
        plane=[]
        index={}
        def vertex(xy):
            if xy not in index:
                index[xy]=len(plane)
                plane.append(V(xy))
            return index[xy]
        domain=[[vertex(project(points[k])) for k in tri.vertices] for tri in triangles]
        edges=[]
        for color,rings in art.layers:
            for ring in rings:
                ids=list(map(vertex,ring))
                edges.extend(zip(ids,ids[1:]+ids[:1]))
        # CDT expects all boundaries to be counterclockwise in the plane.
        # Keep domain in mesh order for barycentric interpolation below.
        def ccw(ids):
            a,b,c=[plane[k] for k in ids]
            return ids if (b-a).cross(c-a)>0 else ids[::-1]
        uv,_,tris,_,_,sources=delaunay_2d_cdt(plane,edges,list(map(ccw,domain)),0,2e-7)
        cache={}
        for ids,owners in zip(tris,sources):
            if not owners:
                continue
            assert len(owners)==1, (group,owners)
            t=owners[0]
            tri=triangles[t]
            poly=tri.polygon_index
            a,b,c=[plane[k].to_3d() for k in domain[t]]
            if abs((b-a).cross(c-a).z)<1e-12:
                continue
            center=sum((uv[i] for i in ids),V((0,0)))/3
            label=art.color_at(*center,labels[poly])
            xyz=[points[k] for k in tri.vertices]
            ns=[normals[k] for k in tri.loops]
            face=[]
            shading=[]
            for i in ids:
                if i not in cache:
                    pt=barycentric_transform(uv[i].to_3d(),a,b,c,*xyz)
                    original=next((k for k in tri.vertices if
                                   (points[k]-pt).length<2e-7),None)
                    if original is None:
                        original=len(points)
                        points.append(pt)
                    cache[i]=original
                face.append(cache[i])
                shading.append(barycentric_transform(uv[i].to_3d(),a,b,c,*ns).normalized())
            if (b-a).cross(c-a).z<0:
                face.reverse()
                shading.reverse()
            if len(set(face))==3:
                replaced[poly].append((face,shading,label))
    faces,corner_normals,metadata=[],[],[]
    for p,label in zip(old.polygons,labels):
        pieces=replaced.get(p.index)
        if not pieces:
            pieces=[(list(p.vertices),[normals[i] for i in p.loop_indices],label)]
        for face,ns,r in pieces:
            if r not in roles:
                roles.append(r)
            faces.append(face)
            corner_normals.extend(ns)
            metadata.append((roles.index(r),p.use_smooth))
            if labels[p.index]=='Spoiler blade' and abs(p.normal.y)>.91:
                if 'wing' not in SURFACES:
                    SURFACES.append('wing')
                new_surfaces.append(SURFACES.index('wing'))
            else:
                new_surfaces.append(surfaces[p.index])
    mesh=bpy.data.meshes.new('Painted panels')
    mesh.from_pydata(points,[],faces)
    mesh.update()
    attr=mesh.attributes.new('face_role','INT','FACE')
    for p,item,(r,smooth) in zip(mesh.polygons,attr.data,metadata):
        p.use_smooth=smooth
        item.value=r
    if any(new_surfaces):
        mesh.attributes.new('paint_surface','INT','FACE').data.foreach_set('value',new_surfaces)
    mesh.normals_split_custom_set(corner_normals)
    ob.data=mesh
    ob['roles']=json.dumps(roles)
    bpy.data.meshes.remove(old)


def cut_livery():
    objects=bpy.data.objects
    shell=objects['Composite body shell']
    grille=Artwork()
    grille.badge('Mint',0,.441,.079,5)
    panels={'hood':(lambda p:(p.x,p.y),hood_art()),
            'tail':(lambda p:(-p.x,p.z),tail_art()),
            'grille':(lambda p:(p.x,p.z),grille)}
    for s in SIDES:
        panels['side',s]=(lambda p,s=s:(s*p.y,p.z),flank_art(s))
        panels['lamp',s]=(lambda p:(p.x,p.z),lamp_art(s))
        panels['rear',s]=(lambda p:(p.x,p.z),rear_lamp_art(s))
        panels['bumper',s]=(lambda p:(p.x,p.z),valance_art(s))

    def panel(p,label):
        x,y,z=p.center
        s=1 if x>0 else -1
        if label in ('Headlamp','Lamp reflector'):
            return 'lamp',s
        if label=='Grille':
            return 'grille'
        if label=='Tail lamp':
            return 'rear',s
        if label=='Rear valance' and .3<abs(x)<.90 and .43<z<.50 and p.normal.y>.4:
            return 'bumper',s
        if label!='Body':
            return
        if y<-.6 and z>.51 and p.normal.z>.60 and abs(x)<.89:
            return 'hood'
        if abs(x)>.89 and Y0<y<Y1 and abs(p.normal.x)>.76 and z<belt(y)-.032:
            return 'side',s
        if y>Y1 and .64<z<.82 and abs(x)<.40 and p.normal.y>.55:
            return 'tail'
    cut_panels(shell,panels,panel)
    cut_panels(objects['Crowned roof panel'],{'roof':(lambda p:(p.y,-p.x),roof_art())},
               lambda p,r:'roof' if r=='Body' else None)
    def rear(p):
        return -p.x,p.z
    wing_panels={'wing':(rear,wing_art()),'bracket':(rear,wing_art(brackets=True))}
    cut_panels(objects['Rear spoiler and adjusters'],wing_panels,wing_panel)


# Map the fine-grained construction labels to shared paint and finish roles.
# Keep face_role intact so the rig's contact diagnostics can still name parts.
FINISHES = {
    'Petrol': 'Body|Arch lip|Spoiler blade|Valve cover|Air cleaner|Seat shell',
    'Jade': 'Side skirt|Roll cage|Harness|Hub cover|Air dam|Ribbon webbing|Lock collar',
    'Mint': 'Coil spring|Spoiler rail|Ignition',
    'Number': 'Release lever|Buckle',
    'Glass': 'Polycarbonate',
    'Lettering': 'Shift knob|Dial',
    'Lens': 'Headlamp|Mirror',
    'Signal red': 'Tail lamp|Caliper|Extinguisher pull|Needle|Bottle|Warning light|Fuel cell|Pull cable',
    'Brass': 'Lamp reflector|Lug nut|Valve|Fire line|Carburetor|Connector|Quick release',
    'Recess': ('Radiator screen|Brake duct|Grille|Pipe interior|Wheel tub|Intake return|'
               'Glazing seal|Tail lamp surround|Headlamp border|Drive belt|Grip|Switch base|'
               'Pointer pivot|Fan shroud|Window trim|Roof liner|Mirror housing|Seat pads'),
    'Rubber': ('Tread|Sidewall|Upper hose|Lower hose|Cage padding|Back cushion|Seat cushion|'
               'Shift boot|Cable|Air filter'),
    'Alloy': ('Gauge bezel|Harness adjuster|Harness roller|Latch plate|Exhaust trim|'
              'Exhaust band|Damper shaft|Damper body|Shift lever|Stay|Retaining rod|'
              'Latch hardware|Pull ferrule|Toggle|Mirror arm|Hub fin|'
              'Wheel stud|Rim lip|Pulley boss|Intake manifold|Panhard rod|Window brace|'
              'Steering shaft|Transmission|Strap|Tie rod|Muffler|Propshaft'),
    'Gunmetal': ('Spun steel|Iron rotor|Exhaust|Headers|Cylinder head|Pulley|'
                 'Steering rack|Pipe wall|Differential|Oil pan|'
                 'Shift plate|Spoke|Radiator|Switch panel|Link cover|Tunnel|Foot well|'
                 'Spring perch|Upright|Pedal|Shelf support|Tank cradle|'
                 'Seat bracket|Trailing link mount|Door plate|Collar|Pull plate|Steering column'),
}
PART_ROLE = {label:r for r,labels in FINISHES.items() for label in labels.split('|')}


def packed_palette(name,rows,data=False):
    """Pack exact 8-bit sRGB or linear data bytes without a disk sidecar."""
    w,h = len(ROLES),len(rows)
    def chunk(kind,payload):
        return struct.pack('>I',len(payload))+kind+payload+struct.pack('>I',zlib.crc32(kind+payload))
    raw = b''.join(b'\0'+b''.join(row) for row in rows)
    png = (b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))+
           chunk(b'IDAT',zlib.compress(raw))+chunk(b'IEND',b''))
    image=bpy.data.images.new(name,width=w,height=h,alpha=False,is_data=data)
    image.source='FILE'
    image.filepath_raw='//'+name+'.png'
    image.pack(data=png,data_len=len(png))
    return image


def paint_car():
    scene=bpy.context.scene
    scene.view_settings.view_transform='Standard'
    mat=bpy.data.materials.new('ChatGPT Racing')
    mat['palette']=json.dumps(dict(roles=ROLES,schemes=list(SCHEMES)))
    nodes,links=mat.node_tree.nodes,mat.node_tree.links
    shader=nodes.get('Principled BSDF')
    def texture(img,y):
        node=nodes.new('ShaderNodeTexImage')
        node.location=(-710,y)
        node.image=img
        node.interpolation='Closest'
        node.extension='EXTEND'
        return node.outputs['Color']
    rows=[[bytes.fromhex(row[k].lstrip('#')) for k in ROLES] for row in SCHEMES.values()]
    links.new(texture(packed_palette('Livery',rows),330),shader.inputs['Base Color'])
    # Roughness and metalness follow the same swatch coordinates. In particular
    # the glass, painted composite, race slicks and metal rims respond differently.
    finishes={'Rubber':(208,0),'Carbon':(148,24),'Recess':(182,0),'Glass':(36,28),
              'Gunmetal':(103,153),'Brass':(85,133),'Alloy':(71,172),'Lens':(53,94)}
    rm=[bytes((255,*finishes.get(k,(78,14)))) for k in ROLES]
    split=nodes.new('ShaderNodeSeparateColor')
    split.location=(-340,-100)
    links.new(texture(packed_palette('Finishes',[rm]*len(rows),True),-20),split.inputs[0])
    links.new(split.outputs[1],shader.inputs['Roughness'])
    links.new(split.outputs[2],shader.inputs['Metallic'])
    # Keep the single material opaque for depth sorting. Transmission is
    # confined to the polycarbonate swatch in viewers that support it.
    glass=[bytes([220 if k=='Glass' else 0]*3) for k in ROLES]
    transmit=texture(packed_palette('Transmission',[glass]*len(rows),True),-390)
    links.new(transmit,shader.inputs['Transmission Weight'])
    v=1-(list(SCHEMES).index(DEFAULT_SCHEME)+.5)/len(SCHEMES)
    for ob in scene.objects:
        if ob.type!='MESH':
            continue
        me=ob.data
        me.materials.append(mat)
        roles=json.loads(ob['roles'])
        us=[(ROLES.index(label if label in ROLES else PART_ROLE.get(label,'Carbon'))+.5)
            /len(ROLES) for label in roles]
        uv=me.uv_layers.new(name='Palette',do_init=False).data
        for p,item in zip(me.polygons,me.attributes['face_role'].data):
            u=us[item.value]
            if roles[item.value]=='Rim lip' and abs(p.center.x)>.136:
                # Strobe marks on the exposed rolled bead turn with the wheel.
                angle=math.atan2(p.center.z,p.center.y)
                rim='Number' if abs(angle)<.15 else 'Mint'
                u=(ROLES.index(rim)+.5)/len(ROLES)
            for i in p.loop_indices:
                uv[i].uv=(u,v)


# Detail charts use the original construction datum, or the spindle/steering
# origin for rotating parts. All coordinates below are lengths, in metres.
RIM_PROFILE=[(.198,.127),(.203,.133),(.202,.139),(.197,.140),
             (.188,.134),(.185,.122),(.185,.079)]
SLICK_PROFILE=[(TIRE_RADIUS,.051),(TIRE_RADIUS-.001,TIRE_WIDTH/2-.043),
               (.336,TIRE_WIDTH/2-.027),(.331,TIRE_WIDTH/2-.017),
               (.323,TIRE_WIDTH/2-.011),(.313,TIRE_WIDTH/2-.006)]


def profile_distance(profile,r,a):
    k=min(range(len(profile)),key=lambda i:math.hypot(r-profile[i][0],a-profile[i][1]))
    return sum(math.dist(profile[j],profile[j+1]) for j in range(k))


def around(a,ref):
    return ref+(a-ref+pi)%tau-pi


def nose_length(x,y):
    a=abs(x)
    t=max(0,min(1,(a-.46)/.49))
    return math.copysign(a-1.05*max(a-.58,0)**2+.84*t*t*(3-2*t)*(y+2.41),x)


def chart_point(zone,pt,ctr):
    x,y,z=pt
    a=abs(x)
    if zone=='flank':
        return y,z
    if zone=='shoulder':
        return y,.84*a-.53*z
    if zone=='lip':
        d=y-(FRONT if ctr.y<0 else REAR)
        h=max(0,z-AXLE_Z)
        u=math.atan2(d,h*ARCH/TREAD_CUT)*.414
        r=math.hypot(d,h*ARCH/TREAD_CUT)-ARCH
        v=np.interp(r,[0,.003,.0138,.0236,.0315],[0,.0058,.0169,.0291,.0377])
        return u+math.copysign(max(0,AXLE_Z-z),d),v
    if zone=='sill':
        return y,z-.39*(a-.94)
    if zone=='splitter':
        v=np.interp(z,[SPLITTER_Z,.036,.059,.070,.076],[0,.0045,.0275,.040,.056])
        return nose_length(x,y),v
    if zone in ('nose','Grille','Headlamp','Radiator screen'):
        return nose_length(x,y),z*1.03
    if zone=='hood':
        return x,y+.22*(z-.75)
    if zone=='deck':
        return x,y+.37*(.881-z)
    if zone=='tail':
        u=.768+.19*math.atan2(a-.768,y-2.30) if a>.768 else a
        return math.copysign(u,x),z-.36*(y-2.50)
    if zone=='roof':
        return x*1.015,y
    if zone in ('pillar','quarter') or zone.startswith('strap'):
        return y,.875*z-.484*a
    if zone=='windshield':
        return x,.90*y+.435*z
    if zone=='backlight':
        return x,.948*y-.318*z
    if zone=='wing':
        return x,.342*y+.94*z
    if zone=='dial':
        return x,(z-.20*y)/sqrt(1.04)
    if zone=='grip':
        def torus(q):
            h=COLUMN.y*q.z-COLUMN.z*q.y
            return math.atan2(h,q.x),math.atan2(COLUMN.dot(q),math.hypot(q.x,h)-.162)
        t,b=torus(pt)
        s,c=torus(ctr)
        return .162*around(t,s),.0175*around(b,c)
    if zone in ('rim','slick'):
        t=around(math.atan2(z,y),math.atan2(ctr.z,ctr.y))
        r=math.hypot(y,z)
        if zone=='rim':
            # Trace the polished outer roll and the powder-coated barrel.
            return .192*t,profile_distance(RIM_PROFILE,r,a)
        # The two shoulders are part of the same strip as the contact band.
        v=SLICK_PROFILE[0][1]+profile_distance(SLICK_PROFILE,r,a)
        return TIRE_RADIUS*t,math.copysign(v,x)
    if zone in ('sidewall','steel','rotor'):
        return y,z
    raise ValueError(zone)


def relax_chart(points,plane):
    """Fit the actual triangle metrics around compound bends. Alternate
    best fitting rotations in the plane with a sparse least squares solve.
    A soft positional weight prevents drift away from the panel datum.
    """
    # The artwork cutter can reconstruct the same edge from either side
    # a fraction of a micron apart. Weld those UV unknowns before solving.
    seed,ids=np.unique(plane.reshape(-1,2),axis=0,return_inverse=True)
    tree=KDTree(len(seed))
    for i,(u,v) in enumerate(seed):
        tree.insert((u,v,0),i)
    tree.balance()
    remap=np.array([min(j for _,j,_ in tree.find_range((u,v,0),1.e-6)) for u,v in seed])
    rows,first,ids=np.unique(remap[ids],return_index=True,return_inverse=True)
    seed=seed[rows]
    ids=ids.reshape(-1,3)
    a,b,c=points.transpose(1,0,2)
    ab,ac=b-a,c-a
    length=np.linalg.norm(ab,axis=1)
    area=np.linalg.norm(np.cross(ab,ac),axis=1)
    if np.any(area<1e-13):
        return plane
    def signed(uv):
        u,v=(uv[:,1:]-uv[:,:1]).transpose(1,0,2)
        return u[:,0]*v[:,1]-u[:,1]*v[:,0]
    winding=np.sign(signed(plane))
    # Unfold each triangle isometrically around its first edge.
    height=area*winding/length
    run=(ab*ac).sum(axis=1)/length
    edges=np.stack([length,run-length+1j*height,-run-1j*height],axis=1)
    w=-(np.roll(edges,1,axis=1)*np.roll(edges.conj(),-1,axis=1)).real/area[:,None]
    source=ids.ravel()
    dest=np.roll(ids,-1,axis=1).ravel()
    def gather(x):
        return np.bincount(source,x)-np.bincount(dest,x)
    anchor=np.bincount(source,np.repeat(area,3))/.22**2+.00001
    diagonal=anchor+np.bincount(source,w.ravel())+np.bincount(dest,w.ravel())
    def apply(x):
        return anchor*x+gather(w.ravel()*(x[source]-x[dest]))
    def solve(x,target):
        b=anchor*x+gather(target.ravel())
        delta=np.zeros_like(x)
        r=b-apply(x)
        p=r/diagonal
        gamma=p@r
        for _ in range(55):
            if gamma<1e-15:
                break
            q=apply(p)
            f=gamma/(p@q)
            delta+=f*p
            r-=f*q
            z=r/diagonal
            g=r@z
            p=z+(g/gamma)*p
            gamma=g
        return x+delta
    z=seed[:,0]+1j*seed[:,1]
    for _ in range(7):
        current=(z[dest]-z[source]).reshape(-1,3)
        t=(current*w*edges.conj()).sum(axis=1)
        rot=t/np.maximum(np.abs(t),1.e-15)
        goal=-w*edges*rot[:,None]
        z=solve(z.real,goal.real)+1j*solve(z.imag,goal.imag)
    # Where a vinyl cut stops at an uncut triangle, hold the extra
    # vertices on its edge. In particular the rear number runs right
    # up to the lip of the recessed tail panel.
    xyz=points.reshape(-1,3)[first]
    pairs,count=np.unique(np.sort(np.stack((source,dest),axis=1),axis=1),
                          axis=0,return_counts=True)
    boundary=pairs[count==1]
    tree=KDTree(len(seed))
    for j in np.unique(boundary):
        tree.insert(xyz[j],int(j))
    tree.balance()
    for i,j in boundary:
        e=xyz[j]-xyz[i]
        length=np.linalg.norm(e)
        if length<1.e-6:
            continue
        for _,k,_ in tree.find_range((xyz[i]+xyz[j])*.5,.5*length+1.e-6):
            if k==i or k==j:
                continue
            f=(xyz[k]-xyz[i])@e/length**2
            if 0<f<1 and np.linalg.norm(xyz[k]-xyz[i]-f*e)<1.e-6:
                z[k]=mix(z[i],z[j],f)
    candidate=np.stack((z.real,z.imag),axis=1)[ids]
    # Preserve the winding of very fine pieces cut by the livery, too.
    for amount in (1.,.75,.5,.25):
        result=mix(plane,candidate,amount)
        if (signed(result)*winding>0).all():
            return result
    return plane


class Chart:
    def __init__(self,key,ob):
        self.key,self.ob=key,ob
        self.faces=[]

    def prepare(self,points,flat_uv,roles):
        self.faces=np.asarray(self.faces)
        self.loops=self.faces.ravel()
        self.points=points[self.faces]
        self.roles=roles[self.faces[:,0]]
        plane=flat_uv[self.faces]
        if self.key[0] in ('shoulder','steel','sill','nose','Headlamp','hood','roof',
                           'deck','tail','pillar','windshield','backlight','splitter'):
            plane=relax_chart(self.points,plane)
        plane=plane*TEXELS_PER_M
        self.uv=plane-plane.min(axis=(0,1))+GUTTER_TX+.5
        self.width,self.height=map(math.ceil,self.uv.max(axis=(0,1))+GUTTER_TX+.5)

    def raster(self):
        # Evaluate the surface at texel centres in the exact triangles used
        # for export, even where a thin piece of lettering splits a panel.
        w,h=self.width,self.height
        positions=np.empty((h,w,3),np.float32)
        paint=np.full((h,w),-1,np.int16)
        for vertices,tri,role in zip(self.points,self.uv-.5,self.roles):
            (u,v),(i,j),(k,l)=tri
            x0,x1=math.ceil(min(u,i,k)),math.floor(max(u,i,k))
            y0,y1=math.ceil(min(v,j,l)),math.floor(max(v,j,l))
            i-=u
            j-=v
            k-=u
            l-=v
            det=i*l-j*k
            if x0>x1 or y0>y1 or abs(det)<1e-10:
                continue
            dx=np.arange(x0,x1+1)-u
            dy=np.arange(y0,y1+1)[:,None]-v
            b=(dx*l-dy*k)/det
            c=(dy*i-dx*j)/det
            mask=(b>=-1e-6)&(c>=-1e-6)&(b+c<=1.000001)
            ys,xs=np.nonzero(mask)
            if len(xs):
                a1,b1,c1=vertices
                positions[ys+y0,xs+x0]=a1+b[mask,None]*(b1-a1)+c[mask,None]*(c1-a1)
                paint[ys+y0,xs+x0]=role
        good=paint>=0
        tile=np.full((h,w),128,np.uint8)
        if good.any():
            tile[good]=surface_paint(self.key,self.ob.name,positions[good].T,paint[good])
            # Guard the light vinyl at boundaries too. A bilinear sample
            # there can otherwise pick up an adjacent gel-coat highlight.
            light_ids=[ROLES.index(k) for k in LIGHT_INKS]
            bright=np.isin(paint,light_ids)
            light_tris=self.uv[np.isin(self.roles,light_ids)]
            if len(light_tris):
                # A narrowing stripe may pass between texel centres.
                # Include a conservative trace along every such edge.
                for tri in light_tris:
                    for a,b in zip(tri,tri[[1,2,0]]):
                        t=np.linspace(0.,1.,math.ceil(2*np.max(np.abs(b-a)))+1)
                        x,y=(a+t[:,None]*(b-a)).astype(int).T
                        bright[y,x]=True
                for axis in (0,1):
                    bright|=np.roll(bright,-1,axis)|np.roll(bright,1,axis)
                tile[bright]=np.minimum(tile[bright],127)
        # Extend the nearest painted edge outwards into the reserved gutter.
        for _ in range(GUTTER_TX):
            old=good.copy()
            for axis,step in ((0,1),(0,-1),(1,1),(1,-1)):
                edge=~good & np.roll(old,step,axis)
                tile[edge]=np.roll(tile,step,axis)[edge]
                good|=edge
        return tile


def panel_charts(ob,off):
    me=ob.data
    me.calc_loop_triangles()
    vertices=[v.co-off if ob.name in ('Body and chassis','Driver window net') else v.co.copy()
              for v in me.vertices]
    zones=me.attributes.get('paint_surface')
    roles=json.loads(ob['roles'])
    labels=[roles[v.value] for v in me.attributes['face_role'].data]
    plane=np.zeros((len(me.loops),2))
    by_face={}
    charts={}
    for p,label in zip(me.polygons,labels):
        zone=SURFACES[zones.data[p.index].value] if zones else None
        if label=='Grip':
            zone='grip'
        elif label=='Dial' and p.normal.y>.9:
            zone='dial'
        if not zone:
            continue
        ids=list(p.loop_indices)
        pts=[vertices[i] for i in p.vertices]
        ctr=sum(pts,V())/len(pts)
        side=0
        if zone in ('flank','shoulder','lip','pillar','quarter','sill','sidewall','Headlamp'):
            side=1 if ctr.x>0 else -1
        if zone=='wing':
            side=1 if p.normal.y>0 else -1
        key=(zone,side,zone=='lip' and ctr.y<0)
        if key not in charts:
            charts[key]=Chart(key,ob)
        by_face[p.index]=charts[key]
        plane[ids]=[chart_point(zone,pt,ctr) for pt in pts]
    for t in me.loop_triangles:
        chart=by_face.get(t.polygon_index)
        if chart:
            chart.faces.append(list(t.loops))
    if zones:
        me.attributes.remove(zones)
    points=np.array(vertices)[[loop.vertex_index for loop in me.loops]]
    inks=np.array([int(uv.uv.x*len(ROLES)) for uv in me.uv_layers[0].data])
    for chart in charts.values():
        chart.prepare(points,plane,inks)
    return list(charts.values())


def pack_charts(charts):
    # Maximal empty rectangles. Try several orderings/rotations before
    # doubling the area. Reserve a border for the neutral UV in every mesh.
    def fit(w,h,order):
        free=[(0,0,w,h-2*GUTTER_TX-4)]
        for c in sorted(charts,key=order,reverse=True):
            choices=[]
            for x,y,a,b in free:
                for r,(cw,ch) in enumerate(((c.width,c.height),(c.height,c.width))):
                    if cw<=a and ch<=b:
                        choices.append((min(a-cw,b-ch),a*b-cw*ch,x,y,cw,ch,r))
            if not choices:
                return False
            _,_,cx,cy,cw,ch,c.rotate=min(choices)
            c.origin=(cx,cy)
            spaces=set()
            for x,y,a,b in free:
                if x>=cx+cw or y>=cy+ch or x+a<=cx or y+b<=cy:
                    spaces.add((x,y,a,b))
                    continue
                if x<cx:
                    spaces.add((x,y,cx-x,b))
                if y<cy:
                    spaces.add((x,y,a,cy-y))
                if x+a>cx+cw:
                    spaces.add((cx+cw,y,x+a-cx-cw,b))
                if y+b>cy+ch:
                    spaces.add((x,cy+ch,a,y+b-cy-ch))
            free=[s for s in sorted(spaces) if not any(
                x<=s[0] and y<=s[1] and x+a>=s[0]+s[2] and y+b>=s[1]+s[3]
                and s!=(x,y,a,b) for x,y,a,b in spaces)]
        return True
    area=sum(c.width*c.height for c in charts)
    print('Padded chart area:',area)
    for power in range(math.ceil(math.log2(area)),32):
        for k in range((power+1)//2,power-4):
            w,h=2**k,2**(power-k)
            for order in (lambda c:max(c.width,c.height),lambda c:c.width*c.height,
                          lambda c:c.width+c.height,lambda c:min(c.width,c.height)):
                if fit(w,h,order):
                    return w,h
    raise ValueError('Could not pack surface detail')


def detail_car(off):
    charts=[]
    meshes=[o for o in bpy.context.scene.objects if o.type=='MESH']
    for ob in meshes:
        charts.extend(panel_charts(ob,off))
    w,h=pack_charts(charts)
    print(f'{len(charts)} detail charts in {w} x {h}',flush=True)
    atlas=np.full((h,w),128,np.uint8)
    uv={ob:np.tile([8.5/w,1-8.5/h],(len(ob.data.loops),1)) for ob in meshes}
    for c in charts:
        x,y=c.origin
        tile=c.raster()
        plane=c.uv.reshape(-1,2)
        if c.rotate:
            tile=tile.T
            plane=plane[:,::-1]
        th,tw=tile.shape
        atlas[y:y+th,x:x+tw]=tile
        uv[c.ob][c.loops]=(plane+(x,y))/(w,h)
    for ob in meshes:
        layers=ob.data.uv_layers
        layers.new(name='Detail',do_init=False).data.foreach_set('uv',uv[ob].astype('f').ravel())
        layers.active_index=0
        layers[0].active_render=True
        ob.data.materials[0]['detail']=DETAIL_FILE
    def chunk(name,data):
        return struct.pack('>I',len(data))+name+data+struct.pack('>I',zlib.crc32(name+data))
    raw=b''.join(b'\0'+row.tobytes() for row in atlas[::-1])
    (HERE/DETAIL_FILE).write_bytes(b'\x89PNG\r\n\x1a\n'+
        chunk(b'IHDR',struct.pack('>IIBBBBB',w,h,8,0,0,0,0))+
        chunk(b'IDAT',zlib.compress(raw,8))+chunk(b'IEND',b''))


# Surface paint. Sample repeatable 3D fields in car space, never image
# coordinates. The two dimensional arguments below are physical distances
# along a panel, a fastener row, or a moving part in its own rest frame.
TX=1/TEXELS_PER_M


def sat(t):
    return np.clip(t,0.,1.)


def smooth(t):
    f=sat(t)
    return f*f*(3-2*f)


def bell(distance,radius):
    return np.exp(-np.square(distance/radius))


def stroke(d,width=SEAM_TX):
    return smooth(.5+width*.5-np.abs(d)/TX)


def interval(x,step):
    return (x+step*.5)%step-step*.5


@lru_cache(maxsize=32)
def field(seed):
    return np.random.default_rng(seed).uniform(-1,1,64**3).astype('f')


def noise(p,scale,seed):
    q=p/np.array(scale,dtype='f').reshape(-1,1)
    b=np.floor(q).astype(np.int32)
    fx,fy,fz=smooth(q-b.astype('f'))
    x,y,z=b
    values=field(seed)
    def row(i,j):
        start=(((z+j)&63)*64+((y+i)&63))*64
        return mix(values[start+(x&63)],values[start+((x+1)&63)],fx)
    return mix(mix(row(0,0),row(1,0),fy),mix(row(0,1),row(1,1),fy),fz)


def grit(p,spacing,radius,seed,rough,depth,stretch=1.):
    # A jittered 3D field of independent rubber fragments. Stretch the
    # footprint in the direction of airflow. Leave space around each cell
    # so a fragment cannot end abruptly at the next cell.
    # Turn each lattice off the body axes to keep the spots from forming
    # rows across a flat hood. The scaling, before rotation, sets the drag.
    t=seed*2.39996
    c,s=cos(t),sin(t)
    rotation=np.array([[c,s,0],[-.8*s,.8*c,.6],[.6*s,-.6*c,.8]],dtype='f')
    q=rotation@(p/np.array([spacing,spacing*stretch,spacing],dtype='f')[:,None])
    cell=np.floor(q).astype(np.int32)
    x,y,z=q-cell.astype('f')-.5
    index=(cell[0]*1597+cell[1]*11003+cell[2]*58171)&262143
    v=field(seed)
    def rand(n):
        return v[(index+36187*n)&262143]
    x-=.212*rand(0)
    y-=.212*rand(1)
    z-=.212*rand(2)
    d=np.sqrt((x+.34*rand(3)*y)**2+(y*.86)**2+(z*(1.12+.26*rand(4)))**2)
    size=radius/spacing*(.91+.37*rand(5)+.25*rough)
    ink=smooth(.5+(size-d)*spacing/(1.15*TX))
    dust=bell(d-size-.88*TX/spacing,1.18*TX/spacing)
    return depth*(ink*np.where(rand(6)>.58,.99,-1.)+.19*dust)


def seam(d):
    return (-SEAM_DEPTH*stroke(d)-JOIN_SHADOW*.52*bell(d,.011)
            +EDGE_LIGHT*stroke(d-3*TX,2.25))


def heads(dx,dy,r=RIVET_RADIUS):
    # Clinched head, compressed dark washer, centre punch.
    t=np.hypot(dx,dy)
    return (RIVET_LIGHT*sat((r-t)/TX+.5)-92*stroke(t-r-TX,2.1)
            -96*stroke(t,2.3)-24*bell(t,2*r))


def pin(x,y):
    r=np.hypot(x,y)
    plate=PIN_LIGHT*.61*sat(.5+(PIN_RADIUS-r)/TX)
    plate+=PIN_LIGHT*(.5*stroke(r-PIN_RADIUS+1.7*TX)-stroke(r-PIN_RADIUS-TX))
    plate-=101*stroke(r-.012,3.6)
    # Spring clip with a closed eye and two offset legs across the post.
    u,v=.89*x+.456*y,.89*y-.456*x
    wire=np.minimum(np.abs(np.hypot(u+.033,v)-.012),
                    np.hypot(np.maximum(0,np.abs(u-.008)-.034),
                             np.abs(v)-(.005+.004*bell(u+.022,.011))))
    return plate-73*stroke(wire,CLIP_TX+3.1)+PIN_LIGHT*1.55*stroke(wire,CLIP_TX)


def shell_hardware(zone,x,y,z):
    a=np.abs(x)
    if zone in ('hood','deck'):
        if zone=='hood':
            leading=y+2.164-.142*(a/.785)**2
            side=.795+.013*(y+1.5)-a
            rear=COWL-.168*(1-(x/base_width(COWL))**2)-y
            d=np.minimum(np.minimum(leading,side),rear)
            # Small corner radius on the lift-off composite hood.
            d-=.25*np.maximum(0,.043-np.abs(leading-side))
            return (seam(d)+pin(a-.417,y+2.058)+pin(a-.715,y+.751)
                    +heads(a-.808,interval(y+.04,RIVET_STEP*1.55))*
                    smooth((y+2.00)/.04)*smooth((rear-.02)/.03)
                    -JOIN_SHADOW*bell(rear,.034))
        d=np.minimum(.754-a,np.minimum(y-BACKLIGHT-.047*(1-(a/.835)**2),2.375-y))
        return (seam(d)+pin(a-.66,y-2.101)-JOIN_SHADOW*bell(y-SPOILER_BASE+.02,.055)
                -JOIN_SHADOW*bell(np.hypot(np.minimum.reduce([np.abs(a-i) for i in (.085,.414,.776)]),
                                           y-SPOILER_BASE+.137),.032))
    if zone in ('nose','splitter'):
        u=a+.88*(y+2.42)*smooth((a-.45)/.51)
        if zone=='splitter':
            return heads(interval(u,.143),z-.05,.006)+EDGE_LIGHT*stroke(z-.060)
        return (heads(interval(u,.152),z-.087,.006)+seam(z-.102)*.85
                -JOIN_SHADOW*bell(z-.073,.024)+.8*heads(interval(u,.182),z-.349)
                +EDGE_LIGHT*.6*stroke(z-.362))
    if zone in ('flank','shoulder','lip','sill'):
        dy=np.where(y<0,y-FRONT,y-REAR)
        h=np.maximum(z-AXLE_Z,0)
        radius=np.hypot(dy,h*ARCH/TREAD_CUT)
        if zone=='lip':
            u=np.arctan2(dy,h*ARCH/TREAD_CUT)*.415+np.sign(dy)*np.maximum(0,AXLE_Z-z)
            return (heads(interval(u,.118),radius-ARCH-.018,.0065)
                    +EDGE_LIGHT*stroke(radius-ARCH-.005)-JOIN_SHADOW*bell(radius-ARCH,.006))
        if zone=='sill':
            return (heads(interval(y,RIVET_STEP),z-.128,.0075)
                    +seam(z-.078)*.71-JOIN_SHADOW*bell(z-.15,.009))
        # Removable nose, tail and door skins, with quarter-turn fasteners.
        d=y-HOOD_START
        for v in (-.832,.84,1.859):
            d=np.where(np.abs(y-v)<np.abs(d),y-v,d)
        joins=seam(d)+heads(d-.021,interval(z-.075,.138))
        if zone=='shoulder':
            return joins*.85+EDGE_LIGHT*.48*stroke(a-.936)
        strip=np.where(y<FRONT,.102,SIDE_FOOT+.002)
        lower=seam(z-strip)+heads(interval(y,.164),z-strip-.022,.007)*smooth((FRONT-y)/.1)
        return (joins+lower*smooth((REAR-y)/.04)
                -.95*JOIN_SHADOW*bell(radius-ARCH-.032,.009))
    if zone=='tail':
        d=z-.558
        return (seam(d)+heads(interval(x,.152),d-.019)
                -JOIN_SHADOW*bell(z-.654,.028)+.67*EDGE_LIGHT*stroke(z-.609))
    if zone=='wing':
        mount=np.minimum.reduce([np.abs(a-i) for i in (.085,.414,.776)])
        return (heads(mount,np.minimum(np.abs(z-.926),np.abs(z-.998)),.009)
                -JOIN_SHADOW*bell(z-.888,.022)+EDGE_LIGHT*.75*stroke(z-1.031))
    if zone=='roof':
        t=(y-ROOF_F)/(ROOF_R-ROOF_F)
        rail=ROOF_W+.012*np.sin(pi*t)-a
        return seam(rail-.03)*.8+heads(rail-.016,interval(y,.154),.006)
    if zone=='pillar':
        return heads(y-.639,interval(z-.038,.11))+.86*seam(y-POST_END)
    return 0.


def window_hardware(zone,x,y,z,glass):
    rear=zone=='backlight'
    a=np.abs(x)
    b=BACKLIGHT if rear else COWL
    t=ROOF_R if rear else ROOF_F
    bw=base_width(b)
    low=b+(.047 if rear else -.168)*(1-(a/bw)**2)
    high=t+(.046 if rear else -.112)*(1-(a/ROOF_W)**2)
    frac=(y-low)/(high-low)
    width=mix(bw,ROOF_W,frac)
    top=(1-frac)*np.hypot(high-low,.29)
    bottom=frac*np.hypot(high-low,.29)
    across=width-a
    row=np.minimum(bottom,top)
    surround=(heads(interval(x,.128),row-.017,.0077)*smooth((across-.04)/.02)
              +heads(across-(.046 if rear else .023),interval(bottom-.072,.116),.0077)
              -.74*JOIN_SHADOW*bell(row-.036,.014))
    shadow=np.minimum(np.minimum(bottom-.085,top-.078),
                      across-(.111 if rear else .08)*width)
    return np.where(glass,-JOIN_SHADOW*bell(shadow,.023),surround)


def detail_material(original,uv_name,pack=False):
    mat=original.copy()
    mat.name=original.name+' · Race night'
    tree=mat.node_tree
    base=tree.nodes.get('Principled BSDF').inputs['Base Color']
    color=base.links[0].from_socket
    tex=tree.nodes.new('ShaderNodeTexImage')
    tex.location=(-750,750)
    tex.image=bpy.data.images.load(str(HERE/mat['detail']))
    tex.image.colorspace_settings.name='Non-Color'
    if pack:
        tex.image.pack()
    coords=tree.nodes.new('ShaderNodeUVMap')
    coords.location=(-980,750)
    coords.uv_map=uv_name
    tree.links.new(coords.outputs['UV'],tex.inputs['Vector'])
    multiply=tree.nodes.new('ShaderNodeVectorMath')
    multiply.location=(-435,620)
    multiply.operation='MULTIPLY'
    tree.links.new(color,multiply.inputs[0])
    tree.links.new(tex.outputs['Color'],multiply.inputs[1])
    gain=tree.nodes.new('ShaderNodeVectorMath')
    gain.location=(-225,620)
    gain.operation='SCALE'
    gain.inputs['Scale'].default_value=2.
    tree.links.new(multiply.outputs[0],gain.inputs[0])
    tree.links.new(gain.outputs[0],base)
    return mat


def road_wear(zone,p,dark):
    x,y,z=p
    # More fallout on the outside of the car, particularly low down on
    # the right side. The fine mist carries over the hood towards the cowl.
    coarse=noise(p,FILM_SCALE,FILM_SEED)
    grain=noise(p,FILM_FINE,FILM_SEED+1)
    fine=noise(p,.005,FILM_SEED+2)
    a=np.abs(x)
    front=smooth((-y-.66)/1.66)
    low=smooth((.66-z)/.58)
    load=.13+.77*front+.59*low+.31*smooth((y-1.9)/.52)
    dust=load*(.52+.42*coarse+.48*grain+.62*fine)
    contrast=np.where(dark,1.25,-1.)
    d=FILM_STRENGTH*dust*contrast
    # Tangential fans start at each opening and trail backwards, tapering
    # into the painted number and the rear quarter.
    behind=np.where(y<.7,y-FRONT-ARCH,y-REAR-ARCH)
    plume=(smooth((behind+.19)/.17)*bell(np.maximum(0,behind),SPRAY_LENGTH)
           *bell(z-.206-.19*behind,SPRAY_HEIGHT)*smooth((a-.72)/.19))
    flow=np.array([x,y,z-y*.20])
    dragged=noise(flow,(.025,.165,.011),SPRAY_SEED)
    d+=contrast*SPRAY_STRENGTH*plume*(.5+.59*dragged+.4*coarse+.67*fine+.45*grain)
    hot=sat(.23+1.14*front+.42*low+.97*plume)
    if zone in ('roof','pillar','deck','wing','shoulder'):
        hot*=.48
    pepper=grit(p,GRIT_SPACING,GRIT_RADIUS,GRIT_SEED,fine,GRIT_DEPTH,1.32)
    pickup=grit(p,MARBLE_SPACING,MARBLE_RADIUS,MARBLE_SEED,grain,MARBLE_DEPTH,1.96)
    d+=hot*(pepper+pickup)*np.where(dark,1.25,1.)
    if zone in ('flank','sill','lip','nose','splitter','tail'):
        # Broken scuffs, strongest at the sacrificial bottom edge.
        edge=np.where(y<FRONT,.047,np.where(y>REAR,.31,.061))
        drag=noise(p,(.041,SCUFF_LENGTH,TX*SCUFF_TX),SCUFF_SEED)
        on_edge=bell(z-edge,.055)+.5*plume
        if zone in ('nose','splitter'):
            drag=noise(p,(SCUFF_LENGTH,.04,TX*SCUFF_TX),SCUFF_SEED)
        d+=SCUFF_LIGHT*on_edge*(1.25*drag+.48*fine)
    if zone in ('flank','sill','lip'):
        dy=y-PIPE_EXIT
        drift=noise(flow,(.019,.117,.022),SOOT_SEED)
        soot=bell(np.maximum(0,dy-.045),SOOT_LENGTH)*smooth((dy+.135)/.115)
        soot*=bell(z-.113-.22*np.maximum(0,dy),SOOT_WIDTH+.082*np.maximum(0,dy))
        d-=SOOT_DEPTH*soot*sat(.98+.3*drift+.19*grain+.15*fine)
        # Partial tyre transfer, with separated shoulder ribs and a short
        # horizontal smear. No metal showing through or missing bodywork.
        u=y-np.where(x>0,-.574,.645)
        v=z-np.where(x>0,.416,.346)
        r=np.hypot(u,v)
        texture=noise(np.array([x,u,r]),(.037,.082,.008),RUB_SEED)
        width=r-RUB_RADIUS-.011*coarse
        arc=bell(width,RUB_BAND)+.5*bell(width+.071,.013)
        arc*=np.where(x>0,1.,.57)*smooth((.14-v)/.17)*smooth((.27+u)/.2)
        d-=RUB_STRENGTH*arc*sat(.73+.71*texture+.34*grain+.28*fine)
        d+=SCUFF_LIGHT*.41*arc*drag
    return d


def raised_letters(u,v):
    # Debossed edges around raised, slanted rubber type. u is arc length.
    # Coordinates run from (0,0) bottom left to (4,4) top right.
    strokes=[
        ('00043443423202','2240'),
        ('00143440','0131'),
        ('4334140301103041',),
        ('2024','04143444','00103040'),
        ('00044044',),
        ('433414030110404222',),
    ]
    width=MOLD_HEIGHT*.82
    pitch=width+.016
    x=u+pitch*2.5+width*.5-.22*(v-MOLD_HEIGHT*.5)
    dist=np.full_like(x,1.)
    for i,letter in enumerate(strokes):
        for line in letter:
            points=[(i*pitch+int(a)*width/4,int(b)*MOLD_HEIGHT/4)
                    for a,b in zip(line[::2],line[1::2])]
            for (a,b),(c,d) in zip(points,points[1:]):
                dx,dy=c-a,d-b
                f=sat(((x-a)*dx+(v-b)*dy)/(dx*dx+dy*dy))
                dist=np.minimum(dist,np.hypot(x-a-f*dx,v-b-f*dy))
    return MOLD_LIGHT*(1.72*stroke(dist,3.4)-.75*stroke(dist,6.5))


def wheel_paint(zone,p,name):
    x,y,z=p
    r=np.hypot(y,z)
    index=(2 if 'rear' in name else 0)+(1 if 'Right' in name else 0)
    angle=np.arctan2(z,y)
    fine=noise(p,.005,SLICK_SEED+index)
    rough=noise(p,SLICK_GRAIN,SLICK_SEED+index)
    if zone=='slick':
        # Directional scrub around the entire circumference. Dense curled
        # pickup at the two soft shoulders, smoother hot centre.
        a=np.abs(x)
        band=smooth((a-.075)/.062)
        streak=noise(p,(SLICK_TX*TX,.091,.091),SLICK_SEED+8+index)
        peel=grit(p,.036,.008,SLICK_SEED+12+index,fine,104,1.19)
        rubber=.22+.53*fine+.58*streak+.4*rough
        return SLICK_CONTRAST*rubber+band*(peel+34*fine)-46*stroke(a-.122)
    if zone=='sidewall':
        d=19*fine+23*rough-58*bell(r-.196,.019)
        for radius in (.217,.229,.289,.305):
            d+=BEAD_LIGHT*(stroke(r-radius,BEAD_TX)-stroke(r-radius-.006,BEAD_TX))
        d+=29*bell(r-.299,.013)*np.sin(136*angle)
        outward=(x>0) if 'Left' in name else (x<0)
        # The tyre chalk and the wheel's index mark rotate together.
        t=np.where(x>0,1.,-1.)*np.arctan2(y,z)
        u=.259*t
        brand=(np.abs(u)<.183)&outward
        d[brand]+=raised_letters(u[brand],r[brand]-.238)
        lower=.252*(np.abs(t)-pi)
        d+=outward*bell(lower,.132)*stroke(r-.257,11)*stroke(interval(lower,.019),3)*45
        chalk=noise(p,.008,CHALK_SEED+index)
        pos=angle*.255+.19*(r-.25)
        d+=outward*CHALK_LIGHT*sat(.92+.68*chalk)*(
            stroke(pos,CHALK_WIDTH/TX)*bell(r-.239,.033)+
            stroke(pos-.021,CHALK_WIDTH/TX*.76)*bell(r-.232,.022))
        d-=outward*50*bell(t+.99,.4)*bell(r-.265,.031)*sat(.74+.76*rough)
        return d
    dust=noise(p,BRAKE_SCALE,BRAKE_SEED+index)
    if zone=='steel':
        studs=np.hypot(r-.130,.13*interval(angle-pi/2,tau/5))
        return -BRAKE_DUST*(.36+.27*dust+.36*fine+.76*bell(studs,.028))+41*stroke(r-.165)
    if zone=='rim':
        return (-BRAKE_DUST*(.26+.34*dust+.25*fine+.58*sat((.131-np.abs(x))/.052))
                +SCUFF_LIGHT*sat(1.6*fine+.58*rough)*bell(r-.202,.006))
    return -BRAKE_DUST*(.23+.27*rough)+26*np.sin(415*r)+17*fine


def cockpit_paint(zone,p):
    x,y,z=p
    if zone=='grip':
        t=np.arctan2(COLUMN.y*z-COLUMN.z*y,x)
        thumb=bell(np.abs(x)-.166,.026)
        return GRIP_LIGHT*(.6*noise(p,GRIP_SCALE,GRIP_SEED)+.5*thumb+
                           .3*noise(p,.005,GRIP_SEED+1))-.8*SEAM_DEPTH*stroke(interval(t,.524)*.162)
    if zone=='dial':
        # Gauge centres and radii are taken from the dashboard layout.
        d=np.zeros_like(x)
        for offset,h,rad in GAUGES:
            u=x+SEAT_X+offset
            v=(z-.673-.2*(y+.354))/sqrt(1.04)-h
            r=np.hypot(u,v)
            theta=np.arctan2(u,v)
            count=16 if offset==0 else 8
            ring=(r>.43*rad)&(r<.76*rad)&(np.abs(theta)<2.43)
            d-=DIAL_DEPTH*ring*stroke(interval(theta,4.72/count)*r,DIAL_TX)
            d-=DIAL_DEPTH*.74*stroke(r-.76*rad)
        return d
    i=int(zone[6:])
    f=(z-NET_BOTTOM)/(NET_TOP-NET_BOTTOM)
    if zone[5]=='V':
        seam_at=y-mix(-.078+.163*f,.562,i/9)
        along=z
    else:
        t=(y+.078-.163*i/4)/(.64-.163*i/4)
        seam_at=(z-mix(NET_BOTTOM,NET_TOP,i/4)+.006*np.sin(np.pi*t))*1.145
        along=y
    woven=noise(p,.006,WEB_SEED)
    edge=NET_STRAP*.5-.004
    return WEB_DEPTH*(.56*woven-.83*stroke(np.abs(seam_at)-edge,WEB_TX)
                      +.44*stroke(interval(along,.015),2.1)*stroke(np.abs(seam_at)-edge,WEB_TX))


LIGHT_INKS=('Mint','Number','Lens','Lettering','Signal red','Brass','Alloy')


def surface_paint(key,name,p,ink):
    zone,side,front=key
    x,y,z=p
    dark=np.isin(ink,[ROLES.index(v) for v in ('Petrol','Carbon','Recess','Rubber','Glass')])
    if zone in ('sidewall','slick','rim','steel','rotor'):
        d=wheel_paint(zone,p,name)
    elif zone.startswith('strap') or zone in ('grip','dial'):
        d=cockpit_paint(zone,p)
    elif zone in ('Grille','Radiator screen'):
        # Diamond mesh in the intake openings, clear of the grille badge.
        u=x+.26*np.sign(x)*np.maximum(0,np.abs(x)-.35)**2
        mesh=np.minimum(np.abs(interval(u+1.28*z,MESH_PITCH)),
                        np.abs(interval(u-1.28*z,MESH_PITCH)))
        d=np.where(dark,MESH_LIGHT*stroke(mesh,MESH_TX*1.4)-46,0.)
    elif zone in ('windshield','backlight','quarter'):
        d=0. if zone=='quarter' else window_hardware(zone,x,y,z,ink==ROLES.index('Glass'))
        f=noise(p,.012,GLASS_SEED)
        d+=grit(p,GLASS_SPACING,GRIT_RADIUS*1.35,GLASS_SEED,f,GLASS_DUST,1.46)
        d+=f*6
    else:
        d=road_wear(zone,p,dark)+shell_hardware(zone,x,y,z)
        if zone in ('Headlamp','tail'):
            lens=np.isin(ink,[ROLES.index(k) for k in ('Signal red','Brass','Alloy','Lens')])
            d-=LENS_DEPTH*lens*stroke(interval(z-.06*np.abs(x),LENS_PITCH),2.2)
    # Coloured vinyl picks up dark rubber and dust instead of reflecting it
    # like the navy gel coat. Keep high values off the lightest swatches.
    light=np.isin(ink,[ROLES.index(k) for k in LIGHT_INKS])
    d=np.where(light & (d>0),-.39*d,d)
    return np.uint8(np.clip(np.rint(128+d),5,251))


if __name__=='__main__':
    main()

