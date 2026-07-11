import os
import json
from collections import Counter
from typing import Dict, Any, List

def run_analysis():
    final_file = "results_final.json"
    verify_file = "verification_stats.json"
    
    if not os.path.exists(final_file):
        print(f"Error: {final_file} not found.")
        return
        
    with open(final_file, "r") as f:
        data = json.load(f)
        
    print(f"Analyzing {len(data)} records...")
    
    # 1. General counts
    total = len(data)
    
    # 2. Auth methods distribution
    auth_list = []
    for app, record in data.items():
        auths = record.get("auth_methods", [])
        # Standardize names
        for a in auths:
            a_lower = a.lower()
            if "oauth" in a_lower:
                auth_list.append("OAuth2")
            elif "api key" in a_lower or "apikey" in a_lower:
                auth_list.append("API Key")
            elif "basic" in a_lower:
                auth_list.append("Basic")
            elif "token" in a_lower:
                auth_list.append("Token")
            else:
                auth_list.append("Other")
    auth_counts = dict(Counter(auth_list))
    
    # 3. Gating distribution
    gating_list = []
    category_gating = {} # Category -> {Self-serve: X, Gated: Y}
    for app, record in data.items():
        gating = record.get("self_serve", "Gated")
        cat = record.get("category", "General")
        
        # Standardize gating name
        if "self-serve" in gating.lower() or "free" in gating.lower() or gating.lower() == "self_serve":
            gating_val = "Self-serve"
        else:
            gating_val = "Gated"
            
        gating_list.append(gating_val)
        
        if cat not in category_gating:
            category_gating[cat] = {"Self-serve": 0, "Gated": 0}
        category_gating[cat][gating_val] += 1
        
    gating_counts = dict(Counter(gating_list))
    
    # 4. Buildability distribution
    build_list = []
    for app, record in data.items():
        verdict = record.get("buildability_verdict", "No")
        if verdict.lower() == "yes":
            build_list.append("Yes")
        else:
            build_list.append("No")
    build_counts = dict(Counter(build_list))
    
    # 5. Blockers analysis
    blocker_list = []
    for app, record in data.items():
        verdict = record.get("buildability_verdict", "No")
        if verdict == "No":
            blocker = record.get("main_blocker", "Gated API")
            if not blocker:
                blocker = "Gated API / Partnership required"
            # Categorize blocker
            b_lower = blocker.lower()
            if "partner" in b_lower or "sales" in b_lower or "outreach" in b_lower or "contact" in b_lower:
                blocker_list.append("Partner-gated / Sales-only")
            elif "no public api" in b_lower or "no api" in b_lower or "private api" in b_lower:
                blocker_list.append("No Public API")
            elif "paid" in b_lower or "billing" in b_lower or "pricing" in b_lower:
                blocker_list.append("Paid Plan Required")
            elif "mcp" in b_lower:
                blocker_list.append("Already has MCP")
            else:
                blocker_list.append("Complex Auth/Technical Limits")
    blocker_counts = dict(Counter(blocker_list))
    
    # 6. Easy Wins vs Outreach Needed
    easy_wins = []
    outreach_needed = []
    
    for app, record in data.items():
        verdict = record.get("buildability_verdict", "No")
        self_serve = record.get("self_serve", "Gated")
        existing_mcp = record.get("existing_mcp", False)
        
        is_self_serve = "self-serve" in self_serve.lower() or "free" in self_serve.lower() or self_serve.lower() == "self_serve"
        
        app_info = {
            "name": app,
            "category": record.get("category"),
            "description": record.get("description"),
            "auth": record.get("auth_methods"),
            "url": record.get("evidence_url")
        }
        
        if verdict == "Yes" and is_self_serve and not existing_mcp:
            easy_wins.append(app_info)
        elif not is_self_serve or verdict == "No":
            app_info["blocker"] = record.get("main_blocker") or "Partner/Sales barrier"
            outreach_needed.append(app_info)
            
    # 7. Verification Stats loading
    v_stats = {}
    if os.path.exists(verify_file):
        with open(verify_file, "r") as f:
            v_stats = json.load(f)
            
    # Prepare analysis results JSON
    analysis = {
        "total_apps": total,
        "auth_distribution": auth_counts,
        "gating_distribution": gating_counts,
        "category_gating": category_gating,
        "buildability_distribution": build_counts,
        "blocker_distribution": blocker_counts,
        "easy_wins_count": len(easy_wins),
        "outreach_needed_count": len(outreach_needed),
        "easy_wins": easy_wins[:15], # Top 15 easy wins
        "outreach_needed": outreach_needed[:15],
        "verification": v_stats
    }
    
    output_file = "analysis_results.json"
    with open(output_file, "w") as f:
        json.dump(analysis, f, indent=2)
    print(f"Saved analysis to {output_file}.")
    
    # Compile base HTML file with the data injected
    compile_dashboard(data, analysis)

def compile_dashboard(raw_data: Dict[str, Any], analysis: Dict[str, Any]):
    """Compile index.html using the raw records and analysis stats."""
    import jinja2
    template_file = "dashboard_template.html"
    if not os.path.exists(template_file):
        print(f"Error: {template_file} not found. Creating a base dashboard template first.")
        return
        
    with open(template_file, "r") as f:
        template_str = f.read()
        
    template = jinja2.Template(template_str)
    
    # Inject JSON structures as safe javascript variables
    rendered_html = template.render(
        apps_json=json.dumps(raw_data, indent=2),
        analysis_json=json.dumps(analysis, indent=2)
    )
    
    with open("index.html", "w") as f:
        f.write(rendered_html)
    print("Compiled final index.html dashboard successfully!")

if __name__ == "__main__":
    run_analysis()
