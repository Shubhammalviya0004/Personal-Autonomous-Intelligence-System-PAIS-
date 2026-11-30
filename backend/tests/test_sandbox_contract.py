import io
import tarfile
import pytest
from app.sandbox.runner import Sandbox


def test_source_archive_has_only_explicit_members_and_nonroot_owner():
    data = Sandbox._source_archive({"main.py": "print(1)", "data.csv": b"a,b\n1,2"})
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        assert {m.name for m in archive.getmembers()} == {"main.py", "data.csv"}
        assert all(m.uid == 65534 and m.gid == 65534 and m.mode == 0o600 for m in archive.getmembers())


def test_artifact_archive_traversal_is_rejected(tmp_path):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as archive:
        member = tarfile.TarInfo("artifacts/../escape.png")
        member.size = 3
        archive.addfile(member, io.BytesIO(b"bad"))

    class Container:
        def get_archive(self, path):
            return iter([data.getvalue()]), {}

    with pytest.raises(ValueError):
        Sandbox._artifacts(Container(), tmp_path / "safe")
    assert not (tmp_path / "escape.png").exists()
