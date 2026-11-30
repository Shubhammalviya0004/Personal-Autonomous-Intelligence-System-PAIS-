"""Opt-in tests execute real containers; never substitute fake experimental outputs."""

import asyncio
import json
import os
from uuid import uuid4
import pytest
from app.sandbox.runner import Sandbox

pytestmark = pytest.mark.skipif(
    os.environ.get("PAIS_TEST_DOCKER") != "1", reason="Set PAIS_TEST_DOCKER=1 and build pais-sandbox:local"
)


@pytest.mark.asyncio
async def test_real_sorting_benchmark_artifacts_and_cleanup(settings, tmp_path):
    code = """import json,random,time,statistics,sys,platform
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
seed=42
random.seed(seed)
values=[random.randint(0,100000) for _ in range(700)]
def insertion_sort(data):
    data=list(data)
    for i in range(1,len(data)):
        value=data[i];j=i-1
        while j>=0 and data[j]>value:
            data[j+1]=data[j];j-=1
        data[j+1]=value
    return data
measurements={}
for name,algorithm in [('builtin_sorted',sorted),('insertion_sort',insertion_sort)]:
    times=[]
    for _ in range(5):
        start=time.perf_counter();result=algorithm(values);times.append(time.perf_counter()-start)
        assert result==sorted(values)
    measurements[name]={'seconds':times,'median_seconds':statistics.median(times),'correct':True}
plt.bar(list(measurements),[v['median_seconds'] for v in measurements.values()])
plt.ylabel('Median seconds (5 runs, 700 integers)');plt.tight_layout();plt.savefig('artifacts/sorting.png')
report={'seed':seed,'python':sys.version,'platform':platform.platform(),'matplotlib':matplotlib.__version__,'measurements':measurements,'limitation':'One seeded input and container; not a general benchmark.'}
open('artifacts/results.json','w').write(json.dumps(report))
print(json.dumps(report))
"""
    sandbox = Sandbox(settings)
    job_id = "test-" + str(uuid4())
    result = await sandbox.run(job_id, {"main.py": code}, artifact_dir=tmp_path / "artifacts")
    assert result.exit_code == 0, result.stderr
    assert result.status == "completed"
    actual = json.loads(result.stdout)
    assert actual["seed"] == 42
    assert all(v["correct"] and v["median_seconds"] > 0 for v in actual["measurements"].values())
    assert {a["name"] for a in result.artifacts} == {"sorting.png", "results.json"}
    assert (tmp_path / "artifacts" / "sorting.png").read_bytes().startswith(b"\x89PNG")
    assert not sandbox.active
    import docker

    client = docker.from_env()
    assert not client.containers.list(all=True, filters={"label": "pais.job=" + job_id})
    assert not client.volumes.list(filters={"label": "pais.job=" + job_id})
    client.close()


@pytest.mark.asyncio
async def test_nonroot_network_root_credentials_and_timeout(settings):
    sandbox = Sandbox(settings)
    code = """import os,json,socket
result={'uid':os.getuid(),'docker_socket':os.path.exists('/var/run/docker.sock'),'key_present':bool(os.getenv('PAIS_DEEPSEEK_API_KEY'))}
try: open('/forbidden','w').write('x'); result['root_readonly']=False
except OSError: result['root_readonly']=True
try:
    sock=socket.socket();sock.settimeout(1);sock.connect(('1.1.1.1',80));result['network_blocked']=False
except OSError: result['network_blocked']=True
print(json.dumps(result))
"""
    result = await sandbox.run("isolation-" + str(uuid4()), {"main.py": code})
    assert result.exit_code == 0, result.stderr
    measured = json.loads(result.stdout)
    assert measured == {
        "uid": 65534,
        "docker_socket": False,
        "key_present": False,
        "root_readonly": True,
        "network_blocked": True,
    }
    settings.sandbox_timeout_seconds = 2
    result = await sandbox.run(
        "timeout-" + str(uuid4()), {"main.py": "import time;print('ready',flush=True);time.sleep(20)"}
    )
    assert result.status == "timeout" and result.exit_code == 124
    assert "ready" in result.stdout
    assert not sandbox.active


@pytest.mark.asyncio
async def test_container_cancellation_and_output_limits(settings):
    sandbox = Sandbox(settings)
    job_id = "cancel-" + str(uuid4())
    handle = asyncio.create_task(sandbox.run(job_id, {"main.py": "import time;time.sleep(30)"}))
    for _ in range(50):
        if job_id in sandbox.active:
            break
        await asyncio.sleep(0.1)
    assert job_id in sandbox.active
    handle.cancel()
    with pytest.raises(asyncio.CancelledError):
        await handle
    assert not sandbox.active
    result = await sandbox.run("output-" + str(uuid4()), {"main.py": 'print("x"*1000000)'})
    assert result.status == "output_limit" and len(result.stdout) <= 65536


@pytest.mark.asyncio
async def test_functional_fastapi_crud_in_sandbox(settings):
    files = {
        "main.py": """from fastapi import FastAPI,HTTPException
from pydantic import BaseModel
app=FastAPI()
items={}
class Item(BaseModel):
    name:str
@app.post('/items',status_code=201)
def create(item:Item):
    identifier=len(items)+1;items[identifier]=item;return {'id':identifier,**item.model_dump()}
@app.get('/items/{identifier}')
def read(identifier:int):
    if identifier not in items:raise HTTPException(404,'Missing item')
    return items[identifier]
@app.delete('/items/{identifier}',status_code=204)
def remove(identifier:int):
    if identifier not in items:raise HTTPException(404,'Missing item')
    del items[identifier]
""",
        "test_main.py": """from fastapi.testclient import TestClient
from main import app
def test_crud():
    client=TestClient(app)
    created=client.post('/items',json={'name':'real test'})
    assert created.status_code==201
    identifier=created.json()['id']
    assert client.get(f'/items/{identifier}').json()['name']=='real test'
    assert client.delete(f'/items/{identifier}').status_code==204
    assert client.get(f'/items/{identifier}').status_code==404
""",
    }
    result = await Sandbox(settings).run("crud-" + str(uuid4()), files, test=True)
    assert result.exit_code == 0, result.stderr + result.stdout
    assert "1 passed" in result.stdout


def test_pdf_upload_is_parsed_only_in_container(client, account):
    import pymupdf as fitz

    headers, _ = account
    document = fitz.open()
    page = document.new_page()
    page.insert_text((72, 72), "PDF source evidence for retrieval testing.")
    data = document.tobytes()
    document.close()
    response = client.post(
        "/api/uploads", headers=headers, files={"file": ("evidence.pdf", data, "application/pdf")}
    )
    assert response.status_code == 201, response.text
    memories = client.get("/api/memories", headers=headers).json()
    assert any("PDF source evidence" in m["content"] and "Page 1:" in m["content"] for m in memories)
    assert all(m["verification_status"] == "pending_confirmation" for m in memories)
