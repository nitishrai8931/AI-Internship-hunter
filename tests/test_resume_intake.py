import hashlib
from uuid import uuid4

import pytest
from resume_samples import docx, pdf

from services.api.resume_storage import LocalStorage
from services.api.resume_validate import DOCX, PDF, validate
from services.api.resumes import multipart


@pytest.mark.parametrize(("media", "data"), [(PDF, pdf()), (DOCX, docx())])
def test_valid_documents(media, data):
    validate(data, media)


@pytest.mark.parametrize(("media", "data"), [
    (PDF, b"%PDF-broken"), (PDF, pdf(encrypted=True)), (PDF, pdf(101)),
    (PDF, docx()), (DOCX, pdf()), (DOCX, docx({"../escape.xml": b"<x/>"})),
    (DOCX, docx({"word/vbaProject.bin": b"test"})),
    (DOCX, docx({"word/embeddings/object.bin": b"test"})),
    (DOCX, docx({"word/_rels/document.xml.rels": b'<Relationships><Relationship TargetMode="External" Target="https://example.org"/></Relationships>'})),
    (DOCX, docx({"word/bomb.xml": b"x" * (50 * 1024 * 1024 + 1)})),
    (DOCX, docx({"word/unsafe.xml": b'<!DOCTYPE x [<!ENTITY y "z">]><x>&y;</x>'})),
])
def test_reject_unsafe(media, data):
    with pytest.raises(Exception):  # noqa: B017 - parser libraries use several exception types
        validate(data, media)


def test_private_storage(tmp_path):
    storage = LocalStorage(tmp_path)
    key = uuid4()
    digest = storage.put(key, b"synthetic")
    assert digest == hashlib.sha256(b"synthetic").digest()
    assert storage.read(key, digest) == b"synthetic"
    with pytest.raises(FileExistsError):
        storage.put(key, b"overwrite")
    with pytest.raises(TypeError):
        storage.path("../../escape")
    with pytest.raises(ValueError):
        storage.read(key, b"x" * 32)
    storage.remove_unreferenced(key)
    assert not storage.path(key).exists()


def test_multipart_limits_and_filename_is_ignored():
    body = (b'--abc\r\nContent-Disposition: form-data; name="file"; filename="../../x.pdf"\r\n'
            b'Content-Type: application/pdf\r\n\r\n' + pdf() + b'\r\n--abc--\r\n')
    data, media = multipart("multipart/form-data; boundary=abc", body)
    assert media == PDF and data.startswith(b"%PDF-")
    with pytest.raises(ValueError):
        multipart("multipart/form-data; boundary=abc", body[:-10])
    with pytest.raises(ValueError):
        multipart("application/pdf", body)

def test_failed_upload_cleanup_and_uncertain_commit(tmp_path, monkeypatch):
    from fastapi import HTTPException
    from sqlalchemy.exc import SQLAlchemyError

    from services.api import resumes

    storage = LocalStorage(tmp_path)
    monkeypatch.setattr(resumes, "LocalStorage", lambda: storage)
    monkeypatch.setattr(resumes, "validate_isolated", lambda *_: True)

    class Connection:
        def __init__(self, outcome):
            self.outcome = outcome

        def scalar(self, *_):
            if isinstance(self.outcome, Exception):
                raise self.outcome
            return self.outcome

    with pytest.raises(HTTPException) as rejected:
        resumes.persist(Connection("quota"), uuid4(), b"synthetic", PDF)
    assert rejected.value.status_code == 409
    assert not list(tmp_path.iterdir())
    # A lost database connection can leave commit outcome uncertain. Preserve
    # the private object for reconciliation instead of deleting a live object.
    with pytest.raises(SQLAlchemyError):
        resumes.persist(Connection(SQLAlchemyError()), uuid4(), b"synthetic", PDF)
    assert len(list(tmp_path.iterdir())) == 1

    def unavailable(*_):
        raise OSError("Synthetic storage outage")

    monkeypatch.setattr(storage, "put", unavailable)
    with pytest.raises(HTTPException) as failed:
        resumes.persist(Connection("created"), uuid4(), b"synthetic", PDF)
    assert failed.value.status_code == 503

def test_reconcile_only_old_unreferenced_objects(tmp_path):
    import os
    import time

    from services.api.resume_reconcile import MIN_AGE, reconcile

    storage = LocalStorage(tmp_path)
    old, referenced, recent = uuid4(), uuid4(), uuid4()
    for key in (old, referenced, recent):
        storage.put(key, b"synthetic")
    stamp = time.time() - MIN_AGE - 100
    for key in (old, referenced):
        os.utime(storage.path(key), (stamp, stamp))
    exists = lambda key: key == referenced
    assert reconcile(tmp_path, exists) == 1
    assert storage.path(old).exists()
    assert reconcile(tmp_path, exists, apply=True) == 1
    assert not storage.path(old).exists()
    assert storage.path(referenced).exists() and storage.path(recent).exists()
