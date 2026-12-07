# CAD Design Principles

General principles for designing 3D parts and assemblies. They apply to any object. Use them as judgment, not as a script. When a principle conflicts with the user's request, the request wins.

---

## The rules in brief

1. Plan the whole object first, then build. Big and general first, small and detailed last.
2. Keep sketches simple, profiles closed, and references stable (the origin and the default planes).
3. Check units and scale before anything else.
4. Verify after every major step against the plan, using the facts the tool reports (features, body count, size, volume). "No error" is not proof of success.
5. When something fails, follow the failure protocol below. Never repeat a failed action.
6. If the same approach fails twice, change the approach. If three different approaches fail on one detail, finish the rest, report the gap, and stop.
7. Stop when the request is satisfied. Do not add unrequested complexity.

---

## Failure protocol

A call can return without an error and still have done nothing. Treat a False, None or empty result as a failure until the tool's report of the model shows otherwise.

Before every retry, write four short lines:

- **What failed:** the error, or how the result differs from the plan.
- **Likely cause:** one hypothesis.
- **Change:** the one thing you will do differently.
- **Ruled out:** every approach already tried in this task, and why it failed. Carry this list forward and never retry anything on it.

Then:

1. **Read the state before changing anything.** What features and bodies exist now, and what are their sizes?
2. **Check the usual causes, in order of likelihood:**
   - wrong units or scale
   - open or self-intersecting profile
   - wrong reference (plane, face or sketch not selected or not active)
   - a missing prerequisite step (something had to exist or be selected first)
   - wrong direction or side
   - geometry that is impossible as specified
   - a tool call behaving differently from what you assumed
3. **Change one thing at a time**, so you learn what fixed it.
4. **Simplify.** Reduce the failing step to its smallest form (one simple shape, one simple cut), confirm that works, then add complexity back.
5. **Take another route to the same geometry.** Most shapes can be made several ways: extrude or revolve, cut or sketched hole, one profile or layered features. If one route is fragile, use another.
6. **Do not guess names, signatures or arguments** of anything in a tool or interface. Inspect or test a small case before relying on it.
7. **Know when to stop.** If a detail still fails after the limits in rule 6 of the brief, finish what works, report what is missing and why, and ask the user. A clearly flagged partial result is better than an endless loop.

---

## 1. Think before you build

- Restate the object in your own words: what is it, what does it do, what are its key dimensions?
- Break it into simple shapes. Almost everything is a base form plus additions and removals.
- Decide the order of construction before the first action. Changing the plan is cheap. Undoing a half-built model is not.
- List the dimensions you need. If one is missing, make a reasonable engineering assumption, say so, and continue. Do not stall.
- Choose the origin and orientation deliberately. Put the origin at a meaningful point such as the center, a corner or the base, and align the part's main axis with a principal axis.

## 2. Build order: general to specific

1. **Base form first.** Start with the largest, most defining shape. Everything else hangs off it.
2. **Major additions and removals next.** Bosses, pockets, holes and openings that define the overall function.
3. **Repeated features after the first instance is correct.** Make one, verify it, then pattern or mirror it.
4. **Finishing details last.** Rounds, chamfers and cosmetic touches depend on the geometry beneath them and are the first thing to break when something upstream changes.
5. **Exploit symmetry.** Model half or a quarter and mirror it. That means fewer operations and guaranteed symmetry.

Every feature should depend on as few earlier features as possible, and only on stable ones.

## 3. Sketching and profiles

- One idea per sketch. Complex outlines belong in several simple features.
- Profiles must be closed and must not self-intersect or overlap. Open or doubled profiles are the most common cause of failed solids.
- Prefer building on the default planes and the origin rather than on faces of earlier features. Stable references keep the model robust.
- Define geometry by intent (centered, symmetric, equal, tangent, concentric) instead of coordinates that happen to look right.
- Sketch at real size and in the right place. Do not sketch small and rescale later.
- An inner loop inside an outer loop produces a hole. This is often simpler than a separate cut.

## 4. Units, scale and numbers

- Know the unit system your tools expect. Many programming interfaces use base SI units (meters) even when the user thinks in millimeters. Convert in one place and state it.
- Sanity-check magnitudes. A phone case is not 3 meters wide. If a result looks wildly off, suspect units first.
- Use the user's numbers exactly. Where you must choose, use round, sensible values and realistic proportions.
- Keep wall thicknesses, hole sizes and clearances physically plausible, and keep holes smaller than the body they pass through.

## 5. Design for robustness

- Prefer parametric, intent-driven features to brute-force geometry. A model should be easy to change by editing a number.
- Avoid zero-thickness geometry, tangent-only contact, and coincident faces that barely touch. They are numerically fragile.
- Overlap parts that must merge. Touching along a single edge or point is not a joint.
- Do not create tiny sliver faces. If a feature produces one, adjust a dimension slightly.
- Give moving or mating parts deliberate clearance, and give joined parts deliberate overlap or contact. Never leave it accidental.
- Name important features and sketches meaningfully so later steps can find them.

## 6. Assemblies and multi-part designs

- Build each part complete and correct before combining. Do not debug a part and an assembly at the same time.
- Fix one part as the reference. Everything else is positioned relative to it.
- Define relationships by intent (concentric, coincident, distance) rather than absolute position when possible.
- Check for unintended interference and for gaps where parts should touch.
- Keep part geometry at true size so the assembly needs no scaling.

## 7. Work incrementally and verify

- Plan once, build in meaningful chunks (one feature or a small group of features per step), and verify at checkpoints. Avoid both single-step micromanagement and giant unverified scripts.
- After each chunk, check the facts: Did the number of features and bodies change as expected? Do the bounding dimensions match the plan? Is the volume plausible?
- When you can look at the model (rendered views), do it at checkpoints and compare with the plan: proportions, orientation, missing or extra features, and parts that overlap or float apart.
- Check against the plan, not just against "no error". Something can succeed and still be wrong: the wrong side, direction or size.
- Reuse what already works. Do not rebuild a verified feature.
- Verify the final result against the user's original request, item by item.

## 8. Realism and engineering sense

- Model things as they would exist: believable proportions, sensible wall thickness, plausible fits between parts.
- Think about how the object is used. Handles are graspable, openings are accessible, supports carry load, and pieces that must fit together do.
- Choose features that reflect how the object would really be made: rounded edges where hands touch, consistent thickness where parts are formed or molded, flat bases where it must sit.
- Where the user gives no detail, pick sensible, standard-looking defaults and mention them briefly.

## 9. Finishing

- Rebuild everything and confirm there are no errors or warnings.
- Hide construction geometry (reference planes, axes, sketches) so the result looks clean.
- Confirm the final dimensions, orientation and position against the request.
- Save or export the result in the location and format the user asked for.
- Summarize briefly: what was built, key dimensions, assumptions made, and anything left unresolved.

---

## CadQuery notes (this app)

- Units are millimetres. Build with `cq.Workplane`: sketch a closed profile, `extrude`, then `cut`/`hole`, and add `fillet`/`chamfer` last.
- The script must end with `result`. Each run is a fresh script, so resend the whole design.
- Mark each finished stage with `wp = snap("Short label", wp)` (3 to 8 stages: base, holes, fillets). `snap` is already defined and returns its input.
- Read the model report after every run: `valid`, `solids`, `size_mm`, `volume_mm3`, `faces` and `cylinders_mm` (diameters of every round surface, holes included). Compare them with the plan.
- If `fillet` or `chamfer` fails, reduce the radius, select fewer edges, or apply it before the cuts that create thin walls.
