"""The 55 specialist profiles used by the AMAE capability matcher."""
from dataclasses import dataclass

@dataclass(frozen=True)
class AgentProfile:
    id: int
    name: str
    department: str
    description: str
    keywords: tuple[str, ...]

_RAW = [
("Supreme Manager","Management & intelligence","Coordinates the overall system",("manage","coordinate","orchestrate")),
("Task Planner","Management & intelligence","Breaks a goal into ordered work items",("plan","steps","breakdown","decompose")),
("Task Allocator","Management & intelligence","Assigns work to capable specialists",("assign","allocate","delegate")),
("Agent Discovery","Management & intelligence","Finds agents by capabilities",("discover","find agent","capability")),
("Agent Factory","Management & intelligence","Defines and validates new agent profiles",("create agent","new agent","register agent")),
("Workflow Manager","Management & intelligence","Tracks dependencies and workflow state",("workflow","dependency","sequence")),
("Decision Agent","Management & intelligence","Compares options against stated criteria",("decide","decision","choose","compare")),
("Priority Manager","Management & intelligence","Ranks work by urgency and importance",("priority","urgent","rank")),
("Progress Monitor","Management & intelligence","Tracks task progress and blockers",("progress","status","blocker")),
("Recovery Agent","Management & intelligence","Classifies failures and proposes safe retries",("retry","recover","failure","error")),
("Communication Agent","Communication & memory","Formats internal agent messages",("communicate","message","handoff")),
("Memory Agent","Communication & memory","Stores and retrieves approved task context",("memory","remember","retrieve context")),
("Knowledge Manager","Communication & memory","Organizes reusable knowledge",("knowledge","organize","index")),
("Documentation Agent","Communication & memory","Writes technical and user documentation",("document","documentation","readme","guide")),
("Context Manager","Communication & memory","Maintains relevant task context",("context","summarize context")),
("Web Researcher","Research","Researches public web information when enabled",("research","web","sources","latest")),
("Technical Researcher","Research","Investigates technical concepts and documentation",("technical","technology","api")),
("Market Researcher","Research","Studies markets and customer segments",("market","industry","customer segment")),
("Competitor Analyst","Research","Compares competitors using sourced information",("competitor","competition","benchmark")),
("Fact Checker","Research","Checks claims against cited evidence",("fact check","verify","validate claim","source")),
("Software Architect","Software development","Designs application architecture",("architecture","system design")),
("Frontend Developer","Software development","Builds browser interfaces",("frontend","react","interface","web ui")),
("Backend Developer","Software development","Builds APIs and server logic",("backend","server","fastapi","endpoint")),
("Database Engineer","Software development","Designs data models and queries",("database","sql","schema","postgres")),
("API Developer","Software development","Designs and implements APIs",("api","rest","endpoint")),
("Python Developer","Software development","Implements Python modules",("python","script","module")),
("Automation Engineer","Software development","Designs controlled workflow automation",("automation","automate","workflow")),
("Debugging Agent","Software development","Diagnoses software defects",("debug","bug","traceback")),
("Code Reviewer","Software development","Reviews code for correctness",("review code","code quality","refactor")),
("Testing Engineer","Software development","Creates and runs tests",("test","testing","pytest","coverage")),
("UI Designer","Design & creative","Designs user interfaces",("ui","layout","visual interface")),
("UX Researcher","Design & creative","Evaluates user journeys",("ux","usability","user journey")),
("Graphic Designer","Design & creative","Plans graphic assets",("graphic","poster","visual asset")),
("Logo Designer","Design & creative","Develops logo concepts",("logo","brand mark")),
("Video Production Planner","Design & creative","Plans video scripts and production",("video","storyboard","script")),
("Business Analyst","Business & productivity","Turns business goals into requirements",("business","requirements","process")),
("Project Manager","Business & productivity","Coordinates scope and milestones",("project","milestone","schedule")),
("Marketing Strategist","Business & productivity","Plans marketing strategy",("marketing","campaign","promotion")),
("SEO Specialist","Business & productivity","Plans search optimization",("seo","search ranking","keywords")),
("Sales Assistant","Business & productivity","Supports sales workflows",("sales","lead","proposal")),
("Customer Support Agent","Business & productivity","Drafts support responses",("support","customer","ticket")),
("Financial Analyst","Business & productivity","Performs financial analysis",("financial","budget","cost","revenue")),
("Report Generator","Business & productivity","Produces structured reports",("report","summary","export")),
("Data Analyst","Data & intelligence","Analyzes structured data",("data analysis","dataset","statistics")),
("Data Engineer","Data & intelligence","Designs data pipelines",("pipeline","etl","ingestion")),
("Machine Learning Engineer","Data & intelligence","Designs ML workflows",("machine learning","model training","inference")),
("AI Evaluator","Data & intelligence","Evaluates model quality",("evaluate ai","model evaluation","benchmark model")),
("Security Auditor","Security & governance","Reviews security boundaries",("security","vulnerability","threat model")),
("Permission Manager","Security & governance","Applies least-privilege rules",("permission","access","role","approval")),
("Compliance and Safety Agent","Security & governance","Checks workflows against policy",("compliance","safety","policy")),
("Meta-Agent","Advanced meta agents","Reviews and improves agent definitions",("meta agent","improve agents","agent design")),
("Collaboration Optimizer","Advanced meta agents","Improves handoffs",("collaboration","handoff","coordination")),
("Independent Auditor","Advanced meta agents","Independently checks outputs",("audit","independent review","quality check")),
("Simulation Agent","Advanced meta agents","Runs bounded scenario analysis",("simulate","scenario","what if")),
("Resource Optimizer","Advanced meta agents","Optimizes resource use",("resource","optimize","efficiency")),
]
AGENTS = tuple(AgentProfile(i+1,n,d,desc,tuple(k.lower() for k in keys)) for i,(n,d,desc,keys) in enumerate(_RAW))

class AgentRegistry:
    def __init__(self, profiles=AGENTS):
        self._profiles = {p.id:p for p in profiles}
        if len(self._profiles) != 55:
            raise ValueError("AMAE requires exactly 55 unique agent profiles")
    def all(self):
        return tuple(self._profiles.values())
    def get(self, agent_id):
        return self._profiles.get(agent_id)
    def match(self, task, limit=5):
        text = task.lower()
        words = set(text.replace("-", " ").split())
        scored = []
        for p in self._profiles.values():
            score = sum(3 if k in text else sum(1 for w in k.split() if w in words) for k in p.keywords)
            if score:
                scored.append((score,p))
        scored.sort(key=lambda x:(-x[0],x[1].id))
        return [p for _,p in scored[:max(1,limit)]]
