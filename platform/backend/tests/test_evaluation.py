from app.services.evaluation import compute_metrics, estimate_cost_usd, estimate_tokens


def test_metrics_on_known_strings():
    m = compute_metrics(
        question="What do cats do?",
        answer="Cats sleep all day.",
        context="Cats are small furry animals that sleep all day.",
        reference_answer="Cats sleep all day.")
    assert m["method"] == "deterministic-offline"
    assert m["faithfulness"] == 1.0
    assert 0 < m["answer_relevancy"] <= 1
    assert m["context_precision"] == 1.0
    assert m["context_recall"] == 1.0


def test_no_reference_gives_none_precision_recall():
    m = compute_metrics("q?", "Cats sleep.", "Cats sleep all day.")
    assert m["context_precision"] is None and m["context_recall"] is None


def test_unfaithful_answer_scores_low():
    m = compute_metrics("What do cats do?", "Zebras live on Mars.",
                        "Cats are small furry animals that sleep all day.")
    assert m["faithfulness"] == 0.0


def test_token_and_cost_estimates():
    assert estimate_tokens("abcd" * 10) == 10
    assert estimate_cost_usd(1000, 1000) > 0


def test_eval_run_via_api(client, user_token, workspace):
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/evaluations/datasets",
                    json={"name": "DS", "workspace_id": workspace["id"]}, headers={"Authorization": f"Bearer {user_token}"})
    ds = r.json()
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/evaluations/datasets/{ds['id']}/questions",
                    json={"question": "What do cats do?", "reference_answer": "Cats sleep all day."},
                    headers={"Authorization": f"Bearer {user_token}"})
    assert r.status_code == 201, r.text
    r = client.post(f"/api/v1/workspaces/{workspace['id']}/evaluations/runs",
                    json={"dataset_id": ds["id"], "config": {}}, headers={"Authorization": f"Bearer {user_token}"})
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "completed"
    r = client.get(f"/api/v1/workspaces/{workspace['id']}/evaluations/runs/{run['id']}/results",
                   headers={"Authorization": f"Bearer {user_token}"})
    assert r.status_code == 200 and len(r.json()) == 1
    assert 0 <= r.json()[0]["faithfulness"] <= 1
