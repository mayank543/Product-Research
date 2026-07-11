import os
import re
import json
import time
import urllib.parse
import requests
from bs4 import BeautifulSoup
from typing import List, Dict, Any
from pydantic import BaseModel, Field

# Import our custom MCP client and LLM client
from mcp_client import AppResearcherMCP
from llm_client import LLMClient

# Define the Pydantic schema for structured output
class AppResearchResult(BaseModel):
    app_name: str = Field(description="Name of the application")
    category: str = Field(description="Category of the application")
    description: str = Field(description="One line description of what the application does")
    auth_methods: List[str] = Field(description="Authentication methods supported (e.g., OAuth2, API Key, Basic, Token, Other)")
    self_serve: str = Field(description="Self-serve vs Gated status: Can a developer get credentials ourselves for free or on a trial (Self-serve), or does it need a paid plan, admin approval, or a partnership/contact-sales gate (Gated)")
    self_serve_details: str = Field(description="Details and explanation of the self-serve vs gated status, including free trial availability")
    api_surface: str = Field(description="Details of public APIs (REST, GraphQL, etc.) and their size/breadth")
    existing_mcp: bool = Field(description="Whether there is an existing public Model Context Protocol (MCP) server for this app")
    buildability_verdict: str = Field(description="Buildability verdict: can this be built as an agent toolkit/MCP server today? (Yes/No)")
    main_blocker: str = Field(description="If not buildable, what is the main blocker? (e.g. Gated API, no public API, complex OAuth, partner verification). Omit or empty string if buildable.")
    evidence_url: str = Field(description="Official developer documentation URL or article URL backing this research")
    confidence: float = Field(description="Confidence score of this research result, between 0.0 and 1.0")
    sources: List[str] = Field(description="List of documentation URLs or search result links used as sources")

def search_web(query: str, num_results: int = 5) -> str:
    """Scrape DuckDuckGo HTML search for a query and return formatted snippets."""
    url = "https://html.duckduckgo.com/html/"
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    }
    params = {"q": query}
    try:
        r = requests.get(url, headers=headers, params=params, timeout=10)
        if r.status_code != 200:
            return f"Search returned status {r.status_code}"
            
        soup = BeautifulSoup(r.text, "html.parser")
        results = []
        count = 0
        for result in soup.find_all("div", class_="result"):
            if count >= num_results:
                break
            title_a = result.find("a", class_="result__url")
            snippet_a = result.find("a", class_="result__snippet")
            if title_a and snippet_a:
                title = title_a.text.strip()
                raw_href = title_a["href"]
                parsed = urllib.parse.urlparse(raw_href)
                qs = urllib.parse.parse_qs(parsed.query)
                actual_url = qs.get("uddg", [raw_href])[0]
                snippet = snippet_a.text.strip()
                
                results.append(f"Result {count+1}:\nTitle: {title}\nURL: {actual_url}\nSnippet: {snippet}\n")
                count += 1
        return "\n".join(results)
    except Exception as e:
        return f"Search error: {e}"

# Python extraction layer: BeautifulSoup + regex + heuristics
def heuristic_extract(app_name: str, app_cat: str, app_hint: str, context7_docs: str, composio_status: dict, search_results: str) -> dict:
    full_text = f"{context7_docs}\n{search_results}\n{json.dumps(composio_status)}".lower()
    
    # 1. Auth Methods
    auths = []
    if "oauth2" in full_text or "oauth 2" in full_text or "authorization code flow" in full_text or "client credentials" in full_text:
        auths.append("OAuth2")
    if "api key" in full_text or "api-key" in full_text or "apikey" in full_text:
        auths.append("API Key")
    if "bearer token" in full_text or "personal access token" in full_text or "api token" in full_text:
        auths.append("Token")
    if "basic auth" in full_text or "basic authentication" in full_text:
        auths.append("Basic")
        
    # 2. Self Serve vs Gated
    self_serve = "Gated"
    self_serve_details = ""
    
    gated_keywords = ["contact sales", "request access", "partner-gated", "partnership gate", "contact us", "enterprise plan required", "sales gate", "invite-only"]
    self_serve_keywords = ["free trial", "sandbox", "sign up", "free tier", "create account", "developer sandbox", "register for free", "open source"]
    
    gated_count = sum(1 for kw in gated_keywords if kw in full_text)
    self_serve_count = sum(1 for kw in self_serve_keywords if kw in full_text)
    
    if self_serve_count > gated_count:
        self_serve = "Self-serve"
        self_serve_details = "Heuristically determined: matches developer sign-up or sandbox trial patterns."
    else:
        self_serve = "Gated"
        self_serve_details = "Heuristically determined: matches contact-sales or partnership requirement patterns."
        
    # 3. API Surface
    api_surface = "Undetermined public API surface."
    if "rest api" in full_text or "restful" in full_text:
        api_surface = "REST API found."
    if "graphql" in full_text:
        if api_surface == "REST API found.":
            api_surface = "REST and GraphQL APIs found."
        else:
            api_surface = "GraphQL API found."
            
    # 4. Existing MCP
    existing_mcp = False
    if "mcp server" in full_text or "model context protocol" in full_text:
        existing_mcp = True
        
    # 5. Buildability
    buildability_verdict = "No"
    main_blocker = "Requires developer portal credential access."
    if self_serve == "Self-serve":
        buildability_verdict = "Yes"
        main_blocker = ""
    else:
        main_blocker = "Partner/sales gate required to access API."
        
    # 6. Evidence URL
    evidence_url = ""
    urls = re.findall(r'https?://[^\s<>"]+|www\.[^\s<>"]+', search_results + "\n" + context7_docs)
    developer_urls = [u for u in urls if any(x in u.lower() for x in ["developer", "docs", "api", "github.com", "developer-docs"])]
    if developer_urls:
        evidence_url = developer_urls[0]
    elif urls:
        evidence_url = urls[0]
    else:
        evidence_url = f"https://{app_hint}" if app_hint else ""
        
    evidence_url = re.sub(r'[\.\)\(]+$', '', evidence_url)
    
    # 7. Confidence Score
    confidence = 0.4
    if auths:
        confidence += 0.15
    if self_serve_count > 0 or gated_count > 0:
        confidence += 0.15
    if evidence_url and any(x in evidence_url.lower() for x in ["developer", "docs", "api", "github.com"]):
        confidence += 0.15
    if "rest" in api_surface.lower() or "graphql" in api_surface.lower():
        confidence += 0.15
        
    # 8. Sources
    sources = list(set([evidence_url])) if evidence_url else []
    for u in urls[:3]:
        cleaned_u = re.sub(r'[\.\)\(]+$', '', u)
        if cleaned_u not in sources:
            sources.append(cleaned_u)
            
    return {
        "app_name": app_name,
        "category": app_cat,
        "description": f"A service providing features in the {app_cat} domain.",
        "auth_methods": auths if auths else ["API Key"],
        "self_serve": self_serve,
        "self_serve_details": self_serve_details,
        "api_surface": api_surface,
        "existing_mcp": existing_mcp,
        "buildability_verdict": buildability_verdict,
        "main_blocker": main_blocker,
        "evidence_url": evidence_url,
        "confidence": round(confidence, 2),
        "sources": sources
    }

# Parse research-data.md
def parse_apps(filepath: str) -> List[Dict[str, str]]:
    apps = []
    current_category = "General"
    
    if not os.path.exists(filepath):
        print(f"File {filepath} not found.")
        return apps

    with open(filepath, "r") as f:
        lines = f.readlines()

    category_regex = re.compile(r'^(?:###\s*)?(\d+)\.\s*(.*)')
    row_regex = re.compile(r'^\|\s*(\d+)\s*\|\s*([^|]+)\s*\|\s*([^|]+)\s*\|')

    for line in lines:
        line = line.strip()
        cat_match = category_regex.match(line)
        if cat_match:
            current_category = cat_match.group(2).strip()
            continue
        
        row_match = row_regex.match(line)
        if row_match:
            num = row_match.group(1).strip()
            name = row_match.group(2).strip()
            hint = row_match.group(3).strip()
            
            if num == "#" or "---" in line:
                continue
                
            apps.append({
                "id": int(num),
                "name": name,
                "hint": hint,
                "category": current_category
            })
            
    return apps

def main():
    # Initialize Clients
    llm_client = LLMClient()
    mcp_researcher = AppResearcherMCP()
    
    apps = parse_apps("research-data. md")
    total = len(apps)
    print(f"Parsed {total} apps to research.")
    
    output_file = "results_raw.json"
    results = {}
    if os.path.exists(output_file):
        try:
            with open(output_file, "r") as f:
                results = json.load(f)
            print(f"Loaded existing progress for {len(results)} apps.")
        except Exception as e:
            print(f"Error loading {output_file}: {e}")
            
    for i, app in enumerate(apps):
        app_name = app["name"]
        app_cat = app["category"]
        app_hint = app["hint"]
        
        # Check if already done
        if app_name in results:
            # Migration check: make sure old files have confidence and sources
            if "confidence" not in results[app_name]:
                results[app_name]["confidence"] = 0.95
                results[app_name]["sources"] = [results[app_name].get("evidence_url", "")]
                with open(output_file, "w") as f:
                    json.dump(results, f, indent=2)
            print(f"[{i+1}/{total}] Skipping {app_name} (already done).")
            continue
            
        print(f"\n========================================\n[{i+1}/{total}] Researching: {app_name} ({app_cat}) \n========================================")
        
        # 1. MCP queries
        context7_docs = mcp_researcher.search_docs(app_name)
        composio_status = mcp_researcher.check_composio_integration(app_name)
        
        # 2. Web search
        web_search_results = search_web(f"{app_name} developer API authentication endpoints pricing")
        
        # 3. Heuristic Extraction Pass
        h_data = heuristic_extract(app_name, app_cat, app_hint, context7_docs, composio_status, web_search_results)
        
        # Check if confidence threshold met
        if h_data["confidence"] >= 0.8 and h_data["evidence_url"]:
            print(f"Heuristic extraction SUCCESS (confidence {h_data['confidence']} >= 0.8). Saving directly!")
            h_data["composio_supported"] = composio_status["is_supported"]
            results[app_name] = h_data
            
            # Save incrementally
            with open(output_file, "w") as f:
                json.dump(results, f, indent=2)
                
            time.sleep(1) # brief pause
            continue
            
        # 4. Fallback to Gemini structured extraction
        print(f"Heuristic confidence low ({h_data['confidence']} < 0.8). Calling Gemini structured extraction...")
        
        system_instruction = (
            "You are an expert developer research assistant. Your task is to research and extract "
            "detailed developer-facing information for the given application. Use the provided search results, "
            "MCP documentation details, and integration statuses to formulate your answers. Make sure to estimate "
            "your confidence level (float between 0.0 and 1.0) and lists all URLs used as sources."
        )
        
        prompt = f"""
Research the app: **{app_name}**
Category: {app_cat}
Hint: {app_hint}

MCP Context7 Docs Data (if any):
{context7_docs}

MCP Composio Integration Status:
{json.dumps(composio_status)}

Web Search Results:
{web_search_results}

Find and extract:
1. Category and what it does in one line.
2. Auth method(s) supported (OAuth2, API Key, Basic, Token, Other).
3. Self-serve vs Gated: Can a developer sign up, get credentials, and use the API for free/trial without admin approval or sales/partner contact (Self-serve), or is it gated behind a paid-only plan, admin approval, or a partnership/contact-sales barrier (Gated)?
4. API Surface: Is there a documented REST or GraphQL API? Roughly how broad is it? Are there existing MCP servers?
5. Buildability: Can an agent connect and call skills on this app today? What is the main blocker if not?
6. Evidence: The official developer docs URL or article URL behind this.

Return the result matching the schema, estimating your confidence score and recording all source links used.
"""
        try:
            response_text = llm_client.generate(
                prompt=prompt,
                system_instruction=system_instruction,
                response_schema=AppResearchResult
            )
            
            res_data = json.loads(response_text)
            res_data["composio_supported"] = composio_status["is_supported"]
            
            results[app_name] = res_data
            
            with open(output_file, "w") as f:
                json.dump(results, f, indent=2)
                
            print(f"Successfully researched {app_name} via Gemini. Confidence: {res_data['confidence']}")
            
            # Respect rate limits
            time.sleep(2)
            
        except Exception as e:
            print(f"Failed to process {app_name} via Gemini fallback: {e}. Saving heuristic fallback.")
            h_data["composio_supported"] = composio_status["is_supported"]
            results[app_name] = h_data
            with open(output_file, "w") as f:
                json.dump(results, f, indent=2)
                
    print(f"\nResearch loop completed. Saved {len(results)} apps to {output_file}.")

if __name__ == "__main__":
    main()
