import uvicorn
from fastapi import FastAPI, UploadFile, File
import time
import json

app = FastAPI()

# -----------------------------------------------------------------
# 1. SYNTHETIC CUSTOMER DATA (10 Customers)
# -----------------------------------------------------------------

# CRM server: Dummy customer KYC data
CRM_DATA = {
    "C101": {"name": "Rohan Gupta", "phone": "98xxxxxx01", "city": "Delhi", "kyc_status": "VERIFIED", "age": 30, "existing_emi": 5000},
    "C102": {"name": "Priya Sharma", "phone": "98xxxxxx02", "city": "Mumbai", "kyc_status": "VERIFIED", "age": 45, "existing_emi": 15000},
    "C103": {"name": "Amit Patel", "phone": "98xxxxxx03", "city": "Pune", "kyc_status": "PENDING", "age": 28, "existing_emi": 0}, # KYC Rejection
    "C104": {"name": "Sneha Reddy", "phone": "98xxxxxx04", "city": "Hyderabad", "kyc_status": "VERIFIED", "age": 22, "existing_emi": 2000}, # Score Rejection
    "C105": {"name": "Vikram Singh", "phone": "98xxxxxx05", "city": "Jaipur", "kyc_status": "VERIFIED", "age": 58, "existing_emi": 25000},
    "C106": {"name": "Ananya Rao", "phone": "98xxxxxx06", "city": "Bangalore", "kyc_status": "VERIFIED", "age": 62, "existing_emi": 10000}, # Age Rejection
    "C107": {"name": "Deepak Kumar", "phone": "98xxxxxx07", "city": "Kolkata", "kyc_status": "VERIFIED", "age": 35, "existing_emi": 18000}, # FOIR Rejection
    "C108": {"name": "Meera Iyer", "phone": "98xxxxxx08", "city": "Chennai", "kyc_status": "VERIFIED", "age": 29, "existing_emi": 0},
    "C109": {"name": "Karan Malhotra", "phone": "98xxxxxx09", "city": "Chandigarh", "kyc_status": "VERIFIED", "age": 42, "existing_emi": 40000},
    "C110": {"name": "Zara Khan", "phone": "98xxxxxx10", "city": "Lucknow", "kyc_status": "VERIFIED", "age": 25, "existing_emi": 0},
}

# Offer Mart server: A mock server or API hosting pre-approved loan offers
OFFER_MART_DATA = {
    "C101": {"pre_approved_limit": 100000, "interest_rate": 14.0}, # Happy Path
    "C102": {"pre_approved_limit": 250000, "interest_rate": 12.5},
    "C103": {"pre_approved_limit": 0, "interest_rate": 18.0}, # KYC Pending
    "C104": {"pre_approved_limit": 50000, "interest_rate": 15.0}, # Low Score
    "C105": {"pre_approved_limit": 500000, "interest_rate": 11.5},
    "C106": {"pre_approved_limit": 150000, "interest_rate": 13.5},
    "C107": {"pre_approved_limit": 75000, "interest_rate": 14.5},
    "C108": {"pre_approved_limit": 300000, "interest_rate": 12.0}, # Good for "Needs Docs"
    "C109": {"pre_approved_limit": 0, "interest_rate": 16.0}, # No pre-approved limit
    "C110": {"pre_approved_limit": 200000, "interest_rate": 13.0},
}

# Credit Bureau API: Mock API to fetch credit scores
CREDIT_BUREAU_DATA = {
    "C101": {"credit_score": 780},
    "C102": {"credit_score": 820},
    "C103": {"credit_score": 710},
    "C104": {"credit_score": 680}, # REJECT_SCORE
    "C105": {"credit_score": 790},
    "C106": {"credit_score": 715},
    "C107": {"credit_score": 760},
    "C108": {"credit_score": 775},
    "C109": {"credit_score": 740},
    "C110": {"credit_score": 785},
}

# This mocks the result of analyzing an uploaded salary slip (part of File Upload)
SALARY_ANALYSIS_DATA = {
    "C101": {"net_monthly_salary": 80000},
    "C102": {"net_monthly_salary": 150000},
    "C103": {"net_monthly_salary": 60000},
    "C104": {"net_monthly_salary": 45000}, # Will fail FOIR check if they ask for more
    "C105": {"net_monthly_salary": 250000},
    "C106": {"net_monthly_salary": 90000},
    "C107": {"net_monthly_salary": 55000},
    "C108": {"net_monthly_salary": 120000}, # Salary for "Needs Docs"
    "C109": {"net_monthly_salary": 70000},
    "C110": {"net_monthly_salary": 100000},
}

# -----------------------------------------------------------------
# 2. MOCK API ENDPOINTS
# -----------------------------------------------------------------

@app.get("/crm/{customer_id}")
async def get_crm_details(customer_id: str):
    """(CRM server) Fetches customer KYC details."""
    time.sleep(0.5) # Simulate network latency
    if customer_id in CRM_DATA:
        return CRM_DATA[customer_id]
    return {"error": "Customer not found"}

@app.get("/offers/{customer_id}")
async def get_offer_details(customer_id: str):
    """(Offer Mart server) Fetches pre-approved loan offers."""
    time.sleep(0.5)
    if customer_id in OFFER_MART_DATA:
        return OFFER_MART_DATA[customer_id]
    return {"error": "Offer not found"}

@app.get("/bureau/score/{customer_id}")
async def get_credit_score(customer_id: str):
    """(Credit Bureau API) Fetches a dummy credit score."""
    time.sleep(1) # Simulate a slower API call
    if customer_id in CREDIT_BUREAU_DATA:
        return CREDIT_BUREAU_DATA[customer_id]
    return {"error": "Score not found"}

@app.post("/upload/salary_slip")
async def upload_salary_slip(customer_id: str, file: UploadFile = File(...)):
    """(File Upload) Simulates file upload and analysis."""
    time.sleep(1.5) # Simulate upload and processing
    
    # In a real app, you'd save the file and run OCR/parsing.
    # Here, we just fetch the pre-canned analysis result for that customer.
    if customer_id in SALARY_ANALYSIS_DATA:
        return {
            "file_id": file.filename,
            "status": "UPLOAD_SUCCESS",
            "analysis": SALARY_ANALYSIS_DATA[customer_id]
        }
    return {"error": "Failed to analyze salary"}


if __name__ == "__main__":
    print("Starting mock API servers on http://120.0.0.1:8000")
    print("--- Now running with 10 dummy customers ---")
    uvicorn.run(app, host="127.0.0.1", port=8000)