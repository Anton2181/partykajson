import asyncio
import json
from typing import Dict, Any, List

from fastapi import FastAPI, WebSocket, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Initialize FastAPI
app = FastAPI(title="Partyka Solver API")

# Setup CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Allow all origins for local dev
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

try:
    from src.runtime import BASE_DIR, CONFIG_PATH, script_command, parse_solver_progress
except ImportError:
    from runtime import BASE_DIR, CONFIG_PATH, script_command, parse_solver_progress

# --- Models ---
class ConfigUpdate(BaseModel):
    ladder: List[str]
    penalty_ratio: float
    effort_threshold: float
    time_limit_seconds: float

# --- Helpers ---
def load_config() -> Dict[str, Any]:
    if not CONFIG_PATH.exists():
        return {}
    with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
        return json.load(f)

def save_config(config: Dict[str, Any]):
    with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
        json.dump(config, f, indent=4, ensure_ascii=False)

async def run_script(script_name: str, args: List[str] | None = None):
    """Runs a Python script from src/ as a subprocess."""
    cmd = script_command(script_name, args)

    process = await asyncio.create_subprocess_exec(
        *cmd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=BASE_DIR,
    )
    
    stdout, stderr = await process.communicate()
    
    if process.returncode != 0:
        raise HTTPException(status_code=500, detail=f"Script failed: {stderr.decode()}")
    
    return {"status": "success", "output": stdout.decode()}

# --- Endpoints ---

@app.get("/api/config")
def get_config():
    return load_config()

@app.post("/api/config")
def update_config(update: ConfigUpdate):
    config = load_config()
    config["ladder"] = update.ladder
    config["penalty_ratio"] = update.penalty_ratio
    config["effort_threshold"] = update.effort_threshold
    config["time_limit_seconds"] = update.time_limit_seconds
    save_config(config)
    return {"status": "updated", "config": config}

@app.post("/api/run/download")
async def run_download():
    return await run_script("step_01_download_data.py")

@app.post("/api/run/aggregate")
async def run_aggregate():
    # Run step 2 and 3 together as "Aggregate" usually implies getting data ready
    await run_script("step_02_convert_data.py")
    return await run_script("step_03_aggregate_groups.py")

@app.post("/api/run/export")
async def run_export():
    return await run_script("step_05_export_csv.py")

@app.websocket("/api/solve/live")
async def websocket_solve(websocket: WebSocket):
    await websocket.accept()
    
    cmd = script_command("step_04_run_solver.py")

    process = None
    try:
        process = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=BASE_DIR,
        )
        
        # Read line by line
        while True:
            line = await process.stdout.readline()
            if not line:
                break
            
            line_str = line.decode().strip()
            
            data = {"raw": line_str}
            parsed = parse_solver_progress(line_str)
            if parsed is not None:
                data["parsed"] = parsed

            await websocket.send_json(data)

        await process.wait()
        await websocket.send_json({"status": "complete" if process.returncode == 0 else "failed",
                                   "return_code": process.returncode})
        
    except Exception as e:
        await websocket.send_json({"error": str(e)})
    finally:
        if process is not None and process.returncode is None:
            process.terminate()
            await process.wait()
        await websocket.close()

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
