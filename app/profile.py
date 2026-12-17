"""User profile helpers: display name migration, access and photo storage.

The workbook ``users`` table has ``username`` (login), ``full_name`` and
``role``. It has no separate human display name, and the interface was showing
the login/role instead of the employee's name. This module adds the smallest
safe migration: an additive ``display_name`` column.

- ``username`` stays the login used for authentication.
- ``role`` stays the assigned position and permissions.
- ``display_name`` is the employee's name shown in the interface. It is not
  invented: when it is not configured the interface shows "Имя не указано".

Nothing here changes authentication, permissions or the imported data.
"""

from __future__ import annotations

import hashlib
import io
import os
import sqlite3
import sys
import tempfile
import warnings
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from app.db import connect, table_columns

UNKNOWN_NAME = "Имя не указано"
PROFILE_PHOTOS_ENV = "PROFILE_PHOTOS_DIR"
MAX_PROFILE_PHOTO_BYTES = 2 * 1024 * 1024
_LOCAL_PHOTO_DIR = Path(__file__).resolve().parents[1] / "data" / "profile_photos"


class ProfilePhotoStorageConfigurationError(RuntimeError):
    """Raised when durable profile-photo storage is not configured."""


def _profile_photo_directory() -> Path:
    configured_directory = os.environ.get(PROFILE_PHOTOS_ENV, "").strip()
    uses_postgres = bool(os.environ.get("DATABASE_URL", "").strip())
    if configured_directory:
        directory = Path(configured_directory).expanduser()
        if not directory.is_absolute():
            raise ProfilePhotoStorageConfigurationError(
                f"{PROFILE_PHOTOS_ENV} должен содержать абсолютный путь."
            )
        if uses_postgres and not os.path.ismount(directory):
            raise ProfilePhotoStorageConfigurationError(
                f"Каталог {directory} не является точкой монтирования. "
                "Подключите постоянный диск Render в этом пути."
            )
    elif uses_postgres:
        raise ProfilePhotoStorageConfigurationError(
            f"Для сохранения фото на Render подключите постоянный диск и задайте "
            f"{PROFILE_PHOTOS_ENV}."
        )
    else:
        directory = _LOCAL_PHOTO_DIR

    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _profile_photo_path(username: str) -> Path:
    if not isinstance(username, str) or not username.strip():
        raise ValueError("Не удалось определить учётную запись сотрудника.")
    filename = hashlib.sha256(username.encode("utf-8")).hexdigest() + ".image"
    return _profile_photo_directory() / filename


def _validate_profile_photo(data: bytes, content_type: str | None) -> None:
    if not data:
        raise ValueError("Выберите непустой файл изображения.")
    if len(data) > MAX_PROFILE_PHOTO_BYTES:
        raise ValueError("Размер фото не должен превышать 2 МБ.")
    expected_format = {"image/jpeg": "JPEG", "image/png": "PNG"}.get(content_type)
    if expected_format is None:
        raise ValueError("Поддерживаются только файлы JPG, JPEG и PNG.")

    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as image:
                if image.format != expected_format:
                    raise ValueError(
                        "Тип файла не соответствует содержимому изображения."
                    )
                if image.width > 4096 or image.height > 4096:
                    raise ValueError(
                        "Размер изображения не должен превышать 4096 пикселей "
                        "по каждой стороне."
                    )
                image.verify()
    except ValueError:
        raise
    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
        OSError,
        UnidentifiedImageError,
    ) as error:
        raise ValueError(
            "Файл не является корректным изображением JPG, JPEG или PNG."
        ) from error


def get_profile_photo(username: str) -> bytes | None:
    """Read only the photo belonging to ``username`` from durable storage."""
    path = _profile_photo_path(username)
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def save_profile_photo(username: str, data: bytes, content_type: str | None) -> None:
    """Validate and atomically replace one employee's profile photo."""
    _validate_profile_photo(data, content_type)
    path = _profile_photo_path(username)
    descriptor, temporary_path = tempfile.mkstemp(
        prefix=".profile-photo-", dir=path.parent
    )
    try:
        with os.fdopen(descriptor, "wb") as photo_file:
            photo_file.write(data)
            photo_file.flush()
            os.fsync(photo_file.fileno())
        os.chmod(temporary_path, 0o600)
        os.replace(temporary_path, path)
    except OSError:
        try:
            os.unlink(temporary_path)
        except FileNotFoundError:
            pass
        raise


def delete_profile_photo(username: str) -> bool:
    """Delete only the photo belonging to ``username``."""
    path = _profile_photo_path(username)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    return True


def ensure_display_name_column(connection: sqlite3.Connection) -> None:
    """Add the ``display_name`` column to ``users`` if it is missing."""
    columns = table_columns(connection, "users")
    if "display_name" not in columns:
        with connection:
            connection.execute("ALTER TABLE users ADD COLUMN display_name TEXT")


def display_name(user: dict | sqlite3.Row | None) -> str:
    """Return the configured name, or the neutral placeholder."""
    if user is None:
        return UNKNOWN_NAME
    name = user["display_name"]
    if isinstance(name, str) and name.strip():
        return name.strip()
    return UNKNOWN_NAME


def set_display_name(
    connection: sqlite3.Connection, username: str, name: str | None
) -> None:
    clean = name.strip() if isinstance(name, str) else None
    cursor = connection.execute(
        "UPDATE users SET display_name = ? WHERE username = ?",
        (clean or None, username),
    )
    connection.commit()
    if cursor.rowcount == 0:
        raise ValueError(f"Unknown user: {username}")


def role_display_names(connection: sqlite3.Connection) -> dict[str, str]:
    """Map each role to the display name of the employee who holds it."""
    return {
        row["role"]: display_name(row)
        for row in connection.execute(
            "SELECT role, display_name FROM users ORDER BY id"
        )
    }


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in {"list", "set-name"}:
        print("Usage:")
        print("  python -m app.profile list")
        print("  python -m app.profile set-name <username> <Имя>")
        return 1

    connection = connect()
    try:
        ensure_display_name_column(connection)
        if argv[0] == "list":
            for row in connection.execute(
                "SELECT username, full_name, role, display_name FROM users ORDER BY id"
            ):
                print(
                    f"{row['username']:<24} {row['role']:<24} "
                    f"{display_name(row)}"
                )
            return 0

        if len(argv) < 3:
            print("set-name requires a username and a name")
            return 1
        set_display_name(connection, argv[1], argv[2])
        print(f"Имя для {argv[1]} сохранено: {argv[2]}")
        return 0
    finally:
        connection.close()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
