"""First-person clips of the MP5 (README.md in this folder): the clip pack `mp5_ccransh` (sources.json,
CC BY 4.0). Its weapon is an MP5SD: the receiver, the grip and the magazine lie on those of the model of w_mp5.py.

    Blender -b --factory-startup -P blender/weapons/w_mp5_fp.py

It also writes blender/previews/fp_w_mp5_check.png: frames of the reload clips with the hands of the pack, the palm
centres (spheres), fwd (red) and the palm normal (blue) that the file has.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_pack as P

ROOT = 'w_mp5'
FINGERS = {f: tuple(f'{b}0{k}_{{S}}' for k in (1, 2, 3)) for f, b in
           (('index', 'Index'), ('middle', 'Middle'), ('ring', 'Ring'), ('pinky', 'Little'))}
FINGERS['thumb'] = ('Thumb00_{S}', 'Thumb01_{S}', 'Thumb02_{S}')
LOOK = (0, -1, 0)


def main():
    P.clear()
    model = P.load_model(ROOT)
    pack = P.Pack('mp5_ccransh', 'bdy', 'mag', 'charginghandle', P.names('Hand_{S}', FINGERS),
                  ('Object_10',), ('Arms_Idle', 0))
    pack.set('Arms_Idle')
    mag = P.group_points(pack, [('Object_7', ('mag',))])
    gun = P.group_points(pack, [('Object_7', ('bdy',)), ('Object_8', None)])
    T, _ = P.fit(gun, model['parts']['body'], P.start(mag, K.points(model['parts']['mag']), LOOK),
                 ((-0.1, -0.15, -0.2), (0.1, 0.11, 0.045)))
    take = lambda act: P.sample(pack, act, T, 'Arms_Idle')
    clips = dict(idle=P.loop(take('Arms_Idle')))
    ref = clips['idle'][0]
    # the part `bolt` is the cocking handle: it stands still at a shot
    clips['fire'] = P.cycle(P.rest(P.trim(take('Arms_Fire')), ref), 0.0)
    clips['reload'] = P.rest(P.trim(take('Arms_notfullreload')), ref)
    clips['reload_empty'] = P.rest(P.trim(take('Arms_fullreload')), ref)
    clips['draw'] = P.rest(P.trim(take('Arms_Draw')), ref, start=False)
    P.contact(model, clips)
    camera = P.level(clips, LOOK)
    P.write(ROOT, clips, camera, pack.key, model)
    P.check(pack, model, T, clips, 'Arms_notfullreload', 'Arms_fullreload')

if __name__ == '__main__':
    main()
