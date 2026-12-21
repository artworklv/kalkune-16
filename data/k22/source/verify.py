"""Blender background QA on both packed formats. Cast real rays into every duct, beyond the roof."""
import bpy,sys,math,json,struct
from pathlib import Path
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
import geometry as g
g.check()
root=g.ROOT;results={}
p=root/'model/Kalkunes22.glb'
with p.open('rb') as f:
 magic,ver,n,jslen,jst=struct.unpack('<4sIIII',f.read(20))
 assert magic==b'glTF' and n==p.stat().st_size and ver==2
 source=json.loads(f.read(jslen))
 assert all('bufferView' in i and 'uri' not in i for i in source['images'])
 assert all('normalTexture' in mat for mat in source['materials'])
 assert all('TEXCOORD_0' in prim['attributes'] and 'TANGENT' in prim['attributes'] for mesh in source['meshes'] for prim in mesh['primitives'])
 print('pbr',len(source['materials']),len(source['images']))
for ext in ('blend','glb'):
 if ext=='blend':
  bpy.ops.wm.open_mainfile(filepath=str(root/'model/Kalkunes22.blend'))
  assert sum(1 for i in bpy.data.images if i.packed_file)>=12
 else:
  bpy.ops.wm.read_factory_settings(use_empty=True)
  bpy.ops.import_scene.gltf(filepath=str(p))
 sc=bpy.context.scene
 ob=[o for o in sc.objects if o.type=='MESH']
 assert all(o.data.uv_layers for o in ob)
 dag=bpy.context.evaluated_depsgraph_get();bpy.context.view_layer.update()
 tri=0
 for o in ob:
  mesh=o.evaluated_get(dag).data
  tri+=len(mesh.loop_triangles)
 assert sum('_Flight_' in o.name for o in ob)==40
 assert all(sum(o.name.startswith(w+'_') and '_Flight_' in o.name for o in ob)==20 for w in ['A','B'])
 assert not any(o.name.startswith('J_') and any(c in o.name for c in ('_Flight_','_MidLanding_','_Entry_','_Core_')) for o in ob)
 assert sum('_Boarding_' in o.name for o in ob)==3
 cnt=0
 for a in g.holes:
  for i in (.08,.50,.92):
   for j in (.08,.50,.92):
    pos=(a['x0']+(a['x1']-a['x0'])*i,a['y0']+(a['y1']-a['y0'])*j,20.)
    hit,p0,normal,face,target,_=sc.ray_cast(dag,Vector(pos),Vector((0,0,-1)),distance=25.)
    assert hit and abs(p0.z-a['bottom_m'])<.002,(a['id'],p0,target)
    cnt+=1
 for x in (1.,2.,3.):
  for h in (.60,2.1):
   hit,*_=sc.ray_cast(dag,Vector((x,-1,h)),Vector((0,1,0)),distance=8.4)
   assert not hit,('passage',x,h)
 # From the rear, trace the clear span of F2 and both openings on F3 to F5.
 # A second group of checks confirms solid parapets, piers, rear access and depth.
 clear=solids=doors=0
 def test_span(x,level,height,want_solid,d=1.95,start=6.9):
  hit,*_=sc.ray_cast(dag,Vector((x,start,g.zlev(level)+height)),Vector((0,-1,0)),distance=d)
  assert bool(hit)==want_solid,(ext,x,level,height,want_solid)
 for floor in range(2,6):
  for x in ([-1.95,-1.,0.,.78,1.98,3.77] if floor==2 else [-1.4,-.78,-.03,1.7,2.4,3.05]):
   for height in (.91,1.55,2.18):
    test_span(x,floor,height,False);clear+=1
  for x in (-1.0,.78,2.4):
   test_span(x,floor,.43,True);solids+=1
  if floor>2:
   test_span(.78,floor,1.35,True);solids+=1
  for x in (-1.46,-1.02,-.64):
   test_span(x,floor,1.58,False,1.92,5.9);doors+=1
  for x in (-1.23,.52,3.42):
   hit,point,*_=sc.ray_cast(dag,Vector((x,5.4,g.zlev(floor)+1.2)),Vector((0,0,-1)),distance=1.6)
   assert hit and abs(point.z-g.zlev(floor))<.002
 # Confirm a continuous floor and free passage from inside A to inside B.
 # Probe width at three transverse offsets and height to 2 m.
 route={}
 for fi in range(6):
  z=g.zlev(fi);floors=lines=0
  for a,b in zip(g.PATH_J,g.PATH_J[1:]):
   d=Vector((b[0]-a[0],b[1]-a[1],0))
   forward=d.normalized()
   side=Vector((-forward.y,forward.x,0))
   for offset in (-.55,0,.55):
    at=Vector((a[0],a[1],z))+side*offset
    for height in (.045,.60,1.40,2.0):
     hit,where,_,_,thing,_=sc.ray_cast(dag,at+Vector((0,0,height)),forward,distance=d.length)
     assert not hit,('A-J-B',ext,fi,offset,height,where,thing)
     lines+=1
    n=math.ceil(d.length/.10)
    for k in range(n+1):
     pt=at+d*(k/n)+Vector((0,0,2.0))
     hit,where,_,_,thing,_=sc.ray_cast(dag,pt,Vector((0,0,-1)),distance=2.2)
     assert hit and abs(where.z-z)<.002,('walkway',ext,fi,pt,where,thing)
     floors+=1
  route[g.level(fi)]=dict(floor_z_m=round(z,2),floor_samples=floors,clear_rays=lines)
 for i in range(65):
  y=.001+6.398*i/64  # Stay one millimetre inside mesh boundaries.
  hit,where,_,_,thing,_=sc.ray_cast(dag,Vector((2.1,y,2.1)),Vector((0,0,-1)),distance=2.3)
  assert hit and abs(where.z-g.grade(y))<.002,(y,thing,where)
 results[ext]=dict(mesh_objects=len(ob),triangles=tri,flights=sum('_Flight_' in obj.name for obj in ob),ducts=len(g.holes),duct_rays_to_basement=cnt,passage_clear_rays=6,link_clear_rays=clear,link_solid_tests=solids,link_entry_rays=doors,link_deck_points=12,stairs_in_J=sum(o.name.startswith('J_') and '_Flight_' in o.name for o in ob),grade_samples=65,A_J_B=route)
 print('VERIFIED',ext,results[ext])
(root/'drawings/validation.json').write_text(json.dumps(results,indent=2))
