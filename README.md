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
right-drag panning, DM fog opacity, closing and help. Only the highlighted controls
are clickable. Action steps wait until you have done them (Next unlocks); Skip step
moves on, Back returns and Exit tour or Esc stops. Show really opens the player
display. Replay it at any time from **Help > Replay tutorial**.

## Maps, player output and fog

Choose a folder with PNG/WebP maps (subfolders supported), filter or refresh its
contents, then **Prepare privately**. Selecting a library row alone does not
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

Fog and developer overlays are **transient**, discarded on close, successful map
replacement, library switch or exit. There is no fog undo, persistence, automatic
line of sight, or effect/text authoring UI. A monitor disconnect/unexpected move
hides output; reconnect does not publish automatically. Select a screen and Show.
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
- Fog brushes are selected from the icon toolbar above the preview: **Pan**,
  **Brush add fog** and **Brush remove fog** (hover for tooltips). Brushes are
  available while fog is enabled. **Right-drag always pans**, regardless of the
  selected tool, so you can paint with the left button and move with the right.

The DM checkbox and `Ctrl+G` are synchronized. Pan preview clicks/drag recenter.

Local preferences use the separate `BattlemapManager/BattlemapManager` QSettings
namespace (Windows registry, `HKEY_CURRENT_USER\Software\BattlemapManager`).
**Battlemap > Reset settings to defaults...** asks for confirmation, forgets all of
them (including per-map views and the tutorial flag; map files are untouched) and
closes the application; start it again to use the defaults. Folder, screen, picture width, grid color/opacity/line
width,
window geometry and per-folder/per-map view are remembered. No campaign settings
are imported.

## Code layout

`main_window.py` only composes the DM window. Each widget family lives in
`src/battlemap_manager/ui/`: `library_panel.py` (maps folder),
`display_panel.py` (screen and calibration), `grid_panel.py` (zoom, grid, offset),
`fog_panel.py` (fog and brushes), `presentation_panel.py` and `toolbar.py` (Show,
tools, preview), `widgets.py` (`SliderField`) and `tutorial.py` (guided tour; add a
`Step` to `build_steps` for new features).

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

- MAP: original-image pixels, pans/scales with the image.
- GRID: cells anchored to the image top-left, keeps physical size under image zoom,
  including when grid lines are hidden. The preview projects via the player view.
- VIEWPORT: target-local logical pixels, unaffected by pan/zoom. The fitted preview
  is not a pixel-identical mirror of the player's viewport.
- PLAYERS elements appear in both views; DM elements never invoke their drawing
  callback on player output. Higher `order` draws later; insertion breaks ties.
- Composition is map -> grid -> overlays -> fog. All scene overlays obey player
  fog and are clipped to the image area; margins stay black. DM outline/brush are
  separate. No above-fog HUD support.
- Painter state is isolated per callback. Final layer clipping is external to the
  callback, so disabling its local clip cannot paint into black margins.
- Extensions are trusted in-process Python code, not arbitrary loaded plugins.
  Editing, hit testing, serialization, animation and built-in element tools are
  deliberately not implemented. QPainter is the rendering contract; a future GPU
  renderer might require drawable adapters.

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
Only the required WebP image plugin is collected (PNG is built in); unrelated
image/icon/input-method plugins and their Qt module dependencies are excluded.
The build rejects unexpected Qt modules without license/source coverage. Qt DLLs remain
separate and replaceable in the one-folder build; preserve notices and sources on
redistribution. The first release build downloads these public source archives;
subsequent builds reuse a checksum-verified local build cache.

Initial performance acceptance: 2048/4096 square maps, 1080p player output and
the actual standalone preview; combined paint p95 <=33.3 ms and real interactive
response <=100 ms **on the actual laptop**. The benchmark reports warmup, measured
cycle count, preview dimensions, memory and a separate 100-shape/text workload.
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
