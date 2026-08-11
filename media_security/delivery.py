import mimetypes

from django.http import FileResponse, Http404


def secure_file_response(field_file, *, filename, inline=False, content_type=None):
    if not field_file:
        raise Http404
    try:
        stream = field_file.open("rb")
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise Http404 from exc
    response = FileResponse(
        stream,
        as_attachment=not inline,
        filename=filename,
        content_type=content_type or mimetypes.guess_type(field_file.name)[0] or "application/octet-stream",
    )
    response["Cache-Control"] = "private, no-store"
    response["Pragma"] = "no-cache"
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return response
