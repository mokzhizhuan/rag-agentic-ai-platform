"""Bound compressed Office uploads before document parsing."""
from io import BytesIO
from zipfile import ZipFile


def validate_office_archive(payload):
    with ZipFile(BytesIO(payload)) as archive:
        entries = archive.infolist()
        if not 1 <= len(entries) <= 2000:
            raise ValueError('Office archive member limit exceeded.')
        names = set()
        total = 0
        for entry in entries:
            name = entry.filename
            if (not name or name in names or name.startswith('/') or '\\' in name
                    or '..' in name.split('/') or entry.flag_bits & 1):
                raise ValueError('Unsafe Office archive member.')
            names.add(name)
            total += entry.file_size
            if entry.file_size > 32 * 1024 * 1024 or total > 100 * 1024 * 1024:
                raise ValueError('Office archive expansion exceeds bounds.')
        if '[Content_Types].xml' not in names:
            raise ValueError('Invalid Office archive.')
