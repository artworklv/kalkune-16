"""First-person clips of the АКС-74У (README.md in this folder): the clip pack `arms_ovelar` (sources.json,
CC BY 4.0); the model of w_aks74u.py is its rifle. The empty reload of the pack has the new magazine in the hand while
the old one is in the rifle: the magazine change is the one of the other reload, then the bolt of RELOAD2.

    Blender -b --factory-startup -P blender/weapons/w_aks74u_fp.py

It also writes blender/previews/fp_w_aks74u_check.png: frames of the reload clips with the hands of the pack, the palm
centres (spheres), fwd (red) and the palm normal (blue) that the file has.
"""
import os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K
import rifle_pack as P

ROOT = 'w_aks74u'
FINGERS = {f: tuple(f'mixamorig7:{{S}}Hand{f.capitalize()}{k}' for k in (1, 2, 3))
           for f in ('thumb', 'index', 'middle', 'ring', 'pinky')}
LOOK = (0, 1, 0)
CHANGE = 1.60           # s: the new magazine is seated, the hand still on it


def main():
    P.clear()
    pack = P.Pack('arms_ovelar', 'Bone', 'carg', 'recam',
                  P.names('mixamorig7:{S}Hand', FINGERS, 'Left', 'Right'), ('Object_57', 'Object_59'), ('IDLE', 0))
    pack.set('IDLE')
    model = P.load_model(ROOT, new=pack.new)
    T = model['place']
    take = lambda act: P.sample(pack, act, T, 'IDLE')
    clips = dict(idle=P.loop(take('IDLE')))
    ref = clips['idle'][0]
    clips['fire'] = P.cycle(P.rest(P.trim(take('SHOOT')), ref), 0.09)
    change = take('RELOAD1')
    # the magazine of `change` stays seated in the second half; the parts of RELOAD2 are the old one and the spare
    bolt = [dict(f, mag=change[-1]['mag']) for f in take('RELOAD2')]
    clips['reload'] = P.rest(P.trim(change), ref)
    i = int(CHANGE * K.FPS)
    j = min(range(i - 12, i + 13), key=lambda k: P.speed(bolt[k], change[i]))
    print(f'reload_empty: RELOAD1 to {i / K.FPS:.2f} s, then RELOAD2 from {j / K.FPS:.2f} s, step '
          f'{P.speed(bolt[j], change[i]) * 1000:.0f} mm', flush=True)
    clips['reload_empty'] = P.rest(P.trim(P.join(change, bolt, i, j, 8)), ref)
    clips['draw'] = P.rest(P.trim(take('DRAW')), ref, start=False)
    P.contact(model, clips)
    camera = P.level(clips, LOOK)
    P.write(ROOT, clips, camera, pack.key, model)
    P.check(pack, model, T, clips, 'RELOAD1', 'RELOAD2')

if __name__ == '__main__':
    main()
