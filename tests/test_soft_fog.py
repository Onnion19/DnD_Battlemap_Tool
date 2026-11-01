from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtCore import QPoint, QPointF, Qt
from PySide6.QtGui import QImage, QMouseEvent, QPixmap
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from test_overlays import render

from battlemap_manager.main_window import MainWindow
from battlemap_manager.model import Size
from battlemap_manager.overlays import Audience
from battlemap_manager.session import MapSession


def prepare(scene: MapSession) -> QImage:
    image = QPixmap(400, 300)
    image.fill(Qt.GlobalColor.red)
    scene.prepare("map.png", image, "folder")
    scene.set_viewport(Size(400, 300))
    scene.set_grid(False)
    scene.set_fog(True)
    assert scene.fog_mask is not None
    return scene.fog_mask


def test_dim_target_is_exact_directional_and_never_crossed(session: MapSession) -> None:
    mask = prepare(session)
    session.paint_fog((200, 150), (200, 150), 100, reveal=True, target_opacity=50)
    assert mask.pixelColor(200, 150).alpha() == 128
    for _ in range(10):
        session.paint_fog((200, 150), (200, 150), 100, reveal=True, target_opacity=50)
    assert mask.pixelColor(200, 150).alpha() == 128
    session.paint_fog((200, 150), (200, 150), 100, reveal=True, target_opacity=75)
    assert mask.pixelColor(200, 150).alpha() == 128
    session.paint_fog((200, 150), (200, 150), 100, reveal=False, target_opacity=25)
    assert mask.pixelColor(200, 150).alpha() == 128
    session.paint_fog((200, 150), (200, 150), 100, reveal=False, target_opacity=75)
    assert mask.pixelColor(200, 150).alpha() == 191
    session.paint_fog((200, 150), (200, 150), 100, reveal=False, target_opacity=100)
    assert mask.pixelColor(200, 150).alpha() == 255


@pytest.mark.parametrize("hardness", [0, 25, 50, 75])
def test_soft_edges_monotonic_and_bounded(session: MapSession, hardness: int) -> None:
    mask = prepare(session)
    session.paint_fog(
        (200.5, 150.5), (200.5, 150.5), 100, reveal=True, hardness=hardness, target_opacity=40
    )
    values = [mask.pixelColor(x, 150).alpha() for x in range(200, 251)]
    assert values[0] == 102 and values[-1] == 255
    assert values == sorted(values)
    assert any(102 < value < 255 for value in values)
    for _ in range(20):
        session.paint_fog(
            (200.5, 150.5), (200.5, 150.5), 100, reveal=True, hardness=hardness, target_opacity=40
        )
    assert all(mask.pixelColor(x, 150).alpha() >= 102 for x in range(150, 251))
    session.paint_fog(
        (200.5, 150.5), (200.5, 150.5), 100, reveal=False, hardness=hardness, target_opacity=75
    )
    assert mask.pixelColor(200, 150).alpha() == 191
    assert mask.pixelColor(260, 150).alpha() == 255


def test_hide_soft_brush_and_stroke_continuity(session: MapSession) -> None:
    mask = prepare(session)
    session.paint_fog((0, 150), (400, 150), 400, reveal=True)
    session.paint_fog(
        (50.5, 150.5), (350.5, 150.5), 80, reveal=False, hardness=50, target_opacity=60
    )
    assert all(mask.pixelColor(x, 150).alpha() == 153 for x in range(50, 351))
    assert 0 < mask.pixelColor(200, 180).alpha() < 153
    assert mask.pixelColor(200, 195).alpha() == 0
    for _ in range(10):
        session.paint_fog(
            (50.5, 150.5), (350.5, 150.5), 80, reveal=False, hardness=50, target_opacity=60
        )
    assert all(mask.pixelColor(x, 180).alpha() <= 153 for x in range(50, 351))


def test_clipping_huge_brush_and_copy_on_write(session: MapSession) -> None:
    mask = prepare(session)
    saved = mask.copy()
    session.paint_fog((-40, -40), (-40, -40), 20, reveal=True, hardness=0)
    assert mask == saved
    session.paint_fog((0, 0), (0, 0), 100, reveal=True, hardness=25)
    assert mask.pixelColor(0, 0).alpha() == 0
    assert saved.pixelColor(0, 0).alpha() == 255
    session.paint_fog((200, 150), (200, 150), 1000000, reveal=True, hardness=50, target_opacity=0)
    assert mask.pixelColor(399, 299).alpha() == 0


@pytest.mark.parametrize("field", ["hardness", "target_opacity"])
@pytest.mark.parametrize("value", [-1, 101, 50.5, float("nan"), True])
def test_invalid_percent_is_explicit(session: MapSession, field: str, value: float) -> None:
    # Deliberately exercise runtime guards with invalid Python input.
    if field == "hardness":
        with pytest.raises(ValueError, match="integer"):
            session.paint_fog((0, 0), (1, 1), 20, reveal=True, hardness=value)  # type: ignore[arg-type]
    else:
        with pytest.raises(ValueError, match="integer"):
            session.paint_fog((0, 0), (1, 1), 20, reveal=True, target_opacity=value)  # type: ignore[arg-type]


def test_player_dim_is_independent_of_dm_preview_opacity(session: MapSession) -> None:
    prepare(session)
    session.paint_fog((200, 150), (200, 150), 100, reveal=True, hardness=50, target_opacity=50)
    assert session.publish()
    for opacity in (0, 50, 100):
        session.set_dm_opacity(opacity)
        pixel = render(session).pixelColor(200, 150)
        assert pixel.red() == pytest.approx(127, abs=1)
        assert pixel.green() == 0
    session.set_dm_opacity(50)
    assert render(session, audience=Audience.DM).pixelColor(200, 150).red() == pytest.approx(
        191, abs=1
    )


def test_controls_change_actual_brush_and_remember_each_tool(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    assert not window.inner_radius_spin.isEnabled() and not window.target_opacity_spin.isEnabled()
    window.fog_check.setChecked(True)
    assert window.inner_radius_spin.isEnabled()
    window.outer_radius_spin.setValue(100)
    window.inner_radius_spin.setValue(50)
    window.target_opacity_spin.setValue(50)
    preview = window.preview
    scene = window.session
    scene.brush_diameter = 200
    point = QPoint(preview.width() // 2, preview.height() // 2)
    QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=point)
    assert scene.fog_mask is not None
    assert scene.fog_mask.pixelColor(400, 300).alpha() == 128
    window.tool_actions["hide"].trigger()
    assert window.target_opacity_spin.value() == 100
    window.target_opacity_spin.setValue(75)
    window.tool_actions["reveal"].trigger()
    assert window.target_opacity_spin.value() == 50
    window.tool_actions["pan"].trigger()
    assert not window.target_opacity_spin.isEnabled()
    window.controller.close_map()
    window.controller.prepare("tavern.png")
    assert not scene.fog_enabled and scene.fog_mask is None
    assert scene.brush_inner_radius == 50 and scene.brush_outer_radius == 100
    assert scene.reveal_opacity == 50 and scene.hide_opacity == 75


def test_soft_paint_failure_blacks_out(window: MainWindow, monkeypatch: pytest.MonkeyPatch) -> None:
    import battlemap_manager.session as module

    window.controller.prepare("tavern.png")
    window.session.set_fog(True)
    window.session.set_brush_hardness(50)
    window.controller.show()

    def failed(*args: object, **kwargs: object) -> None:
        raise MemoryError("injected soft brush failure")

    monkeypatch.setattr(module, "paint_opacity", failed)
    QTest.mouseClick(
        window.preview,
        Qt.MouseButton.LeftButton,
        pos=QPoint(window.preview.width() // 2, window.preview.height() // 2),
    )
    assert window.session.presentation_blocked and not window.session.shared
    assert "soft brush failure" in window.log.toPlainText()


def test_soft_fog_does_not_write_assets_or_preferences(window: MainWindow, maps: Path) -> None:
    from battlemap_manager.settings import MemoryStore

    store = window.settings.store
    assert isinstance(store, MemoryStore)
    window.controller.prepare("tavern.png")
    before = dict(store.values)
    original = (maps / "tavern.png").read_bytes()
    window.session.set_fog(True)
    window.session.paint_fog(
        (100, 200), (700, 200), 150, reveal=True, hardness=30, target_opacity=50
    )
    assert store.values == before
    assert (maps / "tavern.png").read_bytes() == original


@pytest.mark.parametrize("reveal", [True, False])
@pytest.mark.parametrize("target", [0, 50, 100])
def test_distance_profile_values_and_overlap_are_idempotent(
    session: MapSession,
    reveal: bool,
    target: int,
) -> None:
    mask = prepare(session)
    if not reveal:
        session.paint_fog((0, 150), (400, 150), 1000, reveal=True)
    start = (100.5, 150.5)
    end = (300.5, 150.5)
    session.paint_fog(start, end, 100, reveal=reveal, hardness=50, target_opacity=target)
    alpha_target = round(target * 255 / 100)
    assert mask.pixelColor(200, 175).alpha() == alpha_target
    midpoint = round((255 + alpha_target) / 2) if reveal else round(alpha_target / 2)
    assert mask.pixelColor(200, 187).alpha() == pytest.approx(midpoint, abs=8)
    assert mask.pixelColor(200, 199).alpha() == pytest.approx(255 if reveal else 0, abs=2)
    assert mask.pixelColor(200, 200).alpha() == (255 if reveal else 0)
    before = mask.copy()
    for _ in range(30):
        session.paint_fog(start, end, 100, reveal=reveal, hardness=50, target_opacity=target)
    assert mask == before


@pytest.mark.parametrize("reveal", [True, False])
def test_segmented_mouse_path_matches_one_distance_capsule(
    session: MapSession,
    reveal: bool,
) -> None:
    mask = prepare(session)
    if not reveal:
        session.paint_fog((0, 150), (400, 150), 1000, reveal=True)
    original = mask.copy()
    session.paint_fog(
        (50.5, 150.5), (350.5, 150.5), 100, reveal=reveal, hardness=30, target_opacity=50
    )
    expected = mask.copy()
    mask.swap(original)
    session.paint_fog(
        (50.5, 150.5), (50.5, 150.5), 100, reveal=reveal, hardness=30, target_opacity=50
    )
    for x in range(50, 350, 5):
        session.paint_fog(
            (x + 0.5, 150.5), (x + 5.5, 150.5), 100, reveal=reveal, hardness=30, target_opacity=50
        )
    assert mask == expected


def test_explicit_fractional_radii_define_exact_profile(session: MapSession) -> None:
    mask = prepare(session)
    session.set_brush_radii(10.5, 40.5)
    session.paint_fog(
        (200.5, 150.5), (200.5, 150.5), 81, reveal=True, inner_radius=10.5, target_opacity=0
    )
    assert mask.pixelColor(210, 150).alpha() == 0
    assert mask.pixelColor(226, 150).alpha() == pytest.approx(128, abs=8)
    assert mask.pixelColor(240, 150).alpha() >= 254
    assert mask.pixelColor(241, 150).alpha() == 255


def test_radius_controls_preserve_inner_and_bound_it_when_shrinking(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.fog_check.setChecked(True)
    window.inner_radius_spin.setValue(10.5)
    window.outer_radius_spin.setValue(80.5)
    assert window.session.brush_inner_radius == 10.5
    assert window.session.brush_outer_radius == 80.5
    assert window.feather_label.text() == "70.0 image px"
    window.outer_radius_spin.setValue(5.5)
    assert window.inner_radius_spin.value() == 5.5
    assert window.session.brush_inner_radius == 5.5
    assert window.inner_radius_spin.maximum() == 5.5
    assert window.feather_label.text() == "0.0 image px"


@pytest.mark.parametrize(
    "inner,outer", [(-1, 40), (50, 40), (0, 0), (float("nan"), 40), (0, float("inf"))]
)
def test_invalid_radii_are_rejected(session: MapSession, inner: float, outer: float) -> None:
    with pytest.raises(ValueError, match="radii"):
        session.set_brush_radii(inner, outer)


def test_toolbar_icons_tooltips_and_brush_availability(window: MainWindow) -> None:
    from PySide6.QtWidgets import QToolButton

    window.controller.prepare("tavern.png")
    actions = window.tool_actions
    assert list(actions) == ["pan", "hide", "reveal"]
    for action in actions.values():
        assert not action.icon().isNull() and action.toolTip()
        button = window.tool_bar.widgetForAction(action)
        assert isinstance(button, QToolButton)
        assert button.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert actions["pan"].isChecked()
    assert not actions["hide"].isEnabled() and not actions["reveal"].isEnabled()
    window.fog_check.setChecked(True)
    assert actions["reveal"].isChecked() and actions["hide"].isEnabled()
    actions["hide"].trigger()
    assert window.session.tool == "hide" and actions["hide"].isChecked()
    assert not actions["pan"].isChecked()
    window.fog_check.setChecked(False)
    assert window.session.tool == "pan" and actions["pan"].isChecked()


def test_right_drag_pans_without_painting_with_brush_selected(window: MainWindow) -> None:
    window.controller.prepare("tavern.png")
    window.fog_check.setChecked(True)
    window.tool_actions["reveal"].trigger()
    scene = window.session
    assert scene.fog_mask is not None and scene.view is not None
    before = scene.fog_mask.copy()
    scene.zoom(4)
    preview = window.preview
    start = QPoint(preview.width() // 4, preview.height() // 4)
    end = QPoint(preview.width() * 3 // 4, preview.height() * 3 // 4)
    QTest.mousePress(preview, Qt.MouseButton.RightButton, pos=start)
    pan_start = (scene.view.center_x, scene.view.center_y)
    QTest.mouseMove(preview, end)
    move = QMouseEvent(
        QMouseEvent.Type.MouseMove,
        QPointF(end),
        preview.mapToGlobal(QPointF(end)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.RightButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(preview, move)
    QTest.mouseRelease(preview, Qt.MouseButton.RightButton, pos=end)
    assert (scene.view.center_x, scene.view.center_y) != pan_start
    assert scene.fog_mask == before
    assert scene.tool == "reveal"
    QTest.mouseClick(preview, Qt.MouseButton.LeftButton, pos=end)
    assert scene.fog_mask != before
