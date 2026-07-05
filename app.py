import os
import sys
import uuid
import json
import logging
import hashlib
import secrets
from typing import Any, List
from pydantic import BaseModel
from fastapi import FastAPI, HTTPException, Request, Depends, Header, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

# Add current workspace directory to path to ensure main can be imported
sys.path.append(os.path.dirname(os.path.abspath(__file__)))

from main import workflow
# pyrefly: ignore [missing-import]
from google.adk.sessions.in_memory_session_service import InMemorySessionService
# pyrefly: ignore [missing-import]
from google.adk.runners import Runner
# pyrefly: ignore [missing-import]
from google.genai import types

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("compliance_web")

app = FastAPI(title="Compliance Concierge Dashboard")

# Enable CORS for local development
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Shared in-memory session service
session_service = InMemorySessionService()

# In-memory store for active runner states (session_id -> state dict)
active_runners = {}
# In-memory session tokens mapping (token -> username)
active_tokens = {}

USERS_FILE = "users.json"

def hash_password(password: str, salt_hex: str = None) -> tuple[str, str]:
    if salt_hex is None:
        salt = os.urandom(16)
        salt_hex = salt.hex()
    else:
        salt = bytes.fromhex(salt_hex)
    pw_hash = hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), salt, 100000)
    return pw_hash.hex(), salt_hex

def verify_password(password: str, pw_hash_hex: str, salt_hex: str) -> bool:
    new_hash, _ = hash_password(password, salt_hex)
    return new_hash == pw_hash_hex

def load_users() -> dict:
    if os.path.exists(USERS_FILE):
        try:
            with open(USERS_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error loading users: {e}")
            return {}
    return {}

def save_users(users: dict):
    try:
        with open(USERS_FILE, "w", encoding="utf-8") as f:
            json.dump(users, f, indent=4)
    except Exception as e:
        logger.error(f"Error saving users: {e}")

class AuthRequest(BaseModel):
    username: str
    password: str

class AuditRequest(BaseModel):
    file_path: str

class ApproveRequest(BaseModel):
    session_id: str
    approved: bool

# Token validation dependency
def get_current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication token required")
    token = authorization[7:]
    if token not in active_tokens:
        raise HTTPException(status_code=401, detail="Invalid or expired authentication token")
    return active_tokens[token]

# Authentication Endpoints
@app.post("/api/auth/signup")
def signup(req: AuthRequest):
    username = req.username.strip()
    password = req.password
    if not username or not password:
        raise HTTPException(status_code=400, detail="Username and password cannot be empty")
    
    users = load_users()
    if username in users:
        raise HTTPException(status_code=400, detail="Username already exists")
        
    pw_hash, salt = hash_password(password)
    users[username] = {
        "hash": pw_hash,
        "salt": salt
    }
    save_users(users)
    return {"message": "User registered successfully"}

@app.post("/api/auth/login")
def login(req: AuthRequest):
    username = req.username.strip()
    password = req.password
    
    users = load_users()
    if username not in users:
        raise HTTPException(status_code=401, detail="Invalid username or password")
        
    user_data = users[username]
    if not verify_password(password, user_data["hash"], user_data["salt"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")
        
    token = secrets.token_hex(32)
    active_tokens[token] = username
    return {"token": token, "username": username}

@app.post("/api/auth/logout")
def logout(request: Request):
    auth_header = request.headers.get("Authorization")
    if auth_header and auth_header.startswith("Bearer "):
        token = auth_header[7:]
        if token in active_tokens:
            del active_tokens[token]
    return {"message": "Logged out successfully"}

@app.get("/api/auth/me")
def get_me(username: str = Depends(get_current_user)):
    return {"username": username}

class AuditRequest(BaseModel):
    file_path: str

class ApproveRequest(BaseModel):
    session_id: str
    approved: bool

@app.get("/api/documents")
def list_documents(username: str = Depends(get_current_user)):
    """Lists the available sample documents in the documents folder."""
    docs = []
    doc_dir = "documents"
    if os.path.exists(doc_dir):
        for filename in os.listdir(doc_dir):
            if filename.endswith(".txt"):
                file_path = os.path.join(doc_dir, filename)
                try:
                    with open(file_path, "r", encoding="utf-8") as f:
                        preview = f.read(400)
                except Exception as e:
                    logger.error(f"Error reading preview for {filename}: {e}")
                    preview = ""
                docs.append({
                    "name": filename,
                    "path": f"documents/{filename}",
                    "preview": preview
                })
    return docs

@app.post("/api/upload")
async def upload_document(file: UploadFile = File(...), username: str = Depends(get_current_user)):
    """Uploads a custom document file (.txt) to the documents folder."""
    if not file.filename.endswith(".txt"):
        raise HTTPException(status_code=400, detail="Only .txt files are allowed")
    
    safe_name = os.path.basename(file.filename)
    os.makedirs("documents", exist_ok=True)
    file_path = os.path.join("documents", safe_name)
    
    try:
        content = await file.read()
        try:
            decoded_content = content.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(status_code=400, detail="File must be a valid UTF-8 text file")
            
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(decoded_content)
            
        return {"message": "File uploaded successfully", "filename": safe_name}
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error uploading file: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to save file: {str(e)}")

@app.post("/api/audit")
async def start_audit(request: AuditRequest, username: str = Depends(get_current_user)):
    """Starts the compliance audit workflow for a specific document."""
    session_id = uuid.uuid4().hex
    
    # Initialize a new runner for the session
    runner = Runner(
        node=workflow,
        session_service=session_service,
        auto_create_session=True
    )
    
    # Prepare the initial user message (file path to audit)
    user_message = types.Content(
        role="user",
        parts=[types.Part.from_text(text=request.file_path)]
    )
    
    current_message = user_message
    invocation_id = None
    
    interrupted = False
    confirmation_requested = None
    adk_fc_ids = {}
    adk_fc_args = {}
    
    try:
        # Run the workflow asynchronously
        async for event in runner.run_async(
            user_id=username,
            session_id=session_id,
            new_message=current_message,
            invocation_id=invocation_id
        ):
            # Extract and map human confirmation IDs
            if event.content and event.content.parts:
                for part in event.content.parts:
                    fc = part.function_call
                    if fc and fc.name == "adk_request_confirmation" and fc.args:
                        orig_fc = fc.args.get("originalFunctionCall")
                        if orig_fc and "id" in orig_fc:
                            adk_fc_ids[orig_fc["id"]] = fc.id
                            adk_fc_args[orig_fc["id"]] = orig_fc.get("args")
            
            # Detect human approval block
            if event.actions and event.actions.requested_tool_confirmations:
                interrupted = True
                confirmation_requested = event.actions.requested_tool_confirmations
                invocation_id = event.invocation_id
        
        # If the workflow paused for human confirmation
        if interrupted and confirmation_requested:
            active_runners[session_id] = {
                "runner": runner,
                "invocation_id": invocation_id,
                "adk_fc_ids": adk_fc_ids,
                "adk_fc_args": adk_fc_args,
                "confirmation": confirmation_requested
            }
            
            remediations = []
            for fc_id, confirmation in confirmation_requested.items():
                orig_args = adk_fc_args.get(fc_id, confirmation.payload)
                if orig_args and "remediations" in orig_args:
                    remediations = orig_args["remediations"]
                    
            return {
                "session_id": session_id,
                "status": "AWAITING_APPROVAL",
                "remediations": remediations
            }
            
        return {
            "session_id": session_id,
            "status": "COMPLETED"
        }
        
    except Exception as e:
        logger.error(f"Audit failed for session {session_id}: {e}")
        return {
            "session_id": session_id,
            "status": "FAILED",
            "error": str(e)
        }

@app.post("/api/approve")
async def approve_remediation(request: ApproveRequest, username: str = Depends(get_current_user)):
    """Processes the user's decision (y/n) and resumes the paused workflow."""
    session_id = request.session_id
    approved = request.approved
    
    if session_id not in active_runners:
        raise HTTPException(status_code=404, detail="Active session not found or already completed")
        
    state = active_runners.pop(session_id)
    runner = state["runner"]
    invocation_id = state["invocation_id"]
    adk_fc_ids = state["adk_fc_ids"]
    adk_fc_args = state["adk_fc_args"]
    confirmation_requested = state["confirmation"]
    
    # Construct the FunctionResponse for the confirmation tool
    current_message = None
    for fc_id, confirmation in confirmation_requested.items():
        adk_id = adk_fc_ids.get(fc_id, fc_id)
        current_message = types.Content(
            role="user",
            parts=[
                types.Part(
                    function_response=types.FunctionResponse(
                        name="adk_request_confirmation",
                        id=adk_id,
                        response={"confirmed": approved}
                    )
                )
            ]
        )
        break  # Handle the first confirmation request
        
    interrupted = False
    confirmation_requested = None
    
    try:
        # Resume the runner execution
        async for event in runner.run_async(
            user_id=username,
            session_id=session_id,
            new_message=current_message,
            invocation_id=invocation_id
        ):
            if event.content and event.content.parts:
                for part in event.content.parts:
                    fc = part.function_call
                    if fc and fc.name == "adk_request_confirmation" and fc.args:
                        orig_fc = fc.args.get("originalFunctionCall")
                        if orig_fc and "id" in orig_fc:
                            adk_fc_ids[orig_fc["id"]] = fc.id
                            adk_fc_args[orig_fc["id"]] = orig_fc.get("args")
            
            if event.actions and event.actions.requested_tool_confirmations:
                interrupted = True
                confirmation_requested = event.actions.requested_tool_confirmations
                invocation_id = event.invocation_id
                
        if interrupted and confirmation_requested:
            # Re-save the state if another confirmation is requested
            active_runners[session_id] = {
                "runner": runner,
                "invocation_id": invocation_id,
                "adk_fc_ids": adk_fc_ids,
                "adk_fc_args": adk_fc_args,
                "confirmation": confirmation_requested
            }
            remediations = []
            for fc_id, confirmation in confirmation_requested.items():
                orig_args = adk_fc_args.get(fc_id, confirmation.payload)
                if orig_args and "remediations" in orig_args:
                    remediations = orig_args["remediations"]
            return {
                "session_id": session_id,
                "status": "AWAITING_APPROVAL",
                "remediations": remediations
            }
            
        return {
            "session_id": session_id,
            "status": "COMPLETED"
        }
    except Exception as e:
        logger.error(f"Resume failed for session {session_id}: {e}")
        return {
            "session_id": session_id,
            "status": "FAILED",
            "error": str(e)
        }

@app.get("/api/audit/status/{session_id}")
async def get_audit_status(session_id: str, username: str = Depends(get_current_user)):
    """Retrieves all session events and parses them into a timeline trace."""
    # First try default app name "ComplianceWorkflow"
    session = await session_service.get_session(
        app_name="ComplianceWorkflow",
        user_id=username,
        session_id=session_id
    )
    # Fallback to "default" app name
    if not session:
        session = await session_service.get_session(
            app_name="default",
            user_id=username,
            session_id=session_id
        )
        
    if not session:
        raise HTTPException(status_code=404, detail="Audit session not found")
        
    timeline = []
    for event in session.events:
        text = ""
        fc_list = []
        fr_list = []
        
        if event.content and event.content.parts:
            for part in event.content.parts:
                if part.text:
                    text += part.text
                elif part.function_call:
                    fc_list.append({
                        "name": part.function_call.name,
                        "args": part.function_call.args
                    })
                elif part.function_response:
                    fr_list.append({
                        "name": part.function_response.name,
                        "response": part.function_response.response
                    })
                    
        # Skip internal framework events to keep UI trace neat
        if fc_list and fc_list[0]["name"] == "adk_request_confirmation":
            continue
            
        timeline.append({
            "author": event.author,
            "timestamp": event.timestamp,
            "text": text,
            "function_calls": fc_list,
            "function_responses": fr_list,
            "output": event.output
        })
        
    return {
        "session_id": session_id,
        "timeline": timeline
    }

@app.get("/api/receipt")
def get_receipt(username: str = Depends(get_current_user)):
    """Reads and returns the content of the remediation receipt if it exists."""
    receipt_file = "remediation_receipt.json"
    if os.path.exists(receipt_file):
        try:
            with open(receipt_file, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception as e:
            logger.error(f"Error reading receipt file: {e}")
            pass
    return None

# Mount static folder to serve frontend html assets
os.makedirs("static", exist_ok=True)
app.mount("/", StaticFiles(directory="static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
