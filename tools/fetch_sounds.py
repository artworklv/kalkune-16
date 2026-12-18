"""Download free sound effects (all CC0) and write game-ready files into web/public/sfx/.

Sources: Kenney packs, OpenGameArt files and Freesound previews. LICENSE.txt in the output folder lists the
source of each file. Output: mono Ogg Vorbis, 44.1 kHz, peak at -3 dBFS, silence cut at both ends. A name that
ends in `_loop` keeps its full length. index.json gives the number of takes of each sound to web/src/audio.js,
which also needs a row for each name in its table `MIX`.

Needs `ffmpeg` and a `tar` that reads 7z (bsdtar, the `tar` of macOS). The downloads (about 230 MB) stay in
~/.cache/k16-sfx; set K16_SFX_CACHE for another folder.
"""
import json
import os
import re
import shutil
import subprocess
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'web', 'public', 'sfx')
CACHE = os.environ.get('K16_SFX_CACHE') or os.path.expanduser('~/.cache/k16-sfx')
UA = {'User-Agent': 'Mozilla/5.0 (k16-build; Kalkunes iela 16 game)'}
KENNEY = 'https://kenney.nl/assets/'
OGA = 'https://opengameart.org/content/'
OGA_FILES = 'https://opengameart.org/sites/default/files/'

# key -> (author, page, download URL). A Kenney pack has no fixed URL: the site signs a new link for each download,
# and only for a request that comes from the page of the pack.
PACKS = {
    'k-impact': ('Kenney', KENNEY + 'impact-sounds', None),
    'k-rpg': ('Kenney', KENNEY + 'rpg-audio', None),
    'k-scifi': ('Kenney', KENNEY + 'sci-fi-sounds', None),
    'k-ui': ('Kenney', KENNEY + 'interface-sounds', None),
    'firearm': ('Ben Jaszczak et al., The Free Firearm Sound Library', OGA + 'the-free-firearm-sound-library', OGA_FILES + 'Prepared%20SFX%20Library.7z'),
    'impact': ('qubodup', OGA + 'impact', OGA_FILES + 'qubodupImpact.7z'),
    'breaking': ('rubberduck', OGA + '75-cc0-breaking-falling-hit-sfx', OGA_FILES + 'sfx_breaking_and_falling.zip'),
    'sfx100': ('rubberduck', OGA + '100-cc0-sfx-2', OGA_FILES + 'sfx_100_v2.zip'),
    'bang': ('rubberduck', OGA + '25-cc0-bang-firework-sfx', OGA_FILES + '25-CC0-bang-sfx.zip'),
    'rain': ('Ylmir', OGA + 'rain-loopable', OGA_FILES + 'Rain%20OGG.zip'),
    'glass': ('Till Behrend', OGA + 'glass-break', OGA_FILES + 'glass_breaking.wav'),
    'chunky': ('Joth', OGA + 'chunky-explosion', OGA_FILES + 'Chunky%20Explosion.mp3'),
}

# Freesound id -> (user, number of the user in the preview URL, title). All are CC0. The original files need a
# login; the previews (Ogg, quality 6) do not.
FREESOUND = {
    392975: ('morganpurkis', 5937039, 'Ricochet 2.wav'),
    345413: ('Artmasterrich', 4038846, 'Bullet_Ricochet_01'),
    394187: ('saturdaysoundguy', 7280678, 'Ricochet 4.wav'),
    138480: ('JustInvoke', 758593, 'Bullet Blood 3'),
    660769: ('MadPanCake', 5334162, 'Headshot sound'),
    321478: ('dslrguide', 5485024, 'Concrete Hit 2'),
    319226: ('worthahep88', 3443504, 'Single rock hitting wood.wav'),
    319228: ('worthahep88', 3443504, 'Single Rock hitting wood 2.wav'),
    221528: ('unfa', 1038806, 'Glass Break'),
    389804: ('krnash', 6136319, 'Shattering Glass.wav'),
    778608: ('BlondPanda', 8927049, 'Glass_Shards_Impact_05'),
    778603: ('BlondPanda', 8927049, 'Glass_Shards_Crunching_10'),
    351371: ('wilhellboy', 4603244, 'HeavyBulletPing.mp3'),
    267893: ('coolguy244e', 4657534, 'Bullet Hit Metal'),
    789222: ('modusmogulus', 15956618, 'Fly-by whiz SFX (subsonic)'),
    342229: ('Christopherderp', 3908740, 'Hurt 1 - (Male)'),
    342230: ('Christopherderp', 3908740, 'Hurt 2 - (Male)'),
    342231: ('Christopherderp', 3908740, 'Hurt 3 - (Male)'),
    719053: ('unfa', 1038806, 'Oof (original)'),
    173126: ('Replix', 3230525, 'Death sound (male)'),
    554443: ('Blankened', 6512859, 'Male Death Sound'),
    187136: ('000600', 2524193, 'BodyFall.wav'),
    808213: ('arther1974', 17002826, 'jump_grunt_01'),
    808215: ('arther1974', 17002826, 'jump_grunt_02'),
    808216: ('arther1974', 17002826, 'jump_grunt_03'),
    364690: ('alegemaate', 2531187, 'Human Impact on Ground'),
    399183: ('janbezouska', 3287894, 'Major punch'),
    347603: ('NicJonesAudio', 3511792, 'Shell Casing 7.wav'),
    674568: ('serøutōnin--deprivəd', 7157894, '9mm Handgun Being Dry Fired'),
    725402: ('serøutōnin--deprivəd', 7157894, 'A rifle being dry fired once'),
    464529: ('pcmac', 7890039, 'Gun_Pickup.wav'),
    405538: ('nebulasnails', 2723982, 'Pistol Cock.wav'),
    521377: ('Jarusca', 10847299, 'Rocket Launch'),
    235968: ('tommccann', 4265427, 'Explosion_01.wav'),
    396470: ('kev_durr', 5415774, 'Electric Sparks.wav'),
    855248: ('qubodup', 71257, 'Real Bullet Flyby Sound'),
    386854: ('morganpurkis', 5937039, 'Bullet Crack.wav'),
    730351: ('GO_s0unds123', 15855556, 'Bullet Fly By'),
    505238: ('Daleonfire', 150886, 'Whizzby'),
    138680: ('haydensayshi123', 2536305, 'Bullet Fly Bys'),
    148840: ('cedarstudios', 2676248, 'ricochet.mp3'),
    886465: ('harrisonlace', 9839964, 'BLLTBy_Bullet Fly By with Ricochet x 4'),
    201094: ('BlenderDiplom', 2780645, 'Deep metal clang'),
    530486: ('Rickplayer', 2532248, 'Metal Impact'),
    54850: ('qubodup', 71257, 'Rubber Metal Wood Impact Collision Bang'),
    321488: ('dslrguide', 5485024, 'Scraping Stone'),
}

GUNS = 'Prepared SFX Library/'

# Output name -> the takes of that sound. A take is (source, file in the archive, start, longest length): the
# source is a key of PACKS or a Freesound id, the times are in seconds. The output files are <name>_<n>.ogg; a
# name with one take has no number.
SOUNDS = {
    # ---- weapons: one shot each, recorded near the shooter
    'pistol': [('firearm', GUNS + 'Walther PPQ/X_39P.wav', t, 1.2) for t in (1.39, 6.42, 10.64)],
    'ak': [('firearm', GUNS + 'AK-47/C_28P.wav', t, 1.0) for t in (0.59, 3.24, 6.00, 9.14)],
    'rifle': [('firearm', GUNS + 'Mosin Nagant/M_21P.wav', t, 2.0) for t in (1.01, 5.00, 9.14)],
    'rocket_launch': [(521377,)],
    'rocket_fly_loop': [('k-scifi', 'Audio/thrusterFire_000.ogg')],
    'explosion': [('chunky', None, 0, 3.5), (235968, None, 0, 4.0), ('bang', 'cannon_02.ogg')],
    'c4_blast': [('k-scifi', f'Audio/lowFrequency_explosion_00{i}.ogg') for i in range(2)],
    'c4_beep': [('k-ui', 'Audio/select_001.ogg')],
    'collapse': [('k-scifi', f'Audio/explosionCrunch_00{i}.ogg') for i in range(5)],
    'dry_fire': [(674568, None, 0.04, None), (725402,)],
    'shell': [(347603,)],
    'weapon_pickup': [(464529,)],
    'weapon_switch': [(405538,)],
    'armor_pickup': [('k-rpg', 'Audio/clothBelt.ogg')],
    # ---- what a bullet hits
    'hit_flesh': [('impact', 'qubodupImpact/qubodupImpactMeat01.flac'), ('impact', 'qubodupImpact/qubodupImpactMeat02.flac'), (138480,), (660769,)],
    'hit_armor': [('k-impact', f'Audio/impactSoft_medium_00{i}.ogg') for i in range(2)],
    'hit_wall': [('impact', 'qubodupImpact/qubodupImpactStone.flac'), (321478,), ('k-impact', 'Audio/impactMining_000.ogg'), ('k-impact', 'Audio/impactMining_001.ogg')],
    'wall_debris': [('breaking', f'bfh1_rock_falling_0{i}.ogg') for i in (1, 3)],
    'hit_wood': [(319226,), (319228,), ('impact', 'qubodupImpact/qubodupImpactWood.flac'), ('k-impact', 'Audio/impactWood_medium_000.ogg'), ('k-impact', 'Audio/impactPlank_medium_000.ogg')],
    'hit_glass': [('k-impact', f'Audio/impactGlass_medium_00{i}.ogg') for i in range(3)] + [('breaking', 'bfh1_glass_hit_01.ogg')],
    'glass_break': [(221528,), ('glass',), (389804,)],
    'glass_shards': [(778608,), ('breaking', 'bfh1_glass_falling_02.ogg'), ('breaking', 'bfh1_glass_falling_04.ogg')],
    'glass_crunch': [(778603,)],
    'hit_metal': [(351371,), (267893,), ('k-impact', 'Audio/impactMetal_medium_000.ogg')],
    'ricochet': [(392975,), (345413,), (394187,), (148840, None, 0.0, 0.42), (148840, None, 0.42, 0.45), (886465, None, 1.3, 0.5)],
    # ---- a bullet that passes the ears: the whiz of the bullet and the crack of its shock wave
    'bullet_whiz': [(789222,), (505238,), (138680, None, 1.88, 0.25), (138680, None, 3.81, 0.25)],
    'bullet_crack': [(855248,), (386854,), (730351, None, 5.18, 0.4), (730351, None, 6.75, 0.4)],
    # ---- a rocket that glances off a surface: a clang and a scrape
    'rocket_glance': [(201094,), (530486,), (54850, None, 1.45, 1.0), (54850, None, 2.88, 1.0)],
    'scrape': [(321488,)],
    # ---- the player
    'step_concrete': [('k-impact', f'Audio/footstep_concrete_00{i}.ogg') for i in range(5)],
    'step_wood': [('k-impact', f'Audio/footstep_wood_00{i}.ogg') for i in range(5)],
    'step_grass': [('k-impact', f'Audio/footstep_grass_00{i}.ogg') for i in range(5)],
    'step_wet': [('sfx100', f'sfx100v2_footstep_wet_0{i}.ogg') for i in (1, 2, 3)],
    'step_ladder': [('k-impact', f'Audio/impactMetal_light_00{i}.ogg') for i in range(4)],
    'jump': [(808213,), (808215,), (808216,)],
    'land': [(364690,), ('k-impact', 'Audio/impactSoft_heavy_000.ogg')],
    'cloth': [('k-rpg', 'Audio/cloth1.ogg'), ('k-rpg', 'Audio/cloth2.ogg')],
    'punch': [('k-impact', f'Audio/impactPunch_heavy_00{i}.ogg') for i in range(3)] + [(399183,)],
    'hurt': [(342229, None, 0.22, None), (342230,), (342231,), (719053,)],
    'death': [(173126,), (554443,)],
    'body_fall': [(187136,)],
    # ---- the house
    'door_open': [('k-rpg', 'Audio/doorOpen_1.ogg'), ('k-rpg', 'Audio/doorOpen_2.ogg')],
    'door_close': [('k-rpg', f'Audio/doorClose_{i}.ogg') for i in (1, 2, 4)],
    'door_creak': [('k-rpg', 'Audio/creak1.ogg'), ('k-rpg', 'Audio/creak2.ogg')],
    'rain_loop': [('rain', '3.ogg')],
    'switch': [('k-ui', f'Audio/switch_00{i}.ogg') for i in (2, 5)],
    'spark': [(396470, None, t, d) for t, d in ((1.0, 0.45), (4.2, 0.8), (7.6, 1.2))],
    # ---- HUD
    'ui_hit': [('k-ui', 'Audio/tick_001.ogg')],
    'ui_kill': [('k-ui', 'Audio/confirmation_001.ogg')],
    'ui_click': [('k-ui', 'Audio/click_001.ogg')],
}


def get(url, **headers):
    return urllib.request.urlopen(urllib.request.Request(url, headers={**UA, **headers}), timeout=120)


def cached(name, make):
    """Path of `name` in the cache. `make(path)` writes it; a part that an error left behind is not used."""
    path = os.path.join(CACHE, name)
    if not os.path.exists(path):
        os.makedirs(CACHE, exist_ok=True)
        make(path + '.part')
        os.rename(path + '.part', path)
    return path


def kenney_link(page):
    slug = 'assets/' + page.rsplit('/', 1)[1]
    return json.load(get('https://kenney.nl/download-link/' + slug.encode().hex(), Referer=page))['url']


def download(name, url, page=None):
    def make(part):
        link = url or kenney_link(page)
        print(f'download {link}')
        with get(link) as res, open(part, 'wb') as fh:
            while chunk := res.read(1 << 20):
                fh.write(chunk)
    return cached(name, make)


def unpack(archive, folder):
    shutil.rmtree(folder, ignore_errors=True)       # the part of a run that stopped here
    os.makedirs(folder)
    if archive.endswith('.zip'):
        zipfile.ZipFile(archive).extractall(folder)
    else:
        subprocess.run(['tar', '-xf', archive, '-C', folder], check=True)


def source(key, member=None):
    """Path of the source file of a take, and its line for LICENSE.txt."""
    if key in FREESOUND:
        user, uid, title = FREESOUND[key]
        path = download(f'freesound-{key}.ogg', f'https://cdn.freesound.org/previews/{key // 1000}/{key}_{uid}-hq.ogg')
        return path, f'{user}, "{title}", https://freesound.org/s/{key}/'
    author, page, url = PACKS[key]
    path = download(key + (os.path.splitext(url)[1] if url else '.zip'), url, page)
    if member:
        folder = cached(key, lambda part: unpack(path, part))
        path = os.path.join(folder, member)
    return path, f'{author}, {page}' + (f' ({os.path.basename(member)})' if member else '')


def ffmpeg(*args):
    return subprocess.run(['ffmpeg', '-hide_banner', '-nostats', '-y', *args], check=True, capture_output=True, text=True).stderr


def convert(src, dst, start, length, loop):
    cut = ['-ss', str(start)] + (['-t', str(length)] if length else []) + ['-i', src]
    # Float samples in both runs: the mix to mono of integer samples has another level.
    mono = 'aformat=sample_fmts=flt:channel_layouts=mono'
    stats = ffmpeg(*cut, '-af', mono + ',astats=measure_overall=Peak_level:measure_perchannel=none', '-f', 'null', '-')
    peak = float(re.search(r'Peak level dB: (-?[\d.]+)', stats).group(1))
    chain = [mono, f'volume={-3 - peak:.2f}dB']
    if not loop:
        # Cut the silence and the noise before the sound (10 ms stay), and the silence after it. The detection by
        # peak keeps the attack: the default (RMS of 20 ms) cuts into a click or a shot. Where `length` cuts a
        # tail, fade the end.
        chain += ['silenceremove=start_periods=1:start_threshold=-30dB:start_silence=0.01:detection=peak', 'areverse',
                  'silenceremove=start_periods=1:start_threshold=-50dB:detection=peak',
                  *(['afade=d=0.03'] if length else []), 'areverse']
    ffmpeg(*cut, '-af', ','.join(chain), '-ar', '44100', '-c:a', 'libvorbis', '-q:a', '4',
           '-map_metadata', '-1', '-fflags', '+bitexact', '-flags:a', '+bitexact', dst)


def main():
    os.makedirs(OUT, exist_ok=True)
    lines = []
    for name, takes in SOUNDS.items():
        for n, (key, member, start, length) in enumerate(take + (None, 0, None)[len(take) - 1:] for take in takes):
            out = f'{name}_{n + 1}.ogg' if len(takes) > 1 else f'{name}.ogg'
            src, credit = source(key, member)
            convert(src, os.path.join(OUT, out), start, length, name.endswith('_loop'))
            lines.append(f'{out:24s}{credit}')
    with open(os.path.join(OUT, 'LICENSE.txt'), 'w', encoding='utf-8') as fh:
        fh.write('All files in this folder are CC0 (public domain): https://creativecommons.org/publicdomain/zero/1.0/\n'
                 'tools/fetch_sounds.py made them from these sources (cut, mono, level).\n\n' + '\n'.join(lines) + '\n')
    with open(os.path.join(OUT, 'index.json'), 'w', encoding='utf-8') as fh:
        json.dump({name: len(takes) for name, takes in SOUNDS.items()}, fh, separators=(',', ':'))
    print(f'{len(lines)} files in {os.path.relpath(OUT, ROOT)}')


if __name__ == '__main__':
    main()
