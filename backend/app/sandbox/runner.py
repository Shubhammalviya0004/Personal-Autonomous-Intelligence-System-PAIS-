"""Untrusted code runs only in disposable, networkless containers, without host mounts."""

import asyncio
import io
import tarfile
import time
from uuid import uuid4
from pathlib import Path
from dataclasses import dataclass, field


@dataclass
class SandboxResult:
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    status: str
    artifacts: list[dict] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)


class Sandbox:
    def __init__(self, settings):
        self.settings = settings
        self.active = {}
        self._slots = asyncio.Semaphore(2)

    async def run(
        self, job_id, files: dict[str, str | bytes], *, test=False, artifact_dir: Path | None = None
    ):
        async with self._slots:
            return await self._run(job_id, files, test=test, artifact_dir=artifact_dir)

    async def _run(
        self, job_id, files: dict[str, str | bytes], *, test=False, artifact_dir: Path | None = None
    ):
        import docker
        from app.core.security import confined

        if (
            len(files) > 40
            or sum(len(v.encode() if isinstance(v, str) else v) for v in files.values()) > 500_000
        ):
            raise ValueError("Sandbox source size limit exceeded")
        for name in files:
            confined(Path("/work"), name)
        command = (
            ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider"] if test else ["python", "main.py"]
        )
        # Source enters via a bounded archive, avoiding OS command-argument limits.
        bootstrap = (
            "import pathlib,subprocess,sys,os,resource; "
            "resource.setrlimit(resource.RLIMIT_FSIZE,(67108864,67108864)); "
            "pathlib.Path('artifacts').mkdir(exist_ok=True); "
            f"sys.exit(subprocess.call({command!r},env={{**os.environ,'PYTHONHASHSEED':'42','MPLBACKEND':'Agg','HOME':'/tmp'}}))"
        )
        client = await asyncio.to_thread(docker.from_env, timeout=15)
        resource_name = "pais-job-" + uuid4().hex
        container = None
        volume = None
        collection_task = None
        started = time.monotonic()
        try:
            volume_creation = asyncio.create_task(
                asyncio.to_thread(client.volumes.create, name=resource_name, labels={"pais.job": job_id})
            )
            try:
                volume = await asyncio.shield(volume_creation)
            except asyncio.CancelledError:
                volume = await asyncio.shield(volume_creation)
                raise
            creation = asyncio.create_task(
                asyncio.to_thread(
                    client.containers.create,
                    self.settings.sandbox_image,
                    ["python", "-I", "-c", bootstrap],
                    user="65534:65534",
                    working_dir="/work",
                    network_disabled=True,
                    read_only=True,
                    cap_drop=["ALL"],
                    security_opt=["no-new-privileges:true"],
                    mem_limit="512m",
                    memswap_limit="512m",
                    nano_cpus=1_000_000_000,
                    pids_limit=64,
                    tmpfs={"/tmp": "rw,noexec,nosuid,nodev,size=64m,mode=1777"},
                    volumes={volume.name: {"bind": "/work", "mode": "rw"}},
                    detach=True,
                    stdin_open=False,
                    environment={"OMP_NUM_THREADS": "1", "OPENBLAS_NUM_THREADS": "1"},
                    log_config=docker.types.LogConfig(
                        type="json-file", config={"max-size": "128k", "max-file": "1"}
                    ),
                    labels={"pais.job": job_id},
                    name=resource_name,
                )
            )
            try:
                container = await asyncio.shield(creation)
            except asyncio.CancelledError:
                container = await asyncio.shield(creation)
                raise
            self.active[job_id] = container
            await asyncio.to_thread(container.put_archive, "/work", self._source_archive(files))
            await asyncio.to_thread(container.start)

            def kill_if_running():
                try:
                    container.kill()
                except docker.errors.APIError as error:
                    if error.status_code not in {404, 409}:
                        raise

            def collect():
                stdout, stderr, total = [], [], 0
                exceeded = False
                for out, err in container.attach(stream=True, logs=True, demux=True):
                    for data, dest in [(out, stdout), (err, stderr)]:
                        if data:
                            remaining = max(0, 65536 - total)
                            dest.append(data[:remaining])
                            total += len(data)
                    if total > 65536:
                        exceeded = True
                        kill_if_running()
                        break
                result = container.wait(timeout=5)
                return (
                    b"".join(stdout).decode(errors="replace"),
                    b"".join(stderr).decode(errors="replace"),
                    result["StatusCode"],
                    exceeded,
                )

            try:
                collection_task = asyncio.create_task(asyncio.to_thread(collect))
                stdout, stderr, exit_code, exceeded = await asyncio.wait_for(
                    asyncio.shield(collection_task), timeout=self.settings.sandbox_timeout_seconds
                )
                status = "output_limit" if exceeded else ("completed" if exit_code == 0 else "failed")
            except TimeoutError:
                await asyncio.to_thread(kill_if_running)
                try:
                    stdout, stderr, _, _ = await asyncio.wait_for(asyncio.shield(collection_task), timeout=6)
                except Exception:
                    stdout, stderr = "", ""
                stderr = (stderr + "\nExecution timed out")[-65536:]
                exit_code, status = 124, "timeout"
            artifacts = []
            if artifact_dir and status == "completed":
                artifacts = await asyncio.to_thread(self._artifacts, container, artifact_dir)
            return SandboxResult(
                stdout, stderr, exit_code, int((time.monotonic() - started) * 1000), status, artifacts
            )
        except asyncio.CancelledError:
            if container:
                try:
                    await asyncio.shield(asyncio.to_thread(container.kill))
                except Exception:
                    pass
            raise
        finally:
            self.active.pop(job_id, None)
            # A daemon response can time out after creating a resource. Recover only this run's unique names.
            if container is None:
                try:
                    container = await asyncio.shield(asyncio.to_thread(client.containers.get, resource_name))
                except Exception:
                    pass
            if volume is None:
                try:
                    volume = await asyncio.shield(asyncio.to_thread(client.volumes.get, resource_name))
                except Exception:
                    pass
            if container:
                try:
                    await asyncio.shield(asyncio.to_thread(container.remove, force=True))
                except Exception:
                    pass
            if volume:
                try:
                    await asyncio.shield(asyncio.to_thread(volume.remove, force=True))
                except Exception:
                    pass
            if collection_task:
                try:
                    await asyncio.wait_for(asyncio.shield(collection_task), timeout=6)
                except BaseException:
                    pass
            client.close()

    @staticmethod
    def _source_archive(files):
        output = io.BytesIO()
        with tarfile.open(fileobj=output, mode="w") as archive:
            for name, content in files.items():
                data = content.encode() if isinstance(content, str) else content
                member = tarfile.TarInfo(name)
                member.size, member.uid, member.gid, member.mode = len(data), 65534, 65534, 0o600
                archive.addfile(member, io.BytesIO(data))
        return output.getvalue()

    @staticmethod
    def _artifacts(container, output):
        from app.core.security import confined

        output.mkdir(parents=True, exist_ok=True)
        stream, _ = container.get_archive("/work/artifacts")
        chunks, total = [], 0
        for chunk in stream:
            total += len(chunk)
            if total > 8_000_000:
                raise ValueError("Artifact archive exceeds limit")
            chunks.append(chunk)
        artifacts = []
        with tarfile.open(fileobj=io.BytesIO(b"".join(chunks))) as archive:
            for member in archive.getmembers():
                if not member.isfile() or member.size > 2_000_000 or len(artifacts) >= 20:
                    continue
                name = member.name.removeprefix("artifacts/")
                if Path(name).suffix.lower() not in {".png", ".json", ".csv", ".txt"}:
                    continue
                target = confined(output, name)
                source = archive.extractfile(member)
                if source:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(source.read(2_000_001))
                    artifacts.append({"name": name, "size": member.size})
        return artifacts
