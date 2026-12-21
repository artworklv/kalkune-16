"""Kalkūnes 22 | model geometry in metres. All dimensions below are modelling assumptions.
This file is shared by the Blender, plan and QA scripts. No dependencies outside Python.
Local u goes left to right while facing the stair facade in A/B. v points to the loggias.
"""
import json, math, csv, itertools
from pathlib import Path
from collections import Counter
ROOT=Path(__file__).resolve().parents[1]
L=32.0; D=12.4; G=4.0; J=6.4; W=D+G
H=2.8; Z=.48; TOP=Z+5*H; ROOF=TOP+1.23; T=.22
LEVELS=['B1','F1','F2','F3','F4','F5','ATT','ROOF']
elements=[]; holes=[]; stairs=[]; ports=[]
# Horizontal connection inside J. X runs towards B, Y runs inward from A.
PATH_J=[(-7.94,-1.23),(-7.94,2.65),(5.4,2.65)]
GATE_A=(7.29,8.59)
GATE_J=(2.0,3.30)
GATE_B=(9.10,10.40)
# The outer passage crosses the F1 connection at the same elevation.
# Grade transitions run perpendicular to the actual A-J-B route.
def grade(y):
 return max(0.,min(Z,Z*y/1.90,Z*(J-y)/(J-3.40)))
def xy(w,u,v):
 if w=='A':return (-v,u-L)
 if w=='B':return (L+G-u,D-v)
 if w=='J':return (u-D,v)
 raise KeyError(w)
def rect(w,x,y,r,t):
 a,b=xy(w,x,y);c,d=xy(w,r,t)
 return (min(a,c),min(b,d),max(a,c),max(b,d))
def zlev(f):return Z+H*(f-1)
def level(f):return LEVELS[f]
def start(w,f):
 global wing,fl,z,top
 wing=w;fl=f;z=zlev(f);top=z+H-T
def box(cat,mat,a,b,c,d,lo,hi,tag=''):
 assert b>a+.00001 and d>c+.00001 and hi>lo+.00001,(wing,fl,cat,a,b,c,d,lo,hi)
 x,y,X,Y=rect(wing,a,c,b,d)
 elements.append((wing,level(fl),cat,mat,*(round(v,5) for v in [x,y,lo,X,Y,hi]),tag))
def wall(axis,p,l,r,gaps=(),t=.14,mat='Silicate',cat='Partitions',lo=None,hi=None):
 # straight wall, openings measured along wall. All doors are geometric gaps.
 lo=z if lo is None else lo; hi=top if hi is None else hi
 def segment(s,e,a,b):
  if e-s<.0001 or b-a<.0001:return
  coords=(s,e,p-t/2,p+t/2) if axis=='h' else (p-t/2,p+t/2,s,e)
  box(cat,mat,*coords,a,b)
 prev=l
 for g in sorted(gaps):
  s,e=g[:2];h=2.09 if len(g)<3 else g[2]
  assert s>=prev-1e-5 and s<e and e<=r+1e-5,(axis,p,g,l,r)
  segment(prev,s,lo,hi)
  segment(s,e,lo+h,hi)
  prev=e
 segment(prev,r,lo,hi)
def vert(*a,**k):wall('v',*a,**k)
def horiz(*a,**k):wall('h',*a,**k)
def slab(bounds,voids,lo,hi,cat='Slab',mat='Cast'):
 # decompose plate into contact-free strips around true voids
 x0,x1,y0,y1=bounds
 xx=sorted(set([x0,x1]+[a for v in voids for a in v[:2] if x0<a<x1]))
 for a,b in zip(xx,xx[1:]):
  cur=y0
  for c,d in sorted((c,d) for l,r,c,d in voids if r>a and l<b and d>y0 and c<y1):
   if c>cur+1e-5:box(cat,mat,a,b,cur,min(y1,c),lo,hi)
   cur=max(cur,d)
  if cur<y1-1e-5:box(cat,mat,a,b,cur,y1,lo,hi)
# service riser type, min/max u, min/max v; no grilles, caps or shafts spanning voids.
def risers(w):
 if w=='J':return [('V',1.0,1.56,2.50,3.04),('S',9.42,10.06,4.76,5.60)]
 return [(kind,c+a,c+b,p,q) for c in (8,24) for kind,a,b,p,q in
   [('V',-2.54,-1.98,3.66,4.26),('S',1.98,2.65,3.55,4.30),('T',2.24,2.78,7.36,8.06)]]
def service(w,f):
 for i,(kind,l,r,p,q) in enumerate(risers(w)):
  key=w+'-'+kind+str(i+1).zfill(2);t=.10
  if f==0:
   a,b,c,d=rect(w,l,p,r,q)
   holes.append(dict(id=key,wing=w,type=kind,x0=round(a,4),y0=round(b,4),x1=round(c,4),y1=round(d,4),bottom_m=round(z,3),top_m=round((TOP+.40 if w=="J" else ROOF)+(.41 if kind=="V" else .20),3)))
  if f==7:low,high=(TOP+.40 if w=="J" else ROOF)+.045,(TOP+.40 if w=="J" else ROOF)+(.41 if kind=='V' else .2)
  elif f==6:low,high=TOP,(TOP+.40 if w=="J" else ROOF)-.16
  else:low,high=z,top
  if kind=='T' and f<6:continue
  # U-shaped casing with unclosed local -v side; roof has an open curb
  casing='Cast' if f==7 or kind=='S' else 'Silicate'
  span='OpenDucts'
  for a in [l-t,r]:box(span,casing,a,a+t,p,q+t,low,high,key)
  box(span,casing,l,r,q,q+t,low,high,key)
  if f==7:box(span,casing,l-t,r+t,p-t,p,low,high,key)
def coreholes(w,f):
 if not f:return []
 # inner steps never coincide with a floor plate. f=1 separate descent from first floor.
 if w=='J':return []
 if f==1:return [(c-1.42,c-.18,4.48,9.33) for c in [8,24]]+[(c+.04,c+1.41,0,1.63) for c in [8,24]]
 if f<=5:return [(c-1.42,c+1.42,0,2.85) for c in [8,24]]
 if f==6:return [(c-.54,c+.54,3.12,4.14) for c in [8,24]]
 return []
def decks(w,f):
 b=(0,L,0,D) if w!='J' else (0,W,0,J)
 voids=coreholes(w,f)
 if f:voids += [v[1:] for v in risers(w)]
 if f==7:
  roof=ROOF if w!='J' else TOP+.40
  slab(b,voids,roof-.16,roof,'Roof','Cast')
  slab(b,voids,roof,roof+.045,'Roof','Bitumen')
 else:
  if w=='J' and f==1:
   # Walkway for the side doors is coplanar with F1. The ground falls
   # towards the two outdoor mouths. All steps are confined to A and B.
   slab((0,D,0,J),voids+[(JL,D,3.8,J)],z-T,z)
   for a,b,y0,y1 in ((D,W,0,1.90),(D,W,1.90,3.40),(D,W,3.40,J),(JL,D,3.8,J)):
    box('Grade','Cast',a,b,y0,y1,-.15,max(grade(y0),grade(y1)),'exterior')
  else:slab(b,voids,z-T,z)
  if w=='J' and 1<=f<=5:
   box('Slab','Cast',3.38,6.22,J,J+.48,z-T,z)
def flight(x1,x2,v1,v2,h0,h1,n,tag):
 # continuous inclined concrete underside follows the full run
 a,b=xy(wing,x1,v1);c,d=xy(wing,x2,v1);e,g=xy(wing,x1,v2)
 stairs.append((wing,level(fl),tag,a,b,c,d,e,g,h0,h1,n))
def mainstairs(f,c):
 tag=wing+str(1 if c==8 else 2)
 if f==0:
  flight(c-1.4,c-.2,9.31,4.50,z,z+H,16,tag+'-B')
  return
 if f==1:
  # Lower slab in the entrance and 3 treads up to floor 1
  box('Entry','Cast',c-1.42,c+1.42,-.95,0,-.16,0)
  box('Entry','Cast',c+.04,c+1.41,0,.5,-.16,0)
  flight(c+.04,c+1.41,.50,1.63,0,Z,3,tag+'-E')
 if 1<=f<5:
  mid=z+(1.80 if f==1 else H/2)
  flight(c-1.39,c-.06,2.85,.38,z,mid,(11 if f==1 else 9),tag+'-a')
  box('MidLanding','Cast',c-1.42,c+1.42,-.95,.38,mid-.16,mid)
  flight(c+.06,c+1.39,.38,2.85,mid,z+H,(7 if f==1 else 9),tag+'-b')
def plate(a,b,y0,y1,lo,hi,cat='Ribbon',mat='WashedStone'):
 if b-a>.0002 and hi-lo>.0001:box(cat,mat,a,b,y0,y1,lo,hi)
def infill(l,r,y0,y1,lo,hi,isback=False):
 # removable, recessed chalk-coloured blocking evident in the photographs
 if fl==1:
  d=y1-.1 if not isback else y0+.02
  box('Boarding','Closure',l,r,d,d+.08,lo,hi)
def band(l,r,y,op,back=False):
 a,b=(y-.29,y) if back else (y,y+.29)
 # ribbon panels. Edges close against the outside edge of each slab.
 lip0,lip1=(b,b+.058) if back else (a-.058,a)
 sill=.80;head=2.28
 plate(l,r,a,b,z,z+sill);plate(l,r,a,b,z+head,top)
 plate(l,r,lip0,lip1,z-T,z)
 prev=l
 for x,X in op:
  assert prev<=x<X<=r,(wing,fl,l,r,op)
  plate(prev,x,a,b,z+sill,z+head)
  infill(x,X,a,b,z+sill,z+head,back)
  prev=X
 plate(prev,r,a,b,z+sill,z+head)
def entryfront(f):
 # The most complete views show two sets of four narrow paired windows per wing
 for i,c in enumerate((8,24)):
  mainstairs(f,c)
  l=c-1.59;r=c+1.59
  low=z if f>1 else -.09
  box('Core','Silicate',l-.10,l+.17,-1.24,0,low,z+H)
  box('Core','Silicate',r-.17,r+.10,-1.24,0,low,z+H)
  if f<5:
   windows=[(c-.98,c-.28),(c+.28,c+.98)]
   bot=z+1.4+.68;up=bot+1.15
  else:windows=[];bot=up=z+H
  if f==1:
   horiz(-1.095,l+.17,r-.17,[(c-.045,c+1.245,2.04)],t=.29,cat='Core',lo=-.09,hi=bot)
   infill(c-.045,c+1.245,-1.24,-.95,0,1.95)
   plate(l-.09,r+.09,-1.36,-1.24,1.96,2.06,'Entry','Cast')
  else:
   low=z+.525 # previous strip top = previous z+3.23
   plate(l+.17,r-.17,-1.24,-.95,low,bot,'Core','RainBrick' if f==5 else 'Silicate')
  if windows:
   for a,b in [(l+.17,c-.98),(c-.28,c+.28),(c+.98,r-.17)]:plate(a,b,-1.24,-.95,bot,up,'Core','Silicate')
   plate(l+.17,r-.17,-1.24,-.95,up,up+.095,'Lintel','Cast')
 # panel fields are mirrored around each staircase; some masonry inserts were never installed
 for i,(l,r) in enumerate([(.33,6.31),(9.69,15.84),(16.16,22.31),(25.69,31.67)]):
  reverse=i in [1,3]
  if (wing,i,f) in [('A',0,2),('B',3,4),('B',3,5)]:op=[(l+.025,r-.025)]
  else:
   op=[(l+.32,l+2.94),(r-1.99,r-.56)]
   if reverse:op=[(l+r-b,l+r-a) for a,b in reversed(op)]
   if (i,f) in [(1,3),(2,2)] and wing=='A':op=[(l+.32,l+1.78),(l+2.7,r-.31)]
  band(l,r,0,op)
 for a in [0,15.84,31.67]:box('Pilaster','Silicate',a,a+(.32 if a>1 and a<30 else .33),-.16,0,z-T,z+H-T)
def loggias(f):
 # ordered in local u (look at the back from +v to read right to left)
 if wing=='A':cols=[(0,6.4,'deck'),(6.4,12.8,'pair'),(12.8,16,'deck'),(16,22.4,'deck'),(22.4,28.8,'pair'),(28.8,32,'deck')]
 else:cols=[(0,3.2,'deck'),(3.2,6.4,'one'),(6.4,12.8,'pair'),(12.8,16,'deck'),(16,19.2,'deck'),(19.2,22.4,'one'),(22.4,28.8,'pair'),(28.8,32,'deck')]
 for i,(a,b,typ) in enumerate(cols):
  l=a+(.33 if a==0 else .19);r=b-(.33 if b==L else .19)
  if typ=='deck':
   # Floor-to-ceiling side blades, bare slab, a stub at the recessed opening. No rail or glazing.
   j=D-1.39
   xx=l+.27 if i%2 else r-1.29
   if r-l>4:
    start=l+.37;end=r-.36
    openings=[(start,start+1.12,0),(start+1.48,end,.67)]
   else:openings=[(xx,xx+1.03,0)]
   s=l
   for left,right,lip in openings:
    plate(s,left,j-.26,j,z,top,'Recess')
    plate(left,right,j-.26,j,z,z+lip,'Recess')
    plate(left,right,j-.26,j,z+2.2,top,'Recess')
    infill(left,right,j-.26,j,z+lip,z+2.2,True)
    s=right
   plate(s,r,j-.26,j,z,top,'Recess')
   plate(l,r,D,D+.13,z-T,z,'DeckEdge','Cast')
   plate(l,r,D+.13,D+.16,z-.028,z+.02,'DeckEdge','Weathered')
   # small incomplete low concrete pieces at back of open loggia, no railing
   x0=(l+.08 if i%2==0 else r-1.36)
   plate(x0,x0+1.27,D-.35,D-.13,z,z+.63,'SillStub')
  elif typ=='one':
   op=[(l+.48,r-.54)]
   if f==3:op=[(l+.07,r-.025)]
   band(l,r,D,op,True)
  else:
   op=[(l+.55,l+1.76),(r-2.84,r-.26)]
   if wing=='B' and f==3 and i==2:op=[(l+.55,r-.23)]
   if wing=='B' and f==1:op=[(l+.55,l+1.76),(l+2.13,l+3.20),(l+3.43,r-.26)]
   band(l,r,D,op,True)
   if wing=='B' and f==1:
    # deep opening at grade in the wide window bay
    for idx in range(len(elements)-1,-1,-1):
     v=elements[idx]
     if v[0]==wing and v[1]==level(f) and v[2]=='Ribbon' and abs(v[6]-z)<.00001 and abs(v[9]-z-.80)<.00001:
      elements.pop(idx);break
    plate(l,l+2.13,D-.29,D,z,z+.8);plate(l+3.20,r,D-.29,D,z,z+.8)
    infill(l+2.13,l+3.20,D-.29,D,z,z+.8,True)
  if i:
   k=.19
   if typ=='deck' or cols[i-1][2]=='deck':
    box('DeckCheeks','Silicate',a-k,a+k,D-1.69,D+.21,z,top)
   else:box('Pilaster','Silicate',a-k,a+k,D-.29,D+.15,z,top)
   box('Pilaster','Silicate',a-k,a+k,D,D+.21,top,z+H)
 for a in [0,L-.33]:box('DeckCheeks','Silicate',a,a+.33,D,D+.21,z-T,top)
def walls(f):
 # transverse loadbearing walls, upright joints and incomplete room partitions
 m='Silicate' if f else 'Foundation'
 t=.33
 if f:
  for a,b,ma in [(0,4.7,m),(4.7,7.77,'RainBrick' if f in (4,5) else m),(7.77,D,m)]:
   vert(.165,a,b,[],t,ma,'EndWall')
 else:vert(.165,0,D,[],t,m,'EndWall')
 gates=([GATE_A]+([(2.63,3.83)] if f else [])) if wing=='A' else [GATE_B]
 vert(L-t/2,0,D,gates,t,m,'EndWall')
 vert(16,.30,D-1.69,[(5.07,6.37)] if f==0 else [],.32,m,'Structure')
 for c in [8,24]:
  if f==0:
   mainstairs(f,c)
   for xx in [c-1.6,c+1.6]:vert(xx,.3,D-.3,[(2.91,4.15),(9.71,10.99)],.31,m,'Structure')
   for k in (-1,1):
    a,b=sorted([c+k*1.76,c+k*7.65])
    horiz(4.89,a,b,[(a+2.3,a+3.46)],.22,m,'Structure')
    horiz(8.7,a,b,[(a+1.2,a+2.26),(a+4.0,a+5.0)],.15,m)
    vert(a+3.28,8.78,D-.3,[],.12,m)
  else:
   for sg in (-1,1):
    u=c+1.6*sg
    vert(u,.29,D-1.69,[(3.01,4.06),(8.66,9.58)],.36,m,'Structure')
    l,r=sorted([c+sg*1.78,c+sg*7.64])
    A=lambda a:c+sg*a
    def openings(*pairs):return [tuple(sorted([A(a),A(b)])) for a,b in pairs]
    # Service spaces are open, sills stop short of clear channel footprint.
    vert(A(4.53),.29,5.245,[(3.31,4.27)],.13,m)
    horiz(5.32,l,r,openings((2.08,3.19),(5.6,6.55)),.15,m)
    horiz(7.10,l,r,openings((3.11,4.17),(5.64,6.6)),.13,m)
    if f in (2,3,4) and sg>0:
     vert(A(4.8),7.17,10.69,[(7.63,8.52)],.12,m)
    vert(A(4.1),5.41,7.03,[],.12,m)
   horiz(4.415,c-1.42,c+1.42,[(c-1.42,c-.18),(c+.16,c+1.25)] if f==1 else [(c-.54,c+.54)],.12,m)
   if f!=1:horiz(7.7,c-1.42,c+1.42,[(c-.48,c+.43)],.13,m)
   if f==1:vert(c-.09,4.49,9.33,[],.145,m)
 if not f:
  for a in [.15,D-.15]:
   horiz(a,.33,L-.33,[],.3,m,'Basement',hi=(z+H-.64 if a<1 else top))
   if a<1:
    horiz(a,.33,L-.33,[(8.04,9.41,1),(24.04,25.41,1)],.30,m,'Basement',lo=z+H-.64,hi=top)
def attic():
 for a in [0,L-.33]:
  box('EndWall','Silicate',a,a+.33,0,D,TOP,ROOF-.16)
 for i in [3.2,6.4,9.6,12.8,16,19.2,22.4,25.6,28.8]:
  # open ventilation strip on the back of the building
  box('Vents','Silicate',i-.18,i+.18,D-.3,D+.09,TOP,TOP+.44)
 for i in range(10):
  a=i*3.2+.013;b=a+3.174
  plate(a,b,D-.29,D+.055,TOP+.44,ROOF-.16,'Vents')
  plate(a,b,D,D+.055,TOP-T,TOP,'Vents')
  if i not in (2,7):
   plate(a,b,-.035,.29,TOP+.44,ROOF-.16,'Vents')
   plate(a,b,-.035,0,TOP-T,TOP,'Vents')
  if i in (0,5,9):
   mid=[.17,16,31.83][[0,5,9].index(i)]
   box('Vents','Silicate',mid-.16,mid+.16,-.16,0,TOP,ROOF-.16)
 for c in (8,24):
  box('Core','RainBrick',c-1.69,c+1.69,-1.24,-.95,TOP,ROOF-.16)
  for x in [c-1.69,c+1.42]:box('Core','Silicate',x,x+.27,-.95,0,TOP,ROOF-.16)
  box('Cap','Cast',c-1.75,c+1.75,-1.32,0,ROOF-.16,ROOF+.035)
 for a in [6.4,9.6,16,22.4,25.6]:
  vert(a,.29,D-.31,[(4.97,6.01)],.24,'Silicate','Attic',lo=TOP,hi=ROOF-.16)
def coping():
 for a in [-.125,D+.025]:
  box('Cap','Weathered',-.09,L+.09,a,a+.10,ROOF-.08,ROOF+.125)
  box('Cap','Cast',-.09,L+.09,a-.035,a+.135,ROOF+.125,ROOF+.17)
 for a in [-.105,L-.32]:
  box('Cap','Weathered',a,a+.425,-.02,D+.02,ROOF,ROOF+.125)
 for i in range(1,10):
  if i%2==0:box('RoofSeam','Weathered',3.2*i,3.2*i+.055,.02,D-.03,ROOF+.045,ROOF+.061)
# Rear face of the short link. The court side is solid, the outer side
# has one open loggia and three more levels with paired panel openings.
JL=10.34; JR=W; JBACK=4.69
def link_loggia(f):
 # All local u coordinates run right to left when seen from outside.
 # Return at the brick core, then a short return at the B wing.
 plate(10.17,JL,JBACK-.25,J+.07,z,top,'DeckCheeks','Silicate')
 plate(JR-.12,JR,JBACK-.25,J,z,top,'DeckCheeks','Silicate')
 # The walkable deck shares its surface with the slab. Back wall has an
 # empty door and two clear apertures. All of these are through openings.
 back=[(JL,10.77,None),(10.77,11.86,0.),(11.86,12.88,None),
                (12.88,14.12,.73),(14.12,14.51,None),(14.51,15.92,.73),(15.92,JR-.12,None)]
 if f==2:
  back=[(JL,10.65,None),(10.65,11.97,0.),(11.97,12.44,None),
        (12.44,16.09,.73),(16.09,JR-.12,None)]
 for a,b,lo in back:
  if lo is None:
   plate(a,b,JBACK-.25,JBACK,z,top,'LinkRear','Silicate')
  else:
   if lo>0:plate(a,b,JBACK-.25,JBACK,z,z+lo,'LinkRear','Silicate')
   plate(a,b,JBACK-.25,JBACK,z+2.22,top,'LinkRear','Silicate')
 # Continuous exposed-stone parapet. The second floor has no middle pier.
 # The three upper floors have equal openings, separated by a broad mullion.
 spans=[(JL,JR-.12)] if f==2 else [(10.89,12.47),(13.98,15.56)]
 band(JL,JR-.12,J,spans,True)
 plate(JR-.12,JR,J,J+.058,z-T,z,'DeckEdge','WashedStone')
 if f==5:
  plate(JL,JR,J,J+.058,top,TOP+.40,'LinkHead','WashedStone')
 return
def joiner(f):
 # Connect the basements too. The two leaves of each party wall have
 # matching gaps, and all cross-walls share one horizontal passage.
 if f==0:
  for a in [.15,W-.15]:
   vert(a,0,J,[] if a<D else [GATE_J],.30,'Foundation','Basement',hi=top if a<D else -.15)
  for a in [.15,J-.15]:
   gates=[(D-GATE_A[1],D-GATE_A[0])] if a<1 else []
   horiz(a,.30,W-.30,gates,.3,'Foundation','Basement',hi=-.15)
   horiz(a,.30,D if a<1 else JL,[],.3,'Foundation','Basement',lo=-.15,hi=top)
  for a in [3.2,6.4,10.7]:vert(a,.3,J-.3,[GATE_J,(4.04,5.15)],.28,'Foundation','Structure')
  return
 if f==6:
  for a in [.12,W-.12]:vert(a,0,J,[],.24,'Silicate','Attic',lo=TOP,hi=TOP+.24)
  for a in [.13,J-.13]:horiz(a,.24,W-.24,[],.26,'Silicate','Attic',lo=TOP,hi=TOP+.24)
  return
 if f==7:
  plate(-.07,W+.045,-.06,.105,TOP+.40,TOP+.52,'Cap','Weathered')
  plate(-.07,W+.045,J-.12,J+.07,TOP+.40,TOP+.52,'Cap','Weathered')
  return
 for u in (3.2,6.4):
  vert(u,.07,J-.02,[GATE_J],.36,'Silicate','Structure')
 vert(8.83,.07,J-.29,[GATE_J],.16)
 horiz(3.55,9.01,12.10,[(10.23,11.50)],.14)
 vert(D-.15,0,JBACK-.25 if f>1 else 3.80,[GATE_J],.30,'Silicate','Structure')
 # window stack in flank of link beside blind gable
 def side(a,b,low,high):plate(0,.35,a,b,low,high,'EndWall','Silicate')
 side(0,3.84,z,top);side(5.42,J,z,top)
 side(3.84,5.42,z,z+.83);side(3.84,5.42,z+2.18,top)
 if f==1:plate(.24,.32,3.84,5.42,z+.83,z+2.18,'Boarding','Closure')
 for v in [3.44,5.71]:plate(-.27,0,v,v+.32,z-T,top,'Pilaster','Silicate')
 # The projected brick bay is part of the link. Retain the photographed
 # window rhythm with no entry or half-landing.
 plate(.35,3.02,J-.33,J,z,top,'EndWall','Silicate')
 for u in [3.02,6.22]:plate(u,u+.36,J,J+.48,0 if f==1 else z-T,top,'LinkBay','Silicate')
 if f==1:
  plate(3.02,6.58,J,J+.48,-.10,z-T,'LinkBase','Cast')
  plate(3.38,4.85,J,J+.48,z,top,'LinkBay','Silicate')
  plate(6,6.22,J,J+.48,z,top,'LinkBay','Silicate')
  infill(4.85,6,J+.19,J+.48,z,z+2.05,True)
  plate(4.85,6,J+.19,J+.48,z+2.05,top,'LinkBay','Silicate')
 else:
  plate(3.38,6.22,J+.19,J+.48,z,z+.18,'LinkBay','Silicate')
  plate(3.38,6.22,J+.19,J+.48,z+1.65,top,'LinkBay','Silicate')
  for a,b in [(3.38,4.28),(6.13,6.22)]:plate(a,b,J+.19,J+.48,z+.18,z+1.65,'LinkBay','Silicate')
 # A solid brick return stands beside the paired openings. A projecting
 # brick blade catches the light at the junction, as in the rear photograph.
 plate(6.58,JL,J-.29,J+.16,z-T,top,'LinkBay','Silicate' if f<5 else 'RainBrick')
 plate(JL-.38,JL,J+.16,J+.72,0 if f==1 else z-T,top,'Pilaster','Silicate')
 if f==1:
  # Wider mouth on the outside, narrowing to the portal on the court.
  plate(JL-.28,JL,3.62,J,0,top,'Passage','Silicate')
  plate(JL,D,3.53,3.8,0,top,'Passage','Silicate')
  plate(6.58,JL,J-.29,J+.16,-.05,z-T,'Passage','Cast')
 else:
  link_loggia(f)
 if f==5:box('Cap','Cast',3.02,6.58,J,J+.48,top,top+.19)
 if f==1:
  # No infill in the through-passage
  for u in [D,W-.75]:box('Passage','Silicate',u,u+.75,0,.77,0,top-.24)
  box('Passage','Cast',D,W,0,.77,top-.24,top)
  box('Passage','Silicate',W-.3,W,J-.77,J,0,top-.17)
  box('Passage','Cast',JL,W,J-.77,J,top-.17,top)
 else:
  box('Link','RainBrick',D,W,0,.34,z,top)
  # End cheek only at the return. B supplies the party wall.
  plate(D+.035,D+.24,-.12,0,z-T,top,'Pilaster','Silicate')
  plate(W-.24,W-.035,-.12,0,z-T,top,'Pilaster','Silicate')
for w in ('A','B','J'):
 for f in range(8):
  start(w,f)
  decks(w,f)
  service(w,f)
  if w=='J':
   joiner(f);continue
  if f<=5:walls(f)
  if 1<=f<=5:entryfront(f);loggias(f)
  if f==6:attic()
  if f==7:coping()
# Empty intersections along structural edges, to prevent coplanar flicker.
# Prioritise solid returns over panel trim.
def split_boxes(rows):
 bins={};new=[]
 def cells(a,b):
  return itertools.product(*(range(math.floor(x/4),math.floor((y-.000001)/4)+1) for x,y in zip(a,b)))
 def subtract(candidate,r):
  lo=list(candidate[4:7]);hi=list(candidate[7:10])
  x=[max(a,b) for a,b in zip(lo,r[4:7])];y=[min(a,b) for a,b in zip(hi,r[7:10])]
  if any(u>=v-1e-5 for u,v in zip(x,y)):return [candidate]
  res=[]
  for a in range(3):
   if x[a]>lo[a]+1e-5:
    high=hi.copy();high[a]=x[a];res.append((*candidate[:4],*lo,*high,candidate[-1]));lo[a]=x[a]
   if y[a]<hi[a]-1e-5:
    low=lo.copy();low[a]=y[a];res.append((*candidate[:4],*low,*hi,candidate[-1]));hi[a]=y[a]
  return res
 for row in rows:
  ids=set()
  for cell in cells(row[4:7],row[7:10]):ids.update(bins.get(cell,()))
  bits=[row]
  for i in sorted(ids):
   r=new[i]
   if r[4]>=row[7] or r[5]>=row[8] or r[6]>=row[9] or r[7]<=row[4] or r[8]<=row[5] or r[9]<=row[6]:continue
   bits=[o for a in bits for o in subtract(a,r)]
  for o in bits:
   for cell in cells(o[4:7],o[7:10]):bins.setdefault(cell,[]).append(len(new))
   new.append(o)
 return new
# Trim the two sloped pieces at the portal jambs, without cutting the jamb bases.
elements=split_boxes([r for r in elements if r[2]!='Grade']+[r for r in elements if r[2]=='Grade'])
def stair_mesh(s):
 w,lev,tag,a,b,c,d,e,g,lo,hi,n=s
 # holed staircase slabs have a continuous sloped soffit
 profile=[(0,lo-.155)]
 for j in range(n):
  h=lo+(j+1)*(hi-lo)/n
  profile.extend([(j/n,h),((j+1)/n,h)])
 profile.append((1,hi-.155))
 vs=[(x+(e-a)*t,y+(g-b)*t,h) for x,y in [(a,b),(c,d)] for t,h in profile]
 k=len(profile)
 # box edges are orthogonal. Reverse the winding for the mirrored runs.
 faces=[tuple(range(k)),tuple(range(2*k-1,k-1,-1))]
 for j in range(k):
  q=(j+1)%k
  faces.append((j,j+k,q+k,q))
 if (c-a)*(g-b)-(d-b)*(e-a)<0:faces=[f[::-1] for f in faces]
 return vs,faces
def block_mesh(row):
 x,y,h,X,Y,H=row[4:10]
 return [(a,b,grade(b) if row[2]=='Grade' and c==H and H>.001 else c) for c in (h,H) for a,b in [(x,y),(X,y),(X,Y),(x,Y)]],[(3,2,1,0),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)]
def check():
 bad=[]
 for o in holes:
  for r in elements:
   x,y,t,X,Y,T=r[4:10]
   if min(Y,o['y1'])-max(y,o['y0'])>1e-4 and min(X,o['x1'])-max(x,o['x0'])>1e-4 and T>o['bottom_m']+.001:
    bad.append((o['id'],r))
 assert not bad,(len(bad),bad[:4])
 assert len(holes)==14
 assert len(set(elements))==len(elements)
 assert Counter(t[0] for t in stairs)=={'A':20,'B':20}
 assert not any(t[0]=='J' and t[2] in ('MidLanding','Entry','Core') for t in elements)
 assert not any(coreholes('J',f) for f in range(8))
def write():
 check()
 f=ROOT/'drawings'
 f.mkdir(exist_ok=True)
 with open(f/'channels.csv','w',encoding='utf-8-sig',newline='') as h:
  w=csv.DictWriter(h,fieldnames=holes[0].keys());w.writeheader();w.writerows(holes)
 data=dict(name='Kalkunes 22',units='metres',reconstruction=True,point_lat_lon=[55.84695793162612,26.484152981520968],
  register=dict(historical_building='44600042507001',land='44600042507',listed_area_m2=4292.9),
  scheme=dict(A='x=-v, y=u-32',B='x=36-u, y=12.4-v',J='x=u-12.4, y=v',wing=[L,D],elbow=[W,J],pitch=H,thickness=T,
   floor_z=dict(zip(LEVELS,[round(zlev(i),3) for i in range(7)]+[round(ROOF,3)])),ground_z=0,link_roof=TOP+.40),
  link_route=dict(levels=LEVELS[:6],polyline_xy=PATH_J,door_width_m=1.30,door_height_m=2.09,stairs=0,stair_voids=0,
   assumptions='Access locations and dimensions inferred. Exterior grade on F1 runs across the level connector.',
   exterior_grade_y_z=[[0,0],[1.9,.48],[3.4,.48],[6.4,0]],grade_note='For Grade blocks with positive top Z, interpolate the upper face at vertex Y.'),
  rear_link=dict(passage_outer_width_m=5.76,passage_inner_width_m=2.5,view='outside, facing negative Y',clear_depth_m=round(J-.29-JBACK,3),
    outer_openings_x_m={'F2':[[-2.06,3.88]],'F3_F4_F5':[[-1.51,.07],[1.58,3.16]]},
    clear_height_m=1.48,rear_door_x_m={'F2':[-1.75,-.43],'F3_F4_F5':[-1.63,-.54]},inferred_dimensions=True),
  channels=holes,boxes_schema=['wing','level','part','material','x0','y0','z0','x1','y1','z1','tag'],boxes=elements,
  stairs_schema=['wing','level','id','x0','y0','x1','y1','x2','y2','z0','z1','risers'],stairs=stairs)
 (f/'geometry.json').write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')))
 print('Geometry',len(elements),'boxes,',len(stairs),'flights,',len(holes),'shafts')
if __name__=='__main__':write()
