# Ready-made objects, one at a time

`object_library.py` searches four free libraries at once and downloads only the chosen object. It
works without the MCP add-on, without accounts and without keys. Never download a library whole.

| Library | Objects | Good for | Licence |
|---|---|---|---|
| `polyhaven` | 500 | Plants, trees, rocks, old furniture, props. The best finish | CC0 |
| `simready` | 3,300 | Kitchen, food, tools, workshop, warehouse, packaging | CC-BY 4.0 |
| `amazon` | 7,900 | Modern furniture: sofas, chairs, tables, lamps, rugs, wall art | CC-BY 4.0 |
| `google` | 1,000 | Scanned shop products: shoes, toys, bowls, boxes, some electronics | CC-BY 4.0 |

None has people, buildings, vehicles in quantity or data-centre equipment. For those: `search_assets`
(Sketchfab, needs the add-on), or model it.

## Steps

`L` is `"${CLAUDE_SKILL_DIR}/scripts/object_library.py"`.

1. `python3 L search floor lamp` - English names, and every word must match. If there is nothing, try
   a synonym or a single word. The first `amazon` search reads about 90 MB to make its list (some 15
   seconds); say so. Skip it with `--library` if Amazon is not relevant.
2. `python3 L show ID --preview "/scratch/x.png"` - size and picture. **Open the picture before
   choosing**, because names mislead: a "router" from `google` can be its box.
3. Tell the user what will be downloaded, from where and its size, then
   `python3 L get ID "<project>/assets/models"`. It stops above 200 MB; raise `--max-mb` only with
   the user's agreement. `--detail low|high` changes the textures of `polyhaven` (1K, 2K, 4K).
4. Import it and check with a render. Copy `scripts/import_object.py` next to the project's own
   script (`blender/scripts/`), so that the project does not depend on where the skill is installed:
   ```python
   import os, sys
   sys.dont_write_bytecode = True   # no __pycache__ left in the project
   sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
   import import_object
   holder = import_object.load(os.path.join(PROJECT, "assets", "models", "NAME"))
   holder.location = (1.2, 0, 0)
   ```
   It arrives at real size, standing on Z=0, and all its parts follow the returned empty.
5. **Credit.** `get` writes `CREDIT.txt` next to each object. CC-BY objects must be credited wherever
   the render or model is published: give the user those lines at the end.

## Watch out

- Images stay linked to the downloaded folder: keep it in the project or pack them
  (`bpy.ops.file.pack_all()`).
- `polyhaven` nature files often hold several variants side by side: keep the meshes you need. Whole
  trees can have millions of faces; saplings and shrubs are usually enough.
- For many copies, share the mesh data (`o.copy()`) instead of importing again.
- `google` and `amazon` objects are real products with visible brands: mention it if the result is
  for publication. `google` textures have the light of the scan baked in and no roughness.
- `simready` sizes go from 1 MB to over 1 GB for similar objects: compare candidates.
