from uuid import uuid4

from django.core.files.base import ContentFile
from django.core.files.storage import Storage
from vercel.blob.sync import BlobNotFoundError, delete_blob, get_blob, head_blob, put_blob


class PrivateBlobStorage(Storage):
    """Private PDFs are served only by the owner-checked book_pdf view."""

    def get_available_name(self, name, max_length=None):
        # Keep user filenames out of Blob URLs. put_blob also rejects overwrites.
        return f'books/{uuid4().hex}.pdf'

    def _save(self, name, content):
        content.seek(0)
        result = put_blob(name, content.read(), access='private', content_type='application/pdf')
        return result.pathname

    def _open(self, name, mode='rb'):
        if mode != 'rb':
            raise ValueError('Open stored PDFs in binary read mode.')
        try:
            return ContentFile(get_blob(name, access='private').body, name=name)
        except BlobNotFoundError as exc:
            raise FileNotFoundError(name) from exc

    def exists(self, name):
        try:
            head_blob(name)
        except BlobNotFoundError:
            return False
        return True

    def size(self, name):
        return head_blob(name).size

    def url(self, name):
        # Admin file widgets check this property. Never expose a direct URL.
        return None

    def delete(self, name):
        if name:
            delete_blob(name)
