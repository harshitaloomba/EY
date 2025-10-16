import httpx
import json
from fpdf import FPDF
import time

# Base URL for our mock servers
BASE_URL = "http://127.0.0.1:8000"

# --- HELPER: EMI Calculator ---
def _calculate_emi(principal, rate_percent, tenure_months):
    """Helper to calculate EMI."""
    if tenure_months == 0:
        return 0
    monthly_rate = (rate_percent / 12) / 100
    if monthly_rate == 0:
        return principal / tenure_months
    
    emi = principal * monthly_rate * (
        (1 + monthly_rate) ** tenure_months
    ) / (
        ((1 + monthly_rate) ** tenure_months) - 1
    )
    return round(emi, 2)

# --- HELPER: Fetch data from mock APIs ---
# These simulate internal calls the underwriting tool would make
def _get_customer_data(customer_id):
    with httpx.Client() as client:
        crm_resp = client.get(f"{BASE_URL}/crm/{customer_id}")
        offer_resp = client.get(f"{BASE_URL}/offers/{customer_id}")
        score_resp = client.get(f"{BASE_URL}/bureau/score/{customer_id}")
        salary_resp = client.post(f"{BASE_URL}/upload/salary_slip?customer_id={customer_id}", files={"file": ("dummy.pdf", b"")})
        
        return {
            "crm": crm_resp.json(),
            "offer": offer_resp.json(),
            "bureau": score_resp.json(),
            "salary": salary_resp.json().get("analysis", {})
        }

# -----------------------------------------------------------------
# WORKER AGENT 1: Verification Agent (Simplified)
# -----------------------------------------------------------------
def get_customer_details(customer_id: str) -> str:
    """
    (Verification Agent)
    Fetches basic customer KYC, age, and existing EMI.
    """
    print(f"\n[Tool Call: get_customer_details for {customer_id}]")
    try:
        with httpx.Client() as client:
            crm_response = client.get(f"{BASE_URL}/crm/{customer_id}")
            crm_response.raise_for_status()
            crm_data = crm_response.json()
            
            if crm_data.get("kyc_status") != "VERIFIED":
                return json.dumps({
                    "status": "REJECT_KYC",
                    "message": f"Customer KYC is {crm_data.get('kyc_status')}. Cannot proceed."
                })
            
            # Send back all data needed for the application
            return json.dumps({
                "status": "SUCCESS",
                "name": crm_data.get("name"),
                "age": crm_data.get("age"),
                "existing_emi": crm_data.get("existing_emi")
            })
            
    except httpx.HTTPStatusError as e:
        return json.dumps({"status": "ERROR", "message": f"API error: {e}"})

# -----------------------------------------------------------------
# WORKER AGENT 2: The NEW Full Underwriting Agent
# -----------------------------------------------------------------
def run_full_underwriting_decision(customer_id: str, requested_amount: float, requested_tenure_months: int) -> str:
    """
    (Full Underwriting Agent)
    Runs a realistic, multi-step loan decision process.
    This single tool checks age, credit score, adjusts interest, and calculates FOIR.
    """
    print(f"\n[Tool Call: run_full_underwriting for {customer_id}]")
    
    # 1. Fetch all required data from internal systems
    try:
        data = _get_customer_data(customer_id)
        age = data["crm"].get("age", 0)
        existing_emi = data["crm"].get("existing_emi", 0)
        base_rate = data["offer"].get("interest_rate", 15.0) # Default 15% if no offer
        credit_score = data["bureau"].get("credit_score", 0)
        salary = data["salary"].get("net_monthly_salary", 0)
    except Exception as e:
        return json.dumps({"status": "REJECT_SYSTEM", "message": f"Error fetching customer data: {e}"})

    # --- RULE 1: Age Check ---
    if not (21 <= age <= 60):
        return json.dumps({
            "status": "REJECT_AGE",
            "message": f"Loan rejected. Applicant must be between 21 and 60. Your age is {age}."
        })

    # --- RULE 2: Credit Score Check ---
    if credit_score < 720:
        return json.dumps({
            "status": "REJECT_SCORE",
            "message": f"Loan rejected. Your credit score of {credit_score} is below our minimum of 720."
        })

    # --- RULE 3: Adjust Interest Rate based on Credit Score Tier ---
    final_interest_rate = base_rate
    if 720 <= credit_score < 750:
        final_interest_rate += 1.5  # Add 150 BPS (1.5%) for "standard" scores
    # Scores > 750 get the best (base) rate

    # --- RULE 4: Calculate New EMI ---
    new_emi = _calculate_emi(requested_amount, final_interest_rate, requested_tenure_months)

    # --- RULE 5: FOIR Calculation ---
    if salary == 0:
        return json.dumps({"status": "REJECT_SYSTEM", "message": "Error: Could not verify salary."})
    
    total_emi = existing_emi + new_emi
    foir_percentage = (total_emi / salary)
    
    # --- RULE 6: FOIR Check ---
    if foir_percentage > 0.50:
        return json.dumps({
            "status": "REJECT_FOIR",
            "message": f"Loan rejected. Your total monthly EMIs (₹{total_emi:,.0f}) would exceed 50% of your salary (₹{salary:,.0f})."
        })

    # --- All Rules Passed: APPROVE ---
    return json.dumps({
        "status": "APPROVE_FINAL",
        "message": "Congratulations! Your loan has passed all checks.",
        "final_amount": requested_amount,
        "final_rate": final_interest_rate,
        "final_tenure": requested_tenure_months,
        "calculated_emi": new_emi
    })


# -----------------------------------------------------------------
# WORKER AGENT 3: Sanction Letter Generator (Unchanged)
# -----------------------------------------------------------------
def generate_sanction_letter(customer_name: str, customer_id: str, amount: float, rate: float, tenure: int, emi: float) -> str:
    """
    (Sanction Letter Generator)
    Generates a PDF sanction letter with customer and loan details.
    """
    print(f"\n[Tool Call: generate_sanction_letter]")
    
    pdf = FPDF()
    pdf.add_page()
    pdf.set_font("Arial", 'B', 16)
    
    pdf.cell(0, 10, 'Personal Loan Sanction Letter', 0, 1, 'C')
    pdf.ln(10)
    
    pdf.set_font("Arial", '', 12)
    pdf.cell(0, 10, f"Date: {time.strftime('%Y-%m-%d')}", 0, 1)
    pdf.cell(0, 10, f"Customer ID: {customer_id}", 0, 1)
    pdf.cell(0, 10, f"Dear {customer_name},", 0, 1)
    pdf.ln(5)
    
    pdf.multi_cell(0, 5, f"We are pleased to inform you that your personal loan has been approved. The details are as follows:")
    pdf.ln(5)
    
    pdf.set_font("Arial", 'B', 12)
    pdf.cell(60, 10, "Loan Amount:", 1)
    pdf.cell(0, 10, f"Rs. {amount:,.2f}", 1, 1)
    
    pdf.cell(60, 10, "Interest Rate:", 1)
    pdf.cell(0, 10, f"{rate:.2f} % p.a.", 1, 1)
    
    pdf.cell(60, 10, "Loan Tenure:", 1)
    pdf.cell(0, 10, f"{tenure} months", 1, 1)
    
    pdf.cell(60, 10, "EMI:", 1)
    pdf.cell(0, 10, f"Rs. {emi:,.2f}", 1, 1)
    
    pdf.ln(10)
    pdf.set_font("Arial", 'I', 10)
    pdf.cell(0, 5, "This is a system-generated document and does not require a signature.", 0, 1, 'C')
    
    file_path = f"sanction_letter_{customer_id}.pdf"
    pdf.output(file_path)
    
    return json.dumps({
        "status": "SUCCESS",
        "file_path": file_path
    })