# Characters: mesh, skeleton, poses and a short animation

What worked, and what failed without an error message, when building a simple stylised character
from code. Fingers, facial expressions, loose clothes and realistic people were not tried: say so
before promising them. For those, or for a quality mesh, a library model or a paid generator may be
the better start (paid ones only if the user asks).

## Order of work

Keep one script per stage, each saving its own `.blend`, so that a correction does not repeat the rest.

1. **Mesh.** Rest pose with arms at about 45° and knees slightly bent forward, facing -Y, soles at
   Z = 0. Join simple volumes (spheres along each limb), then Remesh modifier in `VOXEL` mode →
   Smooth → `quadriflow_remesh`. About 5,000 faces are enough for a simple figure.
2. **Look at it** from the front and the side before rigging.
3. **Skeleton.** A `root` bone, hips, spine, chest, neck, head, and mirrored limbs named `.L` / `.R`.
   Legs: an IK constraint on the shin (`chain_count = 2`) towards a non-deforming foot control, and
   Copy Rotation from that control to the foot. The knee bends the way it is bent at rest.
4. **Weights.** Parent with `ARMATURE_AUTO`, limit to 4 bones per vertex, normalise. Hard parts
   (eyes, buttons) stay out of the mesh: parent them to the bone and restore their `matrix_world`.
5. **Test poses, then animate.** Both checked with `rig_check.py`.

## What fails silently

- **Automatic weights can do nothing and still return `FINISHED`.** The vertex groups exist but are
  empty and the character does not move. Seen with a closed, correct-looking mesh that had edges of
  0.01 mm left by cuts. Fix: `bmesh.ops.remove_doubles` with about 0.1 % of the height (1 mm for a
  1.2 m figure). Triangulating, or scaling mesh and skeleton ×10, also worked.
- **Mirroring a remeshed mesh leaves the seam open.** Quadriflow does not put vertices on X = 0.
  After `bisect_plane`, snap the vertices next to the plane to exactly X = 0, delete the faces that
  end up flat on it (they would stay inside), duplicate mirrored, weld, and count the edges where
  `not e.is_manifold`. It must be 0; the render looks fine either way.
- **Colours by face give jagged borders.** Cut the mesh with `bisect_plane` where the colour changes
  (neck, wrist, boots), and weld afterwards, because these cuts create the tiny edges above.

## Poses and animation

Rotating in world axes is easier to reason about than in each bone's own axes. To key a movement
relative to the rest pose:

```python
R = bone.bone.matrix_local.to_3x3()
bone.location = R.inverted() @ Vector(world_offset)
bone.rotation_mode = "QUATERNION"
bone.rotation_quaternion = (R.inverted() @ world_rotation_3x3 @ R).to_quaternion()
```

- **Test poses:** arms up, elbows bent, crouch, twist, long step. Put each one on its own frame, so
  that one run of the check covers them all, and render each. Armpits and groin suffer most; arms
  straight up folded the shoulder of the test character. Use the poses the animation needs as the
  bar, and tell the user which ones do not look right.
- **Walk on the spot:** the foot on the ground moves back at constant speed (linear keys on the foot
  controls), the other one swings over it; hips low enough for the legs to reach.
- **Loop:** key the first pose again on the frame after the last one, and render up to the last one
  (keys on 1 and 25, render 1-24).

## Check

```bash
"${CLAUDE_PLUGIN_ROOT}/skills/blender/scripts/blender.sh" -b "/path/character.blend" --python "${CLAUDE_PLUGIN_ROOT}/skills/blender/scripts/rig_check.py" -- --loop --feet foot.L,foot.R
```

It reports vertices without weight, feet that sink or slide, a loop that jumps, IK targets out of
reach, and the frames where the mesh crosses itself or stretches most. Leave out `--loop` and
`--feet` for poses or a character that does not walk. Fix the errors; open the frames named in the
warnings and judge them by eye. A clean report does not mean that the movement looks natural: also
look at a strip of frames.

To use the character in another program, export to GLB, import it back in an empty file and confirm
that the skeleton and the action are there.
