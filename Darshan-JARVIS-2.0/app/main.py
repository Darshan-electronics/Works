import asyncio
import json
import os
import time
from pathlib import Path
from fastapi import FastAPI, Header, HTTPException, WebSocket, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from .config import ROOT, WORKSPACE, get_access_token, get_web_research_enabled, get_searxng_url, get_searxng_urls
from .ai import answer, learn_from_research
from .knowledge import init_knowledge, remember, search_knowledge
from .memory import add_memory, search_memories, audit
from .services.web_research import search_web
from .services.work_engine import create_project
from .services.self_modification import create_proposal, get_proposal, apply_proposal, list_pending
from .services.trading_engine import TradingEngine
from .services.quantum_engine import service_status as quantum_status, analyze_algorithm, quantum_vlsi_plan, bell_state
from .services.trading_analysis import load_csv, run_paper_cycle, daily_report, technical_snapshot, walk_forward_sma, paper_signal, fetch_csv_url, normalize_ohlcv, backtest_sma_cross, compare_strategies
from .services.trading_engine import TradingEngine
from .services.quantum_engine import service_status as quantum_status, analyze_algorithm, quantum_vlsi_plan, bell_state
from .services.trading_engine import TradingEngine
from .services.quantum_engine import available_backends, bell_state, analyze_algorithm, quantum_vlsi_plan
from .services.desktop_inspector import desktop_snapshot, resolve_desktop_app, launch_desktop_app
from .services.terminal_guard import run_safe_command, run_project_tests
from .services.project_context import inspect_project, safe_project_path
from .services.engineering_pipeline import create_plan, get_plan, list_plans, planned_file_path, save_project_memory, search_project_memory, save_plan, project_root
from .services.engineering_validation import validate_engineering_project
from .services.engineering_build import build_engineering_project
from .services.github_publisher import publish_project_pull_request
from .services.flatpak_manager import install_flatpak, uninstall_flatpak
from .services.background_learning import background_learning_loop
from .services.dnf_manager import search_dnf, install_dnf, remove_dnf
from .services.download_manager import download_https

_last_user_activity = time.monotonic()

app = FastAPI(title="Darshan JARVIS 2.0")
mobile_clients: set[WebSocket] = set()
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
)

class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=12000)

class LearnRequest(BaseModel):
    topic: str = Field(min_length=2, max_length=500)
    save: bool = True


class AgentAssistRequest(BaseModel):
    question: str = Field(min_length=3, max_length=8000)
    project_path: str = Field(default=".", max_length=1000)
    app_name: str = Field(default="", max_length=200)
    project_id: str = Field(default="", max_length=32)
    research: bool = True
    save_knowledge: bool = False


class ProjectTestRequest(BaseModel):
    project_path: str = Field(default=".", max_length=1000)
    command: str = Field(min_length=3, max_length=1500)
    confirmed: bool = False


class KnowledgeSaveRequest(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    content: str = Field(min_length=2, max_length=20000)
    source: str = Field(default="user_note", max_length=100)
    url: str = Field(default="", max_length=2000)


class EngineeringPlanRequest(BaseModel):
    request: str = Field(min_length=10, max_length=8000)
    research: bool = True


class EngineeringGenerateRequest(BaseModel):
    files: list[str] | None = None
    confirmed: bool = False


class EngineeringValidateRequest(BaseModel):
    profile: str = Field(min_length=2, max_length=30)
    files: list[str] | None = None
    top_module: str = Field(default="", max_length=100)
    confirmed: bool = False


class EngineeringPublishRequest(BaseModel):
    repository: str = Field(min_length=3, max_length=200)
    base_branch: str = Field(default="main", min_length=1, max_length=100)
    confirmed: bool = False


class EngineeringMemoryRequest(BaseModel):
    title: str = Field(min_length=2, max_length=300)
    content: str = Field(min_length=2, max_length=20000)
    source: str = Field(default="user", max_length=100)
    url: str = Field(default="", max_length=2000)


class EngineeringTestRequest(BaseModel):
    command: str = Field(min_length=3, max_length=1500)
    confirmed: bool = False


class EngineeringBuildRequest(BaseModel):
    command: str = Field(min_length=1, max_length=300)
    confirmed: bool = False

def auth(authorization: str | None):
    token = get_access_token()
    if not token:
        raise HTTPException(503, "JARVIS_ACCESS_TOKEN is not configured")
    if authorization != f"Bearer {token}":
        raise HTTPException(401, "Invalid JARVIS token")

@app.on_event("startup")
def startup():
    init_knowledge()
    audit("server_start", "LOW", "ok", "JARVIS started")
    idle_minutes = max(10, min(240, int(os.getenv("JARVIS_LEARNING_IDLE_MINUTES", "30"))))
    asyncio.create_task(
        background_learning_loop(
            lambda: (time.monotonic() - _last_user_activity) >= idle_minutes * 60
        )
    )

@app.get("/health")
def health():
    return {"ok": True, "ai": __import__("os").getenv("AI_PROVIDER", "ollama"),
            "web_research": get_web_research_enabled()}

@app.get("/desktop/apps")
def desktop_apps(authorization: str | None = Header(default=None)):
    auth(authorization)
    return desktop_snapshot()


@app.get("/desktop/apps/search")
def desktop_app_search(q: str = "", authorization: str | None = Header(default=None)):
    auth(authorization)
    return {"matches": resolve_desktop_app(q)}


class DesktopLaunchRequest(BaseModel):
    desktop_id: str = Field(min_length=1, max_length=255)
    confirmed: bool = False


@app.post("/desktop/apps/launch")
def desktop_app_launch(req: DesktopLaunchRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Opening an application requires explicit confirmation.")
    try:
        result = launch_desktop_app(req.desktop_id)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    audit("app_launch", "MEDIUM", "launched" if result["launched"] else "failed", req.desktop_id)
    return result


class PackageSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=100)


class DnfPackageRequest(BaseModel):
    package: str = Field(min_length=1, max_length=200)
    confirmed: bool = False


@app.post("/packages/dnf/search")
def dnf_package_search(req: PackageSearchRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    try:
        return search_dnf(req.query)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc


@app.post("/packages/dnf/install")
def dnf_package_install(req: DnfPackageRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "DNF installation requires explicit user confirmation.")
    try:
        result = install_dnf(req.package)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    audit("dnf_install", "HIGH", "completed" if result["returncode"] == 0 else "failed", req.package)
    return result


@app.post("/packages/dnf/remove")
def dnf_package_remove(req: DnfPackageRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "DNF removal requires explicit user confirmation.")
    try:
        result = remove_dnf(req.package)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        raise HTTPException(503, str(exc)) from exc
    audit("dnf_remove", "HIGH", "completed" if result["returncode"] == 0 else "failed", req.package)
    return result


class DownloadRequest(BaseModel):
    url: str = Field(min_length=8, max_length=4000)
    confirmed: bool = False


@app.post("/downloads")
def download_file(req: DownloadRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Downloading this exact URL requires explicit user confirmation.")
    try:
        result = download_https(req.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (RuntimeError, OSError) as exc:
        raise HTTPException(502, str(exc)) from exc
    audit("download", "HIGH", "saved_not_executed", result.get("filename", req.url)[:300])
    return result


class TerminalRunRequest(BaseModel):
    command: str = Field(min_length=1, max_length=1500)
    cwd: str = Field(default=".", max_length=1000)
    confirmed: bool = False


@app.post("/terminal/run")
def terminal_run(req: TerminalRunRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Run this exact command only after explicit user approval.")
    result = run_safe_command(req.command, req.cwd)
    audit("terminal_command", "HIGH", "completed" if result["returncode"] == 0 else "failed", req.command[:500])
    return result


class FlatpakActionRequest(BaseModel):
    application_id: str = Field(min_length=3, max_length=200)
    confirmed: bool = False


@app.post("/desktop/apps/install")
def desktop_app_install(req: FlatpakActionRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Installing this Flatpak requires explicit user approval.")
    result = install_flatpak(req.application_id)
    audit("app_install", "HIGH", "completed" if result["returncode"] == 0 else "failed", req.application_id)
    return result


@app.post("/desktop/apps/uninstall")
def desktop_app_uninstall(req: FlatpakActionRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Removing this Flatpak requires explicit user approval.")
    result = uninstall_flatpak(req.application_id)
    audit("app_uninstall", "HIGH", "completed" if result["returncode"] == 0 else "failed", req.application_id)
    return result


@app.get("/learning/status")
def learning_status(authorization: str | None = Header(default=None)):
    auth(authorization)
    interests = os.getenv(
        "JARVIS_INTERESTS",
        "VLSI semiconductor design and ASIC physical design;quantum computing hardware and quantum control electronics;AI accelerators and electronics engineering;embedded systems robotics and FPGA design",
    )
    return {
        "enabled": os.getenv("JARVIS_BACKGROUND_LEARNING", "true").lower() in {"1", "true", "yes", "on"},
        "idle_minutes": int(os.getenv("JARVIS_LEARNING_IDLE_MINUTES", "30")),
        "interval_hours": int(os.getenv("JARVIS_LEARNING_INTERVAL_HOURS", "6")),
        "interests": [item.strip() for item in interests.split(";") if item.strip()],
        "mode": "source-backed summaries stored in local knowledge; model weights are not retrained",
    }




@app.post("/agent/assist")
async def agent_assist(req: AgentAssistRequest, authorization: str | None = Header(default=None)):
    """Combine desktop, project, saved knowledge and optional documentation research."""
    global _last_user_activity
    auth(authorization)
    _last_user_activity = time.monotonic()

    try:
        desktop = desktop_snapshot()
        project = inspect_project(req.project_path, question=req.question)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    app_name = req.app_name.strip()
    question_lower = req.question.lower()
    refers_to_current_app = any(
        phrase in question_lower
        for phrase in ("current app", "this app", "active app", "current window", "this window", "what am i using")
    )
    active = desktop.get("active_window", {}) if isinstance(desktop, dict) else {}
    if not app_name and refers_to_current_app and active.get("available"):
        app_name = str(active.get("process") or active.get("title") or "").strip()

    context = {
        "desktop": desktop,
        "project": project,
        "memories": search_memories(req.question),
        "knowledge": search_knowledge(req.question, 8),
        "project_memory": search_project_memory(req.project_id, req.question, 8) if req.project_id else [],
    }

    sources = []
    research_query = ""
    if req.research and get_web_research_enabled():
        if app_name:
            research_query = f"{app_name} official documentation user guide getting started reference"
        else:
            research_query = f"{project.get('project', 'software project')} {req.question} official documentation"
        for search_url in get_searxng_urls():
            try:
                sources = await search_web(research_query, search_url)
            except Exception:
                sources = []
            if sources:
                break
        if sources:
            context["documentation_sources"] = sources[:8]

    response = await answer(req.question, context)
    if not response.lstrip().lower().startswith("sir"):
        response = "Sir, " + response.lstrip()

    saved = False
    if req.save_knowledge and sources:
        try:
            note = await learn_from_research(research_query, sources)
            source_urls = "\n".join(item.get("url", "") for item in sources[:8] if item.get("url"))
            facts = "\n".join(f"- {item}" for item in note.get("facts", []))
            caveats = "\n".join(f"- {item}" for item in note.get("caveats", []))
            note_content = (
                f"{note.get('summary', '')}\n\nFacts:\n{facts}"
                f"\n\nCaveats:\n{caveats}"
            )
            remember(note.get("title", research_query), note_content, source="agent_documentation_research", url=source_urls)
            saved = True
        except Exception as exc:
            audit("agent_knowledge_save", "LOW", "failed", f"{type(exc).__name__}: {exc}"[:300])

    audit("agent_assist", "LOW", "completed", req.question[:300])
    return {
        "answer": response,
        "app_name": app_name,
        "project": project.get("project"),
        "project_file_count": project.get("file_count"),
        "sources": sources[:8],
        "knowledge_saved": saved,
        "active_window": active,
    }


@app.post("/agent/project/test")
async def agent_project_test(req: ProjectTestRequest, authorization: str | None = Header(default=None)):
    global _last_user_activity
    auth(authorization)
    _last_user_activity = time.monotonic()
    if not req.confirmed:
        raise HTTPException(409, "Running project tests requires explicit confirmation of the selected command.")

    try:
        project_root = safe_project_path(req.project_path)
        project = inspect_project(req.project_path, question="test configuration and project files")
        cwd = str(project_root.relative_to(Path(WORKSPACE).resolve()))
        result = run_project_tests(req.command, cwd=cwd)
    except FileNotFoundError as exc:
        raise HTTPException(503, f"Test runner is not installed: {exc.filename}") from exc
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc

    diagnosis = ""
    if not result.get("passed"):
        try:
            diagnosis = await answer(
                "Diagnose this project test failure. Identify the first actionable failure, likely cause, "
                "evidence from the output, and a safe next fix. Do not claim to change files or rerun tests. "
                "Suggest the next exact command only if it is supported by the project snapshot.\\n\\n"
                + req.command,
                {"project": project, "test_result": result},
            )
            if not diagnosis.lstrip().lower().startswith("sir"):
                diagnosis = "Sir, " + diagnosis.lstrip()
        except Exception as exc:
            diagnosis = (
                "Sir, the tests failed, but JARVIS could not produce an AI diagnosis: "
                f"{type(exc).__name__}: {exc}. Review the captured stdout/stderr."
            )

    audit(
        "project_tests",
        "HIGH",
        "passed" if result.get("passed") else "failed_and_diagnosed",
        f"{req.project_path}: {req.command}"[:500],
    )
    return {"project": project.get("project"), "test_result": result, "diagnosis": diagnosis}


@app.post("/knowledge/save")
def knowledge_save(req: KnowledgeSaveRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    remember(req.title, req.content, source=req.source, url=req.url)
    audit("knowledge_save", "LOW", "saved", req.title[:300])
    return {"saved": True, "title": req.title, "source": req.source}




@app.get("/engineering/projects")
def engineering_projects(authorization: str | None = Header(default=None)):
    auth(authorization)
    return {"projects": list_plans()}


@app.post("/engineering/plan")
async def engineering_plan(req: EngineeringPlanRequest, authorization: str | None = Header(default=None)):
    global _last_user_activity
    auth(authorization)
    _last_user_activity = time.monotonic()
    research = []
    if req.research and get_web_research_enabled():
        for search_url in get_searxng_urls():
            try:
                research = await search_web(req.request + " official documentation design reference", search_url)
            except Exception:
                research = []
            if research:
                break
    try:
        plan = await create_plan(req.request, research=research, knowledge=search_knowledge(req.request, 8))
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (RuntimeError, TimeoutError) as exc:
        raise HTTPException(502, str(exc)) from exc
    source_urls = "\\n".join(item.get("url", "") for item in research[:6] if item.get("url"))
    try:
        save_project_memory(
            plan["id"],
            "Engineering project plan",
            json.dumps(plan, ensure_ascii=False)[:18000],
            source="jarvis_project_plan",
            url=source_urls,
        )
    except Exception as exc:
        audit("engineering_plan_memory", "LOW", "failed", f"{type(exc).__name__}: {exc}"[:300])
    audit("engineering_plan", "MEDIUM", "created", f"{plan['id']}: {plan['name']}")
    return {"plan": plan}


@app.get("/engineering/projects/{project_id}")
def engineering_project(project_id: str, authorization: str | None = Header(default=None)):
    auth(authorization)
    try:
        plan = get_plan(project_id)
        notes = search_project_memory(project_id, plan["name"], 20)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    return {"plan": plan, "notes": notes}


@app.post("/engineering/projects/{project_id}/generate")
async def engineering_generate(project_id: str, req: EngineeringGenerateRequest, authorization: str | None = Header(default=None)):
    global _last_user_activity
    auth(authorization)
    _last_user_activity = time.monotonic()
    if not req.confirmed:
        raise HTTPException(409, "Generating multi-file code proposals requires explicit confirmation.")
    try:
        plan = get_plan(project_id)
        selected = req.files or [item["path"] for item in plan.get("files", [])[:5]]
        if not selected or len(selected) > 5:
            raise ValueError("Generate between 1 and 5 files per batch.")
        known = {item["path"]: item for item in plan.get("files", [])}
        if any(name not in known for name in selected):
            raise ValueError("Every selected file must be present in the saved project plan.")
        snapshot = inspect_project(plan["project_path"], question=plan["request"])
        project_notes = search_project_memory(project_id, plan["request"], 8)
        proposals = []
        generated_files = []
        from .ai import generate_code
        for name in selected:
            item = known[name]
            target = planned_file_path(plan, name)
            context = {
                "engineering_plan": plan,
                "project_snapshot": snapshot,
                "project_memory": project_notes,
                "global_knowledge": search_knowledge(item["purpose"] + " " + plan["request"], 6),
                "documentation_sources": plan.get("research_sources", [])[:6],
                "previously_generated_project_files": generated_files[-4:],
                "file_purpose": item["purpose"],
                "implementation_constraints": [
                    "Implement only this file's responsibility.",
                    "Keep interfaces consistent with the saved project plan.",
                    "Use explicit assumptions and comments for hardware-dependent decisions.",
                    "Do not claim compilation, simulation or hardware verification has happened.",
                ],
            }
            generated = await generate_code(
                f"Implement this planned file: {item['purpose']}. "
                f"Project objective: {plan['objective']}. "
                f"Architecture: {json.dumps(plan.get('architecture', []), ensure_ascii=False)}. "
                f"Requirements: {json.dumps(plan.get('requirements', []), ensure_ascii=False)}",
                target,
                context=context,
            )
            proposal = create_proposal(
                target,
                generated,
                reason=f"Engineering project {plan['name']}: {item['purpose']}",
            )
            proposals.append(proposal)
            generated_files.append({"path": name, "content": generated[:4000]})
        save_project_memory(
            project_id,
            "Generated code proposal batch",
            "Created review proposals for: " + ", ".join(selected),
            source="jarvis_codegen",
        )
        audit("engineering_generate", "HIGH", "proposals_created", f"{project_id}: {len(proposals)} files")
        return {
            "project_id": project_id,
            "project": plan["name"],
            "proposals": proposals,
            "count": len(proposals),
            "message": "These files are proposals only. Review each in Self-Modification before applying.",
        }
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except (RuntimeError, TimeoutError) as exc:
        raise HTTPException(502, str(exc)) from exc


@app.post("/engineering/projects/{project_id}/validate")
def engineering_validate(project_id: str, req: EngineeringValidateRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Running compiler, lint or DRC validation requires explicit confirmation.")
    try:
        plan = get_plan(project_id)
        result = validate_engineering_project(plan, req.profile, req.files, req.top_module)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    plan.setdefault("validation_runs", []).append({
        "profile": req.profile,
        "status": result["status"],
        "file_hashes": result.get("file_hashes", {}),
        "created_at": time.time(),
    })
    save_plan(plan)
    save_project_memory(
        project_id,
        f"{req.profile} validation: {result['status']}",
        json.dumps(result, ensure_ascii=False)[:18000],
        source="jarvis_validation",
    )
    audit("engineering_validation", "HIGH", result["status"].lower(), f"{project_id}: {req.profile}")
    return result






@app.post("/engineering/projects/{project_id}/build")
def engineering_build(project_id: str, req: EngineeringBuildRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Running a project build requires explicit confirmation of the build command.")
    try:
        plan = get_plan(project_id)
        result = build_engineering_project(plan, req.command)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    save_project_memory(
        project_id,
        f"Build run: {result['status']}",
        json.dumps(result, ensure_ascii=False)[:18000],
        source="jarvis_build",
    )
    audit("engineering_build", "HIGH", result["status"].lower(), f"{project_id}: {req.command[:200]}")
    return result


@app.post("/engineering/projects/{project_id}/test")
async def engineering_test(project_id: str, req: EngineeringTestRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Running project tests requires explicit confirmation.")
    try:
        plan = get_plan(project_id)
        root = project_root(plan)
        relative = str(root.relative_to(Path(WORKSPACE).resolve()))
        result = run_project_tests(req.command, cwd=relative)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc

    if not result.get("passed"):
        try:
            diagnosis = await answer(
                "Diagnose this engineering project's test failure. Identify the first actionable failure, "
                "likely cause, evidence in the output, and the smallest safe fix. Do not claim to edit files "
                "or rerun tests.\n\n" + req.command,
                {"engineering_plan": plan, "test_result": result},
            )
        except Exception as exc:
            diagnosis = f"AI diagnosis unavailable: {type(exc).__name__}: {exc}"
        result["diagnosis"] = diagnosis
    save_project_memory(
        project_id,
        f"Test run: {'PASS' if result.get('passed') else 'FAIL'}",
        json.dumps(result, ensure_ascii=False)[:18000],
        source="jarvis_test_run",
    )
    audit("engineering_test", "HIGH", "passed" if result.get("passed") else "failed", f"{project_id}: {req.command[:300]}")
    return result


@app.post("/engineering/projects/{project_id}/notes")
def engineering_note_save(project_id: str, req: EngineeringMemoryRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    try:
        result = save_project_memory(project_id, req.title, req.content, req.source, req.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    audit("engineering_memory", "LOW", "saved", f"{project_id}: {req.title[:200]}")
    return {"saved": True, **result}


@app.get("/engineering/projects/{project_id}/notes")
def engineering_note_search(project_id: str, q: str = "", authorization: str | None = Header(default=None)):
    auth(authorization)
    try:
        return {"notes": search_project_memory(project_id, q, 30)}
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc


@app.post("/engineering/projects/{project_id}/publish")
def engineering_publish(project_id: str, req: EngineeringPublishRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Publishing to GitHub requires confirmation of the target repository and pull request.")
    try:
        plan = get_plan(project_id)
        result = publish_project_pull_request(plan, req.repository, req.base_branch)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(404, str(exc)) from exc
    except Exception as exc:
        raise HTTPException(502, f"GitHub publishing failed: {type(exc).__name__}: {exc}") from exc
    audit("engineering_github_publish", "HIGH", "pull_request_created", result["pull_request_url"])
    return result


@app.get("/research/status")
async def research_status():
    enabled = get_web_research_enabled()
    urls = get_searxng_urls()
    reachable = False
    active_url = ""
    error = ""
    if enabled:
        import httpx
        for url in urls:
            try:
                async with httpx.AsyncClient(timeout=3, follow_redirects=True) as client:
                    r = await client.get(url + "/search", params={"q": "JARVIS", "format": "json"})
                    r.raise_for_status()
                    reachable = True
                    active_url = url
                    break
            except Exception as exc:
                error = f"{type(exc).__name__}: {exc}"
    return {"enabled": enabled, "reachable": reachable, "url": active_url or urls[0], "candidates": urls, "ready": enabled and reachable, "error": error}

@app.get("/")
def index():
    return FileResponse(Path(__file__).resolve().parent.parent / "frontend" / "index.html")

@app.get("/ui/session")
def ui_session(request: Request):
    """Issue the local API token to the dashboard only when JARVIS is bound to localhost."""
    host = request.client.host if request.client else ""
    normalized_host = host.removeprefix("::ffff:")
    if normalized_host not in {"127.0.0.1", "::1", "localhost"}:
        raise HTTPException(403, "Dashboard session bootstrap is local-only")
    token = get_access_token()
    if not token:
        raise HTTPException(503, "JARVIS_ACCESS_TOKEN is not configured")
    return {"token": token}

@app.post("/chat")
async def chat(req: ChatRequest, authorization: str | None = Header(default=None)):
    global _last_user_activity
    auth(authorization)
    _last_user_activity = time.monotonic()
    memories = search_memories(req.message)
    knowledge = search_knowledge(req.message)
    try:
        desktop = desktop_snapshot()
    except Exception as exc:
        desktop = {"error": f"Desktop inventory unavailable: {type(exc).__name__}"}
    context = {"memories": memories, "knowledge": knowledge, "desktop": desktop}
    lowered = req.message.lower()
    active = desktop.get("active_window", {}) if isinstance(desktop, dict) else {}
    refers_to_current_app = any(
        phrase in lowered
        for phrase in ("this app", "current app", "active app", "this window", "what am i using")
    )
    known_app_names = [
        str(app.get("name", "")).lower()
        for app in desktop.get("applications", [])
        if isinstance(app, dict) and len(str(app.get("name", ""))) >= 3
    ]
    known_process_names = [
        str(name).lower()
        for name in desktop.get("running_processes", [])
        if len(str(name)) >= 3
    ]
    mentions_known_app = any(name in lowered for name in known_app_names + known_process_names)
    app_question = (
        refers_to_current_app
        or any(term in lowered for term in (" application ", " app ", " software ", " process ", " program "))
        or ("why is " in lowered and mentions_known_app)
        or ("what does " in lowered and mentions_known_app)
        or ("what is " in lowered and mentions_known_app)
        or ("explain " in lowered and mentions_known_app)
        or ("about " in lowered and mentions_known_app)
    )
    if app_question and get_web_research_enabled():
        try:
            research_question = req.message
            if refers_to_current_app and active.get("available"):
                research_question = (
                    f"{active.get('title', '')} {active.get('process', '')} "
                    "software application purpose and use"
                )
            async def search_application_sources():
                for search_url in get_searxng_urls():
                    matches = await search_web(
                        research_question + " software application purpose and use",
                        search_url,
                    )
                    if matches:
                        return matches
                return []
            app_research = await asyncio.wait_for(search_application_sources(), timeout=8)
            if app_research:
                context["app_research"] = app_research[:6]
        except Exception:
            pass
    result = await answer(req.message, context)
    if not result.lstrip().lower().startswith("sir"):
        result = "Sir, " + result.lstrip()
    audit("chat", "LOW", "ok", req.message[:300])
    return {"answer": result, "memory_hits": len(memories), "knowledge_hits": len(knowledge)}

@app.post("/learn")
async def learn(req: LearnRequest, authorization: str | None = Header(default=None)):
    global _last_user_activity
    auth(authorization)
    _last_user_activity = time.monotonic()
    if not get_web_research_enabled():
        raise HTTPException(503, "Web research is disabled in JARVIS configuration")
    results = []
    for search_url in get_searxng_urls():
        results = await search_web(req.topic, search_url)
        if results:
            break
    if not results:
        raise HTTPException(502, "No research results. Check primary and fallback SearXNG services.")
    note = await learn_from_research(req.topic, results)
    if req.save:
        source_urls = "\n".join(x.get("url", "") for x in results[:8] if x.get("url"))
        facts = "\n".join(f"- {x}" for x in note.get("facts", []))
        content = f"{note.get('summary','')}\n\nFacts:\n{facts}\n\nCaveats:\n" + "\n".join(f"- {x}" for x in note.get("caveats", []))
        remember(note.get("title", req.topic), content, source="web_research", url=source_urls)
        add_memory("learned_topic", f"Learned about {req.topic}", source="web_research", confidence=0.7, approved=True)
        audit("learn", "MEDIUM", "saved", req.topic)
    return {"topic": req.topic, "note": note, "sources": results[:8], "saved": req.save}



class PhoneCallRequest(BaseModel):
    to_number: str = Field(min_length=8, max_length=32)
    confirmed: bool = False


@app.websocket("/mobile/events")
async def mobile_events(websocket: WebSocket):
    auth_header = websocket.headers.get("authorization")
    token = get_access_token()
    if not token or auth_header != "Bearer " + token:
        await websocket.close(code=1008, reason="Unauthorized")
        return
    await websocket.accept()
    mobile_clients.add(websocket)
    try:
        await websocket.send_json({"type": "connected", "service": "jarvis", "message": "JARVIS mobile event channel connected"})
        while True:
            await websocket.receive_text()
    except Exception:
        pass
    finally:
        mobile_clients.discard(websocket)

@app.post("/phone/call")
async def phone_call(req: PhoneCallRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    if not req.confirmed:
        raise HTTPException(409, "Phone call requires explicit confirmation.")
    from .services.phone_gateway import create_call
    result = await create_call(req.to_number)
    audit("phone_call", "HIGH", "started", req.to_number[-4:])
    return {"ok": True, "call": result}


@app.websocket("/phone/media")
async def phone_media(websocket: WebSocket):
    await websocket.accept()
    from .services.realtime_phone import run_call_bridge
    try:
        opening = websocket.query_params.get("opening", "")
        await run_call_bridge(websocket, answer, opening_message=opening)
    except Exception as exc:
        audit("phone_media", "HIGH", "error", str(exc)[:300])
        try:
            await websocket.close(code=1011)
        except Exception:
            pass

@app.post("/phone/twiml/start")
async def phone_twiml_start(opening: str = ""):
    from .services.phone_gateway import start_twiml
    return start_twiml(opening)

@app.post("/phone/twiml/turn")
async def phone_twiml_turn(
    SpeechResult: str = "",
    CallSid: str = "",
):
    from .services.phone_gateway import turn_twiml
    return await turn_twiml(SpeechResult, CallSid, answer)

@app.post("/phone/status")
async def phone_status(
    CallSid: str = "",
    CallStatus: str = "",
    CallDuration: str = "",
    From: str = "",
    To: str = "",
):
    from .services.phone_gateway import status
    payload = status({
        "CallSid": CallSid,
        "CallStatus": CallStatus,
        "CallDuration": CallDuration,
        "From": From,
        "To": To,
    })
    audit("phone_status", "LOW", CallStatus or "unknown", CallSid)
    return {"ok": True, "status": payload}



class AlertRequest(BaseModel):
    event_key: str = Field(min_length=2, max_length=200)
    level: str = Field(default="MEDIUM", max_length=20)
    message: str = Field(min_length=1, max_length=4000)
    confirmed: bool = False

@app.post("/alerts/evaluate")
async def evaluate_alert(req: AlertRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    from .services.urgency import decide
    decision = decide(req.level, req.event_key)
    call_result = None

    if decision.call:
        from .services.phone_gateway import create_call
        target = __import__("os").getenv("JARVIS_PHONE_NUMBER", "")
        if not target:
            raise HTTPException(503, "JARVIS_PHONE_NUMBER is not configured")
        call_result = await create_call(target, f"Important JARVIS alert: {req.message}")

    event = {"type": "alert", "event_key": req.event_key, "level": decision.level, "message": req.message, "call": decision.call}
    stale = []
    for client in mobile_clients:
        try:
            await client.send_json(event)
        except Exception:
            stale.append(client)
    for client in stale:
        mobile_clients.discard(client)
    audit("alert", decision.level, decision.reason, req.event_key)
    return {
        "level": decision.level,
        "notify": decision.notify,
        "call": decision.call,
        "reason": decision.reason,
        "message": req.message,
        "call_result": call_result,
    }

class WorkRequest(BaseModel):
    request: str = Field(min_length=5, max_length=12000)

@app.post("/trading/paper-cycle")
def trading_paper_cycle(req: dict):
    candles = load_csv(req["csv_path"])
    return run_paper_cycle(candles, req["symbol"], float(req.get("quantity", 1.0)))


@app.get("/trading/daily-report")
def trading_daily_report():
    return daily_report()


@app.post("/trading/market-snapshot")
def trading_market_snapshot(req: dict):
    candles = load_csv(req["csv_path"])
    return technical_snapshot(candles)


@app.post("/trading/walk-forward")
def trading_walk_forward(req: dict):
    candles = load_csv(req["csv_path"])
    return walk_forward_sma(
        candles,
        train_size=int(req.get("train_size", 100)),
        test_size=int(req.get("test_size", 30)),
        starting_cash=float(req.get("starting_cash", 20.0)),
    )


@app.post("/trading/paper-signal")
def trading_paper_signal(req: dict):
    candles = load_csv(req["csv_path"])
    return paper_signal(candles)


@app.post("/trading/fetch-csv")
def trading_fetch_csv(req: dict):
    rows = normalize_ohlcv(fetch_csv_url(req["url"]))
    return {"rows": rows, "count": len(rows), "warning": "Verify provider, symbol, timezone and data quality before use."}


@app.post("/trading/backtest")
def trading_backtest(req: dict):
    candles = load_csv(req["csv_path"])
    return backtest_sma_cross(
        candles,
        fast=int(req.get("fast", 10)),
        slow=int(req.get("slow", 30)),
        starting_cash=float(req.get("starting_cash", 20.0)),
        fee_pct=float(req.get("fee_pct", 0.1)),
    )


@app.post("/trading/compare")
def trading_compare(req: dict):
    candles = load_csv(req["csv_path"])
    return compare_strategies(candles, starting_cash=float(req.get("starting_cash", 20.0)))


@app.get("/trading/status")
def trading_status():
    return TradingEngine().status()


@app.post("/trading/propose")
def trading_propose(req: dict):
    engine = TradingEngine()
    return engine.propose(
        symbol=req["symbol"],
        price=float(req["price"]),
        stop=float(req["stop"]),
        target=float(req["target"]),
        quantity=float(req.get("quantity", 1.0)),
        strategy=req.get("strategy", "manual-research"),
        rationale=req.get("rationale", ""),
    )


@app.post("/trading/paper-buy")
def trading_paper_buy(req: dict):
    engine = TradingEngine()
    return engine.paper_buy(
        symbol=req["symbol"],
        price=float(req["price"]),
        stop=float(req["stop"]),
        target=float(req["target"]),
        quantity=float(req.get("quantity", 1.0)),
        strategy=req.get("strategy", "manual-research"),
        rationale=req.get("rationale", ""),
    )


@app.post("/trading/paper-sell")
def trading_paper_sell(req: dict):
    return TradingEngine().paper_sell(
        symbol=req["symbol"],
        price=float(req["price"]),
        strategy=req.get("strategy", "manual-research"),
    )


@app.get("/trading/history")
def trading_history(limit: int = 50):
    return TradingEngine().history(limit)


@app.get("/quantum/status")
def quantum_backend_status():
    return {"available": True, "backends": available_backends()}


@app.post("/quantum/analyze")
def quantum_analyze(req: WorkRequest):
    return analyze_algorithm(req.request)


@app.post("/quantum/vlsi-plan")
def quantum_vlsi(req: WorkRequest):
    return quantum_vlsi_plan(req.request)


@app.post("/quantum/bell")
def quantum_bell():
    return bell_state()


@app.post("/artifacts/project")
async def create_artifacts(req: WorkRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    result = await create_project(req.request)
    audit("artifact_project", "MEDIUM", "created", result["name"])
    return result

@app.post("/artifacts/validate")
async def validate_artifacts(req: WorkRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    from .services.validation import validate_project
    result = validate_project(req.request)
    audit("artifact_validation", "LOW", "completed", req.request[:200])
    return result

class CodeChangeRequest(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    new_content: str = Field(max_length=200000)
    reason: str = Field(default="", max_length=2000)


class CodeGenerationRequest(BaseModel):
    path: str = Field(min_length=1, max_length=500)
    task: str = Field(min_length=5, max_length=8000)
    project_path: str = Field(default=".", max_length=1000)
    research: bool = True


class CodeApprovalRequest(BaseModel):
    approved: bool

@app.post("/code/generate-proposal")
async def code_generate_proposal(req: CodeGenerationRequest, authorization: str | None = Header(default=None)):
    global _last_user_activity
    auth(authorization)
    _last_user_activity = time.monotonic()
    from .ai import generate_code
    try:
        project = inspect_project(req.project_path, question=req.task)
        context = {
            "project": project,
            "knowledge": search_knowledge(req.task, 8),
            "memories": search_memories(req.task, 6),
        }
        sources = []
        if req.research and get_web_research_enabled():
            research_query = f"{project.get('project', 'software project')} {req.task} official documentation"
            for search_url in get_searxng_urls():
                try:
                    sources = await search_web(research_query, search_url)
                except Exception:
                    sources = []
                if sources:
                    break
            if sources:
                context["documentation_sources"] = sources[:6]
        generated = await generate_code(req.task, req.path, context=context)
        result = create_proposal(
            req.path,
            generated,
            reason=f"Context-aware AI-generated draft: {req.task[:1500]}",
        )
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except (RuntimeError, TimeoutError) as exc:
        raise HTTPException(502, str(exc)) from exc
    audit("code_generated", "HIGH", "proposal_created", req.path)
    return {
        **result,
        "preview": generated[:12000],
        "message": "AI generated a draft using project context. It is not applied until you review and approve it.",
        "project": context.get("project", {}).get("project"),
        "sources": sources[:6],
    }


@app.post("/code/propose")
async def code_propose(req: CodeChangeRequest, authorization: str | None = Header(default=None)):
    auth(authorization)
    # Proposal only: JARVIS is NEVER allowed to modify its own code at this stage.
    result = create_proposal(req.path, req.new_content, req.reason)
    return {
        **result,
        "message": "Code change is waiting for explicit user approval. Nothing has been modified."
    }

@app.get("/code/pending")
def code_pending(authorization: str | None = Header(default=None)):
    auth(authorization)
    return {"proposals": list_pending()}

@app.get("/code/proposals/{proposal_id}")
def code_proposal(proposal_id: str, authorization: str | None = Header(default=None)):
    auth(authorization)
    p = get_proposal(proposal_id)
    # Do not expose old/new source to unauthenticated callers.
    return {
        "id": p["id"],
        "status": p["status"],
        "path": p["path"],
        "reason": p.get("reason", ""),
        "old_sha256": p["old_sha256"],
        "new_sha256": p["new_sha256"],
        "created_at": p["created_at"],
        "old_content": p["old_content"],
        "new_content": p["new_content"],
    }

@app.post("/code/proposals/{proposal_id}/decision")
def code_decision(
    proposal_id: str,
    req: CodeApprovalRequest,
    authorization: str | None = Header(default=None),
):
    auth(authorization)
    # This endpoint is the ONLY path that can apply a self-modification.
    result = apply_proposal(proposal_id, req.approved)
    return result

@app.get("/knowledge")
def knowledge(q: str = "", authorization: str | None = Header(default=None)):
    auth(authorization)
    return {"results": search_knowledge(q, 20) if q.strip() else []}

@app.get("/memory")
def memory(q: str = "", authorization: str | None = Header(default=None)):
    auth(authorization)
    return {"results": search_memories(q, 20) if q.strip() else []}
