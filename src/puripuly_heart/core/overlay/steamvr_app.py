from __future__ import annotations

import ctypes
import json
import os
from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal, Protocol

STEAMVR_APP_KEY = "com.salee.PuriPulyHeart"
STEAMVR_APP_NAME = "PuriPuly <3"
STEAMVR_APP_DESCRIPTION = "Real-time two-way voice translator"
STEAMVR_MANIFEST_FILE_NAME = "PuriPulyHeart.vrmanifest"
STEAMVR_MANIFEST_DIR_NAME = "steamvr"
OPENVR_RUNTIME_DLL_NAME = "openvr_api.dll"
APP_ICON_RELATIVE_PATH = Path("app", "puripuly_heart", "data", "icons", "icon.png")

AutoLaunchChange = Literal["on", "off", "keep"]
SteamVrAppStatus = Literal[
    "registered",
    "unregistered",
    "not_registered",
    "steamvr_not_installed",
    "openvr_runtime_missing",
    "openvr_unavailable",
    "openvr_failed",
]

_VR_APPLICATION_UTILITY = 4
_VR_APPLICATION_ERROR_NONE = 0
_VR_APPLICATION_PROPERTY_BINARY_PATH = 13
_APPLICATIONS_INTERFACE_VERSIONS = ("IVRApplications_008", "IVRApplications_007")
_FN_ADD_APPLICATION_MANIFEST = 0
_FN_REMOVE_APPLICATION_MANIFEST = 1
_FN_IS_APPLICATION_INSTALLED = 2
_FN_GET_APPLICATION_PROPERTY_STRING = 14
_FN_SET_APPLICATION_AUTO_LAUNCH = 17
_FN_GET_APPLICATION_AUTO_LAUNCH = 18


class SteamVrAppError(Exception):
    def __init__(self, status: SteamVrAppStatus, operation: str, code: int | None = None) -> None:
        super().__init__(f"{operation} failed: {status} ({code})")
        self.status: SteamVrAppStatus = status
        self.operation = operation
        self.code = code


class SteamVrApplicationsApi(Protocol):
    def add_manifest(self, manifest_path: Path) -> int: ...

    def remove_manifest(self, manifest_path: Path) -> int: ...

    def is_installed(self, app_key: str) -> bool: ...

    def binary_path(self, app_key: str) -> str | None: ...

    def set_auto_launch(self, app_key: str, enabled: bool) -> int: ...

    def get_auto_launch(self, app_key: str) -> bool: ...


SteamVrSessionFactory = Callable[[], AbstractContextManager[SteamVrApplicationsApi]]


@dataclass(frozen=True, slots=True)
class SteamVrAppResult:
    status: SteamVrAppStatus
    app_key: str = STEAMVR_APP_KEY
    manifest_path: str | None = None
    binary_path: str | None = None
    auto_launch: bool | None = None
    operation: str | None = None
    error_code: int | None = None

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)


def default_manifest_path(user_data_root: Path) -> Path:
    return user_data_root / STEAMVR_MANIFEST_DIR_NAME / STEAMVR_MANIFEST_FILE_NAME


def build_vrmanifest(host_executable: Path, image_path: Path | None) -> dict[str, object]:
    application: dict[str, object] = {
        "app_key": STEAMVR_APP_KEY,
        "launch_type": "binary",
        "binary_path_windows": str(host_executable),
        "is_dashboard_overlay": True,
        "strings": {
            "en_us": {"name": STEAMVR_APP_NAME, "description": STEAMVR_APP_DESCRIPTION},
        },
    }
    if image_path is not None:
        application["image_path"] = str(image_path)
    return {"source": "builtin", "applications": [application]}


def write_vrmanifest(manifest_path: Path, host_executable: Path, image_path: Path | None) -> None:
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(build_vrmanifest(host_executable, image_path), ensure_ascii=False, indent=2)
    temporary = manifest_path.with_name(manifest_path.name + ".tmp")
    temporary.write_text(text + "\n", encoding="utf-8")
    os.replace(temporary, manifest_path)


def register_steamvr_app(
    *,
    host_executable: Path,
    manifest_path: Path,
    image_path: Path | None,
    auto_launch: AutoLaunchChange,
    session: SteamVrSessionFactory,
) -> SteamVrAppResult:
    write_vrmanifest(manifest_path, host_executable, image_path)
    try:
        with session() as api:
            _check("add_application_manifest", api.add_manifest(manifest_path))
            if auto_launch != "keep":
                _check(
                    "set_application_auto_launch",
                    api.set_auto_launch(STEAMVR_APP_KEY, auto_launch == "on"),
                )
            return SteamVrAppResult(
                status="registered",
                manifest_path=str(manifest_path),
                binary_path=api.binary_path(STEAMVR_APP_KEY),
                auto_launch=api.get_auto_launch(STEAMVR_APP_KEY),
            )
    except SteamVrAppError as error:
        return _failure(error, manifest_path)


def unregister_steamvr_app(
    *,
    manifest_path: Path,
    session: SteamVrSessionFactory,
) -> SteamVrAppResult:
    try:
        with session() as api:
            if manifest_path.is_file():
                _check("remove_application_manifest", api.remove_manifest(manifest_path))
            installed = api.is_installed(STEAMVR_APP_KEY)
    except SteamVrAppError as error:
        return _failure(error, manifest_path)
    manifest_path.unlink(missing_ok=True)
    return SteamVrAppResult(
        status="registered" if installed else "unregistered",
        manifest_path=str(manifest_path),
    )


def steamvr_app_status(
    *,
    manifest_path: Path,
    session: SteamVrSessionFactory,
) -> SteamVrAppResult:
    try:
        with session() as api:
            if not api.is_installed(STEAMVR_APP_KEY):
                return SteamVrAppResult(status="not_registered", manifest_path=str(manifest_path))
            return SteamVrAppResult(
                status="registered",
                manifest_path=str(manifest_path),
                binary_path=api.binary_path(STEAMVR_APP_KEY),
                auto_launch=api.get_auto_launch(STEAMVR_APP_KEY),
            )
    except SteamVrAppError as error:
        return _failure(error, manifest_path)


def _check(operation: str, code: int) -> None:
    if code != _VR_APPLICATION_ERROR_NONE:
        raise SteamVrAppError("openvr_failed", operation, code)


def _failure(error: SteamVrAppError, manifest_path: Path) -> SteamVrAppResult:
    return SteamVrAppResult(
        status=error.status,
        manifest_path=str(manifest_path),
        operation=error.operation,
        error_code=error.code,
    )


@contextmanager
def openvr_utility_session(dll_path: Path) -> Iterator[SteamVrApplicationsApi]:
    if not dll_path.is_file():
        raise SteamVrAppError("openvr_runtime_missing", "load_openvr_api")
    try:
        dll = ctypes.CDLL(str(dll_path))
    except OSError as error:
        raise SteamVrAppError("openvr_runtime_missing", "load_openvr_api") from error
    dll.VR_IsRuntimeInstalled.restype = ctypes.c_bool
    dll.VR_InitInternal.argtypes = [ctypes.POINTER(ctypes.c_int), ctypes.c_int]
    dll.VR_InitInternal.restype = ctypes.c_void_p
    dll.VR_ShutdownInternal.restype = None
    dll.VR_GetGenericInterface.argtypes = [ctypes.c_char_p, ctypes.POINTER(ctypes.c_int)]
    dll.VR_GetGenericInterface.restype = ctypes.c_void_p
    if not dll.VR_IsRuntimeInstalled():
        raise SteamVrAppError("steamvr_not_installed", "is_runtime_installed")
    init_error = ctypes.c_int(0)
    dll.VR_InitInternal(ctypes.byref(init_error), _VR_APPLICATION_UTILITY)
    if init_error.value != 0:
        raise SteamVrAppError("openvr_unavailable", "openvr_init", init_error.value)
    try:
        yield _OpenVrApplications(_applications_table(dll))
    finally:
        dll.VR_ShutdownInternal()


def _applications_table(dll: ctypes.CDLL) -> ctypes.Array[ctypes.c_void_p]:
    last_error = 0
    for version in _APPLICATIONS_INTERFACE_VERSIONS:
        error = ctypes.c_int(0)
        pointer = dll.VR_GetGenericInterface(f"FnTable:{version}".encode(), ctypes.byref(error))
        if error.value == 0 and pointer:
            return ctypes.cast(pointer, ctypes.POINTER(ctypes.c_void_p * 19)).contents
        last_error = error.value
    raise SteamVrAppError("openvr_unavailable", "get_applications_interface", last_error)


class _OpenVrApplications:
    def __init__(self, table: ctypes.Array[ctypes.c_void_p]) -> None:
        def function(index: int, restype: object, *argtypes: object) -> Callable[..., object]:
            address = table[index]
            if not address:
                raise SteamVrAppError("openvr_unavailable", f"applications_function_{index}")
            return ctypes.CFUNCTYPE(restype, *argtypes)(address)

        text = ctypes.c_char_p
        self._add = function(_FN_ADD_APPLICATION_MANIFEST, ctypes.c_int, text, ctypes.c_bool)
        self._remove = function(_FN_REMOVE_APPLICATION_MANIFEST, ctypes.c_int, text)
        self._is_installed = function(_FN_IS_APPLICATION_INSTALLED, ctypes.c_bool, text)
        self._property_string = function(
            _FN_GET_APPLICATION_PROPERTY_STRING,
            ctypes.c_uint32,
            text,
            ctypes.c_int,
            ctypes.c_char_p,
            ctypes.c_uint32,
            ctypes.POINTER(ctypes.c_int),
        )
        self._set_auto_launch = function(
            _FN_SET_APPLICATION_AUTO_LAUNCH, ctypes.c_int, text, ctypes.c_bool
        )
        self._get_auto_launch = function(_FN_GET_APPLICATION_AUTO_LAUNCH, ctypes.c_bool, text)

    def add_manifest(self, manifest_path: Path) -> int:
        return int(self._add(str(manifest_path).encode(), False))

    def remove_manifest(self, manifest_path: Path) -> int:
        return int(self._remove(str(manifest_path).encode()))

    def is_installed(self, app_key: str) -> bool:
        return bool(self._is_installed(app_key.encode()))

    def binary_path(self, app_key: str) -> str | None:
        buffer = ctypes.create_string_buffer(4096)
        error = ctypes.c_int(0)
        self._property_string(
            app_key.encode(),
            _VR_APPLICATION_PROPERTY_BINARY_PATH,
            buffer,
            len(buffer),
            ctypes.byref(error),
        )
        if error.value != _VR_APPLICATION_ERROR_NONE:
            return None
        return buffer.value.decode("utf-8", errors="replace") or None

    def set_auto_launch(self, app_key: str, enabled: bool) -> int:
        return int(self._set_auto_launch(app_key.encode(), enabled))

    def get_auto_launch(self, app_key: str) -> bool:
        return bool(self._get_auto_launch(app_key.encode()))
