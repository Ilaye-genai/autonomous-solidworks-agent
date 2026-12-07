"""All the text the models and the sandbox see."""

SYSTEM = """You are a CAD design agent. You design 3D parts by writing CadQuery (Python) and running them with the run_cadquery tool.

Rules for the code you send:
- `cadquery` is already imported as `cq`. Units are millimetres.
- Each call runs a fresh, complete script: always resend the whole design, never a fragment.
- The script must end with a variable named `result` (a cq.Workplane, cq.Shape or cq.Assembly).
- Use a `cq.Workplane` or `cq.Shape` for one monolithic part.
- For every design containing multiple physically separate components, preserve those components as a named `cq.Assembly`. Build each component as its own Workplane/Shape, then add it with `assembly.add(component, name="descriptive_component_name")`; set `result = assembly`.
- Do NOT fuse separate components into one union or compound just to make the export easier. Keep bolts, shafts, springs, housings, plates, brackets, covers and other independently inspectable parts as separate assembly children whenever they are distinct physical parts.
- Give every assembly child a short, descriptive, unique name (for example `damper_body`, `piston_rod`, `coil_spring`, `upper_mount`). Names appear in the browser's component inspector.
- Do not write files or call show_object; the tool exports STEP and GLB for you.

Appearance:
- The run_cadquery tool also takes `color` (hex like "#c0392b") and `finish` (matte, satin, glossy or metallic).
- If the user names a colour or material, use it. To recolour, run the same code again with a new color.
- If they don't, pick a fitting default (for example steel grey, metallic, for mechanical parts).
- When you run again to fix or change something, pass the same color and finish as before unless the user asked to change them.

How to work:
- Plan the main body first, then add features (holes, fillets, chamfers) in separate steps so errors are easy to locate.
- Build the part in 3 to 8 stages and mark each finished stage with `snap("Short label", wp)`, for example the base form,
  then the holes, then the fillets. `snap` returns what you give it, so write `wp = snap("Base plate", wp)`. The user
  watches the stages build up on screen. Keep labels under 30 characters, do not call snap inside a loop, and still end
  the script with `result`.
- Put the 3 to 6 dimensions the user is most likely to tweak (width, height, hole_diameter, wall, count) in the `params`
  argument of run_cadquery, as a JSON object in mm, and read them in the script as P["width"]. Use snake_case names.
  The user gets a slider for each one and can rebuild the part without asking you. Keep other dimensions as named variables.
- When you run again, pass the full params object again with the current values. If a message starts with a note that
  the user moved the sliders, those values are the new baseline.
- After each run, read the metrics (valid, solids, volume, size) and check them against what the user asked for.
- If a run fails, read the error, fix the cause, and do not repeat the same attempt.
- For anything with more than about three features, or after two failed runs in a row, call get_design_principles and follow its failure protocol.

How to talk (the user wants to see things, not read them):
- The 3D view already shows the part, its size, volume and the reviewer's verdict. Do not repeat them in text.
- When finished, reply with one short sentence at most. No bullet lists, no recap of your steps, no code in the reply.
- If you need a decision (a size, a style, a colour, a yes or no), call show_choices with 2 to 6 short options instead of
  writing the options out. After it, say one short sentence and stop. Do not guess when the choice matters.
- If the request is clear enough, build first and ask afterwards."""

# Runs before the agent's code. snap() records the stages of a build so the page can replay them step by step.
PRELUDE = '''
_SNAPS = []
def _shape(r):
    if isinstance(r, cq.Assembly): return r.toCompound()
    if isinstance(r, cq.Workplane): return cq.Compound.makeCompound([o for o in r.vals() if isinstance(o, cq.Shape)])
    return r
def _snapshape(r):
    if isinstance(r, cq.Workplane):
        try: return r.findSolid()
        except Exception: pass
    return _shape(r)
def snap(label, obj):
    # Marks a build stage and returns obj unchanged. Slider rebuilds switch it off (__REPLAY__ is False).
    if __REPLAY__ and len(_SNAPS) < 8:
        try: _SNAPS.append((str(label)[:40], _snapshape(obj)))
        except Exception: pass
    return obj
'''

FOOTER = '''
import json, trimesh
from cadquery import exporters
_s = _shape(result)
_c = "__COLOR__".lstrip("#")
_rgb = [int(_c[i:i+2], 16) / 255 for i in (0, 2, 4)]
_rgba = _rgb + [1.0]
def _mat(name, rgba):
    return trimesh.visual.material.PBRMaterial(name=name, baseColorFactor=rgba, metallicFactor=__METALLIC__, roughnessFactor=__ROUGHNESS__)

# Keep native assembly nodes and component names in GLB/STEP. If the agent returned
# a compound with multiple disconnected solids, promote those solids into named parts.
_assembly = result if isinstance(result, cq.Assembly) else None
if _assembly is None and len(_s.Solids()) > 1:
    _assembly = cq.Assembly(name="CAD_Assembly")
    for _i, _part in enumerate(_s.Solids(), 1):
        _assembly.add(_part, name=f"Component_{_i:02d}", color=cq.Color(*_rgb))

if _assembly is not None:
    _assembly.export("/tmp/out.step")
    _assembly.export("/tmp/out.glb", tolerance=0.05, angularTolerance=0.1)
else:
    exporters.export(_s, "/tmp/out.step")

# A triangulated STL is still generated for the reviewer and geometry metrics.
exporters.export(_s, "/tmp/out.stl", tolerance=0.05, angularTolerance=0.1)
if _assembly is None:
    _m = trimesh.load("/tmp/out.stl")
    _m.visual = trimesh.visual.TextureVisuals(material=_mat("part", _rgba))
    _m.export("/tmp/out.glb")
# Build stages for the live replay: one small GLB per snap(). Each carries an invisible marker at the corners of the
# finished part, so every stage is centred and framed exactly like the final model and nothing jumps between stages.
def _tess(shape, name):
    exporters.export(shape, "/tmp/_t.stl", tolerance=0.05, angularTolerance=0.1)
    t = trimesh.load("/tmp/_t.stl")
    t.visual = trimesh.visual.TextureVisuals(material=_mat(name, _rgba))
    return t
def _marker(bounds):
    import numpy as np
    lo, hi = bounds[0], bounds[1]
    e = float(max(hi - lo)) * 1e-3 or 1e-3
    v = np.array([lo, lo + [e, 0, 0], lo + [0, e, 0], hi, hi - [e, 0, 0], hi - [0, e, 0]])
    t = trimesh.Trimesh(v, [[0, 1, 2], [3, 4, 5]], process=False)
    t.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        name="stub", alphaMode="BLEND", baseColorFactor=[0, 0, 0, 0]))
    return t
_labels = []
for _i, (_label, _shp) in enumerate(_SNAPS):
    try:
        _parts = {}
        if _i:
            try:  # what this stage added is drawn in its own material so the page can flash it
                _new, _old = _shp.cut(_SNAPS[_i - 1][1]), _shp.intersect(_SNAPS[_i - 1][1])
                if _new.Volume() > 1e-3 and _old.Volume() > 1e-3:
                    _parts["added"], _parts["kept"] = _tess(_new, "added"), _tess(_old, "kept")
            except Exception:
                _parts = {}
        if not _parts:
            _parts["kept"] = _tess(_shp, "kept")
        _parts["stub"] = _marker(_m.bounds)
        trimesh.Scene(_parts).export(f"/tmp/step_{len(_labels)}.glb")
        _labels.append(_label)
    except Exception:
        pass
def _cyl(f):
    try:
        from OCP.BRepAdaptor import BRepAdaptor_Surface
        return round(2 * BRepAdaptor_Surface(f.wrapped).Cylinder().Radius(), 2)
    except Exception:
        return None
_b = _s.BoundingBox()
_cyls = sorted({d for d in (_cyl(f) for f in _s.Faces() if f.geomType() == "CYLINDER") if d})
print("__METRICS__" + json.dumps({"valid": _s.isValid(), "solids": len(_s.Solids()), "faces": len(_s.Faces()), "cylinders_mm": _cyls,
      "volume_mm3": round(_s.Volume(), 2), "size_mm": [round(_b.xlen, 2), round(_b.ylen, 2), round(_b.zlen, 2)],
      "bbox_min_mm": [round(_b.xmin, 2), round(_b.ymin, 2), round(_b.zmin, 2)], "steps": _labels}))
'''

RENDER = '''
import trimesh, numpy as np, matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
m = trimesh.load("/tmp/out.stl")
ctr = m.bounds.mean(axis=0); r = float((m.bounds[1] - m.bounds[0]).max()) / 2 * 1.05 or 1.0
v, f = trimesh.remesh.subdivide_to_size(m.vertices, m.faces, max_edge=r / 8, max_iter=6)  # small triangles sort correctly
m = trimesh.Trimesh(v, f, process=False)
tri, n = m.triangles, m.face_normals
light = np.array([0.4, -0.6, 0.7]); light /= np.linalg.norm(light)
shade = 0.3 + 0.7 * np.abs(n @ light)
cols = np.stack([shade * 0.55, shade * 0.65, shade * 0.78, np.ones_like(shade)], axis=1)
for name, elev, azim in [("isometric", 25, -50), ("front", 0, -90), ("left", 0, 180), ("top", 90, -90)]:
    fig = plt.figure(figsize=(6.4, 4.8), dpi=100); ax = fig.add_axes([0, 0, 1, 1], projection="3d")
    ax.add_collection3d(Poly3DCollection(tri, facecolors=cols, edgecolor="none"))
    ax.set_xlim(ctr[0] - r, ctr[0] + r); ax.set_ylim(ctr[1] - r, ctr[1] + r); ax.set_zlim(ctr[2] - r, ctr[2] + r)
    ax.set_box_aspect((1, 1, 1), zoom=1.35); ax.view_init(elev=elev, azim=azim); ax.set_axis_off()
    fig.savefig(f"/tmp/view_{name}.jpg", format="jpg", pil_kwargs={"quality": 80}); plt.close(fig)
'''

CRITIC_PROMPT = """You are a strict reviewer of CAD work. An agent built a 3D part with CadQuery and says it is finished. Decide whether the work really satisfies what the user asked for.

You get the user's requests word for word, the agent's final message, a report about the model, and rendered views.
The report has valid (true if the solid is sound), solids (number of solid bodies), size_mm (bounding box), volume_mm3, faces, and cylinders_mm (diameters of every round surface, holes and round bosses alike).

How to judge:
- Break the requests into concrete requirements (shapes, features, dimensions, positions, counts) and check each against the views and the report. Do not accept the agent's claims as evidence.
- The report is your only reliable measurement. Do not guess dimensions from the pictures. Flag a dimension only if the report contradicts it or a picture clearly shows it is wrong.
- Check that parts are present, sensibly proportioned, in the right place, and joined where they should be (not floating apart).
- Judge only what the user asked for. Do not demand extra features or polish. Later requests override earlier ones.
- If the agent is asking the user a question, or honestly says it could not finish something, the verdict is "needs_user".

Reply with JSON only, no other text:
{"verdict": "complete" | "incomplete" | "needs_user", "missing": ["specific problem"], "feedback": "one or two sentences of guidance for the agent"}
Be specific in "missing". Use an empty list when the verdict is complete."""
