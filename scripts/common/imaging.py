"""Image compositing helpers built on Blender's image datablocks."""

import bpy
import numpy as np


def load_pixels(path):
    image = bpy.data.images.load(path)
    width, height = image.size
    buffer = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(buffer)
    bpy.data.images.remove(image)
    return buffer.reshape(height, width, 4)


def stitch_grid(paths, output_path, name="ContactSheet"):
    tiles = [load_pixels(path) for path in paths]
    top = np.concatenate(tiles[:2], axis=1)
    bottom = np.concatenate(tiles[2:], axis=1)
    # Blender pixel rows run bottom-up, so the first pair has to be concatenated last.
    grid = np.concatenate([bottom, top], axis=0)

    sheet = bpy.data.images.new(name, width=grid.shape[1], height=grid.shape[0], alpha=True)
    sheet.alpha_mode = "STRAIGHT"
    sheet.pixels.foreach_set(grid.ravel())
    sheet.file_format = "PNG"
    sheet.filepath_raw = output_path
    sheet.save()
    bpy.data.images.remove(sheet)
    return output_path
