"""Render frames of render/hero.blend to WebP.

blender -b render/hero.blend -P render/render_frames.py -- --frames 0,40,100 --out render/test --scale 50 --samples 48
blender -b render/hero.blend -P render/render_frames.py -- --range 0 419 --out site/frames/desktop

Frames from SWITCH on are rendered with a transparent background so the page colour shows through.
"""
import bpy, sys, os, argparse, time

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument('--frames', default='')
ap.add_argument('--range', nargs=2, type=int)
ap.add_argument('--step', type=int, default=1)
ap.add_argument('--out', default='render/test')
ap.add_argument('--scale', type=int, default=100)
ap.add_argument('--samples', type=int, default=0)
ap.add_argument('--png', action='store_true')
ap.add_argument('--quality', type=int, default=82)
ap.add_argument('--mobile', action='store_true')
ap.add_argument('--skip-existing', action='store_true')
a = ap.parse_args(argv)

SWITCH = 377
s = bpy.context.scene
prefs = bpy.context.preferences.addons['cycles'].preferences
prefs.compute_device_type = 'OPTIX'
prefs.get_devices()
for d in prefs.devices:
    d.use = d.type == 'OPTIX'
s.cycles.device = 'GPU'
s.render.resolution_percentage = a.scale
if a.mobile:
    # portrait: keep a horizontal field of view close to the desktop one so the truck still fits
    s.render.resolution_x, s.render.resolution_y = 720, 1280
    cam = s.camera.data
    cam.sensor_fit = 'HORIZONTAL'
    cam.sensor_width = 30
if a.samples:
    s.cycles.samples = a.samples
s.render.image_settings.file_format = 'PNG' if a.png else 'WEBP'
s.render.image_settings.quality = a.quality
s.render.image_settings.color_mode = 'RGBA'

frames = []
if a.frames:
    frames = [int(x) for x in a.frames.split(',') if x.strip()]
if a.range:
    frames += list(range(a.range[0], a.range[1] + 1, a.step))
out = os.path.abspath(a.out)
os.makedirs(out, exist_ok=True)
ext = '.png' if a.png else '.webp'
t0 = time.time()
for i, f in enumerate(frames):
    path = os.path.join(out, 'f%03d%s' % (f, ext))
    if a.skip_existing and os.path.exists(path):
        continue
    s.frame_set(f)
    s.render.film_transparent = f >= SWITCH
    s.render.filepath = path
    t = time.time()
    bpy.ops.render.render(write_still=True)
    print('FRAME %d done in %.1fs (%d/%d, total %.0fs)' % (f, time.time() - t, i + 1, len(frames), time.time() - t0), flush=True)
