"""Generate periodic architectural surface maps in metres. Requires numpy + Pillow."""
from pathlib import Path
import numpy as np
from PIL import Image
import json
out=Path(__file__).resolve().parents[1]/'textures'
out.mkdir(parents=True,exist_ok=True)
rng=np.random.default_rng(22041991)
def setup(w,h):
 global W,H,Y,X
 W=w; H=h
 Y,X=np.mgrid[:h,:w].astype('f')
def rand(*s):return rng.standard_normal(size=s,dtype='f')
def noise(n,m=None):
 if m==None:m=n
 a=rand(m,n)
 x=np.arange(W,dtype='f')*(n/W);y=np.arange(H,dtype='f')[:,None]*(m/H)
 i=x.astype('i');j=y.astype('i')
 p=((x-i)**2*(3-2*(x-i))).astype('f');q=((y-j)**2*(3-2*(y-j))).astype('f')
 return (1-q)*((1-p)*a[j,i]+p*a[j,(i+1)%n])+q*((1-p)*a[(j+1)%m,i]+p*a[(j+1)%m,(i+1)%n])
def clip(a):return np.clip(a,0.,1.)
def color(g,tone,shift=0):
 return np.stack([g+tone[0]+shift,g+tone[1],g+tone[2]-shift],axis=-1)
spec={}
def save(name,w,h,rgb,ht,rough):
 # ht is relief in metres. Image coordinates point down, tangent Y points up.
 dx=(np.roll(ht,1,1)-np.roll(ht,-1,1))*W/(2*w)
 dy=(np.roll(ht,-1,0)-np.roll(ht,1,0))*H/(2*h)
 n=np.stack([dx,dy,np.ones_like(dx)],axis=-1)
 n=n/np.linalg.norm(n,axis=-1,keepdims=True)
 for suffix,arr in [('Color',rgb),('NormalGL',127.5+127.5*n)]:
  Image.fromarray(np.uint8(np.clip(arr+.5,0,255))).save(out/(name+'_'+suffix+'.jpg'),quality=89,subsampling=0,optimize=False)
 spec[name]=dict(size_m=[w,h],resolution=[W,H],roughness=rough)
 print(name,flush=True)
setup(2048,1536)
# calcium-silicate stretchers, half-staggered. One tile spans 12 bricks, 32 courses.
u=X/W*12+noise(172,180)*.002+noise(28,85)*.0026
v=Y/H*32+noise(90,120)*.007+noise(35,64)*.009
j=np.floor(v).astype('i');u+=.5*(j%2)
i=np.floor(u).astype('i')
d=np.minimum(np.minimum(u%1,1-u%1)*.26,np.minimum(v%1,1-v%1)*.075)
a=clip((d-.0034+rand(H,W)*.00046)/.0030)
b=rand(32,12)[j%32,i%12];t=rand(32,12)[j%32,i%12]
st=clip(-.65*noise(7,3)-.44*noise(17,5)-.25*noise(45,5)-.19*noise(90,17)-.18)
fleck=rand(H,W);stain=(noise(8,9)*2+noise(19,23)*1.5+noise(122)*2-st*22)
brick=color(stain+fleck*5+b*8+noise(422)*3.,[190,174,151],t*3+st*6)
mortar=color(stain*.8+fleck*12+noise(350)*6,[106,99,88])
save('Silicate',3.12,2.4,a[:,:,None]*brick+(1-a[:,:,None])*mortar,.0023*a+fleck*.00018+.00022*noise(370)+b*.0003,.9)
# A streaked group of courses in the exposed end-wall centre and upper stair faces.
rain=clip(.8*noise(17,3)+.53*noise(38,3)+.26*noise(92,8)+.22*noise(220,18)-.15)
exposed=stain+fleck*6+b*9+noise(422)*3.-rain*37-8
dirt=color(exposed,[184,168,145],t*3+st*6+rain*6)
save('RainBrick',3.12,2.4,a[:,:,None]*dirt+(1-a[:,:,None])*mortar,.0023*a+fleck*.00018+.00022*noise(370)+b*.0003,.94)
setup(1536,1536)
# Angular mineral chips of varied sizes with narrow mortar valleys.
def stones(n):
 fx=X*n/W;fy=Y*n/H
 ix=np.floor(fx).astype('i');iy=np.floor(fy).astype('i')
 fx-=ix;fy-=iy
 z=np.full_like(fx,30.);z2=z.copy()
 lut=rand(n,n); seed=rng.random((n,n,2),dtype='f')*.9+.05
 g=np.zeros_like(fx)
 for dy in [-1,0,1]:
  for dx in [-1,0,1]:
   i=(ix+dx)%n;j=(iy+dy)%n
   d=(fx-dx-seed[j,i,0])**2+(fy-dy-seed[j,i,1])**2
   g=np.where(d<z,lut[j,i],g)
   z2=np.minimum(z2,np.maximum(z,d));z=np.minimum(z,d)
 return g,clip((np.sqrt(z2)-np.sqrt(z))/.22)
grain,a=stones(98);peb,b=stones(217)
f=rand(H,W);mud=noise(6)*4+noise(23)*4+noise(100)*3
v=grain*a*32+peb*b*20+f*11+mud+(a-.6)*18+(b-.6)*11
save('WashedStone',1.72,1.72,color(v,[145,144,135],grain*4+peb*2),.0014*a+.0008*b+f*.00019+grain*.00036+peb*.00011,.88)
setup(1024,1024)
pores=clip((rand(H,W)-1.9)*.8)*clip(noise(78)+.5)
r=noise(5)*6+noise(14,32)*4+noise(96)*4+noise(240)*2+rand(H,W)*6-pores*48
save('Cast',2,2,color(r,[163,159,146],noise(6)*2),r*.000024,.92)
r=noise(6)*5+noise(28)*3+noise(257)*3+rand(H,W)*6
save('Closure',2,2,color(r,[216,207,192]),r*.000011,.91)
r=noise(9)*3+noise(55)*2+rand(H,W)*7-clip(1-abs(X%256-64)/4)*20
save('Bitumen',4,4,color(r,[74,74,72]),r*.000032,.96)
(out/'pbr.json').write_text(json.dumps(spec,indent=2))
