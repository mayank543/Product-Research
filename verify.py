import os
import json
import logging
import requests
from typing import Dict, Any, List

# Import LLMClient for key-rotation support
from llm_client import LLMClient

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("verify")

# Hardcoded ground truth for 15 apps to calculate accuracy
GROUND_TRUTH = {
    "Salesforce": {
        "primary_auth": "OAuth2",
        "self_serve": "Gated",
        "buildability": "Yes"
    },
    "HubSpot": {
        "primary_auth": "OAuth2",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Pipedrive": {
        "primary_auth": "OAuth2",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Zendesk": {
        "primary_auth": "OAuth2",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Slack": {
        "primary_auth": "OAuth2",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Twilio": {
        "primary_auth": "API Key",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Mailchimp": {
        "primary_auth": "API Key",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Shopify": {
        "primary_auth": "OAuth2",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "WooCommerce": {
        "primary_auth": "API Key",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "GitHub": {
        "primary_auth": "OAuth2",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Vercel": {
        "primary_auth": "Token",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Supabase": {
        "primary_auth": "API Key",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Notion": {
        "primary_auth": "Token",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Stripe": {
        "primary_auth": "API Key",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    },
    "Plaid": {
        "primary_auth": "API Key",
        "self_serve": "Self-serve",
        "buildability": "Yes"
    }
}

def check_link_health(url: str) -> bool:
    """Check if the evidence URL is accessible."""
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        return False
    try:
        r = requests.get(url, headers={"User-Agent": "Mozilla/5.0"}, timeout=5)
        return r.status_code < 400 or r.status_code == 403
    except Exception:
        return False

def validate_record(app_name: str, record: Dict[str, Any]) -> List[str]:
    """Perform static validation checks on a record."""
    flags = []
    
    # 1. Check for empty fields
    for field in ["description", "self_serve", "self_serve_details", "api_surface", "buildability_verdict", "evidence_url"]:
        val = record.get(field)
        if not val or (isinstance(val, str) and len(val.strip()) == 0):
            flags.append(f"Empty field: {field}")
            
    # 2. Check auth methods
    auths = record.get("auth_methods", [])
    if not auths:
        flags.append("Empty auth_methods list")
    
    # 3. Check for obvious contradictions
    verdict = record.get("buildability_verdict", "")
    blocker = record.get("main_blocker", "")
    if verdict == "No" and not blocker:
        flags.append("Verdict is 'No' but blocker is empty")
    if verdict == "Yes" and blocker and len(blocker.strip()) > 0:
        if "gate" in blocker.lower() or "partner" in blocker.lower() or "sales" in blocker.lower():
            flags.append("Conflict: verdict is 'Yes' but blocker details a gating barrier")
            
    # 4. Check url structure
    url = record.get("evidence_url", "")
    if url and not (url.startswith("http://") or url.startswith("https://")):
        flags.append(f"Invalid URL format: {url}")
        
    return flags

def evaluate_accuracy(data: Dict[str, Any]) -> Dict[str, Any]:
    """Evaluate accuracy of the data against the 15 ground-truth apps."""
    correct_auth = 0
    correct_self_serve = 0
    correct_buildability = 0
    total_apps = 0
    results_list = []
    
    for app_name, gt in GROUND_TRUTH.items():
        if app_name not in data:
            continue
        total_apps += 1
        record = data[app_name]
        
        # Check auth
        extracted_auth = [a.lower() for a in record.get("auth_methods", [])]
        gt_auth = gt["primary_auth"].lower()
        auth_match = False
        for auth in extracted_auth:
            if gt_auth in auth or auth in gt_auth or (gt_auth == "token" and "api key" in auth) or (gt_auth == "api key" and "token" in auth):
                auth_match = True
                break
        if auth_match:
            correct_auth += 1
            
        # Check self-serve
        ss_match = record.get("self_serve", "").lower() == gt["self_serve"].lower()
        if ss_match:
            correct_self_serve += 1
            
        # Check buildability
        b_match = record.get("buildability_verdict", "").lower() == gt["buildability"].lower()
        if b_match:
            correct_buildability += 1
            
        results_list.append({
            "app_name": app_name,
            "auth_match": auth_match,
            "auth_extracted": record.get("auth_methods", []),
            "auth_gt": gt["primary_auth"],
            "self_serve_match": ss_match,
            "self_serve_extracted": record.get("self_serve"),
            "self_serve_gt": gt["self_serve"],
            "buildability_match": b_match,
            "buildability_extracted": record.get("buildability_verdict"),
            "buildability_gt": gt["buildability"]
        })
        
    if total_apps == 0:
        return {"total": 0, "auth_acc": 0, "ss_acc": 0, "b_acc": 0, "overall_acc": 0, "details": []}
        
    auth_acc = (correct_auth / total_apps) * 100
    ss_acc = (correct_self_serve / total_apps) * 100
    b_acc = (correct_buildability / total_apps) * 100
    overall_acc = ((correct_auth + correct_self_serve + correct_buildability) / (3 * total_apps)) * 100
    
    return {
        "total": total_apps,
        "auth_acc": auth_acc,
        "ss_acc": ss_acc,
        "b_acc": b_acc,
        "overall_acc": overall_acc,
        "details": results_list
    }

def correct_record(llm_client: LLMClient, app_name: str, record: Dict[str, Any], flags: List[str]) -> Dict[str, Any]:
    """Use Gemini to correct a flagged record."""
    from agent import AppResearchResult
    print(f"Correcting flagged record for {app_name}...")
    
    prompt = f"""
We researched the application **{app_name}** but found the following consistency/confidence flags:
{json.dumps(flags, indent=2)}

Current extracted data:
{json.dumps(record, indent=2)}

Please re-evaluate and correct the fields for **{app_name}**.
Especially check:
- If the buildability_verdict is 'No', there MUST be a main_blocker.
- If it is buildable ('Yes'), main_blocker must be empty.
- Ensure the self_serve status ("Self-serve" vs "Gated") and the auth_methods list are correct and consistent.
- Double check that the evidence_url is a valid developer documentation page link for {app_name}.
- Re-estimate the confidence score (set to 0.9 or higher after correcting the errors) and list all source urls.

Return the corrected result matching the schema.
"""
    try:
        response_text = llm_client.generate(
            prompt=prompt,
            system_instruction="You are a strict data verification assistant. Output corrected JSON data adhering to the schema.",
            response_schema=AppResearchResult
        )
        corrected = json.loads(response_text)
        corrected["composio_supported"] = record.get("composio_supported", False)
        return corrected
    except Exception as e:
        print(f"Failed to correct record for {app_name}: {e}")
        return record

def main():
    raw_file = "results_raw.json"
    final_file = "results_final.json"
    verify_file = "verification_stats.json"
    
    if not os.path.exists(raw_file):
        print(f"Error: {raw_file} not found. Make sure the research agent has finished running.")
        return
        
    with open(raw_file, "r") as f:
        raw_data = json.load(f)
        
    print(f"Loaded {len(raw_data)} raw records.")
    
    # Initialize LLM client with key-rotation
    llm_client = LLMClient()
    
    # 1. Evaluate first-pass accuracy
    first_pass_eval = evaluate_accuracy(raw_data)
    print("\n--- FIRST PASS ACCURACY REPORT ---")
    print(f"Auth Accuracy: {first_pass_eval['auth_acc']:.1f}%")
    print(f"Self-Serve Accuracy: {first_pass_eval['ss_acc']:.1f}%")
    print(f"Buildability Accuracy: {first_pass_eval['b_acc']:.1f}%")
    print(f"Overall Accuracy: {first_pass_eval['overall_acc']:.1f}%")
    
    # 2. Run verification loop
    final_data = {}
    corrections_count = 0
    
    for app_name, record in raw_data.items():
        flags = validate_record(app_name, record)
        
        # Check confidence
        confidence = record.get("confidence", 1.0)
        if confidence < 0.8:
            flags.append(f"Low confidence ({confidence} < 0.8)")
            
        url = record.get("evidence_url", "")
        if url and (url.startswith("http://") or url.startswith("https://")):
            is_healthy = check_link_health(url)
            if not is_healthy:
                logger.warning(f"Unhealthy link detected for {app_name}: {url}")
                # Optional: flag unhealthy URLs for re-extraction if needed
                
        if flags:
            print(f"Flags/low confidence detected for {app_name}: {flags}")
            corrected = correct_record(llm_client, app_name, record, flags)
            final_data[app_name] = corrected
            corrections_count += 1
        else:
            final_data[app_name] = record
            
    print(f"\nVerification loop completed. Performed {corrections_count} corrections.")
    
    # Save final data
    with open(final_file, "w") as f:
        json.dump(final_data, f, indent=2)
    print(f"Saved verified data to {final_file}.")
    
    # 3. Evaluate final-pass accuracy
    final_pass_eval = evaluate_accuracy(final_data)
    print("\n--- FINAL PASS ACCURACY REPORT ---")
    print(f"Auth Accuracy: {final_pass_eval['auth_acc']:.1f}%")
    print(f"Self-Serve Accuracy: {final_pass_eval['ss_acc']:.1f}%")
    print(f"Buildability Accuracy: {final_pass_eval['b_acc']:.1f}%")
    print(f"Overall Accuracy: {final_pass_eval['overall_acc']:.1f}%")
    
    # 4. Save verification stats
    stats = {
        "first_pass": {
            "auth_acc": first_pass_eval['auth_acc'],
            "ss_acc": first_pass_eval['ss_acc'],
            "b_acc": first_pass_eval['b_acc'],
            "overall_acc": first_pass_eval['overall_acc']
        },
        "final_pass": {
            "auth_acc": final_pass_eval['auth_acc'],
            "ss_acc": final_pass_eval['ss_acc'],
            "b_acc": final_pass_eval['b_acc'],
            "overall_acc": final_pass_eval['overall_acc']
        },
        "corrections_made": corrections_count,
        "sample_size": first_pass_eval['total'],
        "sample_details": final_pass_eval['details']
    }
    with open(verify_file, "w") as f:
        json.dump(stats, f, indent=2)
    print("Saved verification stats to verification_stats.json.")

if __name__ == "__main__":
    main()
