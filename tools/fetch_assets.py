"""Download the Poly Haven assets (CC0) of the entrance and the site into data/polyhaven/.

Textures: 1k JPG colour (sRGB) and OpenGL normal maps. Models: 1k glTF with their textures.
The build script (blender/build_k16.py) reads them from there. Files that exist are kept.
"""
import json
import os
import urllib.request

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'polyhaven')
API = 'https://api.polyhaven.com/files/'
UA = {'User-Agent': 'k16-build (Kalkunes iela 16 game)'}

# id -> what it is in the model (owner's photo of entrance, 2024)
TEXTURES = {
    'brick_wall_09': 'orange brick round the two street doors',
    'white_planks_clean': 'painted vertical boards of the street doors (tinted beige)',
    'concrete_floor_worn_001': 'porch slab, canopy underside',
    'concrete_moss': 'moss on the canopy',
    'asphalt_01': 'drive and the pads in front of the porches',
    'brushed_concrete': 'curb stones, bench blocks, light-well rims',
    'rough_pine_door': 'bench boards (tinted red-brown)',
    'leafy_grass': 'lawn',
}
MODELS = {
    'water_manhole_cover': 'manhole on the pad',
    'shrub_04': 'bush east of the bench',
    'nettle_plant': 'nettles west of the porch',
}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()


def save(url, path):
    if os.path.exists(path):
        return
    os.makedirs(os.path.dirname(path), exist_ok=True)
    data = get(url)
    with open(path, 'wb') as fh:
        fh.write(data)
    print(f'{len(data) // 1024:6d} KiB  {os.path.relpath(path, ROOT)}')


def main():
    for tid in TEXTURES:
        files = json.loads(get(API + tid))
        for key, suffix in (('Diffuse', 'diff'), ('nor_gl', 'nor_gl')):
            save(files[key]['1k']['jpg']['url'], os.path.join(OUT, 'textures', f'{tid}_{suffix}_1k.jpg'))
    for mid in MODELS:
        g = json.loads(get(API + mid))['gltf']['1k']['gltf']
        base = g['url'].rsplit('/', 1)[0]
        save(g['url'], os.path.join(OUT, 'models', mid, os.path.basename(g['url'])))
        for rel, info in g['include'].items():
            save(info['url'], os.path.join(OUT, 'models', mid, rel))
    with open(os.path.join(OUT, 'LICENSE.txt'), 'w', encoding='utf-8') as fh:
        fh.write('All files in this folder come from https://polyhaven.com and are CC0 (public domain).\n')


if __name__ == '__main__':
    main()
