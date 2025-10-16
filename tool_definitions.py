# This file defines the tools for the OpenAI API.

tools_schema = [
    {
        "type": "function",
        "function": {
            "name": "get_customer_details",
            "description": "(Verification Agent) Fetches customer KYC & pre-approved offer details from CRM and Offer Mart servers.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {
                        "type": "string",
                        "description": "The customer's unique ID, e.g., C101."
                    }
                },
                "required": ["customer_id"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_initial_underwriting",
            "description": "(Underwriting Agent - Part 1) Runs initial underwriting rules based on credit score and requested amount.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string"},
                    "requested_amount": {"type": "number"},
                    "pre_approved_limit": {"type": "number"}
                },
                "required": ["customer_id", "requested_amount", "pre_approved_limit"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "run_final_underwriting_with_docs",
            "description": "(Underwriting Agent - Part 2) Simulates salary slip upload and runs final FOIR check.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_id": {"type": "string"},
                    "requested_amount": {"type": "number"},
                    "requested_tenure_months": {"type": "integer"},
                    "interest_rate": {"type": "number"}
                },
                "required": ["customer_id", "requested_amount", "requested_tenure_months", "interest_rate"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "generate_sanction_letter",
            "description": "(Sanction Letter Generator) Generates a PDF sanction letter with final loan details.",
            "parameters": {
                "type": "object",
                "properties": {
                    "customer_name": {"type": "string"},
                    "customer_id": {"type": "string"},
                    "amount": {"type": "number"},
                    "rate": {"type": "number"},
                    "tenure": {"type": "integer"},
                    "emi": {"type": "number"}
                },
                "required": ["customer_name", "customer_id", "amount", "rate", "tenure", "emi"]
            }
        }
    }
]