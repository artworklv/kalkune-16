"""First-person clips of the АС ВАЛ (README.md in this folder): the clip pack `val_snedlee` (sources.json,
CC BY 4.0), whose ВАЛ lies on the model of w_val.py.

    Blender -b --factory-startup -P blender/weapons/w_val_fp.py

It also writes blender/previews/fp_w_val_check.png: frames of the reload clips with the hands of the pack, the palm
centres (spheres), fwd (red) and the palm normal (blue) that the file has.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_pack as P

ROOT = 'w_val'
FINGERS = {f: tuple(f'{f}{k}.{{S}}' for k in (1, 2, 3)) for f in ('index', 'middle', 'ring', 'pinky')}
FINGERS['thumb'] = ('thumb_meta.{S}', 'thumb1.{S}', 'thumb2.{S}')
LOOK = (0, 1, 0)


def main():
    P.clear()
    model = P.load_model(ROOT)
    pack = P.Pack('val_snedlee', 'wpn_body', 'mag', 'slide', P.names('hand.{S}', FINGERS),
                  ('Object_126', 'Object_13', 'Object_14'), ('wpn_val_idle', 0),
                  ends=lambda s, f: ('thumb2.%s_end' if f == 'thumb' else f + '3.%s_end') % s.upper())
    pack.set('wpn_val_idle')
    mag = P.group_points(pack, [('Object_130', ('mag',))])
    gun = P.group_points(pack, [(n, ('wpn_body',)) for n in ('Object_129', 'Object_130', 'Object_131')])
    T, _ = P.fit(gun, model['parts']['body'], P.start(mag, K.points(model['parts']['mag']), LOOK),
                 ((-0.1, -0.4, -0.2), (0.1, 0.6, 0.1)))
    take = lambda act: P.sample(pack, act, T, 'wpn_val_idle')
    clips = dict(idle=P.loop(take('wpn_val_idle'), longest=5.5))
    ref = clips['idle'][0]
    clips['fire'] = P.cycle(P.rest(P.trim(take('wpn_val_shoot')), ref), 0.07)
    clips['reload'] = P.rest(P.trim(take('wpn_val_reload')), ref)
    clips['reload_empty'] = P.rest(P.trim(take('wpn_val_reload_full')), ref)
    clips['draw'] = P.rest(P.trim(take('wpn_val_draw')), ref, start=False)
    P.contact(model, clips)
    camera = P.level(clips, LOOK)
    P.write(ROOT, clips, camera, pack.key, model)
    P.check(pack, model, T, clips, 'wpn_val_reload', 'wpn_val_reload_full')

if __name__ == '__main__':
    main()
