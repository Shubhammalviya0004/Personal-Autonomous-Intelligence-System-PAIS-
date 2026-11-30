def test_feedback_is_owned_evidence_and_applies_no_system_change(client, account, app):
    headers, user_id = account
    task, _ = app.state.manager.create(user_id, "Review a retrieval approach", "feedback-test-key")
    with app.state.db.session() as session:
        from app.database.models import Task

        session.get(Task, task.id).status = "completed"
    response = client.post(
        "/api/tasks/" + task.id + "/feedback",
        headers=headers,
        json={
            "success": True,
            "lesson": "For retrieval work, inspect provenance before reusing conclusions.",
            "proposed_change": "Evaluate source coverage in a future regression suite.",
        },
    )
    assert response.status_code == 200, response.text
    data = response.json()
    assert not data["system_changes_applied"]
    assert data["memory"]["source_type"] == "user_feedback"
    assert data["memory"]["source_id"] == data["reflection_id"]
    assert "User-reported" in data["memory"]["content"]
    assert app.state.memory.search(user_id, "retrieval provenance")[0]["id"] == data["memory"]["id"]


def test_feedback_cannot_complete_an_active_task(client, account, app):
    headers, user_id = account
    task, _ = app.state.manager.create(user_id, "An active task", "feedback-active-key")
    assert (
        client.post(
            "/api/tasks/" + task.id + "/feedback",
            headers=headers,
            json={"success": True, "lesson": "Premature claim"},
        ).status_code
        == 409
    )
