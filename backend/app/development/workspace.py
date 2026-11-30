import difflib
import os
from pathlib import Path
from app.core.security import confined, digest, contains_secret
from app.database.models import DevelopmentChange


class Workspace:
    """Each user/project receives a server-owned directory. No arbitrary host path registration."""

    def __init__(self, db, root):
        self.db, self.root = db, root

    def project_root(self, user_id, project_id):
        # IDs come from owned database records, never raw tool-generated directory names.
        root = self.root / user_id / project_id
        if not root.resolve().is_relative_to(self.root.resolve()) or root.is_symlink():
            raise ValueError("Project root escapes approved workspace")
        root.mkdir(parents=True, exist_ok=True)
        return root

    def list_files(self, user_id, project_id):
        root = self.project_root(user_id, project_id)
        files = []
        for directory, folders, names in os.walk(root, followlinks=False):
            folders[:] = [
                n
                for n in folders
                if n not in {".git", "node_modules", ".venv"} and not Path(directory, n).is_symlink()
            ]
            for name in names:
                relative = Path(directory, name).relative_to(root).as_posix()
                try:
                    path = confined(root, relative)
                except ValueError:
                    continue
                files.append({"path": relative, "size": path.stat().st_size})
                if len(files) >= 500:
                    return files
        return files

    def read(self, user_id, project_id, path):
        target = confined(self.project_root(user_id, project_id), path)
        if not target.is_file():
            raise ValueError("File does not exist")
        if target.stat().st_size > 100000:
            raise ValueError("File exceeds read limit")
        content = target.read_text(encoding="utf-8")
        if contains_secret(content):
            raise ValueError("File contains possible secrets; access denied")
        return content

    def write(self, user_id, task_id, project_id, path, content, expected_hash):
        if contains_secret(content):
            raise ValueError("Generated file contains a possible secret")
        root = self.project_root(user_id, project_id)
        target = confined(root, path)
        before = self.read(user_id, project_id, path) if target.exists() else ""
        if digest(before) != expected_hash:
            raise ValueError("File changed since approval; inspect and propose again")
        diff = "".join(
            difflib.unified_diff(
                before.splitlines(keepends=True),
                content.splitlines(keepends=True),
                fromfile=path,
                tofile=path,
            )
        )
        with self.db.session() as session:
            record = DevelopmentChange(
                user_id=user_id,
                task_id=task_id,
                project_id=project_id,
                path=path,
                before_hash=expected_hash,
                before_content=before,
                after_content=content,
                diff=diff,
            )
            session.add(record)
            session.flush()
            # Trace is committed before modifying the approved workspace. Recovery can inspect intended changes.
            change_id = record.id
        target.parent.mkdir(parents=True, exist_ok=True)
        target = confined(root, path)
        temporary = target.with_name(target.name + ".pais-tmp")
        if temporary.exists():
            raise ValueError("Temporary file already exists")
        with temporary.open("x", encoding="utf-8", newline="") as stream:
            stream.write(content)
        os.replace(temporary, target)
        return {"path": path, "change_id": change_id, "diff": diff}

    def diff(self, user_id, project_id):
        from sqlalchemy import select

        with self.db.session() as session:
            records = session.scalars(
                select(DevelopmentChange)
                .where(DevelopmentChange.user_id == user_id, DevelopmentChange.project_id == project_id)
                .order_by(DevelopmentChange.created_at)
            ).all()
            return [{"id": r.id, "path": r.path, "diff": r.diff} for r in records]

    def source_snapshot(self, user_id, project_id):
        result = {}
        for file in self.list_files(user_id, project_id):
            if Path(file["path"]).suffix in {".py", ".toml", ".json", ".txt", ".cfg", ".ini", ".md"}:
                result[file["path"]] = self.read(user_id, project_id, file["path"])
        return result
