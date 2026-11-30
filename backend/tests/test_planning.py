import json
import pytest
from sqlalchemy import select
from app.database.models import TaskStep
from app.orchestrator.plans import TaskPlan
from app.orchestrator.executor import PlanExecutor
from app.core.security import digest


def test_plan_rejects_cycles_and_privilege_escalation():
    with pytest.raises(ValueError):
        TaskPlan(
            task_id="task",
            objective="test",
            subtasks=[
                {
                    "id": "one",
                    "objective": "test",
                    "agent": "research",
                    "dependencies": ["one"],
                    "success_criteria": "test",
                }
            ],
        )
    with pytest.raises(ValueError):
        TaskPlan(
            task_id="task",
            objective="test",
            subtasks=[
                {
                    "id": "one",
                    "objective": "test",
                    "agent": "conversation",
                    "tools": ["file_write"],
                    "success_criteria": "test",
                }
            ],
        )


@pytest.mark.asyncio
async def test_parallel_analysis_tracks_step_outcomes(client, account, app, provider):
    _, user_id = account
    task, _ = app.state.manager.create(user_id, "Compare two strategies", "parallel-plan-fixture")
    with app.state.db.session() as session:
        first = TaskStep(
            user_id=user_id,
            task_id=task.id,
            objective="Analyze first approach",
            agent="reviewer",
            success_criteria="State limitations",
            token_budget=5000,
        )
        second = TaskStep(
            user_id=user_id,
            task_id=task.id,
            objective="Analyze second approach",
            agent="reviewer",
            success_criteria="State limitations",
            token_budget=5000,
        )
        session.add_all([first, second])
    reply = {
        "role": "assistant",
        "content": json.dumps(
            {
                "summary": "Fixture analysis",
                "evidence_ids": [],
                "limitations": ["No execution"],
                "success": True,
            }
        ),
    }
    provider.responses = [reply, reply]
    events = []

    async def emit(name, data):
        events.append((name, data))

    result = await PlanExecutor(app.state.db, app.state.llm).execute(user_id, task.id, emit)
    assert result["status"] == "completed" and len(result["outputs"]) == 2
    assert all(not call["tools"] for call in provider.calls)
    with app.state.db.session() as session:
        assert all(s.status == "completed" and s.attempts == 1 for s in session.scalars(select(TaskStep)))


def test_native_git_checkpoint_and_confined_rollback(client, account, app):
    from app.development.git import Git

    headers, user_id = account
    project = client.post("/api/projects", headers=headers, json={"name": "Git project"}).json()
    task, _ = app.state.manager.create(
        user_id, "Git validation", "git-fixture-task", project_id=project["id"]
    )
    workspace = app.state.workspace
    workspace.write(user_id, task.id, project["id"], "main.py", "print(1)\n", digest(""))
    git = Git(workspace)
    assert git.mutate(user_id, project["id"], "initialize")["initialized"]
    git.mutate(user_id, project["id"], "checkpoint")
    git.mutate(user_id, project["id"], "branch", "pais/test")
    assert "pais/test" in git.status(user_id, project["id"])["status"]
    with pytest.raises(ValueError):
        git.mutate(user_id, project["id"], "branch", "--bad-option")
    with pytest.raises(ValueError):
        workspace.write(user_id, task.id, project["id"], "main.py", "unexpected", digest("stale"))
