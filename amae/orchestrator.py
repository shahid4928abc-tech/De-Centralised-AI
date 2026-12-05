"""Supreme Manager and deterministic baseline runner."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from uuid import uuid4
from .catalog import AgentRegistry
from .store import Store
from .policy import evaluate_action

class SupremeManager:
    def __init__(self,store=None,registry=None,max_workers=4):
        self.store=store or Store(); self.registry=registry or AgentRegistry()
        self.max_workers=max(1,min(max_workers,8))
    def submit(self,description):
        if not description or not description.strip(): raise ValueError("Task description cannot be empty")
        task_id=str(uuid4()); self.store.create_task(task_id,description.strip())
        self.store.update_task(task_id,"running"); self.store.add_event(task_id,"planner.started",{})
        agents=self.registry.match(description,limit=4)
        if not agents: agents=[self.registry.get(1),self.registry.get(2)]
        results=[]
        with ThreadPoolExecutor(max_workers=min(self.max_workers,len(agents))) as pool:
            futures={pool.submit(self._run_specialist,a,description):a for a in agents}
            for future in as_completed(futures):
                agent=futures[future]
                try:
                    result=future.result(); results.append(result); self.store.add_event(task_id,"agent.completed",result)
                except Exception as exc:
                    item={"agent_id":agent.id,"agent":agent.name,"error":str(exc)}
                    results.append(item); self.store.add_event(task_id,"agent.failed",item)
        results.sort(key=lambda x:x["agent_id"])
        output={"task_id":task_id,"summary":f"AMAE selected {len(agents)} specialist agent(s).",
                "selected_agents":[{"id":a.id,"name":a.name,"department":a.department} for a in agents],
                "agent_results":results,"approval_boundary":"Consequential external actions pause for human approval."}
        self.store.update_task(task_id,"completed",output); self.store.add_event(task_id,"task.completed",{"agent_count":len(agents)})
        return output
    def _run_specialist(self,agent,task):
        return {"agent_id":agent.id,"agent":agent.name,"department":agent.department,"task":task,
                "status":"completed","deliverable":f"{agent.name} prepared a specialist work outline.",
                "next_step":"Connect an approved model or domain tool for full specialist execution."}
    def request_action(self,action):
        d=evaluate_action(action)
        return {"action":action,"allowed":d.allowed,"requires_approval":d.requires_approval,"reason":d.reason}
