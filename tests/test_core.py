from amae.catalog import AgentRegistry
from amae.orchestrator import SupremeManager
from amae.policy import evaluate_action
from amae.store import Store

def test_registry_has_55_unique_agents():
    r=AgentRegistry(); assert len(r.all())==55; assert len({a.id for a in r.all()})==55

def test_match_finds_python_specialist():
    assert any(a.name=="Python Developer" for a in AgentRegistry().match("Write a Python script",4))

def test_sensitive_action_requires_approval():
    d=evaluate_action("send_email"); assert d.requires_approval and not d.allowed

def test_unrestricted_shell_is_blocked():
    assert not evaluate_action("shell:rm -rf /").allowed

def test_task_runs_and_persists():
    s=Store(":memory:"); result=SupremeManager(store=s).submit("Review Python code and write tests")
    assert s.get_task(result["task_id"])["status"]=="completed"
    assert result["selected_agents"] and s.events(result["task_id"])
