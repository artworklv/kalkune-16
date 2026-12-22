"""First-person clips of the M16A4 (README.md in this folder): the clip pack `m4_barcode` (sources.json,
CC BY 4.0). Its weapon is an M4: the receiver and the magazine lie on those of the model of w_m16.py.

    Blender -b --factory-startup -P blender/weapons/w_m16_fp.py

It also writes blender/previews/fp_w_m16_check.png: frames of the reload clips with the hands of the pack, the palm
centres (spheres), fwd (red) and the palm normal (blue) that the file has.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_pack as P

ROOT = 'w_m16'
FINGERS = {f: tuple(f'{{S}}Hand{f.capitalize()}{k}' for k in (1, 2, 3)) for f in ('thumb', 'index', 'middle', 'ring', 'pinky')}
LOOK = (0, -1, 0)
REF = 'Reload'          # its first frame: the rest pose (the pack has no idle clip)


def main():
    P.clear()
    model = P.load_model(ROOT)
    side = dict(l='Left', r='Right')
    pack = P.Pack('m4_barcode', 'Main_M4_D_0', 'Mag1_M4_D_0', 'Bolt_M4_D_0',
                  P.names('{S}Hand', FINGERS, 'Left', 'Right'), ('Object_7', 'Object_8'), ('Draw', 1),
                  ends=lambda s, f: f'{side[s]}Hand{f.capitalize()}4')
    pack.set(REF)
    T, _ = P.fit(P.group_points(pack, [('Main_M4_D_0', None)]), model['parts']['body'],
                 P.start(P.group_points(pack, [('Mag1_M4_D_0', None)]), K.points([model['parts']['mag'][0]]), LOOK),
                 ((-0.1, -0.12, -0.2), (0.1, 0.13, 0.05)))
    take = lambda act: P.sample(pack, act, T, REF)
    reload_, empty = take('Reload'), take('Reload_Empty')
    ref = reload_[0]
    clips = dict(idle=P.breath(ref), fire=P.cycle(P.rest(P.trim(take('Fire')), ref), 0.075),
                 reload=P.rest(P.trim(reload_), ref), reload_empty=P.rest(P.trim(empty), ref),
                 draw=P.rest(P.trim(take('Draw')), ref, start=False))
    P.contact(model, clips)
    camera = P.level(clips, LOOK)
    P.write(ROOT, clips, camera, pack.key, model)
    P.check(pack, model, T, clips, 'Reload', 'Reload_Empty')


if __name__ == '__main__':
    main()
