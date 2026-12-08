from __future__ import annotations

import json
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import pytest

import puripuly_heart.main as main_module
from puripuly_heart.core.overlay import steamvr_app


@dataclass
class FakeApplications:
    manifests: set[str] = field(default_factory=set)
    auto_launch: dict[str, bool] = field(default_factory=dict)
    add_error: int = 0
    calls: list[str] = field(default_factory=list)

    def add_manifest(self, manifest_path: Path) -> int:
        self.calls.append("add")
        if self.add_error:
            return self.add_error
        self.manifests.add(str(manifest_path))
        return 0

    def remove_manifest(self, manifest_path: Path) -> int:
        self.calls.append("remove")
        self.manifests.discard(str(manifest_path))
        return 0

    def is_installed(self, app_key: str) -> bool:
        return bool(self.manifests)

    def binary_path(self, app_key: str) -> str | None:
        if not self.manifests:
            return None
        manifest = json.loads(Path(next(iter(self.manifests))).read_text(encoding="utf-8"))
        return manifest["applications"][0]["binary_path_windows"]

    def set_auto_launch(self, app_key: str, enabled: bool) -> int:
        self.calls.append(f"auto_launch={enabled}")
        self.auto_launch[app_key] = enabled
        return 0

    def get_auto_launch(self, app_key: str) -> bool:
        return self.auto_launch.get(app_key, False)


def _session(api: FakeApplications):
    @contextmanager
    def factory():
        yield api

    return factory


def _failing_session(status: steamvr_app.SteamVrAppStatus):
    @contextmanager
    def factory():
        raise steamvr_app.SteamVrAppError(status, "openvr_init", 110)
        yield

    return factory


def test_register_writes_dashboard_overlay_manifest_for_installed_host(tmp_path: Path) -> None:
    host = tmp_path / "install dir" / "PuriPulyHeart.exe"
    icon = tmp_path / "install dir" / "icon.png"
    manifest_path = steamvr_app.default_manifest_path(tmp_path / "data")
    api = FakeApplications()

    result = steamvr_app.register_steamvr_app(
        host_executable=host,
        manifest_path=manifest_path,
        image_path=icon,
        auto_launch="keep",
        session=_session(api),
    )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    application = manifest["applications"][0]
    assert application["app_key"] == steamvr_app.STEAMVR_APP_KEY
    assert application["launch_type"] == "binary"
    assert application["is_dashboard_overlay"] is True
    assert application["binary_path_windows"] == str(host)
    assert application["image_path"] == str(icon)
    assert application["strings"]["en_us"]["name"] == steamvr_app.STEAMVR_APP_NAME
    assert result.status == "registered"
    assert result.binary_path == str(host)
    assert result.auto_launch is False
    assert api.calls == ["add"]


@pytest.mark.parametrize(("change", "expected"), [("on", True), ("off", False)])
def test_register_changes_auto_launch_only_when_asked(
    tmp_path: Path, change: steamvr_app.AutoLaunchChange, expected: bool
) -> None:
    api = FakeApplications(auto_launch={steamvr_app.STEAMVR_APP_KEY: not expected})

    result = steamvr_app.register_steamvr_app(
        host_executable=tmp_path / "PuriPulyHeart.exe",
        manifest_path=tmp_path / "app.vrmanifest",
        image_path=None,
        auto_launch=change,
        session=_session(api),
    )

    assert result.auto_launch is expected
    assert api.calls == ["add", f"auto_launch={expected}"]


def test_register_keep_preserves_existing_auto_launch_choice(tmp_path: Path) -> None:
    api = FakeApplications(auto_launch={steamvr_app.STEAMVR_APP_KEY: True})

    result = steamvr_app.register_steamvr_app(
        host_executable=tmp_path / "PuriPulyHeart.exe",
        manifest_path=tmp_path / "app.vrmanifest",
        image_path=None,
        auto_launch="keep",
        session=_session(api),
    )

    assert result.auto_launch is True
    assert api.calls == ["add"]


def test_register_reports_openvr_error_without_touching_auto_launch(tmp_path: Path) -> None:
    api = FakeApplications(add_error=107)

    result = steamvr_app.register_steamvr_app(
        host_executable=tmp_path / "PuriPulyHeart.exe",
        manifest_path=tmp_path / "app.vrmanifest",
        image_path=None,
        auto_launch="on",
        session=_session(api),
    )

    assert result.status == "openvr_failed"
    assert result.operation == "add_application_manifest"
    assert result.error_code == 107
    assert api.calls == ["add"]


def test_unregister_removes_manifest_from_steamvr_and_disk(tmp_path: Path) -> None:
    api = FakeApplications()
    manifest_path = tmp_path / "app.vrmanifest"
    steamvr_app.register_steamvr_app(
        host_executable=tmp_path / "PuriPulyHeart.exe",
        manifest_path=manifest_path,
        image_path=None,
        auto_launch="keep",
        session=_session(api),
    )

    result = steamvr_app.unregister_steamvr_app(manifest_path=manifest_path, session=_session(api))

    assert result.status == "unregistered"
    assert not manifest_path.exists()
    assert api.manifests == set()


def test_status_without_steamvr_reports_reason(tmp_path: Path) -> None:
    result = steamvr_app.steamvr_app_status(
        manifest_path=tmp_path / "app.vrmanifest",
        session=_failing_session("steamvr_not_installed"),
    )

    assert result.status == "steamvr_not_installed"


def test_missing_openvr_runtime_is_reported(tmp_path: Path) -> None:
    result = steamvr_app.steamvr_app_status(
        manifest_path=tmp_path / "app.vrmanifest",
        session=lambda: steamvr_app.openvr_utility_session(tmp_path / "openvr_api.dll"),
    )

    assert result.status == "openvr_runtime_missing"


def test_cli_registers_given_host_and_prints_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    host = tmp_path / "PuriPulyHeart.exe"
    host.write_bytes(b"")
    api = FakeApplications()
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(steamvr_app, "openvr_utility_session", lambda dll_path: _session(api)())

    exit_code = main_module.main(
        ["steamvr-app", "register", "--auto-launch", "on", "--host-executable", str(host)]
    )

    output = json.loads(capsys.readouterr().out)
    assert exit_code == 0
    assert output["status"] == "registered"
    assert output["auto_launch"] is True
    assert output["binary_path"] == str(host.resolve())


def test_cli_maps_missing_steamvr_to_distinct_exit_code(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    host = tmp_path / "PuriPulyHeart.exe"
    host.write_bytes(b"")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setattr(
        steamvr_app,
        "openvr_utility_session",
        lambda dll_path: _failing_session("steamvr_not_installed")(),
    )

    exit_code = main_module.main(["steamvr-app", "status", "--host-executable", str(host)])

    assert exit_code == 3
    assert json.loads(capsys.readouterr().out)["status"] == "steamvr_not_installed"
