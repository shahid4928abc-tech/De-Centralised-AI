"""FastAPI entry point."""
import os
from pathlib import Path
from fastapi import FastAPI, HTTPException, Header
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from .catalog import AgentRegistry
from .orchestrator import SupremeManager
from .store import Store

app=FastAPI(title="AMAE API",version="0.1.0",description="Safety-governed 55-agent orchestration foundation.")
store=Store(); manager=SupremeManager(store=store); registry=AgentRegistry()

class TaskRequest(BaseModel):
    description: str=Field(min_length=1,max_length=10000)
class ActionRequest(BaseModel):
    action: str=Field(min_length=1,max_length=100)

def authorize(authorization: str|None):
    expected=os.getenv("AMAE_API_KEY")
    if expected and authorization != f"Bearer {expected}": raise HTTPException(401,"Invalid API token")
    if not expected and os.getenv("RAILWAY_ENVIRONMENT"): raise HTTPException(503,"Set AMAE_API_KEY before exposing this service")

@app.get("/",include_in_schema=False)
def dashboard():
    return FileResponse(Path(__file__).resolve().parent.parent / "web" / "index.html")

@app.get("/health")
def health(): return {"status":"ok","service":"amae","version":"0.1.0"}

@app.get("/agents")
def agents(authorization: str|None=Header(default=None)):
    authorize(authorization)
    return {"count":len(registry.all()),"agents":[{"id":a.id,"name":a.name,"department":a.department,"description":a.description,"keywords":list(a.keywords)} for a in registry.all()]}

@app.post("/tasks")
def create_task(request:TaskRequest,authorization:str|None=Header(default=None)):
    authorize(authorization)
    try: return manager.submit(request.description)
    except ValueError as exc: raise HTTPException(400,str(exc))

@app.get("/tasks/{task_id}")
def get_task(task_id:str,authorization:str|None=Header(default=None)):
    authorize(authorization); task=store.get_task(task_id)
    if not task: raise HTTPException(404,"Task not found")
    return {"task":task,"events":store.events(task_id)}

@app.post("/policy/check")
def check_action(request:ActionRequest,authorization:str|None=Header(default=None)):
    authorize(authorization); return manager.request_action(request.action)
