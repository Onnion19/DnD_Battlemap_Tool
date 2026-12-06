# Battlemap Manager

Offline Windows battlemap presentation for a laptop and a second display.
Python 3.12, PySide6 6.10.2 / Qt Widgets and QPainter; no campaign, Git or network services.
The original CampaignManager application and data are not used or modified.

## Run

Extract the **entire** portable ZIP and run `BattlemapManager.exe`. Keep its
`_internal` folder beside the executable. No Python or Git installation is needed.

For development, in PowerShell from this folder:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[dev]'
.\.venv\Scripts\python.exe -m battlemap_manager
# Optionally supply the maps folder as the positional argument.
```

## First run and guided tutorial

On first launch a guided tour starts. It dims the window, spotlights the control
to use and explains it, walking through every feature with your own maps: choosing
the folder, preparing privately, screen and picture width, the ruler, Show, zoom,
pan, grid and grid offset, fog, both brushes, brush radii and opacity targets,
right-drag panning, DM fog opacity, shapes (placing, styling, moving, resizing and
deleting), closing and help. Only the highlighted controls
are clickable. Action steps wait until you have done them (Next unlocks); Skip step
moves on, Back returns and Exit tour or Esc stops. Show really opens the player
display. Replay it at any time from **Help > Replay tutorial**.

## Collapsible control panels

Each panel in the controls column (Maps folder, display, grid, fog and Shapes) sits
under a clickable title: click it to collapse or expand the panel, or use
**Battlemap > Expand all panels / Collapse all panels**. Collapsed panels are
remembered between runs. The tutorial expands any panel it points at; choosing a
shape tool or selecting a shape scrolls to a collapsed Shapes panel's title
without expanding it.

## Maps, player output and fog

Choose a folder with PNG, WebP or JPEG (`.jpg` / `.jpeg`) maps (subfolders
supported), filter or refresh its contents, then **Prepare privately**. Selecting
a library row alone does not
change the prepared map. Only **Show on player display** publishes it. Automatic
display selection prefers a screen other than the DM window's; explicit selection
and single-screen windowed use are supported.

Preparing a replacement blacks out existing output until Show is pressed again.
A failed preparation reports the error and retains the prior scene. Images are
referenced in place and never copied or edited. Back up your assets yourself.
Nested symlinks/junctions are not followed.

Fog starts OFF. Enable it **before Show** if the map must be hidden. Enabling or
re-enabling starts fully black; disabling exposes the entire shared map. Reveal /
Hide paint circular strokes in the private fitted preview. Brush and fog settings
use sliders with a number box next to each for exact values: radii 1-250 image
pixels (one decimal in the box), opacities 0-100%. **Outer radius** and
**inner radius** are independently editable in original-image pixels (including
fractional pixels). Inside the inner radius the brush is hard and sets the
**inner target opacity**. Between the two radii the change follows a smoothstep
curve from no change at the outer radius to the **outer band target opacity** at
the inner radius; at the outer radius it has no effect.
**Feather width = outer minus inner** is displayed explicitly.
Equal radii give a hard edge; inner radius zero gives a fully soft brush.
The outer cursor ring and inner dashed ring show the actual boundaries.
Reducing the outer radius below the inner radius also reduces the inner radius;
increasing the outer radius leaves the inner radius unchanged.

Opacity targets: 0% is clear, 50% dims the map, 100% is fully black. The two
targets may differ, so the band can jump at the inner radius. Example: Remove fog
with inner 0% and outer 50% gives a clear core with a soft dim-light ring (like
bright/dim light). Equal targets give one ordinary soft brush. Remove fog only
lowers opacity; Add fog only raises it. Strokes use a non-accumulating distance
profile: Remove fog combines it with existing fog using minimum opacity, Add fog
using maximum opacity. Repeated/overlapping passes preserve the gradient rather
than building it up. An already-clearer area is unchanged by Remove fog, and an
already-darker area is unchanged by Add fog. Each tool remembers its own inner
and outer targets during the application run. No fog or brush settings are
saved to disk.

Changes immediately affect a shared map. Pan / recenter
returns to navigation. DM opacity (initially 50%) affects only the preview.

Fog, shapes and developer overlays are **transient**, discarded on close, successful
map replacement, library switch or exit. There is no fog or shape undo, persistence,
automatic line of sight, or text/area-effect authoring UI. A monitor
disconnect/unexpected move hides output (and drops the active shape tool) but keeps
the shapes; reconnect does not publish automatically. Select a screen and Show.
Rendering/allocation failures report in the visible log and block publication.

## Grid calibration

Measure the **visible picture width** in cm, not the bezel or diagonal. The default
90 cm width on a 1920-pixel display gives 54.1867 physical pixels per 2.54 cm cell.
Qt uses logical pixels: Windows scaling is accounted for exactly once. Resolution
and OS DPI alone cannot determine centimetres.

Press **Show ruler on player display**: the ruler appears immediately on the
selected screen (it reveals nothing, so no separate Show is needed). Measure between the
first and last tick: **25.4 cm**, within **2 mm over that span** after calibration.
Use native resolution and disable TV overscan. A different display needs its width
entered/checked. The DM ruler preview is illustrative; measure the player output.

Grid zoom is independent of image zoom. Cell buttons/bracket keys adjust spacing
by 2%; **1 inch** resets to 2.54 cm. The current approximate cm/logical-pixel value
is shown. Inherited bounds are 8..400 logical pixels; if calibration/restoration
hits these bounds, an explicit notice appears, and the cm readout shows the actual
bounded size. Custom view spacing is saved in cm, not stale logical pixels.

**Grid offset X / Y** sliders (with exact number boxes) shift the grid right/down
along the original map axes, which rotate with the map,
from 0 to one full cell, to line it up with squares drawn on the map. Defaults are
0. The offset is stored as a fraction of a cell, so it is kept when cell size
changes and saved per map with the view. Grid-space overlays follow the offset.

**Grid color...** opens a picker that previews live on the player display while you
pick (keeping the grid opacity). **OK** saves the color; **Cancel** restores the
previous one. **Grid line width** (slider and number box, 1-10 logical px in 0.5
steps, default 1) thickens the grid lines on the player display immediately and is
remembered for all maps.

Player shortcuts: `+` / `-` zoom, `[` / `]` cell size, arrows pan, `F` fit,
`G` grid, `Esc` close. Mouse drag pans and wheel zooms under the pointer.
- The icon toolbar above the preview picks the tool (hover for tooltips): **Pan**,
  **Add fog** and **Remove fog** (the brushes, available while fog is enabled), then
  the shape tools described under Shapes. **Right-drag always pans**, regardless of
  the selected tool, so you can paint or draw with the left button and move with the
  right.

The DM checkbox and `Ctrl+G` are synchronized. Pan preview clicks/drag recenter.

Local preferences use the separate `BattlemapManager/BattlemapManager` QSettings
namespace (Windows registry, `HKEY_CURRENT_USER\Software\BattlemapManager`).
**Battlemap > Reset settings to defaults...** asks for confirmation, forgets all of
them (including per-map views and the tutorial flag; map files are untouched) and
closes the application; start it again to use the defaults. Folder, screen, picture width, grid color/opacity/line
width,
window geometry, collapsed panels, DM preview mode, the last export folder and per-folder/per-map view are remembered. No campaign settings
are imported.

## Map rotation and DM preview

The two curved-arrow toolbar buttons rotate the player map **90 degrees clockwise
or counterclockwise**, together with its grid, offsets, fog and shapes. They work
both while preparing privately and while casting, but not on the calibration ruler.
Rotation keeps the current zoom, physical cell size and central map point; near an
edge, the view is repositioned only as needed to respect map boundaries.
**Fit** fits the rotated map. Preparing a map, including the same map again, resets
its rotation to zero; rotation is not saved.

**Keep DM preview upright**, next to the preview, is checked by default. The DM map,
fog, shapes and editing aids stay in the original orientation while the yellow
outline tracks the rotated player viewport. Uncheck it to rotate the fitted
overview with the players. This global preference is remembered across restarts
and map preparations; changing it never changes the player view.

The selected tool and placed shapes are kept. Rotating or switching preview mode
cancels a half-drawn shape/resize or active drag, and ends any brush/pan gesture.
Already-painted fog is retained. Images, fog masks and shape geometry are not
repeatedly rotated or resampled; the scene uses shared coordinate transforms.

## Export for offline play

**Battlemap → Export map as PNG...** saves the prepared map as a PNG you can show
later in any image viewer, without Battlemap Manager. It is available whenever a map
is prepared, privately or while casting, but not on the calibration ruler.

- The **whole map** is exported at its **original resolution**, turned with the
  current rotation (a 90/270-degree turn swaps width and height). Zoom and pan do not
  matter.
- Layers match the player display: map, the grid (only if shown, in the player grid
  color), the placed shapes, then the fog. **Include fog** in the export dialog is on
  by default; hidden areas are black, as for players. It is unavailable while fog is
  off.
- Grid lines and shape borders keep the thickness they have on the player display
  relative to the map (a 1 px grid stays one image pixel). DM-only marks such as the
  yellow outline, selection and snap aids are never exported.
- The PNG resolution metadata makes one grid cell one inch, for viewers and printers
  that honour it.
- The file name defaults to `<map>-export.png` in the last export folder (else the
  map's folder). The original map file is never overwritten and a failed export
  leaves no partial file. Very large maps need memory for one full-size image (four
  bytes per pixel) plus the shapes layer.

## Shapes

Circles and squares/rectangles mark areas of effect, hazards or objects during play.
A shape lives in grid space: it keeps its size in cells (so its physical size follows
the calibration), follows zoom, pan and the grid offset, sits under the fog and
renders identically on the private preview and on the player display. You draw and
edit on the preview; the player display only shows the result.

The shape tools follow the fog brushes on the icon toolbar. They unlock once the map
is **shown** on the player display. The **Shapes** group in the controls column holds
the style and scrolls into view when you pick a shape tool or select a shape.

- **Select**: click a shape to select it (cyan outline), drag it to move it in whole
  cells (its center stays on the map), click empty space to deselect.
- **Circle**: click a cell for the center, then move out and click again, or press on
  the center, drag and release. The center snaps to the middle of a cell and the
  radius grows in half-cell steps, so the diameter is a whole number of cells and a
  circle can fit in a single cell (radius 0.5 to 100 cells).
- **Square**: click one corner, then the opposite corner, or press, drag and release.
  Corners snap to grid intersections. Hold **Shift** for an exact square; release it
  for any rectangle.
- **Edit size**: with a shape selected, click a new center (circle) or corner
  (square), then set the new size. The shape keeps its style, identity and selection.
- **Delete shape** (**Del**, or Backspace on the preview) removes the selected shape.
  **Remove all shapes** clears the map at once, with no confirmation and no undo.
  A map holds at most 100 shapes.
- **Esc** backs out one step at a time: it undoes a drag, drops a half-drawn shape,
  leaves the active tool for Select, then deselects.

While you size a shape, a live ghost, a snap grid, the anchor marker and a size
readout (for example `Ø 4 (R 2)` or `3 × 2`) follow the pointer on **your preview
only**; players see the shape once it is placed. Placing a shape selects it and
returns to Select. Snapping, drawing and hit testing follow the **grid offset**.

Style: **Border width** (0-20 px, 0 draws none), **Border color...**, **Interior
color...** and **Interior opacity** (0-100%). With a shape selected the controls
restyle it live on both screens and also become the look of the next shapes; with
none selected they only set the look of the next ones (initially a 3 px red border and
a 35% red interior). The color pickers preview live and Cancel restores the color.
The look is remembered while the application runs, not saved.

Shapes are discarded together with the fog: when the map is closed (Close map, or Esc
on the player display), another map is prepared, the library changes or the app exits.
A display disconnect or a failure hides the output and leaves the shape tool but keeps
the shapes until Show publishes again.

## Code layout

`main_window.py` only composes the DM window. Each widget family lives in
`src/battlemap_manager/ui/`: `library_panel.py` (maps folder),
`display_panel.py` (screen and calibration), `grid_panel.py` (zoom, grid, offset),
`fog_panel.py` (fog and brushes), `shape_panel.py` (shape style),
`presentation_panel.py` and `toolbar.py` (Show, tools, preview), `export_dialog.py`
(Export map as PNG flow), `widgets.py`
(`SliderField`), `color_dialog.py` (live-preview color picker), `help_dialog.py`
(scrolling help) and `tutorial.py` (guided tour; add a `Step` to `build_steps` for new
features).

`src/battlemap_manager/shapes/` holds the shape drawing: `base.py` (`GenericShape`,
`ShapeStyle` and the `SHAPE_TYPES` registry), `circle.py` and `rectangle.py` (the two
kinds), `editor.py` (`ShapeEditor`: selection, placing, moving, editing and limits),
`grid.py` (snapping and cell geometry) and `aids.py` (the DM-only snap grid, ghost and
readout). `tools.py` names the built-in tools; each shape kind adds one more.

## Overlay extension boundary

`src/battlemap_manager/overlays.py` defines `Drawable`, immutable `Overlay`,
`Space`, `Audience` and `RenderContext`. Add a new drawable implementation and
insert it using `window.session.add_overlay(entry)`; there is no canvas type switch.
Updates replace entries through `update_overlay`; removal uses `remove_overlay`.
Drawables should be immutable and must return conservative bounds including text
and stroke extents.

```python
from dataclasses import dataclass
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter
from battlemap_manager.overlays import Overlay, RenderContext, Space

@dataclass(frozen=True)
class ExampleMark:
    def bounds(self) -> QRectF:
        return QRectF(0, 0, 2, 2)

    def draw(self, painter: QPainter, context: RenderContext) -> None:
        painter.fillRect(self.bounds(), Qt.GlobalColor.red)

# In an extension using the existing prepared session:
entry = Overlay("example-mark", ExampleMark(), space=Space.GRID)
session.add_overlay(entry)
```

- MAP: original-image pixels, pans/scales/rotates with the image on the player display.
- GRID: cells anchored to the image top-left, keeps physical size under image zoom,
  including when grid lines are hidden. Its local axes and offsets rotate with the map.
  The preview projects using the player cell-to-image scale and its chosen orientation.
- VIEWPORT: target-local logical pixels, unaffected by pan/zoom/rotation. The fitted preview
  is not a pixel-identical mirror of the player's viewport.
- `MapView.quarter_turns` is transient. `RenderContext` projects MAP and GRID with
  that orientation for players, but uses zero for a pinned DM overview. Always use
  the context inverse for input and `transform_scale()` for scale; `m11()` alone
  becomes zero or negative when rotated.
- PLAYERS elements appear in both views; DM elements never invoke their drawing
  callback on player output. Higher `order` draws later; insertion breaks ties.
- Composition is map -> grid -> overlays -> fog. All scene overlays obey player
  fog and are clipped to the image area; margins stay black. DM outline/brush are
  separate. No above-fog HUD support.
- Painter state is isolated per callback. Final layer clipping is external to the
  callback, so disabling its local clip cannot paint into black margins.
- Extensions are trusted in-process Python code, not arbitrary loaded plugins.
  The overlay layer itself stays neutral: it has no editing, hit testing,
  serialization or animation. The `shapes` package adds editing and hit testing for
  circles and squares on top of it; text and area-effect tools are not implemented.
  QPainter is the rendering contract; a future GPU renderer might require drawable
  adapters.

## Adding a shape kind

A shape kind is one class. The toolbar button (its icon is painted from `sample()`),
the placing, live preview and edit flow, hit testing, the Shapes panel, the tutorial's
tool highlight and the contract tests all work from `GenericShape` and the
`SHAPE_TYPES` registry, so none of them changes. Put the class in its own module (for
example `shapes/diamond.py`) and import that module in `shapes/__init__.py`:

```python
from dataclasses import dataclass
from typing import ClassVar, Self

from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QPainterPath

from .base import GenericShape, ShapeStyle, register_shape


@register_shape  # last: checks the class and adds it to SHAPE_TYPES
@dataclass(frozen=True)  # first: a shape is an immutable value
class DiamondShape(GenericShape):
    kind: ClassVar[str] = "diamond"  # tool key and registry key
    title: ClassVar[str] = "Diamond"  # toolbar button name
    tip: ClassVar[str] = "Click a cell for the center, then move out and click."

    cx: float  # the geometry, as positional fields in grid units (one unit = one cell)
    cy: float
    reach: float

    def __post_init__(self) -> None: ...  # call super(); keep the values finite and valid

    @classmethod
    def snap_anchor(cls, point: QPointF) -> QPointF: ...  # snap the first click

    @classmethod
    def from_anchor(
        cls,
        anchor: QPointF,
        pointer: QPointF,
        *,
        constrain: bool = False,
        style: ShapeStyle | None = None,
    ) -> Self: ...  # the snapped shape between the anchor and the pointer

    @classmethod
    def sample(cls) -> Self: ...  # a shape inside the unit square, for the tool icon

    @property
    def center(self) -> QPointF: ...

    def outline_bounds(self) -> QRectF: ...  # the geometry alone, without the stroke
    def translated(self, dx: float, dy: float) -> Self: ...
    def signed_distance(self, x: float, y: float) -> float: ...  # cells, negative inside
    def path(self) -> QPainterPath: ...  # the outline in cells, closed; the base class draws it
    def label(self) -> str: ...  # the live size readout, such as "3 x 5"
```

- `from_anchor` must be total: it never raises for finite input, clamps to the kind's
  limits and returns the smallest shape when the pointer is on the anchor. It drives
  the ghost, **Edit size** and press-drag-release. `constrain` is the Shift key.
  `shapes/grid.py` has `snap_cell_center` and `snap_intersection` for the two usual
  anchors.
- Validate in `__post_init__` (a drawable that raises blacks out the player display)
  and do not use `slots=True`.
- `path()` is the whole drawing contract: one closed outline in grid units (call
  `closeSubpath()` after `addPolygon`, so the mitered corners are right) that stays
  inside `outline_bounds()` and agrees with `signed_distance`. `draw()` fills and
  strokes it with the style. It maps the outline to pixels first and draws with no
  scale on the painter, because Qt rasterizes curves several times slower under the
  scale of a whole cell; a kind should not override `draw()` to paint in grid units.
  Small rendered shapes are cached by scale, pixel alignment, border width and
  display density. Each shape keeps at most four rasters of 256 KiB each; larger
  shapes draw directly. Geometry/style replacements start with an empty cache, and
  closing the map releases its caches. No GPU textures or full-map cache are needed.
- `GenericShape` also supplies `bounds()` with the stroke, `hit()`, `with_style()` and
  `describe()`, and `paint()`, the plain outline with the painter's own pen, brush and
  transform that draws the DM's selection outlines and the tool icon. Override
  `paint_anchor` to mark a placed anchor differently.
- `register_shape` rejects a `kind` that is not a lowercase identifier, is already
  registered or names a built-in tool/rotation command (`pan`, `hide`, `reveal`,
  `select`, `edit`, `rotate_cw`, `rotate_ccw`), a
  missing `title` or `tip`, an abstract class and a class that is not a frozen
  dataclass.
- `tests/test_shape_contract.py` runs the same checks against every registered kind
  (snapping, totality, bounds, hit testing, `path()` against `signed_distance`,
  drawing in pixels, extreme zoom and cell sizes, rendering on both screens, grid
  offset, clipping, draw order and fog). `DiamondShape` in
  `tests/shape_support.py` is a complete, tested kind defined outside the package.
  `tests/test_shape_raster.py` checks cache reuse, pixel equivalence, invalidation,
  display scaling, memory limits and release on map close for every kind.

## Verify and build

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\ruff.exe format --check src tests benchmarks packaging
.\.venv\Scripts\ruff.exe check src tests benchmarks packaging
.\.venv\Scripts\python.exe -m mypy
.\.venv\Scripts\python.exe -m battlemap_manager --smoke
.\.venv\Scripts\python.exe benchmarks\render_bench.py --output dist\render-benchmark.json
.\.venv\Scripts\python.exe packaging\build_release.py
```

The build includes Qt platform/image plugins, third-party license notices, a
SHA-256 checksum and packaged/extracted-ZIP smoke verification from a path with
spaces and System32-only PATH. No installer or bundled Git is required.

The standalone app pins a verified open-source PySide6 release. Upstream confirms
that PyPI wheels support LGPL/GPL use even though wheel metadata includes a
commercial-license notice. The build includes LGPL/GPL texts, third-party notices
and checksum-verified corresponding QtBase/QtImageFormats/PySide source archives.
Only the required WebP and JPEG image plugins are collected (PNG is built in);
unrelated image/icon/input-method plugins and their Qt module dependencies are excluded.
The build rejects unexpected Qt modules without license/source coverage. Qt DLLs remain
separate and replaceable in the one-folder build; preserve notices and sources on
redistribution. The first release build downloads these public source archives;
subsequent builds reuse a checksum-verified local build cache.

This software is based in part on the work of the Independent JPEG Group.

Initial performance acceptance: 2048/4096 square maps, 1080p player output and
the actual standalone preview; combined paint p95 <=33.3 ms and real interactive
response <=100 ms **on the actual laptop**. The benchmark reports warmup, measured
cycle count, preview dimensions, memory, a separate 100-element synthetic shape/text
workload and the real shapes: 20 circles and squares placed through the shape editor
(a busy combat) and the 100-shape cap packed over the whole screen, each at 1080p and
held to the same 33.3 ms budget, plus 4K output with and without the cap. The 4K rows
are stress workloads that may exceed the budget. The benchmark rejects output sizes
clamped by the desktop; use its default offscreen backend for full 4K measurements.
Shape raster caches are bounded to 1 MiB per shape (100 MiB at the 100-shape cap),
allocated on demand rather than reserved upfront, and discarded with the shapes.
The development-machine offscreen run (200 cycles after 10 warmups, 4096-square map)
measured 17.4 ms p95 with 20 shapes and **23.2 ms p95 with 100 shapes at 1080p**;
the 100-shape 4K stress row measured 65.8 ms p95. Working memory in the 1080p cap
row was 225.5 MiB and returned to 73.5 MiB after closing the map.
The rotation workload additionally measures a 4096 x 3072 map at all four
orientations with both upright and following DM previews. The development run
(200 cycles after 10 warmups, 1080p output, 816 x 465 preview) measured up to
31.9 ms p95 with 20 shapes and 37.2 ms p95 with 100 shapes. The 100-shape rows
at 90/270 degrees exceed the 33.3 ms target: `rotation_target_passed` is false.
This shortfall is accepted for now (an occasional frame drop in that heavy case);
the existing shape caches remain bounded and no additional map-raster cache has
been introduced.
Larger images are stress cases, not a hard application size cap; original-pixel
fog uses four bytes per pixel (64 MiB at 4096 square), beyond image/output buffers.
Soft/partial-opacity strokes use NumPy over only the affected image rows, with
row-sized scratch arrays rather than a second full-map mask. The original hard
clear/black brush retains the existing native Qt fast path.

Developer-machine/offscreen results are not actual laptop or physical TV
certification. Before accepting hardware use, check the ruler, first visible frame
with fog, pointer/scaling usability, screen unplug/reconnect and republishing,
and measure visible input latency <=100 ms. No unlimited overlay-complexity,
animation or frame-rate guarantee is made.

### Verified development results

- Unreleased rotation adds 90-degree toolbar commands and a remembered, default-on
  upright DM preview option; **912 tests** pass at scale factors 1 and 1.5.
  The 100-shape rotated frame-time shortfall is accepted, as documented above.
- Version 0.7.0 adds grid-snapped circles and squares with editable styles and
  collapsible control panels; **664 tests** pass.
- Version 0.6.0 adds a first-run guided tutorial (Help > Replay tutorial), live grid color
  preview with Cancel restore, adjustable grid line width, grid opacity slider,
  Reset settings to defaults, and the DM window split
  into per-widget-family modules under `ui/`; **153 tests** pass.
- Version 0.5.0 adds two-target soft brushes (hard inner core, smoothstep outer
  band), slider controls, one-click ruler on the player display and grid X/Y offset;
  **135 tests** pass.
- Version 0.4.0 replaces the tool dropdown with an icon toolbar (Pan, Brush add
  fog, Brush remove fog) and makes right-drag always pan; **125 tests** pass.
- Version 0.3.0 replaces the percentage hardness control with independent inner/
  outer radii and an explicit feather-width readout. **123 tests** pass, including
  fractional radius accuracy, radius constraints and control synchronization.

- Version 0.2.1 fixes overlapping strokes flattening the feathered gradient.
  **116 tests** pass, including exact inner/mid/outer falloff values, repeated-pass
  invariance and segmented mouse-path equivalence for both Reveal and Hide.
  The original hard-brush path remains unchanged.

- Version 0.2.0 adds target-opacity fog and feathered brush controls. **108 tests**
  pass, including partial-alpha direction/limits, soft edges, control wiring,
  player/DM opacity isolation, source immutability and failure blackout.
  On the development machine, the 4096-square/1080p/708x533-preview workload with
  50% hardness strokes measured **19.1 ms p95** (100 cycles after 10 warmups).
  NumPy adds approximately 14 MiB baseline working memory here, not GPU requirements.
  Actual-laptop/TV acceptance remains pending.

Historical 0.1.0 baseline:

- 87 automated tests passed on Qt 6.10.2; 47 GUI/overlay/display tests also passed
  at both 150% and 200% scaling.
- Ruff formatting/lint and strict mypy passed.
- Source smoke passed with both offscreen and native Windows platform backends.
- At 1920x1080 output plus a 708x533 preview, 100 cycles after 10 warmups:
  2048-square p95 **11.0 ms**, 4096-square p95 **14.9 ms**, and 4096-square plus
  100 synthetic shape/text elements p95 **24.7 ms**. The larger 6144-square stress
  case used approximately **350 MiB** process working memory; closing scenes
  returned it to approximately **55 MiB**.
- These were synchronous developer-machine measurements, not physical display
  latency or an integrated-laptop performance guarantee. The benchmark JSON
  records the environment and complete measurements.
- Physical ruler accuracy, real-TV first-frame/hotplug safety and actual-laptop
  visible interaction latency remain **pending manual acceptance**.
