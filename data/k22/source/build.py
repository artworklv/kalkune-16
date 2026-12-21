"""Run via Blender 5.x in background in a fresh session. See AGENT.md.
Rewrites the generated models and numeric data only."""
import bpy,sys,math,json,os
from pathlib import Path
from mathutils import Vector
sys.path.insert(0,str(Path(__file__).resolve().parent))
import geometry as g
g.write()
base=g.ROOT;dest=base/'model';dest.mkdir(exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
sc=bpy.context.scene
sc.unit_settings.system='METRIC';sc.unit_settings.scale_length=1
sc.unit_settings.length_unit='METERS'
sc['building']='Kalkūnes iela 22 · historic shell · reconstruction, before 2025 demolition'
sc['dimensions']='Inferred for visual modelling. See AGENT.md. Datum is ground, Z up.'
def rgb(c):return tuple((a/255.)**2.2 for a in c)+(1.,)
def coll(name,parent=None):
 x=bpy.data.collections.new(name);(parent or sc.collection).children.link(x);return x
def obj(name,data,parent):
 x=bpy.data.objects.new(name,data);parent.objects.link(x);return x
spec=json.loads((base/'textures/pbr.json').read_text())
mats={}
dims={}
images={}
def material(k,key,color):
 sp=spec[key];dims[k]=sp['size_m']
 m=bpy.data.materials.new('K22_'+k);m.use_nodes=True;m.diffuse_color=rgb(color)
 n=m.node_tree.nodes;con=m.node_tree.links.new
 p=n.get('Principled BSDF');p.inputs['Roughness'].default_value=sp['roughness']
 tex=n.new('ShaderNodeTexCoord');tex.location=(-1020,150)
 for i,j in enumerate(['Color','NormalGL']):
  path=base/'textures'/(key+'_'+j+'.jpg')
  im=images.get(path)
  if im is None:
   im=bpy.data.images.load(str(path));images[path]=im
   if i:im.colorspace_settings.name='Non-Color'
  img=n.new('ShaderNodeTexImage');img.image=im;img.extension='REPEAT';img.location=(-760,280-i*375);con(tex.outputs['UV'],img.inputs[0])
  if i:
   normal=n.new('ShaderNodeNormalMap');normal.location=(-385,-58);normal.inputs['Strength'].default_value=.82
   con(img.outputs['Color'],normal.inputs['Color']);con(normal.outputs[0],p.inputs['Normal'])
  else:con(img.outputs['Color'],p.inputs['Base Color'])
 mats[k]=m
for k,key,color in [('Silicate','Silicate',(191,178,155)),('RainBrick','RainBrick',(154,138,119)),('WashedStone','WashedStone',(150,148,138)),('Cast','Cast',(153,148,135)),('Foundation','Cast',(138,134,120)),('Weathered','Bitumen',(75,74,73)),('Bitumen','Bitumen',(75,74,73)),('Closure','Closure',(216,207,192))]:
 material(k,key,color)
levels={l:coll('%02d | %s'%(i,l)) for i,l in enumerate(g.LEVELS)}
boards=coll('08 | BOARDING • removable at F1')
cams=coll('09 | Camera rig')
groups={}
def insert(key,mesh):
 v,f=mesh;X,Y=groups.setdefault(key,([],[]));count=len(X)
 X.extend(v);Y.extend([tuple(i+count for i in a) for a in f])
for item in g.elements:
 wing,level,cat,mat=item[:4]
 insert((wing,level,cat,mat),g.block_mesh(item))
for item in g.stairs:insert((item[0],item[1],'Flight_'+item[2],'Cast'),g.stair_mesh(item))
for (wing,level,cat,mat),(points,faces) in groups.items():
 name='_'.join([wing,level,cat,mat])
 mesh=bpy.data.meshes.new(name);mesh.from_pydata(points,[],faces);mesh.update()
 ob=obj(name,mesh,boards if cat=='Boarding' else levels[level])
 ob['wing']=wing;ob['floor']=level;ob['part']=cat
 ob['status']='inferred geometry';ob['units']='m'
 mesh.materials.append(mats[mat]);uv=mesh.uv_layers.new(name='Real_scale')
 w,h=dims[mat]
 for f in mesh.polygons:
  axis=max(range(3),key=lambda j:abs(f.normal[j])); sign=1 if f.normal[axis]>0 else -1
  for k in f.loop_indices:
   x,y,z=points[mesh.loops[k].vertex_index]
   u,v=((y*sign,z),(-x*sign,z),(x*sign,y))[axis]
   uv.data[k].uv=(u/w,(v-g.Z)/h)
 # tiny eased edges on the exposed concrete of landings, loggias and stairs
 if cat in ('DeckCheeks','DeckEdge','SillStub','MidLanding','Pilaster','Lintel') or cat.startswith('Flight'):
  bevel=ob.modifiers.new('Broken arris 8 mm','BEVEL');bevel.width=.008;bevel.segments=1;bevel.harden_normals=True
 if cat.startswith('Flight'):
  tri=ob.modifiers.new('Triangulate stair string','TRIANGULATE')
for ob in sc.objects:ob.select_set(ob.type=='MESH')
bpy.ops.export_scene.gltf(filepath=str(dest/'Kalkunes22.glb'),export_format='GLB',use_selection=True,export_yup=True,export_apply=True,export_extras=True,export_tangents=True,export_image_format='AUTO')
bpy.ops.object.select_all(action='DESELECT')
for path,im in images.items():
 im.pack();im.filepath='//../textures/'+path.name
world=bpy.data.worlds.new('Open sky');sc.world=world;world.use_nodes=True
bg=world.node_tree.nodes.get('Background');bg.inputs[0].default_value=(.71,.80,.94,1);bg.inputs[1].default_value=.79
sun=obj('Afternoon',bpy.data.lights.new('Soft sun','SUN'),cams)
sun.data.energy=2.5;sun.data.color=(1,.92,.78);sun.data.angle=math.radians(14)
sun.rotation_euler=Vector((-.38,.65,-.79)).to_track_quat('-Z','Y').to_euler()
def view(k,at,target,lens,ortho=0):
 c=obj(k,bpy.data.cameras.new(k),cams);c.location=at;c.rotation_euler=(Vector(target)-Vector(at)).to_track_quat('-Z','Y').to_euler()
 c.data.lens=lens;c.data.clip_start=.025;c.data.clip_end=360
 if ortho:c.data.type='ORTHO';c.data.ortho_scale=ortho
 return c
cam=view('Court',(44.6,-53.2,3.8),(6.1,-7.7,7.15),27)
view('Aerial',(69,-79,57),(11.8,-9.6,6),40,76)
view('Transition',(-9.85,37.4,1.98),(1.68,7.6,7.86),55)
view('InsideJ',(-8.68,2.65,7.53),(4.80,2.65,7.34),24)
view('Outside',(-37,43,9.3),(2.6,.6,7.5),33)
view('Storey',(50,-66,70),(11.8,-9.6,2.3),50,73)
view('Detail',(20.1,-13.7,3.7),(19.2,.4,7.1),28)
view('Hall',(-4.18,-23.90,7.47),(-.17,-24,7.85),19)
view('Channel',(-2.40,-26.25,8.35),(-4.01,-26.26,6.12),22)
view('OpenTop',(-2.80,-25.80,18.3),(-3.96,-26.26,15.88),37)
view('Void',(-8.96,-21.58,7.63),(-7.71,-21.49,6.04),23)
view('Skin',(12.4,-17.4,8.5),(10.12,.4,7.95),49)
sc.camera=cam
sc.render.engine='CYCLES';sc.cycles.samples=10;sc.cycles.max_bounces=3;sc.cycles.use_denoising=True
sc.render.resolution_x=1728;sc.render.resolution_y=904;sc.render.resolution_percentage=100
sc.render.image_settings.file_format='PNG'
sc.view_settings.view_transform='AgX';sc.view_settings.look='AgX - Medium High Contrast'
sc.render.filepath='//../views/Court.png'
for screen in bpy.data.screens:
 for area in screen.areas:
  if area.type=='VIEW_3D':
   v=area.spaces.active;v.region_3d.view_distance=62;v.region_3d.view_location=(11.8,-9.6,6);v.region_3d.view_rotation=bpy.data.objects['Aerial'].rotation_euler.to_quaternion();v.region_3d.view_perspective='ORTHO'
   v.shading.color_type='TEXTURE';v.overlay.show_overlays=False;v.clip_end=1000
bpy.context.preferences.filepaths.save_version=0
bpy.ops.wm.save_as_mainfile(filepath=str(dest/'Kalkunes22.blend'),compress=True)
