"""EPLAN MCP server and CLI, Python 3.10+, stdio JSON-RPC."""
import argparse
import json
import math
import os
from pathlib import Path
import re
import sys
import uuid

import bridge

STR = {"type": "string", "minLength": 1, "maxLength": 512}
PORT = {"type": "integer", "minimum": 1, "maximum": 65535}
APPLY = {"type": "boolean", "default": False}
PROJECT = dict(STR, description="Exact open .elk path. Omit for MCP_Test.")
PAGE = dict(STR, description="Exact page name from eplan_pages, e.g. /901")
COORD = {"type": "number", "minimum": 0, "maximum": 2000}


def schema(properties, required=()):
    return dict(type="object", properties=properties, required=list(required), additionalProperties=False)


ITEM = schema(dict(x=COORD, y=COORD, symbol=STR, tag=STR, text=STR,
                   file=dict(STR, description="Basename of a trusted .ema in local/macros"),
                   variant={"type": "integer", "minimum": 0, "maximum": 7}), ("x", "y"))
TOOLS = {}


def tool(name, description, required=(), **fields):
    if name != "instances":
        fields["port"] = PORT
    TOOLS["eplan_" + name] = dict(name="eplan_" + name, description=description,
        inputSchema=schema(fields, required),
        annotations={"readOnlyHint": name not in ("draw", "create", "pdf", "open"),
                     "destructiveHint": False, "openWorldHint": False})


tool("instances", "List local EPLAN 2025 sessions. Specify port if more than one.")
tool("ping", "Verify the selected EPLAN 2025 session.")
tool("projects", "List open projects, page counts and symbol libraries.")
tool("pages", "List page names in an open project.", project=PROJECT)
tool("inspect", "Read page functions, positions and connection endpoints.", ("page",),
     page=PAGE, project=PROJECT)
tool("symbols", "Find up to 60 symbol names, variants and pin counts.", ("library",),
     project=PROJECT, library=STR, query=STR)
tool("create", "Preview or create the fixed test project from a local .zw9 template.",
     template=STR, apply=APPLY)
tool("open", "Reopen the existing workspace test project.")
tool("draw", "Validate or add a new schematic page to MCP_Test only. Each item is a symbol + tag, text, or macro file. Coordinates in mm. Preview by default. Inspect after writing.",
     ("page", "library", "items"), page=dict(STR, pattern="^[1-9][0-9]{0,5}$"),
     library=STR, items={"type": "array", "minItems": 1, "maxItems": 100, "items": ITEM}, apply=APPLY)
tool("pdf", "Export all of MCP_Test or a selected page to a new local PDF.", page=PAGE)


def validate(value, spec, path="arguments"):
    t = spec["type"]
    if t == "object" and isinstance(value, dict):
        missing = set(spec["required"]) - value.keys()
        extra = value.keys() - spec["properties"].keys()
        if missing or extra:
            raise ValueError(f"{path}: missing {sorted(missing)}, unknown {sorted(extra)}")
        return {k: validate(v, spec["properties"][k], path+"."+k) for k, v in value.items()}
    if t == "array" and isinstance(value, list) and spec["minItems"] <= len(value) <= spec["maxItems"]:
        return [validate(v, spec["items"], f"{path}[{i}]") for i,v in enumerate(value)]
    if t == "string" and isinstance(value, str) and value.strip() and len(value) <= spec["maxLength"]:
        if not re.search(r"[\x00-\x1f]", value) and re.fullmatch(spec.get("pattern", ".+"), value):
            return value
    if t == "boolean" and type(value) is bool:
        return value
    if (t == "integer" and type(value) is int) or (t == "number" and type(value) in (int, float)):
        if spec["minimum"] <= value <= spec["maximum"] and math.isfinite(value):
            return value
    raise ValueError(f"Invalid {path} ({t})")


def check_items(items):
    tags, positions = set(), set()
    for item in items:
        if sum(k in item for k in ("symbol", "text", "file")) != 1:
            raise ValueError("Specify exactly one of symbol, text or file")
        if ("tag" in item) != ("symbol" in item):
            raise ValueError("Only symbols take a required device tag")
        if "tag" in item:
            tag = item["tag"].casefold()
            if tag in tags or "?" in tag:
                raise ValueError("Duplicate or unnumbered tag")
            tags.add(tag)
        if "file" in item:
            name = item["file"]
            if not re.fullmatch(r"[^\\/:*?\"<>|]+\.ema", name, re.I):
                raise ValueError("Use a local macro filename")
            folder = bridge.LOCAL / "macros"
            macro = (folder / name).resolve()
            if macro.parent != folder.resolve() or not macro.is_file():
                raise ValueError("Missing macro in local/macros")
            item["file"] = str(macro)
        xy = item["x"], item["y"]
        if xy in positions:
            raise ValueError("Duplicate insertion point")
        positions.add(xy)


def template_path(custom):
    if custom:
        path = Path(custom)
    elif os.getenv("EPLAN_TEMPLATE"):
        path = Path(os.environ["EPLAN_TEMPLATE"])
    else:
        b = Path((bridge.BIN / "platform.txt").read_text("utf-8-sig"))
        relative = Path("EPLAN/O_Data/Electric P8 Data") / b.parent.name / "Templates/EPLAN/IEC_bas001.zw9"
        candidates = [b.parents[4] / "ProgramData" / relative, Path(os.environ["ProgramData"]) / relative]
        path = next((p for p in candidates if p.is_file()), candidates[0])
    if not path.is_absolute() or path.drive.startswith("\\") or path.suffix.lower() != ".zw9" or not path.is_file():
        raise ValueError("Provide the absolute path of a local 2025 .zw9 template")
    return str(path.resolve())


def call(name, args):
    if name not in TOOLS:
        raise ValueError("Unknown tool")
    kw = validate(args, TOOLS[name]["inputSchema"])
    op = name.removeprefix("eplan_")
    if op == "instances":
        return bridge.instances()
    if op == "create":
        kw["template"] = template_path(kw.get("template"))
        if not kw.get("apply"):
            return {"template": kw["template"], "target": str(bridge.PROJECT),
                    "exists": bridge.PROJECT.exists(), "preview": True}
    if op == "draw":
        check_items(kw["items"])
    if op == "pdf":
        folder = bridge.LOCAL / "exports" / uuid.uuid4().hex
        folder.mkdir(parents=True)
        kw["output"] = str(folder / "MCP_Test.pdf")
    return bridge.invoke(op, **kw)


def rpc(req):
    if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
        return failure(None, -32600, "Invalid request")
    if "id" not in req:
        return None
    key, method, params = req["id"], req["method"], req.get("params", {})
    if not isinstance(params, dict):
        return failure(key, -32602, "Expected params object")
    if method == "initialize":
        version = params.get("protocolVersion")
        if version not in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"):
            version = "2025-11-25"
        data = dict(protocolVersion=version, capabilities={"tools": {}},
                    serverInfo={"name": "eplan-2025", "version": "0.1.0"})
    elif method == "ping":
        data = {}
    elif method == "tools/list":
        data = {"tools": list(TOOLS.values())}
    elif method == "tools/call":
        try:
            result = call(params.get("name"), params.get("arguments", {}))
            data = dict(content=[dict(type="text", text=json.dumps(result, ensure_ascii=False))])
        except Exception as exc:
            data = dict(isError=True, content=[dict(type="text", text=str(exc))])
    else:
        return failure(key, -32601, "Method not found")
    return dict(jsonrpc="2.0", id=key, result=data)


def failure(key, code, msg):
    return dict(jsonrpc="2.0", id=key, error=dict(code=code, message=msg))


def serve():
    for line in sys.stdin.buffer:
        try:
            response = rpc(json.loads(line))
        except ValueError:
            response = failure(None, -32700, "Parse error")
        if response is not None:
            print(json.dumps(response, allow_nan=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("command", nargs="?", choices=["serve"]+[t[6:] for t in TOOLS], default="serve")
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--port", type=int)
    for opt in ["template", "page", "project", "library", "query"]:
        parser.add_argument("--"+opt)
    ns = parser.parse_args()
    if ns.command == "serve":
        serve()
    else:
        sys.stdout.reconfigure(encoding="utf-8")
        options = json.loads(ns.plan.read_text("utf-8-sig")) if ns.plan else {}
        options.pop("apply", None)
        options.update({k:v for k,v in vars(ns).items() if k not in ("command", "plan") and v})
        try:
            print(json.dumps(call("eplan_"+ns.command, options), ensure_ascii=False, indent=2))
        except Exception as error:
            sys.exit(str(error))
