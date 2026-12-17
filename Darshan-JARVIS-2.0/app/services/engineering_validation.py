from __future__ import annotations

import shutil
import subprocess
import tempfile
import re
import hashlib
import shlex
from pathlib import Path

from .engineering_pipeline import project_root

PROFILE_EXTENSIONS = {
    "python": {".py"},
    "javascript": {".js"},
    "typescript": {".ts", ".tsx"},
    "c": {".c", ".cpp", ".h", ".hpp"},
    "hdl": {".v", ".sv", ".vh"},
    "hdl_sim": {".v", ".sv", ".vh"},
    "verilator": {".v", ".sv", ".vh"},
    "yosys": {".v", ".sv", ".vh"},
    "ngspice": {".cir", ".sp", ".spice"},
    "kicad": {".kicad_pcb"},
    "kicad_erc": {".kicad_sch"},
}


def _source_files(plan: dict, names: list[str] | None, profile: str) -> list[Path]:
    root = project_root(plan).resolve()
    planned = {item["path"] for item in plan.get("files", [])}
    selected = names or list(planned)
    if not selected or len(selected) > 16:
        raise ValueError("Select between 1 and 16 planned project source files.")
    result = []
    for name in selected:
        if name not in planned:
            raise ValueError(f"{name} is not a planned project file.")
        relative = Path(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("Project source path traversal is not allowed.")
        candidate = root / relative
        if candidate.is_symlink():
            raise ValueError(f"Project source symlinks are not allowed: {name}")
        path = candidate.resolve()
        if root not in path.parents or not path.is_file():
            raise ValueError(f"Project source file is missing or outside the project: {name}")
        if path.suffix.lower() not in PROFILE_EXTENSIONS[profile]:
            raise ValueError(f"{name} is not supported by the {profile} validation profile.")
        result.append(path)
    return result


def _run(command: list[str], cwd: Path, timeout: int = 120) -> dict:
    try:
        result = subprocess.run(
            command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return {
            "ok": result.returncode == 0,
            "returncode": result.returncode,
            "stdout": result.stdout[-16000:],
            "stderr": result.stderr[-10000:],
            "command": command,
        }
    except FileNotFoundError:
        return {"ok": False, "returncode": 127, "stdout": "", "stderr": f"{command[0]} is not installed", "command": command}
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        return {"ok": False, "returncode": None, "stdout": stdout[-16000:], "stderr": stderr[-10000:], "timed_out": True, "command": command}


def _check_spice_netlist(path: Path, root: Path) -> None:
    if path.stat().st_size > 500_000:
        raise ValueError("SPICE netlist is larger than the 500 KB safety limit.")
    for line_number, raw in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        line = raw.strip()
        if not line or line.startswith(("*", ";")):
            continue
        if re.match(r"^(?:shell\b|source\b|!)", line, flags=re.IGNORECASE):
            raise ValueError(
                f"SPICE netlist contains a shell or external-script command at line {line_number}; refusing to run it."
            )
        try:
            tokens = shlex.split(line, comments=True)
        except ValueError as exc:
            raise ValueError(f"Invalid SPICE quoting on line {line_number}: {exc}") from exc
        if not tokens:
            continue
        directive = tokens[0].lower()
        if directive in {".include", ".lib"} and len(tokens) >= 2:
            include_path = Path(tokens[1])
            if include_path.is_absolute() or ".." in include_path.parts:
                raise ValueError(f"SPICE include escapes the project folder at line {line_number}.")
            resolved = (root / include_path).resolve()
            if root not in resolved.parents or not resolved.is_file():
                raise ValueError(f"SPICE include must resolve to a file inside the project: {tokens[1]}")
        if directive in {"wrdata", "write", "hardcopy"} and len(tokens) >= 2:
            output_path = Path(tokens[1])
            if output_path.is_absolute() or ".." in output_path.parts:
                raise ValueError(f"SPICE output path escapes the project folder at line {line_number}.")
            resolved_output = (root / output_path).resolve()
            if root not in resolved_output.parents:
                raise ValueError(f"SPICE output path resolves outside the project at line {line_number}.")


def validate_engineering_project(plan: dict, profile: str, names: list[str] | None = None, top_module: str = "") -> dict:
    if profile not in PROFILE_EXTENSIONS:
        raise ValueError(f"Unknown validation profile: {profile}")
    root = project_root(plan)
    files = _source_files(plan, names, profile)
    results = []

    if profile == "python":
        for path in files:
            results.append(_run(["python3", "-m", "py_compile", str(path)], root))
    elif profile == "javascript":
        node = shutil.which("node")
        if not node:
            results.append({"ok": False, "returncode": 127, "stderr": "node is not installed"})
        else:
            for path in files:
                results.append(_run([node, "--check", str(path)], root))

    elif profile == "typescript":
        compiler = shutil.which("tsc")
        if not compiler:
            results.append({"ok": False, "returncode": 127, "stderr": "TypeScript compiler (tsc) is not installed"})
        else:
            results.append(_run([compiler, "--noEmit", "--skipLibCheck", *[str(path) for path in files]], root, timeout=180))
    elif profile == "c":
        has_cpp = any(path.suffix.lower() in {".cpp", ".hpp"} for path in files)
        compiler = (
            shutil.which("g++") or shutil.which("clang++")
            if has_cpp
            else shutil.which("gcc") or shutil.which("clang")
        )
        if not compiler:
            results.append({"ok": False, "returncode": 127, "stderr": "A suitable C/C++ compiler is not installed"})
        else:
            source = [str(path) for path in files if path.suffix.lower() in {".c", ".cpp"}]
            if not source:
                raise ValueError("Select at least one .c or .cpp translation unit.")
            standard = "-std=c++17" if has_cpp else "-std=c11"
            results.append(_run([compiler, standard, "-Wall", "-Wextra", "-fsyntax-only", *source], root))
    elif profile == "hdl":
        compiler = shutil.which("iverilog")
        if not compiler:
            results.append({"ok": False, "returncode": 127, "stderr": "iverilog is not installed"})
        else:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", top_module):
                raise ValueError("Enter a valid HDL top-module identifier.")
            results.append(_run([compiler, "-g2012", "-tnull", "-s", top_module, *[str(path) for path in files]], root))

    elif profile == "hdl_sim":
        compiler = shutil.which("iverilog")
        simulator = shutil.which("vvp")
        if not compiler or not simulator:
            results.append({"ok": False, "returncode": 127, "stderr": "iverilog and vvp are required for HDL simulation"})
        else:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", top_module):
                raise ValueError("Enter a valid HDL testbench top-module identifier.")
            with tempfile.TemporaryDirectory(prefix="jarvis-hdl-") as temporary:
                output = str(Path(temporary) / "simulation.vvp")
                compiled = _run([compiler, "-g2012", "-s", top_module, "-o", output, *[str(path) for path in files]], root)
                compiled["stage"] = "compile"
                results.append(compiled)
                if compiled.get("ok"):
                    simulated = _run([simulator, output], root, timeout=180)
                    simulated["stage"] = "simulate"
                    results.append(simulated)
    elif profile == "verilator":
        verilator = shutil.which("verilator")
        if not verilator:
            results.append({"ok": False, "returncode": 127, "stderr": "verilator is not installed"})
        else:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", top_module):
                raise ValueError("Enter a valid HDL top-module identifier.")
            with tempfile.TemporaryDirectory(prefix="jarvis-verilator-") as temporary:
                results.append(_run([
                    verilator, "--lint-only", "--Wall", "--Wno-fatal",
                    "--top-module", top_module, "--Mdir", str(Path(temporary) / "obj_dir"),
                    *[str(path) for path in files],
                ], root, timeout=180))
    elif profile == "yosys":
        yosys = shutil.which("yosys")
        if not yosys:
            results.append({"ok": False, "returncode": 127, "stderr": "yosys is not installed"})
        else:
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_$]*", top_module):
                raise ValueError("Enter a valid HDL top-module identifier.")
            source_list = " ".join('"' + path.relative_to(root).as_posix().replace('"', '') + '"' for path in files)
            script = f"read_verilog -sv {source_list}; hierarchy -check -top {top_module}; proc; check"
            results.append(_run([yosys, "-Q", "-p", script], root, timeout=180))
    elif profile == "kicad":
        cli = shutil.which("kicad-cli")
        if not cli:
            results.append({"ok": False, "returncode": 127, "stderr": "kicad-cli is not installed"})
        else:
            for path in files:
                with tempfile.TemporaryDirectory(prefix="jarvis-kicad-") as temporary:
                    report = str(Path(temporary) / "drc.rpt")
                    results.append(_run([cli, "pcb", "drc", "--severity-all", "--exit-code-violations", "-o", report, str(path)], root, timeout=180))

    elif profile == "kicad_erc":
        cli = shutil.which("kicad-cli")
        if not cli:
            results.append({"ok": False, "returncode": 127, "stderr": "kicad-cli is not installed"})
        else:
            for path in files:
                with tempfile.TemporaryDirectory(prefix="jarvis-kicad-") as temporary:
                    report = str(Path(temporary) / "erc.rpt")
                    results.append(_run([cli, "sch", "erc", "--severity-all", "--exit-code-violations", "-o", report, str(path)], root, timeout=180))
    elif profile == "ngspice":
        simulator = shutil.which("ngspice")
        if not simulator:
            results.append({"ok": False, "returncode": 127, "stderr": "ngspice is not installed"})
        else:
            for path in files:
                _check_spice_netlist(path, root)
                with tempfile.TemporaryDirectory(prefix="jarvis-spice-") as temporary:
                    log = str(Path(temporary) / "ngspice.log")
                    results.append(_run([simulator, "-b", "-o", log, str(path)], root, timeout=240))

    passed = sum(1 for item in results if item.get("ok"))
    file_hashes = {}
    for path in files:
        try:
            file_hashes[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:
            continue
    return {
        "project_id": plan["id"],
        "project": plan["name"],
        "file_hashes": file_hashes,
        "profile": profile,
        "status": "PASS" if results and passed == len(results) else "FAIL",
        "passed": passed,
        "total": len(results),
        "results": results,
    }
