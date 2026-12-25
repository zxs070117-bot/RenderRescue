"""Create an original miniature Blender scene for RenderRescue integration tests.

Run with: blender -b -t 2 --factory-startup --python examples/create_demo_blend.py -- /absolute/path/demo.blend
This script writes only the path explicitly supplied by the operator.
"""
import sys
import math
from pathlib import Path
import bpy
from mathutils import Vector

def aim(obj, target):
    obj.rotation_euler = (Vector(target) - obj.location).to_track_quat("-Z", "Y").to_euler()

def material(name, base, metallic=0.0, roughness=0.42):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*base, 1.0)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get("Principled BSDF")
    shader.inputs["Base Color"].default_value = (*base, 1.0)
    shader.inputs["Metallic"].default_value = metallic
    shader.inputs["Roughness"].default_value = roughness
    return mat

def main():
    args = sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else []
    if len(args) != 1:
        raise SystemExit("Supply a single new .blend output path.")
    output = Path(args[0]).expanduser().resolve()
    if output.suffix.lower() != ".blend" or output.exists() or not output.parent.is_dir():
        raise SystemExit("Output must be a new .blend in an existing directory.")
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.name = "Recovery Demo"
    s.render.engine = 'CYCLES'
    s.cycles.device = 'CPU'
    s.cycles.samples = 16
    s.cycles.use_denoising = False
    s.render.resolution_x = 320
    s.render.resolution_y = 180
    s.render.resolution_percentage = 100
    s.render.fps = 12
    s.render.fps_base = 1
    s.frame_start = 1
    s.frame_end = 12
    s.frame_step = 1
    s.render.image_settings.file_format = 'PNG'
    s.render.image_settings.color_mode = 'RGB'
    s.render.image_settings.color_depth = '8'
    s.render.filepath = '//frames/shot_'
    s.render.use_file_extension = True
    s.render.threads_mode = 'FIXED'
    s.render.threads = 2
    s.world = bpy.data.worlds.new('Twilight')
    s.world.use_nodes = True
    s.world.node_tree.nodes['Background'].inputs[0].default_value = (0.06, 0.09, 0.17, 1)
    s.world.node_tree.nodes['Background'].inputs[1].default_value = 0.35
    ground = material("Slate", (0.035, 0.055, 0.075), .25, .30)
    copper = material("Copper", (.62,.21,.065), .72, .26)
    teal = material("Glacier", (.055,.5,.55), .65, .27)
    bpy.ops.mesh.primitive_plane_add(size=200)
    bpy.context.object.data.materials.append(ground)
    bpy.ops.mesh.primitive_torus_add(major_radius=1.25, minor_radius=.21, major_segments=64, minor_segments=16, location=(0,0,1.38), rotation=(math.pi/2.7,0,0))
    ring = bpy.context.object
    ring.name = "Animated copper ring"
    ring.data.materials.append(copper)
    for p in ring.data.polygons:
        p.use_smooth = True
    ring.rotation_euler.z = 0
    ring.keyframe_insert(data_path="rotation_euler", frame=1)
    ring.rotation_euler.z = math.pi/3
    ring.keyframe_insert(data_path="rotation_euler", frame=12)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3, radius=.72, location=(0,0,1.38))
    sphere=bpy.context.object
    sphere.data.materials.append(teal)
    for p in sphere.data.polygons:
        p.use_smooth=True
    for i in range(12):
        angle = i*math.tau/12
        bpy.ops.mesh.primitive_cube_add(size=.21, location=(2.0*math.cos(angle),2.0*math.sin(angle),.11))
        b = bpy.context.object
        b.data.materials.append(copper if i%2 else teal)
    for name, pos, energy, color, size in [
        ("Warm softbox", (4,-4,6), 1100,(1,.72,.46),4),
        ("Cool fill", (-4,-1,4), 850,(.29,.65,1),3),
        ("Rim", (0,5,5), 1150,(.5,.87,1),4)]:
        bpy.ops.object.light_add(type='AREA', location=pos)
        light = bpy.context.object
        light.name=name
        light.data.energy=energy
        light.data.color=color
        light.data.shape='DISK'
        light.data.size=size
        aim(light,(0,0,1))
    bpy.ops.object.camera_add(location=(5,-7,4.4))
    camera=bpy.context.object
    camera.data.lens=48
    aim(camera,(0,0,1.0))
    s.camera=camera
    s.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(output))
if __name__ == "__main__":
    main()
