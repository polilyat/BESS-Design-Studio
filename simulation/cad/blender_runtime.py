"""Use the registered renderer with the denoising capability of the host Blender."""
import runpy
from pathlib import Path

import _cycles
import bpy
from bpy.app.handlers import persistent


@persistent
def select_denoiser(scene, *_args):
    if not _cycles.with_openimagedenoise:
        scene.cycles.use_denoising = False


bpy.app.handlers.render_pre.append(select_denoiser)
runpy.run_path(str(Path(__file__).with_name("render_powerstack.py")), run_name="__main__")
