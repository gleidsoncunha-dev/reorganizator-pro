"""Fluxos da janela com catálogos e preferências isolados."""

import pytest
from test_interface import StubDialogs, _idle, _prepared, _window, qtbot_app

from reorganizator import __version__
from reorganizator.ui import style


@pytest.fixture(autouse=True)
def preferences(monkeypatch, tmp_path):
    path = tmp_path / "preferencias" / "tema.txt"
    monkeypatch.setattr(style, "theme_path", lambda: path)
    return path


def test_themes_apply_immediately_and_reopen(qtbot, tmp_path, preferences):
    dialogs = StubDialogs()
    window = _window(qtbot, tmp_path, dialogs)
    assert window.windowTitle() == f"Reorganizator Pro | Versão {__version__}"
    assert window.settings.themes.checkedButton().text() == "Claro"
    window.tabs.buttons.button(6).click()
    assert window.tabs.currentWidget().widget() is window.settings
    first = qtbot_app().palette().window().color()
    window.settings.themes.buttons()[1].click()
    assert qtbot_app().palette().window().color() != first
    assert preferences.read_text(encoding="utf-8") == "Escuro"
    window.close()
    other = _window(qtbot, tmp_path, dialogs)
    assert other.settings.themes.checkedButton().text() == "Escuro"
    other.settings.themes.buttons()[0].click()
    assert style.current_theme() == "Claro"
    assert not dialogs.errors


def test_invalid_theme_and_empty_catalog(qtbot, tmp_path, preferences):
    preferences.parent.mkdir()
    preferences.write_bytes(b"invalid")
    window = _window(qtbot, tmp_path, StubDialogs())
    home = window.dashboard.home
    assert window.settings.themes.checkedButton().text() == "Claro"
    assert not home.recent.ids
    assert home.target is window.dashboard.scan_button
    assert not window.simulate_button.isEnabled()
    assert not window.execution.run_button.isEnabled()


def test_overview_navigation_and_review_counts(qtbot, tmp_path):
    source, run_id, classification_id, _ = _prepared(tmp_path)
    dialogs = StubDialogs()
    window = _window(qtbot, tmp_path, dialogs)
    home = window.dashboard.home
    qtbot.waitUntil(lambda: window.dashboard.data is not None)
    assert home.recent.ids == [run_id]
    assert home.values[0].text() == "5"
    assert home.recent.rows[0][0].text() == source.name
    home.recent.rows[0][0].click()
    assert window.tabs.currentWidget().widget() is window.dashboard.details
    window.tabs.open_page(window.dashboard)
    before = window.dashboard.data["classificacao"]["sem_decisao"]
    assert int(window.tabs.badge.text()) == before
    home.action.click()
    page = window.classification_page
    assert window.tabs.currentWidget().widget() is page
    assert page.filters()["review"] == "pendente"
    qtbot.waitUntil(lambda: page.model.complete and not page.model.loading)
    assert page.model.rowCount() == before
    page.view.selectRow(0)
    page.accept_button.click()
    _idle(qtbot, window)
    qtbot.waitUntil(lambda: window.tabs.badge.text() == str(before - 1))
    window.tabs.open_page(window.dashboard.duplicate_page)
    assert window.tabs.tabBar().isChecked()
    window.dashboard.duplicates_button.click()
    qtbot.waitUntil(lambda: classification_id in window.duplicate_totals)
    assert window.duplicate_totals[classification_id]["leitura"]["calculados"] == 0
    qtbot.waitUntil(lambda: home.values[2].text() == "0")
    window.tabs.open_page(window.execution)
    assert not window.notice.isHidden()
    assert "código de confirmação" in window.notice.text()
    assert not dialogs.errors
