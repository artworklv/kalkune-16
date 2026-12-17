"""Unzips the MakeHuman system assets (CC0) into the MPFB user data folder. Runs inside Blender
(tools/setup_mpfb.sh), with BLENDER_USER_RESOURCES set to the project profile .blender-user/.
"""
import importlib
import os
import sys
import zipfile

import bpy

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ZIP = os.path.join(ROOT, 'data', 'mpfb', 'makehuman_system_assets_cc0.zip')
PKG = 'bl_ext.user_default.mpfb'


def dynamic_import(module, name):
    """A class of the MPFB extension, by module path relative to the extension (`services.humanservice`)."""
    return getattr(importlib.import_module(f'{PKG}.{module}'), name)


def main():
    if not os.environ.get('BLENDER_USER_RESOURCES'):
        sys.exit('BLENDER_USER_RESOURCES is not set: this would change the Blender profile of the owner')
    if PKG not in bpy.context.preferences.addons:
        bpy.ops.preferences.addon_enable(module=PKG)
    LocationService = dynamic_import('services.locationservice', 'LocationService')
    AssetService = dynamic_import('services.assetservice', 'AssetService')
    probe = 'male_casualsuit05.mhclo'
    for target in (LocationService.get_user_data(), LocationService.get_mpfb_data()):
        if AssetService.find_asset_absolute_path(probe, asset_subdir='clothes'):
            break
        os.makedirs(target, exist_ok=True)
        print('unzip', ZIP, '->', target)
        with zipfile.ZipFile(ZIP) as z:
            z.extractall(target)
        AssetService.update_all_asset_lists()
    path = AssetService.find_asset_absolute_path(probe, asset_subdir='clothes')
    assert path is not None, f'MPFB cannot find {probe}'
    print('MPFB assets OK:', path)


main()
