from io import BytesIO

from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, override_settings
from django.test import RequestFactory
from django.http import HttpResponse
from PIL import Image

from .scanners import ScanVerdict, scan_upload
from .services import validate_and_scan
from .storage import PrivateFileSystemStorage
from .middleware import MediaRequestSizeMiddleware
from .validators import inspect_image, inspect_pdf


def infected_scanner(upload):
    return ScanVerdict.INFECTED


def unavailable_scanner(upload):
    return ScanVerdict.ERROR


class MediaValidationTest(SimpleTestCase):
    def image_upload(self, *, name="camera-name.png", content_type="image/png", size=(2, 2)):
        output = BytesIO()
        Image.new("RGB", size, "white").save(output, format="PNG")
        return SimpleUploadedFile(name, output.getvalue(), content_type=content_type)

    def test_decoded_image_is_accepted_and_name_is_normalized(self):
        upload = self.image_upload()
        validate_and_scan(upload, inspect_image)
        self.assertEqual(upload.name, "upload.png")

    def test_private_filesystem_storage_has_no_public_url(self):
        storage = PrivateFileSystemStorage(location="private-test")
        with self.assertRaises(ValueError):
            storage.url("identity/opaque.png")

    @override_settings(MEDIA_MAX_REQUEST_BYTES=100)
    def test_declared_oversized_body_is_rejected_before_parsing(self):
        request = RequestFactory().post(
            "/api/v2/artists/me/portfolio/media/",
            data=b"x" * 101,
            content_type="application/octet-stream",
        )
        response = MediaRequestSizeMiddleware(lambda request: HttpResponse())(request)
        self.assertEqual(response.status_code, 413)

    def test_mime_spoof_and_invalid_pdf_are_rejected(self):
        with self.assertRaises(ValidationError):
            inspect_image(self.image_upload(content_type="image/jpeg"))
        invalid_pdf = SimpleUploadedFile(
            "invoice.pdf", b"%PDF-1.7\nno trailer", content_type="application/pdf"
        )
        with self.assertRaises(ValidationError):
            inspect_pdf(invalid_pdf)

    @override_settings(MEDIA_MAX_IMAGE_PIXELS=1)
    def test_excessive_image_dimensions_are_rejected(self):
        with self.assertRaises(ValidationError):
            inspect_image(self.image_upload(size=(2, 2)))

    @override_settings(MEDIA_MALWARE_SCANNER="media_security.tests.infected_scanner")
    def test_infected_upload_is_rejected(self):
        with self.assertRaises(ValidationError):
            scan_upload(self.image_upload())

    @override_settings(MEDIA_MALWARE_SCANNER="media_security.tests.unavailable_scanner")
    def test_scanner_failure_is_fail_closed(self):
        with self.assertRaises(ValidationError):
            scan_upload(self.image_upload())
