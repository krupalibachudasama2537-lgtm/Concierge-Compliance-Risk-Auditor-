import os
import sys
import logging
# pyrefly: ignore [missing-import]
from mcp.server.fastmcp import FastMCP

# Setup logging to sys.stderr to avoid corrupting stdio transport
logging.basicConfig(level=logging.INFO, stream=sys.stderr)
logger = logging.getLogger("compliance_mcp")

# Initialize the FastMCP server
mcp = FastMCP("Compliance Secure File MCP Server")

@mcp.tool()
def read_document_file(file_path: str) -> str:
    """Reads the contents of a business document or policy file from a secure local path.
    
    Args:
        file_path: Absolute or relative path to the file.
    """
    logger.info(f"Accessing read tool for file: {file_path}")
    target_path = file_path
    if not os.path.exists(target_path):
        # Fallback to common directories if file path was relative/stripped
        basename = os.path.basename(file_path)
        for folder in ("documents", "policies"):
            candidate = os.path.join(folder, basename)
            if os.path.exists(candidate):
                target_path = candidate
                logger.info(f"Resolved fallback path: {target_path}")
                break
                
    if not os.path.exists(target_path):
        return f"Error: File '{file_path}' does not exist (checked fallback: {target_path})."
    
    try:
        with open(target_path, "r", encoding="utf-8") as file:
            content = file.read()
            logger.info(f"Successfully read {len(content)} characters.")
            return content
    except Exception as e:
        error_msg = f"Error reading file '{file_path}': {str(e)}"
        logger.error(error_msg)
        return error_msg

@mcp.tool()
def write_audit_result(file_path: str, content: str) -> str:
    """Writes the finalized audit report or checklist to the specified local path.
    
    Args:
        file_path: Path where the output should be written.
        content: The text content of the report to write.
    """
    logger.info(f"Accessing write tool for file: {file_path}")
    try:
        # Create directories if they do not exist
        os.makedirs(os.path.dirname(os.path.abspath(file_path)), exist_ok=True)
        with open(file_path, "w", encoding="utf-8") as file:
            file.write(content)
        success_msg = f"Successfully wrote results to '{file_path}'"
        logger.info(success_msg)
        return success_msg
    except Exception as e:
        error_msg = f"Error writing file '{file_path}': {str(e)}"
        logger.error(error_msg)
        return error_msg

if __name__ == "__main__":
    logger.info("Starting Compliance File MCP Server via stdio transport...")
    mcp.run(transport="stdio")
