import streamlit as st
import os
import json
import re
from dotenv import load_dotenv

# Use LangChain to connect to the local Ollama model
from langchain_ollama import ChatOllama
from langchain_core.messages import HumanMessage, SystemMessage, AIMessage

# Import the tool functions
from tools_no_langgraph import (
    get_customer_details, 
    run_full_underwriting_decision,
    generate_sanction_letter,
    _calculate_emi
)

# Load .env file
load_dotenv()

# --- 1. Client and Tool Setup ---

# We only need ONE client, for chatting.
# We will NOT ask it to output JSON, as it's unreliable.
chat_llm = ChatOllama(model="gemma:2b", temperature=0.2)


# --- 2. Helper Functions for Parsing ---

def extract_loan_details(text: str):
    """
    Uses Python regex to find the amount and tenure.
    This is much more reliable than asking the local LLM.
    """
    amount = None
    tenure = None
    
    # Remove commas to help with matching
    text_clean = text.replace(",", "").lower()
    
    # 1. Find Amount (e.g., "50000", "150000", "1.5 lakh")
    amount_match = re.search(r"(\d+)\s*(k|lakh|thousand)?", text_clean)
    if amount_match:
        num = float(amount_match.group(1))
        multiplier_str = amount_match.group(2)
        if multiplier_str == "k" or multiplier_str == "thousand":
            amount = num * 1000
        elif multiplier_str == "lakh":
            amount = num * 100000
        else:
            amount = num

    # 2. Find Tenure (e.g., "12 months", "2 years", "24m")
    tenure_match = re.search(r"(\d+)\s*(month|m|year|y)", text_clean)
    if tenure_match:
        num = int(tenure_match.group(1))
        unit = tenure_match.group(2)
        if unit == "year" or unit == "y":
            tenure = num * 12
        else:
            tenure = num
            
    return amount, tenure

# --- 3. Streamlit Session State Initialization ---
st.title("🤖 NBFC Loan Sales Agent (Realistic Rules)")
st.markdown("Powered by 100% free, local Ollama (Gemma)")

if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant", "content": "Hello! I'm your personal loan assistant. To get started, could you please provide your customer ID?"}
    ]

if "app_state" not in st.session_state:
    st.session_state.app_state = {
        "app_stage": "awaiting_id", # This is our State Machine
        "customer_id": None,
        "customer_name": None,
        "age": None,
        "existing_emi": None
    }

# --- 4. Chat History Display ---
for msg in st.session_state.messages:
    st.chat_message(msg["role"]).write(msg["content"])

# --- 5. Main Chat Logic (The New State Machine) ---
if prompt := st.chat_input("Your response..."):
    # Add user's message to display
    st.session_state.messages.append({"role": "user", "content": prompt})
    st.chat_message("user").write(prompt)

    app_state = st.session_state.app_state
    
    with st.chat_message("assistant"):
        with st.spinner("Agent is processing..."):
            
            response_text = "" # This will be our bot's reply

            # -----------------------------------------------------------------
            # STAGE 1: AWAITING CUSTOMER ID
            # -----------------------------------------------------------------
            if app_state["app_stage"] == "awaiting_id":
                customer_id = prompt.strip().upper()
                
                # --- PYTHON calls the tool ---
                tool_response_str = get_customer_details(customer_id)
                tool_response = json.loads(tool_response_str)
                
                if tool_response.get("status") == "REJECT_KYC":
                    response_text = tool_response.get("message")
                    app_state["app_stage"] = "done" # End conversation
                
                elif tool_response.get("status") == "SUCCESS":
                    # Save our data
                    app_state["customer_id"] = customer_id
                    app_state["customer_name"] = tool_response.get("name")
                    app_state["age"] = tool_response.get("age")
                    app_state["existing_emi"] = tool_response.get("existing_emi")
                    
                    # --- Now, ask LLM *only* to chat ---
                    llm_prompt = f"""
                    You are a loan agent. Greet the customer by name '{app_state["customer_name"]}'.
                    You have verified their details.
                    Ask them how much money they need and for how many months.
                    """
                    response = chat_llm.invoke([HumanMessage(content=llm_prompt)])
                    response_text = response.content
                    app_state["app_stage"] = "awaiting_amount" # Move to next stage
                
                else:
                    response_text = "Sorry, I couldn't find your details. Please check the customer ID."
                    # We stay in "awaiting_id" stage

            # -----------------------------------------------------------------
            # STAGE 2: AWAITING LOAN AMOUNT (This is now the final logic step)
            # -----------------------------------------------------------------
            elif app_state["app_stage"] == "awaiting_amount":
                
                # --- PYTHON tries to parse the prompt ---
                amount, tenure = extract_loan_details(prompt)

                if not amount or not tenure:
                    # --- PYTHON asks LLM to re-prompt ---
                    llm_prompt = f"""
                    You are a helpful loan agent. The user's last message was "{prompt}".
                    This is either vague (like "I want a loan") or missing information.
                    Politely ask them again to provide *both* the specific amount and the tenure in months.
                    For example: 'I can certainly help with that! How much were you looking for, and for how many months?'
                    """
                    response = chat_llm.invoke([HumanMessage(content=llm_prompt)])
                    response_text = response.content
                    # We stay in "awaiting_amount" stage
                
                else:
                    # --- PYTHON has valid numbers! ---
                    
                    # --- PYTHON calls the ONE underwriting tool ---
                    tool_response_str = run_full_underwriting_decision(
                        app_state["customer_id"],
                        float(amount),
                        int(tenure)
                    )
                    tool_response = json.loads(tool_response_str)

                    # --- PYTHON handles the logic ---
                    status = tool_response.get("status")
                    message = tool_response.get("message")
                    
                    if status == "APPROVE_FINAL":
                        final_amount = tool_response.get("final_amount")
                        emi = tool_response.get("calculated_emi")
                        final_rate = tool_response.get("final_rate")
                        final_tenure = tool_response.get("final_tenure")

                        # Call the sanction letter tool
                        letter_response_str = generate_sanction_letter(
                            app_state["customer_name"],
                            app_state["customer_id"],
                            final_amount,
                            final_rate,
                            final_tenure,
                            emi
                        )
                        letter_response = json.loads(letter_response_str)
                        file_path = letter_response.get("file_path")

                        response_text = (
                            f"Congratulations, {app_state['customer_name']}! Your loan of ₹{final_amount:,.0f} is approved! "
                            f"Your final interest rate is {final_rate:.2f}% and the EMI will be ₹{emi:,.0f} for {final_tenure} months. "
                            f"Your sanction letter is ready: {file_path}"
                        )
                        app_state["app_stage"] = "done"
                    
                    else: # Any REJECT status
                        response_text = message
                        app_state["app_stage"] = "done"
            
            # -----------------------------------------------------------------
            # STAGE 3: DONE
            # -----------------------------------------------------------------
            elif app_state["app_stage"] == "done":
                response_text = "I'm sorry, that application is complete. Please refresh the page to start a new one."
            
            # Add the final response to the chat
            st.session_state.messages.append({"role": "assistant", "content": response_text})
            st.write(response_text)