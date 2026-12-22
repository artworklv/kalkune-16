"""Validation of the rifle slices: for w_ak74m and w_svd, runs prepare() and reads <root>_fp.json; prints each clip
(frames, duration, events) and checks: idle frame 0 = grip_l / grip_r (1 mm), mag and bolt identity at idle frame 0,
fwd / palm unit and orthogonal (0.02), w rigid.

    Blender -b --factory-startup -P blender/weapons/rifle_validate.py [-- w_val w_m16 ...]
"""
import bpy, json, math, os, sys
import numpy as np
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import rifle_kit as K


def check(root):
    for o in list(bpy.data.objects):
        bpy.data.objects.remove(o, do_unlink=True)
    P = os.path.join(HERE, f'{root}.py')
    g = {'__file__': P, '__name__': f'k16weapon_{root}'}
    exec(compile(open(P).read(), P, 'exec'), g)
    info = g['prepare']()
    d = json.load(open(os.path.join(HERE, f'{root}_fp.json')))
    bad = []
    print(f'== {root}: fps {d["fps"]}, source {d["source"]}')
    print(f'   parts', {k: (len(v), K.tris(v)) for k, v in info['parts'].items()}, 'checks',
          [(l, round(m, 1), t, f'{(m / t - 1) * 100:+.1f} %') for l, m, t in info['checks']])
    for k in ('muzzle', 'sight', 'eye', 'lens'):
        if k in info:
            print(f'   {k}', info[k] if k != 'lens' else {'pos': K.v3(info[k]['pos'], 4), 'r': round(info[k]['r'], 4)})
    for name, c in d['clips'].items():
        fr = c['frames']
        worst = 0.0
        for f in fr:
            for s in ('l', 'r'):
                fw, n = Vector(f[s][1]), Vector(f[s][2])
                worst = max(worst, abs(fw.length - 1), abs(n.length - 1), abs(fw.dot(n)))
            W = K.unrows(f['w']).to_3x3()
            worst = max(worst, max(abs(x) for x in (W.transposed() @ W - Matrix.Identity(3)).col[0]),
                        abs(W.determinant() - 1))
            for part in ('mag', 'bolt'):
                if part in f:
                    R = K.unrows(f[part]).to_3x3()
                    worst = max(worst, abs(R.determinant() - 1))
        print(f'   {name:13s} loop {c["loop"]!s:5s} frames {len(fr):4d} duration {(len(fr) - 1) / d["fps"]:.3f} s '
              f'events {c["events"]}  axes error {worst:.5f}')
        if worst > 0.02:
            bad.append(f'{name}: axes error {worst}')
    f0 = d['clips']['idle']['frames'][0]
    for gname, s in (('grip_l', 'l'), ('grip_r', 'r')):
        pos = Vector(info['grips'][gname][0])
        e = (pos - Vector(f0[s][0])).length * 1000
        print(f'   idle 0 {s} vs {gname}: {e:.3f} mm')
        if e > 1:
            bad.append(f'{gname} {e} mm')
    for part in ('mag', 'bolt'):
        M = K.unrows(f0[part])
        e = max(abs(M[i][j] - (i == j)) for i in range(4) for j in range(4))
        print(f'   idle 0 {part} identity error {e:.2e}')
        if e > 1e-4:
            bad.append(f'{part} not identity')
    print('   RESULT', 'OK' if not bad else bad)
    return not bad


if __name__ == '__main__':
    roots = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else ['w_ak74m', 'w_svd']
    ok = all([check(r) for r in roots])
    print('ALL OK' if ok else 'FAILED')
