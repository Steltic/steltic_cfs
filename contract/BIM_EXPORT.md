# Physical data export and legacy replay (v1)

## Stage 3 consumer extensions

The openBIM 0.2 consumer and matching HR/CFS contract add optional fields to the
v1 package. Existing v1 packages remain supported. Older strict validators may
reject packages using these extensions; upgrade the consumer and shared contract
together rather than bypassing validation.

- `member.analysis_segments` maps fractions of an analysis element to physical
  pieces, using `{analysis_id, start, end}` with `0 <= start < end <= 1`. Fractions
  across pieces must cover the whole element without overlap. `analysis_ids`
  continues to claim entire elements. This permits real column splices between
  analysis nodes without inventing a new analysis mesh.
- `joint.attachments` supports interior attachments using `{member_id, station,
  offset}`. The station is a fraction of the reference member axis and the offset
  is a global XYZ vector in inches. Joint coordinates must match that declaration.
  A joint needs member ends or attachments; all physical member ends must still
  be accounted for.
- Profile family `round` has positive diameter `d`, for solid rods.
- Optional root `review` holds the recipe identity and coordination items. An
  unresolved item produces a `needs_input` finding independently of the stored
  readiness value. A question answer alone is not a resolved physical model.

CFS physical wall replay honours `cfg['line_plan_pos_ft']` keyed as `X-LINE` or
`Y-LINE`, falling back to `WallLine.pos` when no override is supplied. Both the
physical and original analysis positions are retained in layout evidence. This
does not change the analysis model or fitted tributary properties.

Replay also fingerprints common job-local data files (`json`, `csv`, `tsv`,
`txt`, `yaml`, `yml`, `toml`, `xlsx`) outside generated-output folders, in addition
to Python helpers and the explicitly tracked calculation/schedule files. Put
additional inputs in `bim_inputs.json` as a JSON array of job-relative paths, e.g.
`["design/physical_layout.json", "data/section_table.dat"]`. Paths must resolve to
existing files inside the job. Generated BIM packages are excluded to avoid a
self-referential fingerprint. Dependencies outside the job must be brought into
the job or otherwise supplied as explicit provenance; they are not auto-discovered.

Stage 3 review recipes use a physical profile convention: local Y is profile
width and `(member axis cross local Y)` is depth. They explicitly convert from
source-engine axes and retain the reference axis plus global end offsets. The
viewer renders design profile dimensions, not rolled fillets, bend radii or
unresolved cut polygons. See `docs/stage3` in openBIM for the pinned pilot scope.

This module publishes `design/bim_package.json` for dimensioned design drawings and
IFC export in Steltic openBIM. The export joins native model geometry with the
completed calculation package and explicit physical declarations. It does not run
load cases, solve, size members, calculate capacities, or alter the completed design.
Fabrication/shop detailing and IFC import are later work.

## New design jobs

`new_activity_log` creates `design/bim_request.json` with `required: true` and
`require_connection_parts: true` for a new
design job. Existing jobs and the separate HR build-only workflow retain their
previous completion rules. For a new job:

1. Author `cfg['bim']` alongside the building model, using `schema_version: '1.0'`
   and `required: True`. Record physical member axes, orientation, profiles,
   materials, panels, openings, and real secondary framing as these are selected.
2. Run the normal design pipeline and complete its engineering checks. Put
   connection occurrences and located physical parts,
   and source-record mappings in the calculation package's top-level `bim` object.
   Both declaration objects have the same collection names. Declare a given ID in
   only one place; conflicting duplicates fail.
3. Run `consistency.check(name)` against the saved files. After structural
   consistency passes, this automatically replays the model without analysis and
   writes the BIM package. Structural and BIM verdicts remain separate: the
   structural consistency stamp retains its original meaning. BIM problems are
   returned/printed separately and block final completion for required jobs.
4. Resolve the BIM findings using actual design decisions. Re-run consistency
   after editing source files. Do not edit the generated readiness flag or remove
   the requirement marker. Source changes make an export stale.

The exporter records data; it cannot decide unspecified geometry. Design agents
must record their selections as structured fields during the job. Never claim a
missing part or a connection location from a demand-only analysis model. Retain
existing engineering checks and responsibility boundaries. If an upstream pipeline
rerun reseeds its calculation package, revalidate/reapply the matching `bim` block
after completing that new design; do not reuse stale connection selections.

## Replay completed jobs

Install HR and CFS in separate environments (both expose the Python package
`steltic` and native engine module names). In the matching environment:

```text
python -m steltic.bim_export replay /path/to/job --output /path/to/export/bim_package.json
python -m steltic.bim_export batch /path/to/jobs --output-root /path/to/exports
python -m steltic.bim_export validate /path/to/export/bim_package.json
```

Installed commands are `steltic-bim` for HR and `steltic-cfs-bim` for CFS. Without
`--output`, replay writes only `job/design/bim_package.json`. Use an external output
directory for immutable gold jobs. `--timeout` defaults to 120 seconds **per job**.
`--require-ready` makes missing physical data a nonzero exit result; normal replay
permits `needs_input` exports so legacy evidence is usable. Invalid packages and
failed workers always return nonzero. Batch continues after an individual failure
and writes `replay_summary.json`. Validate returns 0 for ready, 2 for any findings.

Each replay runs trusted job Python in a separate process and temporary working
directory. Tracked job inputs are staged together under the original job name,
so ordinary relative data reads, nested helpers, `runpy.run_path` and
`__file__`-relative paths use that staged tree. Generated relative files remain
in scratch, and the original source fingerprints are checked before publication.
Known analysis/design entry points are disabled; timeout kills its owned
process tree. Python configuration execution is **not a security sandbox**. Only
replay trusted jobs. Fingerprints detect changes to source evidence and prevent
publication if it changes; this detects accidental writes, not malicious code.

HR uses `engine3d.build` and captures actual OpenSees nodes, elements, transforms,
local axes, restraints and source properties. If `model_opensees.py` exists, tags,
connectivity, coordinates, element arguments and transforms are compared. If a
configuration dependency is missing, a strictly literal, top-level whitelist of
saved model commands can rebuild the saved model; arbitrary saved Python and its
modal self-check are never executed. That fallback remains `needs_input`, with the
missing dependency recorded; it is not an independent configuration reconstruction.

CFS portals use `cfs_frame.build_portal` without a solve and replicate **all**
explicit frame stations. Provide `frame_positions_ft`, or consistent `n_frames`,
`spacing_ft` and/or `length_ft`; no viewer frame cap or representative-frame default
is used. Straight analysis chains become physical candidates; bends remain split.
CFS walls use physical line declarations, not equivalent springs. Add optional
`WallLine(..., segment_positions_ft={story: [(start_ft, end_ft), ...]})`, ordered to
match `segments[story]`. This layout property does not change analysis. Unambiguous
numeric `braced_bay_layout.braced_bays_ft` ranges in a saved package can supply
legacy positions. Unlocated segments remain findings; no schematic spacing is used.

## Contract and coordinate conventions

`steel_engine/bim_package.schema.json` defines the JSON shape;
`steel_engine/bim_contract.py` applies geometry, reference and coverage checks.
Both are byte-identical in HR, CFS and openBIM. Consumers must call `validate` and
recompute readiness; schema validation alone does not establish completeness.

Canonical units are **inches, kips, ksi**, with a right-handed global XYZ frame and
Z upward. HR retains native axes. CFS maps portal transverse X to global X, frame
position to Y and elevation to Z; wall X/Y directions retain their named plan axes.
Every physical declaration uses canonical units, even when CFS inputs use feet.

The root contains `analysis`, `physical`, `design_records`, `design_context`,
`layout_evidence`, `source_findings`, `provenance`, `required` and `readiness`.
Analysis entities are evidence, not automatically physical components. Native
metadata is retained; tuple-key maps are represented as typed `entries` lists.

| Physical collection | Required meaning |
| --- | --- |
| `members` | Stable ID/kind, two reference-axis endpoints, unit `local_y` perpendicular to that axis, profile/material IDs, `reference_line`, two global `end_offsets`, `analysis_ids` |
| `profiles` | ID, family, numeric cross-section dimensions; built-up profiles reference placed constituents |
| `materials` | ID and explicit specification, with additional grade/properties as available |
| `panels` | ID/kind, ordered planar boundary vertices, physical thickness and material |
| `openings` | ID, host member/panel ID, ordered planar boundary vertices |
| `joints` | ID, global point, member end assignments (`start`/`end`); optional global `joint_offset` on each assignment |
| `connections` | An actual joint occurrence, source design record IDs, scope, and located parts or a versioned design-detail reference |
| `interfaces` | ID, scope, responsible party, representation, and versioned detail reference for delegated or existing work |

Member local X runs from axis start to end; local Z is X cross Y. `end_offsets`
are global translations from each reference-axis endpoint to the physical end
(cutback/extension/eccentricity). State the cardinal/reference line explicitly;
the exporter does not infer it from the analysis. A joint point must equal its
member reference endpoint plus `joint_offset` (default zero); end cutbacks remain
independent. Profile component offsets are in the local YZ plane, with
`rotation_deg` about local X. Declare member roll through `local_y`.

Supported profile families/dimensions:

- `i`: `d,bf,tf,tw`; `rhs`: `h,b,t`; `chs`: `d,t`.
- `channel` and `z`: `d,b,lip,t,r` (zero lip/radius is allowed when intended).
- `angle`: `h,b,t`; `flat`: `width,thickness`.
- `built_up`: `dimensions: {}` and `components`, each with `profile_id`, local
  two-coordinate `offset`, and `rotation_deg`; constituents must be declared,
  non-built-up profiles. Do not substitute gross equivalent stiffness for geometry.
- `box_envelope`: `width,depth`, only with `scope: 'delegated'` and a documented
  `basis`; it represents a declared envelope, not supplier internals.

Section coordinates use local Y for width and local Z for depth. I, RHS, CHS
and flat sections are centred; channel/Z sections use the web mid-depth centre,
with channel flanges opening toward positive local Y. Angles use the outside
corner. These are profile reference points, not automatically computed section
centroids. `reference_line` describes the supplied axis; use explicit offsets
where the intended physical profile reference point differs from that axis.
For a built-up channel box, place the two web reference points at their actual
separation; do not apply offsets as if each channel were centred on its bounding
box. Every ply must occupy separate steel volume. Gross overlap of straight
web/flange cores is reported as `physical_constituent_overlap` and prevents a
`ready` result. This limited check excludes lips, fillets and unsupported curved
cores; a clean result is not a complete interference or fabrication-fit check.

Connection `parts` each carry ID, kind, material ID and geometry. Geometry supports
oriented `box` (origin is its minimum local corner), `cylinder` (origin is base
centre), `extruded_profile` (origin is profile reference point) and `polyline`.
All coordinates/axes are global. Record bolt/anchor/hole dimensions, pitch, gauge,
edge distances, weld sizes and assembly notes in part `parameters` as applicable
to the design drawing. Their detailed fabrication semantics are not validated in
v1. No weld or fastener capacity is recalculated by this exporter.

A hosted opening's boundary must lie in its declared panel plane as well as
within its bounds. A diagonal strip with the correct bounding box is not a
vertical wall host. Non-coplanar boundaries produce
`physical_opening_host_plane`; they cannot be treated as resolved openings
merely because a boundary reference can be exported.

`physical_opening_workline` reports declared member axes (including end offsets)
crossing convex planar opening reservations within the host thickness. It uses
the actual opening edges, with a 5 mm tolerance at the jambs, head and sill;
rotated walls and reversed boundary winding are supported. Concave/nonplanar
boundaries require separate geometry review. Resolve reported framing clashes
before claiming readiness. This limited check does not establish clearance of
full profiles or connection parts, which still need coordination.

`physical_part_dimensions` reports contradictions between explicitly labelled
inch-valued dimensions and supported part solids. For plate/gusset/stiffener/
washer/strap/sheet boxes, `thickness_in` or `plate_thickness_in` must match a
local box dimension. For cylindrical shafts, `diameter_in` must match twice
the radius; heads, nuts and washers are excluded from this diameter screen.
Tolerance is the larger of 0.005 in and 2%. Non-numeric labels are not inferred.
Reconcile both geometry and metadata with the actual completed design; changing
a label alone does not establish that the solid matches the calculation.

A `detail_ref` has `id` and `revision` and must name an actual controlled design
detail. V1 preserves the reference but does not fetch or render a detail library;
openBIM's future renderer must resolve it before issuing that sheet. Delegated
connections additionally require `responsible_party` and `representation`.
Existing-shell CFS component work must declare an interface with `scope: 'existing'`
and identify the existing members as context, not newly designed steel.

## Mapping and completeness

Use stable physical IDs; native analysis IDs are `hr:element:<tag>` or
`cfs:frame:<station>:element:<index>`. Declarations can consolidate analysis
segments through `analysis_ids`. Each analysis element must map to one member or
have an explicit `analysis_only` entry and reason. Zero-length/rigid idealizations
are classified separately. Physical panels can replace wall/strip idealizations
with documented analysis-only dispositions. Never draw rigid links as steel.

Every top-level list of objects in the calculation package is preserved in
`design_records`, with full source data and JSON pointer. IDs are
`<table>/<source-id>` or `<table>/@<zero-based-index>` when absent. Other context,
including primitive lists, remains in `design_context`. Physical entities may link
`design_record_ids`. A grouped design row can link multiple real occurrences.

Each connection record and drawing-related member/schedule record must be mapped
or explicitly disposed in `record_dispositions`: `not_applicable` with a reason,
`covered_by_assembly` with entity IDs, or `delegated` with an interface ID. Every
declared member end needs a joint; each joint needs a connection or an explicit
free/continuous `joint_dispositions` reason. Waived engineering records remain
preserved as evidence and do not require a fictitious component.

`coverage` requires `primary_members`, `secondary_members`, `openings` and
`connections`, each with `complete: true` and a meaningful `basis` identifying how
the full building/scope was covered. It is an authored completeness assertion,
not a quantity inferred from the analysis model. Missing categories block readiness.

Statuses:

- `ready`: declared v1 geometry/references/mappings/coverage pass the contract.
- `needs_input`: valid evidence export with outstanding physical declarations.
- `invalid`: malformed or contradictory data, unresolved declared references, or
  disagreement with the saved HR model.

`ready` is **data-contract readiness**, not a structural, constructability,
fabrication or drawing-issue approval. The contract checks planar/nondegenerate
geometry and references; it does not validate clashes, connection capacity,
opening containment, detail-library availability or omitted real-world scope.

Provenance records source SHA-256 hashes (configuration/local helpers, calculation
package, consistency stamp, member schedule and saved viewer/model where present),
replay engine file hashes, engine version, and `analysis_executed: false`. Set
`STELTIC_BIM_REVISION` to the replay checkout commit for an additional revision label.
The historical producer revision is null when unknown; never infer it from the
current replay engine. Repeated runs on unchanged inputs/code are deterministic.

See `bim_declaration.example.json` for a synthetic one-member contract example.
Its values demonstrate the data shape and must not be used as a structural design.

## Occurrence validation and stable inputs (0.7.1 consumer)

Mapped analysis intervals must form the actual physical reference axis. The
validator rejects section-group and catch-all geometry as incomplete, even
when every analysis ID has been accounted for. Parallel occurrences, branches,
overlaps and gaps cannot be combined into one physical member. Collinear
subdivisions and explicit physical splice intervals remain supported. Record
storeys and actual joint locations while constructing occurrence records.

Runner scratch files under `.run` and root conversation/run logs are excluded
from automatic input fingerprints. They change after a normal completed run.
Configuration helpers and job-local data remain tracked; explicit entries in
`bim_inputs.json` can include an otherwise excluded file when actually used.

A drawing consumer can show captured HR worklines provisionally when physical
declarations are incomplete. This does not resolve the producer findings or
authorize invented physical dimensions, connection geometry or a ready flag.

## Physical consistency screens

The shared validator independently checks explicit built-up section count labels
(e.g. 6xCHANNEL must contain six CHANNEL constituents), opening vertices outside
panel-host bounds, and explicitly sized connection box parts more than 72 inches
from their assigned joint. Box distance uses transformed bounds, not only the
origin. Findings are `needs_input`, even when an older package says `ready`.
Resolve the source declaration before completing a required new job. No section,
coordinate or calculation record is automatically repaired. Legacy replay and
coordination export may retain these findings for review. These limited screens
do not establish capacity, architectural agreement, complete framing or fit.

## Reference systems and connection geometry requirements

Optional `bim.reference_system` is carried unchanged to the package root. It
records explicit coordination datums and grid polylines in inches, independently
of physical member offsets or simplified analysis coordinates:

```json
{
  "basis": "Architectural reference coordinates; physical post offsets are separate",
  "levels": [{"level": 0, "name": "Ground", "elevation_in": 0},
             {"level": 1, "name": "Platform", "elevation_in": 144}],
  "grids": [{"id": "A", "label": "A", "direction": "U", "points_in": [[0,0,0],[120,120,0]]},
            {"id": "1", "label": "1", "direction": "V", "points_in": [[0,120,0],[120,0,0]]}]
}
```

An optional `source_ifc_sha256` links the declared reference system to its IFC
input. Grid IDs and integer level IDs must be unique; grid curves must have
length and include both U and V families. Do not infer architectural grids from
member bounds. Record each member/panel/joint's numeric `level` separately where
known; grid and datum declarations do not invent object assignments. Optional
entity `source_ifc_guid` retains the corresponding architectural source identity.

The new-job request marker's `require_connection_parts` is preserved through
consistency and replay, and copied to the package root. When true, every designed
connection needs physical parts; detail references and reference polylines alone
produce `connection_parts_required`. Explicit delegated interfaces still require
a named responsible party, versioned detail and representation, and do not require
invented supplier geometry. Older jobs without this requirement retain the prior
controlled-reference contract. A job may explicitly opt in with
`cfg['bim']['require_connection_parts'] = True`. This is design coordination
geometry, not fabrication approval.

## Bound architectural inputs

When a design starts or resumes with an openBIM architectural handoff, the
framework saves its original grids, named levels, IFC fingerprint and every
door/window as `architectural_input.json`. This file is an input to the design
and is fingerprinted by physical replay. The complete original brief, wall and
floor/roof evidence stays in `architectural_handoff.txt`. `new_activity_log` preserves this
binding. A later complete handoff can revise it, retaining the previous input
in `architectural_input_history`.

Read this file and copy its `reference_system` into `cfg['bim']`; use the supplied
numeric level IDs consistently. Every architectural opening needs one physical
opening with the exact `source_ifc_guid`, retained bounds and an explicit host.
The exporter copies the source fingerprint directly from the saved input.
If no reference system was declared, it carries the original architectural
reference system without assigning any member to a storey.

Coverage statements are checked against this bound input. Missing or moved
openings, changed/missing grids or named datums, duplicate opening mappings,
and coincident identical physical members prevent readiness. Edit the physical
declarations to resolve these findings. The framework-owned input and its
request marker cannot be changed with `write_file`.

The optional package `architectural_input` field is supported by openBIM 0.8.17
and later. Update the consumer together with the producers. Legacy jobs without
a bound IFC input keep their existing contract. These checks preserve supplied
data; they do not infer framing, connection design or omitted architectural data.


## Explicit joint exceptions for new jobs (openBIM 0.8.25)

When `require_connection_parts` is true, a joint without its own connection must
have an explicit `joint_dispositions[].kind`. A reason or representative detail
alone no longer establishes occurrence coverage. Keep the explanatory `reason`.

- `free_end`: one physical member end, with no support attachments.
- `continuous_member`: two opposing collinear physical ends meeting at the joint,
  or one interior attachment on an uninterrupted member with no other member
  ends. A connected branch, column base, splice or cutback gap is not a continuous
  subdivision merely because its note says so.
- `bearing_interface`: a real hardware-free interface, with `design_record_ids`
  for its completed bearing/load-path checks and `supporting_entity_ids` for the
  actual supporting members or panels. Do not use this to omit screws, clips,
  welds or hold-downs required by the design.
- `shared_connection`: `connection_ids` identify existing located assemblies
  serving this joint. Reuse actual assembly references instead of duplicating
  hardware. A typical detail elsewhere is not a shared local assembly.

For example, an actual free tip can use
`{"joint_id":"tip","kind":"free_end","reason":"Unloaded cantilever tip"}`.
A genuinely shared seat can use
`{"joint_id":"beam-end","kind":"shared_connection","connection_ids":["seat-at-B2"],"reason":"This seat serves both coincident member-end joints"}`.

These are conservative topology, reference and absence checks, not engineering
capacity or fabrication-fit approval. Use real selected components and locations
for every repeated connection family; do not relabel an error to pass a check.
Reason-only legacy declarations remain readable for jobs without the located-part
requirement. Upgrade producers and consumer together for these optional v1 fields.
Panel and opening vertices must follow a simple perimeter, including gable peaks;
self-intersection/backtracking blocks readiness before IFC export.


Selected connection components are also checked in required jobs (openBIM 0.8.26):
explicit bolt, screw, anchor and weld selections in connection/anchorage/base
records need corresponding located part categories. A plate alone does not
represent its selected anchors or welds. Solids or explicit reference groups
are acceptable at design coordination level; retain actual counts, sizes and
locations from the checked design. This limited absence screen does not verify
quantities, contact, capacity or fabrication detail. Generic code citations do
not create new component selections. Do not relabel unrelated solids to pass.

Selected-component checks also read nested component dictionaries and explicit
fastener selections in schedules (openBIM 0.8.27). A covered-by-assembly note must
point to actual selected hardware: ordinary framing does not represent its
bolts/anchors. Explicitly waived/delegated records retain their scope. Exact
duplicate solids inside an assembly also prevent readiness; top/bottom plates
and welds need their actual separate locations. These are bounded absence and
duplicate-emission checks, not a general clash, quantity or fabrication test.

Continuous secondary framing still needs all actual intermediate support
connections required by its schedule. Model interior joints with attachments
and locate the real hardware at each frame. At a shared beam/brace/column
joint, provide every applicable connection family; one base plate or one brace
gusset does not represent all other attached members' connections.


## Declared fastener quantities (openBIM 0.8.28)

For jobs requiring connection parts, a `count`/`quantity` on one solid does not
create an array. Emit the actual distinct located bolt, screw or anchor solids
for the selected pattern. The validator compares explicit part counts with
distinct solids of that category in the same local design assembly; split
assemblies may share the same joint and design record. Washer/head solids and
coincident copies do not supply extra shafts. Keep the actual selected count;
do not lower or remove metadata to conceal missing hardware. A fastener-group
bounding box is not a collection of physical bolts or rods.

Existing reference-only and delegated scope retain their contract. This check
is a lower-bound data consistency screen, not a free-text schedule parser,
spacing/edge-distance check or fastening-capacity certification. Independently
reconcile each repeated family with its own selected quantities and spacings.


## Native physical selections (version 1)

`physical_inputs.json` is independent of the checked calculation/configuration bytes.
It holds inch/kip/ksi declarations, original-source bindings, requests, decisions and
a monotonic revision. `PhysicalModel.save(job)` rejects concurrent changes. OpenBIM
uses the native service endpoints `GET /api/physical/{job}/requests`,
`POST /api/physical/{job}/answers` and `POST /api/physical/{job}/replay`. Answer and replay
requests carry the expected revision and SHA-256; answers also support an idempotent
`decision_id`. Replaying builds geometry only and never calls the LLM or runs analysis.

A confirmed change is retained even if export or drawing regeneration fails. Existing
drawing revisions remain available. Pending design reviews are not cleared by replay.
The accepted proposal and the final quantitative answer are distinct states.

Local `assemblies` retain each selected component, receiver and source record. Each
connection instance supplies an orthonormal frame, the exact template revision and
a binding for every receiver. Actual geometry, profile, orientation and extent are
validated against the bound physical member, including its physical end offsets.

CFS equivalent wall segments can be subdivided using `layout.wall_segment_groups`:
for example a 30-foot checked segment can bind to three contiguous 10-foot bays.
The one-based groups must partition the physical ranges in order, remain contiguous
and preserve each checked width. This changes only the staged physical capture;
it does not edit the source stiffness model. Candidate panel replacements retain the
original outline and an explicit mapping to the declared physical assembly as evidence.

For immutable historical HR designs with unavailable local helper modules,
`python -m steel_engine.bim_export snapshot JOB` records whitelisted literal model
commands from a saved checked model. Replay tries cfg.py first and uses the snapshot
only for missing dependencies. It verifies every source hash and the saved geometry,
and labels this portable capture as NOT an independent configuration rebuild.

Data completeness remains separate from structural capacity and shop/fabrication
approval. Fictional coordination connections require an explicitly logged accepted
test decision and `engineering_status: not_checked`; they cannot discard selected
design-record references.

An answer that changes a design-dependent field leaves a pending engineering review.
After reviewing the affected selections and obtaining a current consistency PASS,
the engineering workflow calls `physical_inputs.record_design_review(job,
request_id=..., author=..., note=..., source_pointers=["/connections/0"],
expected_revision=..., expected_sha256=...)` with the current request-register
revision/hash and the actual affected calculation pointers. The review records those
record hashes, the physical revision and the checking engineer's basis. A normal
consistency run, replay, proposal acceptance or drawing refresh never clears this
review automatically. Re-export after recording the review.



Use openBIM 0.8.34 or later for native requests and assembly instances. Hub 0.2.6
supplies the local HR/CFS service URLs; standalone openBIM can set HR_URL/CFS_URL.

When a single immutable source record selects different base and floor hardware,
use typed `source_record_selections` on its actual connection occurrences. Each
entry names the original record ID, exact `selection` or `components` field,
`base` or `floors` clause, verbatim clause text, actual floor level and basis.
The validator checks exact, exhaustive source clauses and their application;
arbitrary excerpts cannot discard another selected component. Keep the complete
source record and source hash. This is applicability, not a modified calculation.

Straight horizontal reinforcement may declare `bond_interfaces` on a versioned
assembly without additional steel hardware. Each interface identifies its actual
bar receivers and concrete panel receiver, a basis, and
`engineering_status: not_verified`. Supported kinds are
`reinforcement_bond_development` (the full physical bar) and
`reinforcement_bond_lap` (two touching parallel bars with an explicit `length_in`).
The host must declare concrete, its top-surface boundary, positive thickness and
`thickness_direction: negative_global_z`; bars must fit within it and avoid all
declared openings. Only recomputed geometric checks satisfy the physical-connection
gate. They do not verify cover requirements, development length, lap class or
capacity. Receiver bindings retain member/panel/interface type even if IDs collide.
Use openBIM 0.8.48 or later to retain these host relationships and bond references
in IFC and drawings.

## Native CFS physical model from structured selections (`physical_design`, version 1)

A completed CFS job carries the engineer's structured physical selections in
`design/calc_package_cfs.json#/physical_design` (`schema: steltic.cfs_physical_design`,
`version: 1`, `kind: "wall" | "portal"`). `steel_engine/cfs_physical.py` turns them into the
full declaration set of `physical_inputs.json`: every member, panel and opening as a located
occurrence, every selected fastener, plate, weld and anchor as a located solid in a versioned
assembly template, and every occurrence linked to the calculation record that selected it.

```python
import cfs_physical, physical_inputs
cfs_physical.build(job)                    # after the report is rendered: the viewer is fingerprinted
physical_inputs.bind_checked_design(job)   # then the ordinary consistency run exports design/bim_package.json
```

The builder is a recorder, not a designer. It never sizes a member, chooses a spacing,
calculates a capacity or reads a selection out of prose; a missing selection raises
`PhysicalDesignError` naming the field. The field lists are the module docstrings:

* `kind: "wall"` (`cfs_physical.WallModel`): wall lines by story (studs, tracks, sheathed or
  strap-braced segments, chord packs, tie-down rods, anchors, wall-to-floor shear screws),
  openings with headers and jambs, floors and roofs by joist zone. Options: `through_segments_ft`
  (an interrupted wall whose upper chords and rods pass through), `uplift_tie` (a strap on every
  stud), `top_drop_in` (panel under a beam), and top-level `post_lines` (box posts on base plates
  with one beam per bay on post caps, the beams acting as joist supports `PL:<id>/<bay>`).
  With a set-out the same kind gives the detailed model: see "Detailed wall model from a set-out".
* `kind: "portal"` (`cfs_physical_portal.PortalModel`): frames taken member by member from the
  analysed planar frame (`bim_adapter.portal`), brackets, bases, purlins, girts, flange braces,
  straps, end walls, side doors, struts and hanger posts. `frame` has four forms:
  * built-up channel packs with one gusset per pair and pinned cleat bases (default), see
    "Portal buildings of channel packs";
  * `frame.existing`: an existing shell shown as context members with delegated joints
    (component designs);
  * `frame.canopy`: toe-to-toe box columns with batten plates on fixed bases, one continuous
    rafter over welded head plates, knee braces, purlin overhangs (`portal_canopy`);
  * `frame.sbmf`: cold-formed steel special bolted moment frames (AISI S400 E4), see below.

Every unlinked design record needs a `record_dispositions` entry (`not_applicable`,
`delegated` with an interface, or `covered_by_assembly` with entity ids); the builder adds the
ones it can derive and leaves the rest to the engineer.

### Numbers of repeated details

Number, rows, spacing and plate sizes of a repeated detail come from the selections or from the
design record, never from the builder. `physical_design.details.<name>` holds them:

```json
"details": {"joist_bearing": {"record": "connections/bearing", "stations_in": [0.85, 2.35]}}
```

* A storey, line or opening may state its own values; they go before the building-wide ones.
* The design record named by `record` may carry the same numbers in its own `detail` object. A record
  that covers several details holds one entry per detail name:
  `"detail": {"edge_ply": {"rows": 2, "spacing_in": 6.0}, "tie": {"spacing_in": 12.0}}`. Where
  selection and record both state a number they must agree, otherwise the build stops and names both.
  Write the numbers into the record: a selection that differs from the text of its record is not found.
* All missing numbers of a job are listed in one message, each with its detail and record.
* Actual spacings are equal steps that are never wider than the recorded spacing.

Needed by the wall model without a set-out:

| Where | Fields |
|---|---|
| `chord.tie` (chord pack of two or more plies with `stitch_record`) | `t_in`, `height_in`, `per_ply`, `pitch_in`, `spacing_in`, `clear_ends_in`: plates on both faces, because plies that stand toe to toe have no common steel |
| `chord.stitch` (optional) | `rows`, `gauge_in`, `spacing_in`, `end_in`: screws through the webs that touch |
| `strap` | `first_in`, `pitch_in`, `gauge_in`, `chord_pitch_in`, `track_pitch_in`, `gusset.size_in` |
| `sheathing`, storey higher than 102 in. | `sheet_height_in`; for a horizontal joint also `blocking` {`width_in`, `t_in`, `material`} |
| `openings[].clip_screws`, `details.header_clip` | number in each leg pair; `t_in`, `leg_in`, `height_in` |
| `details.joist_bearing` | `stations_in`, from the joist end |
| `uplift_tie` | `lap_in`; in the base storey `embed_in` |

This model has no set-out of its own: tracks of two lines meet at the corner on their worklines, and
plates of rods and anchors have a nominal size. Use a set-out where that matters.

### Detailed wall model from a set-out

`physical_design.set_out_file` (a JSON file inside the job folder) or `physical_design.set_out`
(inline) gives the position of every part in inches; the selections keep the sections, numbers and
records. The two files are read together and must name the same wall lines and storeys. The field
lists are the docstrings of the functions named here.

| Set-out | Parts | Module |
|---|---|---|
| `walls.<line>.<storey>` | track pieces, studs, chord packs, strap or sheathed bays, bridging, anchors | `physical_wall` |
| `openings` | jambs, headers with two-leg clips, cap and sill tracks, cripples | `physical_wall` |
| `floor_lines`, `joist_bays` | floor members, hat strips, drag straps, joists with bearing, stiffeners and bracing | `physical_floor` |
| `rods`, `jamb_blocks`, `floor_ties`, `wall_top_straps` | tie-down rods with plates and blocks, ties across a floor | `physical_floor` |
| `roof` | `trusses`, `transfer_panels`, `rake_walls`, `panel_strips`, `brace_sets`, `brace_clips`, `chord_straps` | `physical_roof` |
| `decks`, `interfaces`, `reference_system`, `covered_by` | deck panels, delegated parts, levels and grids, records that several connections carry | `physical_assembly` |

* `fasteners` holds one entry per screw size: {`size`, `d_in`, `material`}. A selection names the
  entry (`screw`, or `screw_key` where `screw` is the printed text). `part_materials` {`member`,
  `clip`, `plate_strap`, `plate`, `nut`} names the materials of parts that have no selection.
* **Clearance pass.** After all parts stand, every screw is tested: it joins at least two plies, has
  the edge distance 1.5 d and the spacing 3 d (AISI S100 J4.1, J4.2), and touches no other part. A
  screw may move a short way in its own plane, through the same plies. If one still has no place, the build stops and names
  the connection, the screw and the reason. Number and rows never change.
  Sheathing with a sloped edge is not counted as a ply in this test.
* **Roof.** `slope` and `z0` give the underside of the deck: z = `z0` + `slope` x y. Trusses are
  single slope; their webs and panel points are delegated to the supplier. `rake_walls` stand
  between a wall top and the deck, `transfer_panels` between the truss ends of a level wall.
* New member kinds: `drag_strap`, `ledger`, `strip_blocking`, `brace_strap`, `brace_block`,
  `chord_strap`; panel kind `horizontal_panel_strip`. Each has `level` or a `wall_line`; a panel
  outside a braced bay has no `wall_line`.
* `covered_by`: [{`record_id`, `pattern`}] links a design record to the located connections that
  carry it. A pattern that matches nothing stops the build.
* The build summary gives `screws`, `screws_moved` and `screw_conflicts`.

A joint may stand beside a member end (cut end, eccentric seat). Its `member_ends` row then has
`joint_offset`: joint point minus modelled member end, global inches, left out when it is zero.

### Portal buildings of channel packs

| Block | Holds | Field list (module docstring) |
|---|---|---|
| `frame` | `column`, `rafter`, `knee`, `valley`, `apex`, `base` | `portal_frames` |
| `purlins`, `girts` | sections by line and bay, line positions, laps, supports, flange braces, bridging | `portal_secondary` |
| `straps` | list of side-wall and roof straps: bays, panels, end screws | `portal_secondary` |
| `end_walls` | posts, post heads and bases, girts, corner connections, door header, straps | `portal_end_walls` |
| `side_doors` | jambs, head, clips and feet; the girts are cut at the opening | `portal_doors` |
| `struts`, `hanger_posts` | column-line struts, posts under the rafters | `cfs_physical_portal` |

Rules:

* **Positions come from the record.** Every bolt, screw, rod, line and step is given in inches;
  there is no default. A missing number stops the build with the name of the field. A fastener
  that would miss the steel it joins, a rod outside its base plate, or a plate that does not fit
  between the flanges stops it too.
* **Members end where they are cut.** `column.cut_in` is measured from the work point down to the
  square cut under the rafter, `rafter.cut_in` from the ridge, `rafter.valley_cut_in` from a column
  that carries two rafters. The modelled axis is the cut length. The joint keeps the work point and
  its `member_ends` row gives `joint_offset` = joint point minus member end.
* **The analysis needs a node at every cut end.** A point load there, for example the weight of the
  bracket, sets one. The analysis merges points within 0.75 in. of each other. The elements between
  the cut end and the work point are declared in `analysis_only` as rigid lengths. A single slope is
  divided at midspan by the analysis and needs `apex` and `rafter.cut_in` for that joint.
* **Knee bolts count from the work point**: `column_bolts_in` down the column, `rafter_bolts_in`
  along the rafter. Columns of different height share one knee.
* **Zees stand on sole plates outside the frame member**; the lips slope outward
  (`lip_inside: false`, `lip_angle_deg` = 180 minus the slope of the lip).
* **One column and one rafter section per building.** `frame.by_frames` is refused.
* `end_walls` and `side_doors` need frames of channel packs. What is not selected is not modelled:
  say in `coverage` that end walls or door frames are missing.

```json
"frame": {
  "column": {"section": "1200S350-118", "n": 4, "material": "ZEE50", "record": "members/column", "cut_in": 6.5,
             "interconnect": {"gap_in": 0.5, "first_in": 24.0, "last_in": -24.0, "spacing_in": 36.0, "gauge_in": 7.0,
                              "plate_length_in": 4.0, "plate_edge_in": 1.5, "plate_material": "PL50",
                              "bolt_d_in": 0.5, "bolt_material": "A325"}},
  "rafter": {"...": "as column", "cut_in": 1.25},
  "knee":   {"plate_t_in": 0.5, "plate_material": "PL50", "side_in": 5.5, "edge_in": 1.5, "column_bolts_in": [8.5, 12.0, 15.5],
             "rafter_bolts_in": [4.5, 8.0, 11.5], "gauge_in": 7.0, "bolt_d_in": 0.75, "bolt_material": "A325", "record": "connections/knee"},
  "apex":   {"...": "as knee, without column_bolts_in", "rafter_bolts_in": [4.0, 7.5], "record": "connections/apex"},
  "base":   {"plate_in": [13.0, 28.0], "plate_t_in": 0.75, "plate_material": "PL50", "anchors_in": [[0.0, -12.0], [0.0, 12.0]],
             "anchor_d_in": 0.75, "anchor_material": "ROD36", "embed_in": 12.0, "projection_in": 2.5, "cleat_t_in": 0.5,
             "cleat_height_in": 8.0, "cleat_side_in": 5.5, "bolts_z_in": [2.5, 6.0], "gauge_in": 7.0, "bolt_d_in": 0.75,
             "bolt_material": "A325", "weld_leg_in": 0.25, "record": "anchorage/column"}}
```

`tests/test_cfs_portal_physical.py` holds complete selections for every form, with end walls and a
side door.

Selections written for the earlier builder stop with a message that names the new field:

| Earlier field | Now |
|---|---|
| `purlins` / `girts`: `spacing_ft`, `lap_ft`, `cleat_t_in`, `flange_brace`, ... | `lines_in`, `lap_in`, `support`, `brace` |
| `bracing` | `straps` |
| `knee` / `apex`: `rows`, `pitch_in` | `column_bolts_in`, `rafter_bolts_in` |
| `base`: `n_anchors`, `bolts_per_pair`, `anchor_pattern_in` | `anchors_in`, `bolts_z_in` |
| `sbmf` column | `past_in` added |
| canopy `head`, `kb_end`: number, rows, pitch | bolt stations; `column.cut_in`, `knee_brace.cut_in` added |
| `struts`: `n_bolts`; `hanger_posts.connection`: `n_rafter_bolts`, `n_clamp_bolts` | `bolts_in`; `rafter_bolts_in`, `clamp_bolts_in`, `clamp_plate_in` |

### Special bolted moment frames (`frame.sbmf`)

```json
"frame": {"sbmf": true,
  "column": {"section": "HSS12X12X1/2", "n": 1, "hss": {"h": 12.0, "b": 12.0, "t": 0.465}, "past_in": 7.9,
             "material": "A500C", "record": "members/frame-col"},
  "rafter": {"section": "1600S350-118", "n": 2, "material": "SS55", "record": "members/frame-raf", "interconnect": {"gap_in": 12.0}},
  "joint":  {"bolt_d_in": 1.0, "a_in": 3.0, "b_in": 6.0, "c_in": 6.25, "bolt_material": "A325",
             "record": "connections/conn-knee", "record_interior": "connections/conn-valley"},
  "splice": {"at_ft": [30.0, 50.0], "plate_t_in": 0.25, "plate_in": [18.0, 13.0], "plate_material": "A572-50",
             "bolt_d_in": 0.75, "bolt_material": "A325", "rows": 3, "gauge_in": 3.0, "pitch_in": 4.5, "record": "connections/conn-apex"},
  "base":   {"plate_t_in": 1.0, "plate_in": [14.0, 24.0], "plate_material": "A572-50", "anchor_d_in": 1.0,
             "anchors_in": [[-4.0, -9.5], [4.0, -9.5], [-4.0, 9.5], [4.0, 9.5]], "anchor_material": "F1554-55", "embed_in": 15.0, "projection_in": 3.0, "weld_leg_in": 0.3125, "weld_material": "E70", "record": "anchorage/base-anchor"}}
```

The column is one hollow section (profile family `rhs`) from the pinned base to `past_in` above
the beam centreline, so that all eight bolts pass through it and it stays below the top of the
beam. Its analysis elements are declared in `analysis_only` with the name of the column. The
beam is two lipped channels with their webs on the two column faces (`interconnect.gap_in` =
column width), straight over the whole frame; a beam that is not straight between its ends is
refused. Each column carries one eight-bolt group through both beam webs and both column
walls, set out by the `a`, `b`, `c` spacings of AISI S400 Table E4.3.3-1; interior columns of
a multi-bay frame use `record_interior`. `splice.at_ft` cuts the beam into shipping pieces at
analysis nodes only. The engine screens of `cfs_frame.sbmf_screens` follow E4.4.1: one story,
35 ft, no column splices, pinned bases, one beam and one column size per frame. The number of
bays is not limited; a multi-bay frame is reported as engaging every column of its line.

## Composite CFS projects (`steel_engine/cfs_composite.py`)

Some projects are two structures standing side by side, or one inside the other, behind a
seismic joint: a moment-frame shop with a free-standing braced mezzanine, a high bay with an
office wing. Each structure is a complete CFS job of its own kind. A composite project binds
the finished jobs into one deliverable without re-designing anything.

`<project>/compose.json` (`schema: steltic.cfs_composite`, `version: 1`) names the parts
(single-letter id, job, title, `origin_in` = plan position of the part's own origin in the
project system; parts are not rotated) and the interface: a statement, the supplementary
record of one part that derives the required separation, and the clear gaps to be held
(`a`/`b` part selections by member kind and position, plan `axis`, `stated_in`,
`required_key` = the row key of the record that holds the required separation).

```
python -m cfs_composite <project> [jobs_dir]
```

writes `report.html` (project cover with the composition table, the clear-gap table and the
interface record repeated verbatim, followed by every part report in full),
`viewer_3d.html` with `viewer_3d_<id>.html`, and `design/composite.json` (part hashes,
set-out, interface with `required_in` resolved). It refuses an unfinished part, a physical
package that belongs to another building, and a stated gap smaller than the record requires.
Steltic openBIM (`python -m steltic_openbim.cfs_composite`) then delivers one drawing set and
one IFC model for the project and checks them against the certified parts and this manifest.
