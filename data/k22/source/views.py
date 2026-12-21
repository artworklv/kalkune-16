"""Render selected cameras in a temporary process. Does not resave the model."""
import bpy,sys,os
from pathlib import Path
from mathutils import Vector
s=bpy.context.scene
dest=Path(__file__).resolve().parents[1]/'views';dest.mkdir(exist_ok=True)
vlist=sys.argv[sys.argv.index('--')+1:] if '--' in sys.argv else ['Court','Aerial','Outside','Detail','Storey']
s.cycles.samples=int(os.getenv('SAMPLES','10'))
s.render.resolution_percentage=int(os.getenv('PCT','100'))
bpy.ops.mesh.primitive_plane_add(size=400,location=(10,-10,-.005))
floor=bpy.context.object;floor.name='Render stage only'
m=bpy.data.materials.new('Neutral plinth');m.use_nodes=True;p=m.node_tree.nodes.get('Principled BSDF');p.inputs[0].default_value=(.41,.445,.414,1);p.inputs['Roughness'].default_value=.94
floor.data.materials.append(m)
bpy.ops.object.light_add(type='POINT')
bulb=bpy.context.object;bulb.data.shadow_soft_size=1.35;bulb.data.color=(1,.94,.86)
fill=[]
for x in (-5.10,-1.80,2.70,5.6):
 bpy.ops.object.light_add(type='POINT',location=(x,2.65,7.88))
 a=bpy.context.object;a.data.energy=0;a.data.shadow_soft_size=1.05
 a.data.color=(.92,.96,1.0);fill.append(a)
for name in vlist:
 for a in fill:a.data.energy=46 if name=='InsideJ' else 0
 s.camera=bpy.data.objects[name]
 bulb.location=s.camera.location+Vector((.44,0,.26))
 bulb.data.energy=195 if name=='InsideJ' else 155 if name=='Hall' else 71 if name in ('Channel','Void') else 0
 s.render.resolution_x,s.render.resolution_y={'Court':(2000,924),'Outside':(1780,952),'Transition':(1536,1416),'Detail':(1232,1040),'Hall':(1200,900),'InsideJ':(1500,1000)}.get(name,(1664,1220))
 for c in s.collection.children:
  ix=int(c.name[:2]);c.hide_render=(name=='Storey' and ix not in [3,9])
 floor.hide_render=name=='Storey'
 s.render.film_transparent=name=='Storey'
 s.view_settings.exposure=1.14 if name in ('Hall','Channel','Void','InsideJ') else -.02
 sun=bpy.data.objects['Afternoon'];sun.rotation_euler=Vector((.56,-.52,-.72) if name in ('Outside','Transition') else (-.38,.65,-.79)).to_track_quat('-Z','Y').to_euler()
 if name=='Transition':
  sun.rotation_euler=Vector((.7,.28,-1.)).to_track_quat('-Z','Y').to_euler()
  s.view_settings.exposure=-.08
  s.view_settings.look='AgX - High Contrast'
 else:s.view_settings.look='AgX - Medium High Contrast'
 s.render.filepath=str(dest/(name+'.png'));bpy.ops.render.render(write_still=True)
