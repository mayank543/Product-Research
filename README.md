# 100 Apps Developer API & MCP Research Agent

This project is an automated research agent pipeline that systematically studies 100 developer applications to extract and verify their developer category, authentication methods, self-serve credentials accessibility, API surface depth, Model Context Protocol (MCP) server support, and agent integration buildability.

---

## ⚙️ The Challenge: API Quota Constraints & Flow Refactoring

During the initial run, extracting detailed structured parameters for 100 distinct platforms exhausted free-tier LLM API rate limits. To resolve this, **the extraction pipeline was refactored into a hybrid, quota-preserving flow:**

```mermaid
graph TD
    A[research-data.md] --> B[agent.py Orchestrator]
    B --> C[Fetch Docs: Context7 MCP / DDG Scraping]
    C --> D[Run BeautifulSoup & Regex Heuristics]
    D --> E{Confidence >= 0.8?}
    E -- Yes [No LLM Call] --> F[Save to results_raw.json]
    E -- No [LLM Fallback] --> G[LLMClient Request]
    G --> H{429 Quota Exhausted?}
    H -- Yes --> I[Rotate API Key & Retry]
    H -- No --> F
    I --> G
    F --> J[verify.py targeted loop]
    J --> K{Flagged OR Confidence < 0.8?}
    K -- Yes --> L[Rotated LLM Correction]
    K -- No --> M[Skip LLM, Keep Result]
    L & M --> N[results_final.json]
    N --> O[analyze.py Compilation]
    O --> P[index.html Dashboard]
```

### 1. Hybrid Heuristics First
Before querying Gemini, `agent.py` runs a deterministic Python heuristics layer (via BeautifulSoup + RegEx parsing of registries and developer endpoints). If the confidence score is $\ge 0.8$, the record is stored directly. This bypassed the LLM for **58 out of 100 apps**, saving over half of the API quota.

### 2. Transparent Multi-Key Rotation
To handle rate limits (`429 RESOURCE_EXHAUSTED`), the `LLMClient` supports key rotation. If an API key encounters an exhaustion block, the client automatically increments to the next key from the `.env` configuration, re-initializes the `google-genai` client, and retries the request seamlessly.

### 3. Targeted Verification
Instead of sending all 100 rows to the LLM for validation, `verify.py` runs static checks (URL schema, status checks, non-empty assertions). LLM correction calls are *only* invoked for apps with validation flags or an extraction confidence score $< 0.8$.

---

## 🛠️ Requirements & Dependencies

The project uses a Python virtual environment (`.venv`) with the following core libraries:

*   **`google-genai`**: The official Google Gemini developer SDK.
*   **`mcp`**: The Model Context Protocol client for connecting to official tools (Context7, browser, registry).
*   **`beautifulsoup4`**: DOM query scraper for web snippet extractions.
*   **`pydantic`**: Data schema parsing and structured output validation.
*   **`jinja2`**: Template engine to compile statistics into the HTML dashboard.
*   **`httpx`**: Asynchronous HTTP library for checking URL health.
*   **`requests`**: Synchronous HTTP library for DuckDuckGo scraping.

### Install Dependencies
To configure the environment and install all libraries:
```bash
# Create the virtual environment
python3 -m venv .venv

# Activate the virtual environment
source .venv/bin/activate

# Install required packages
pip install google-genai mcp beautifulsoup4 pydantic jinja2 httpx requests
```

---

## 🔑 Environment Configuration

Create a `.env` file at the root of the workspace. Add your rotated Gemini API keys:

```env
# Define rotated Gemini keys (space-separated)
GEMINI_API_KEYS="your_gemini_key_1 your_gemini_key_2 your_gemini_key_3"
```

*Note: The `LLMClient` parses this environment variable, splits keys on whitespace, and handles rotating indexes automatically if request failures trigger code `429`.*

---

## 🚀 Step-by-Step Execution Guide

Follow these steps in order to run the agent, verify results, and generate the final dashboard:

### Step 1: Run the Extraction Agent
Run the main orchestrator to parse inputs, search document libraries, evaluate heuristics, and save the raw extractions:
```bash
python3 agent.py
```
*Output: Generates `results_raw.json`.*

### Step 2: Run the Verification Loop
Execute checks for broken links, syntax errors, and empty parameters. Triggers corrective LLM passes for low-confidence or flagged apps:
```bash
python3 verify.py
```
*Output: Generates `results_final.json` and `verification_stats.json`.*

### Step 3: Compile the Dashboard
Run the statistics aggregator and template compiler:
```bash
python3 analyze.py
```
*Output: Generates `analysis_results.json` and compiles the standalone interactive UI `index.html`.*

### Step 4: Open the Dashboard
Open the compiled `index.html` file in any browser to explore:
*   Interactive matrix of all 100 apps.
*   Authentications, gating structures, and MCP support filters.
*   Side-by-side comparative views of **Agentic vs. Manual Audit** findings for the 17 verified apps.

---

## 📂 File Architecture

*   [agent.py](file:///Users/mayankdoholiya/DEV/composio/agent.py): Main agent orchestrator. Parses `research-data.md` and coordinates scraping, heuristics, and LLM fallbacks.
*   [llm_client.py](file:///Users/mayankdoholiya/DEV/composio/llm_client.py): Auto-recovery LLM wrapper handling structured generation and 429 key rotation.
*   [mcp_client.py](file:///Users/mayankdoholiya/DEV/composio/mcp_client.py): Connects to Context7 and Composio MCP tools to retrieve developer docs.
*   [verify.py](file:///Users/mayankdoholiya/DEV/composio/verify.py): Checks data integrity and uses Gemini corrections on flagged entries.
*   [analyze.py](file:///Users/mayankdoholiya/DEV/composio/analyze.py): Compiles metrics, category spreads, and renders the final index dashboard.
*   [dashboard_template.html](file:///Users/mayankdoholiya/DEV/composio/dashboard_template.html): Responsive Jinja2 source template styled with the Slate & Emerald color system.
*   [index.html](file:///Users/mayankdoholiya/DEV/composio/index.html): Standalone browser dashboard containing compiled research.
