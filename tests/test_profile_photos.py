import base64
import io
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from app import profile


def _png(pixel: bytes) -> bytes:
    def chunk(name: bytes, payload: bytes) -> bytes:
        checksum = zlib.crc32(name + payload) & 0xFFFFFFFF
        return (
            struct.pack(">I", len(payload))
            + name
            + payload
            + struct.pack(">I", checksum)
        )

    header = struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(b"\x00" + pixel))
        + chunk(b"IEND", b"")
    )


def _jpeg() -> bytes:
    image = Image.new("RGB", (1, 1), color=(25, 50, 75))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG")
    return buffer.getvalue()


class ProfilePhotoStorageTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.environment = patch.dict(
            os.environ,
            {
                "DATABASE_URL": "",
                "PROFILE_PHOTOS_DIR": self.directory.name,
            },
        )
        self.environment.start()

    def tearDown(self) -> None:
        self.environment.stop()
        self.directory.cleanup()

    def test_photo_survives_process_restart_and_is_private_per_username(self) -> None:
        photo = _png(b"\x11\x22\x33")
        encoded = base64.b64encode(photo).decode("ascii")
        script = (
            "import base64; from app import profile; "
            f"profile.save_profile_photo('employee-a', "
            f"base64.b64decode('{encoded}'), 'image/png')"
        )
        subprocess.run(
            [sys.executable, "-c", script],
            check=True,
            capture_output=True,
            text=True,
            cwd=Path(__file__).resolve().parents[1],
            env=os.environ.copy(),
        )

        self.assertEqual(profile.get_profile_photo("employee-a"), photo)
        self.assertIsNone(profile.get_profile_photo("employee-b"))
        stored_names = [path.name for path in Path(self.directory.name).iterdir()]
        self.assertTrue(stored_names)
        self.assertNotIn("employee-a", stored_names[0])

    def test_replacement_and_deletion_are_limited_to_that_employee(self) -> None:
        first_photo = _png(b"\x01\x02\x03")
        replacement = _jpeg()
        other_photo = _png(b"\x07\x08\x09")

        profile.save_profile_photo("employee-a", first_photo, "image/png")
        profile.save_profile_photo("employee-b", other_photo, "image/png")
        profile.save_profile_photo("employee-a", replacement, "image/jpeg")

        self.assertEqual(profile.get_profile_photo("employee-a"), replacement)
        self.assertEqual(profile.get_profile_photo("employee-b"), other_photo)
        self.assertTrue(profile.delete_profile_photo("employee-a"))
        self.assertIsNone(profile.get_profile_photo("employee-a"))
        self.assertEqual(profile.get_profile_photo("employee-b"), other_photo)
        self.assertFalse(profile.delete_profile_photo("employee-a"))

    def test_rejects_mismatched_mime_type_and_oversized_file(self) -> None:
        with self.assertRaisesRegex(ValueError, "не соответствует"):
            profile.save_profile_photo(
                "employee-a", _png(b"\x01\x02\x03"), "image/jpeg"
            )
        with self.assertRaisesRegex(ValueError, "корректным изображением"):
            profile.save_profile_photo(
                "employee-a", b"\xff\xd8\xffnot-an-image", "image/jpeg"
            )

        oversized = b"x" * (profile.MAX_PROFILE_PHOTO_BYTES + 1)
        with self.assertRaisesRegex(ValueError, "2 МБ"):
            profile.save_profile_photo(
                "employee-a", oversized, "image/png"
            )

    def test_postgres_requires_a_configured_persistent_mount(self) -> None:
        with patch.dict(
            os.environ, {"DATABASE_URL": "postgresql://test"}, clear=True
        ):
            with self.assertRaises(profile.ProfilePhotoStorageConfigurationError):
                profile.get_profile_photo("employee-a")

        with patch.dict(
            os.environ,
            {
                "DATABASE_URL": "postgresql://test",
                "PROFILE_PHOTOS_DIR": self.directory.name,
            },
            clear=True,
        ):
            with self.assertRaisesRegex(
                profile.ProfilePhotoStorageConfigurationError,
                "не является точкой монтирования",
            ):
                profile.get_profile_photo("employee-a")


if __name__ == "__main__":
    unittest.main()
