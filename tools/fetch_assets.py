"""Download the CC0 assets of the build scripts.

data/polyhaven/: Poly Haven textures of the entrance and the site (1k JPG colour and OpenGL normal maps), models
(1k glTF), and the prop textures of the weapons and the vest (2k colour, normal, AO/roughness/metal).
web/public/soil/: Poly Haven soil layers (1k JPG colour and OpenGL normal maps); the game loads them at run time.
data/ual/: Quaternius Universal Animation Library (glTF), the character animations.
data/mpfb/: the MPFB2 Blender extension and the MakeHuman system assets (characters, clothes); not in git.
The build scripts read them from there. Files that exist are kept.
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
    # the water tower of Randene (blender/build_randene.py), tinted after the owner's photos and the package
    'stony_dirt_path': 'the dirt track to the water tower',
    'concrete_wall_008': 'the concrete pylons of the water tower',
    'rusty_metal_02': 'painted steel with rust: the tanks, the equipment booth, the steel doors',
    'rust_coarse_01': 'rusty steel: the fence posts, the gate frame, beams and pipes',
    'worn_corrugated_iron': 'the galvanized arched roof of the equipment booth',
}
# 2k maps of the weapons (blender/build_props.py) and of the vest (blender/build_chars.py)
PROP_TEXTURES = {
    'metal_plate': 'blued/parkerized steel micro detail',
    'ash_veneer': 'SVD and RPG-7 laminated wood (tinted)',
    'rough_linen': 'Cordura weave of the vest',
}
# soil layers under the yard, from the top down (web/src/terrain.js, SOIL_LAYERS)
SOIL_TEXTURES = {
    'farm_soil': 'humus topsoil, 0 .. 0.3 m',
    'excavated_soil_wall': 'brown loam, 0.3 .. 1.2 m',
    'dense_sand': 'glacial sand, 1.2 .. 2.5 m',
    'red_mud_stones': 'red-brown moraine loam with stones, below 2.5 m',
}
UAL = 'https://raw.githubusercontent.com/J-Ponzo/gltf-universal-animation-library/main/glTF/'
UAL_FILES = ('AnimationLibrary_Godot_Standard.gltf', 'AnimationLibrary_Godot_Standard.bin')
MPFB = {
    'add-on-mpfb-v2.0.18.zip': [
        'https://extensions.blender.org/download/sha256:c075b3e9b94b8e5556a5f03f4653602d02ea306de08126e8f55ed6dee28a2dad'
        '/add-on-mpfb-v2.0.18.zip'
    ],
    'makehuman_system_assets_cc0.zip': [
        'https://files.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip',
        'https://files2.makehumancommunity.org/asset_packs/makehuman_system_assets/makehuman_system_assets_cc0.zip',
    ],
}
MODELS = {
    'water_manhole_cover': 'manhole on the pad',
    'shrub_04': 'bush east of the bench',
    'nettle_plant': 'nettles west of the porch',
}


def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=600).read()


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
    for tid in PROP_TEXTURES:
        files = json.loads(get(API + tid))
        for key, suffix in (('Diffuse', 'diff'), ('nor_gl', 'nor_gl'), ('arm', 'arm')):
            save(files[key]['2k']['jpg']['url'], os.path.join(OUT, 'textures', f'{tid}_{suffix}_2k.jpg'))
    with open(os.path.join(OUT, 'LICENSE.txt'), 'w', encoding='utf-8') as fh:
        fh.write('All files in this folder come from https://polyhaven.com and are CC0 (public domain).\n')
    soil = os.path.join(ROOT, 'web', 'public', 'soil')
    for tid in SOIL_TEXTURES:
        files = json.loads(get(API + tid))
        for key, suffix in (('Diffuse', 'diff'), ('nor_gl', 'nor_gl')):
            save(files[key]['1k']['jpg']['url'], os.path.join(soil, f'{tid}_{suffix}_1k.jpg'))
    with open(os.path.join(soil, 'LICENSE.txt'), 'w', encoding='utf-8') as fh:
        fh.write('All files in this folder come from https://polyhaven.com and are CC0 (public domain).\n')

    ual = os.path.join(ROOT, 'data', 'ual')
    for name in UAL_FILES:
        save(UAL + name, os.path.join(ual, name))
    with open(os.path.join(ual, 'LICENSE.txt'), 'w', encoding='utf-8') as fh:
        fh.write('Quaternius Universal Animation Library (https://quaternius.com), CC0 (public domain).\n'
                 f'glTF conversion: {UAL}\n')

    for name, urls in MPFB.items():
        path = os.path.join(ROOT, 'data', 'mpfb', name)
        for url in urls:
            try:
                save(url, path)
                break
            except OSError as e:
                print(f'failed: {url}: {e}')
        else:
            raise SystemExit(f'cannot download {name}')


if __name__ == '__main__':
    main()
