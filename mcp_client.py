import requests
import json
import logging
import re

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("mcp_client")

class MCPClient:
    def __init__(self, url: str, headers: dict, client_name: str = "research-agent"):
        self.url = url
        self.headers = headers.copy()
        self.headers.update({
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream"
        })
        self.client_name = client_name
        self.session_id = None

    def initialize(self) -> bool:
        """Initialize the connection and retrieve the session ID."""
        try:
            payload = {
                "jsonrpc": "2.0",
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": self.client_name, "version": "1.0.0"}
                },
                "id": 1
            }
            logger.info(f"Initializing MCP session with {self.url}...")
            r = requests.post(self.url, headers=self.headers, json=payload, timeout=15)
            if r.status_code == 200:
                self.session_id = r.headers.get("mcp-session-id") or r.headers.get("MCP-Session-Id")
                if self.session_id:
                    self.headers["MCP-Session-Id"] = self.session_id
                    logger.info(f"Successfully initialized session: {self.session_id}")
                    return True
                else:
                    logger.warning("No session ID returned in headers.")
            else:
                logger.error(f"Failed to initialize session. Status: {r.status_code}, Body: {r.text}")
        except Exception as e:
            logger.error(f"Error during MCP initialization: {e}")
        return False

    def call_tool(self, tool_name: str, arguments: dict) -> dict:
        """Call a tool on the MCP server."""
        if not self.session_id:
            if not self.initialize():
                logger.error("Cannot call tool: Session not initialized.")
                return {}
        
        try:
            payload = {
                "jsonrpc": "2.0",
                "method": "tools/call",
                "params": {
                    "name": tool_name,
                    "arguments": arguments
                },
                "id": 2
            }
            logger.info(f"Calling tool {tool_name} on {self.url}...")
            r = requests.post(self.url, headers=self.headers, json=payload, timeout=20)
            if r.status_code == 200:
                for line in r.text.split("\n"):
                    if line.startswith("data: "):
                        data_json = json.loads(line[6:])
                        if "error" in data_json:
                            logger.error(f"MCP Tool call returned error: {data_json['error']}")
                            return {}
                        return data_json.get("result", {})
                logger.warning(f"No SSE data frame found in response: {r.text}")
            else:
                logger.error(f"Tool call failed. Status: {r.status_code}, Body: {r.text}")
        except Exception as e:
            logger.error(f"Error calling tool {tool_name}: {e}")
        return {}

    def list_tools(self) -> dict:
        """List all tools on the MCP server."""
        if not self.session_id:
            if not self.initialize():
                return {}
        try:
            payload = {
                "jsonrpc": "2.0",
                "method": "tools/list",
                "params": {},
                "id": 3
            }
            r = requests.post(self.url, headers=self.headers, json=payload, timeout=15)
            if r.status_code == 200:
                for line in r.text.split("\n"):
                    if line.startswith("data: "):
                        data_json = json.loads(line[6:])
                        return data_json.get("result", {})
            else:
                logger.error(f"List tools failed. Status: {r.status_code}, Body: {r.text}")
        except Exception as e:
            logger.error(f"Error listing tools: {e}")
        return {}


class AppResearcherMCP:
    def __init__(self):
        self.context7 = MCPClient(
            url="https://mcp.context7.com/mcp",
            headers={"CONTEXT7_API_KEY": "ctx7sk-4b17b05c-f839-4582-8fb6-410f14c35fe2"}
        )
        self.composio = MCPClient(
            url="https://connect.composio.dev/mcp",
            headers={"x-consumer-api-key": "ck_9XCohMdTlZ7I66dNkNRa"}
        )

    def search_docs(self, app_name: str) -> str:
        """Query Context7 for app documentation."""
        try:
            # 1. Resolve library ID
            logger.info(f"Resolving library ID for {app_name}...")
            res = self.context7.call_tool(
                "resolve-library-id",
                {"libraryName": app_name, "query": f"developer documentation for {app_name}"}
            )
            
            content_list = res.get("content", [])
            text_content = ""
            for item in content_list:
                if item.get("type") == "text":
                    text_content += item.get("text", "")
            
            # Find the library ID from the output text
            match = re.search(r'(?:library ID|library_id|ID):\s*(/[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+)', text_content, re.IGNORECASE)
            if not match:
                # Direct regex search for /org/project format
                match = re.search(r'(/[a-zA-Z0-9_-]+/[a-zA-Z0-9_.-]+)', text_content)
                
            if match:
                lib_id = match.group(1)
                logger.info(f"Found library ID {lib_id} for {app_name}")
                
                # 2. Query documentation
                docs_res = self.context7.call_tool(
                    "query-docs",
                    {"libraryId": lib_id, "query": f"Describe auth methods, API type (REST/GraphQL), and self-serve access for {app_name}"}
                )
                docs_content = docs_res.get("content", [])
                docs_text = ""
                for item in docs_content:
                    if item.get("type") == "text":
                        docs_text += item.get("text", "")
                return docs_text
            else:
                logger.warning(f"Could not resolve Context7 library ID for {app_name}")
        except Exception as e:
            logger.error(f"Error querying docs from Context7 for {app_name}: {e}")
        return ""

    def check_composio_integration(self, app_name: str) -> dict:
        """Check remote-composio tools list for app integration."""
        result = {"is_supported": False, "tools": [], "summary": ""}
        try:
            tools_data = self.composio.list_tools()
            tools_list = tools_data.get("tools", [])
            
            app_lower = app_name.lower().replace(" ", "")
            matched = []
            for tool in tools_list:
                t_name = tool.get("name", "").lower()
                if app_lower in t_name or t_name.startswith(app_lower):
                    matched.append(tool)
                    
            if matched:
                result["is_supported"] = True
                result["tools"] = [t.get("name") for t in matched]
                result["summary"] = f"Composio supports {app_name} with {len(matched)} tools: {', '.join(result['tools'][:5])}"
                logger.info(f"Composio integration found for {app_name}!")
            else:
                # Try search_tools
                search_res = self.composio.call_tool(
                    "COMPOSIO_SEARCH_TOOLS",
                    {"query": app_name}
                )
                content = search_res.get("content", [])
                text_val = ""
                for item in content:
                    if item.get("type") == "text":
                        text_val += item.get("text", "")
                
                if text_val and "no tools" not in text_val.lower() and app_lower in text_val.lower():
                    result["is_supported"] = True
                    result["summary"] = f"Composio Search Result: {text_val[:300]}"
                    logger.info(f"Composio search matches found for {app_name}!")
        except Exception as e:
            logger.error(f"Error checking Composio integration for {app_name}: {e}")
        return result


if __name__ == "__main__":
    researcher = AppResearcherMCP()
    print("Testing stripe docs from Context7...")
    print(researcher.search_docs("Stripe")[:400])
    print("\nTesting github integration from Composio...")
    print(researcher.check_composio_integration("GitHub"))
