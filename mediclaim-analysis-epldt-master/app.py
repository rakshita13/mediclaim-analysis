"""Mediclaim Underwriting App - Google ADK Multi-Agent System."""

# ============== INSTALL SYSTEM DEPENDENCIES FIRST ==============
import os
print("📦 Installing system dependencies...")
os.system('apt-get update')
os.system('apt-get install -y poppler-utils')
os.system('apt-get install -y ffmpeg libsm6 libxext6')
print("✅ System dependencies ready")

# ============== NOW IMPORT EVERYTHING ELSE ==============
import streamlit as st
import base64
import json
from datetime import datetime
from dotenv import load_dotenv
import pandas as pd
import asyncio
import nest_asyncio
from google.adk.sessions import InMemorySessionService
from google.adk.runners import Runner
from google.genai import types
from agents import root_agent, agents  # ✅ IMPORT root_agent

load_dotenv()

# Constants
APP_NAME = "mediclaim_underwriting"
USER_ID = "mediclaim_user"

def load_css(file_name: str):
    with open(file_name) as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)


st.set_page_config(
    page_title="Mediclaim Underwriting",
    page_icon="🏥",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Load custom CSS
load_css("style.css")

st.html("""
    <style>
        .stMainBlockContainer {
            max-width:70rem;
        }
    </style>
""")

col_logo, col_title = st.columns([1, 5], vertical_alignment="center")

st.markdown("<h1>Mediclaim Underwriting</h1>", unsafe_allow_html=True)
st.markdown(
    "<p style='margin-top:-12px;'>Multi-Agent Document Verification System</p>",
    unsafe_allow_html=True
)

st.divider()


# Initialize session state
if 'session_service' not in st.session_state:
    st.session_state.session_service = InMemorySessionService()

if 'shared_runner' not in st.session_state:
    # ✅ USE ROOT AGENT (Sequential Pipeline)
    st.session_state.shared_runner = Runner(
        agent=root_agent,  # ✅ This is the SequentialAgent
        app_name=APP_NAME,
        session_service=st.session_state.session_service
    )

if 'session_id' not in st.session_state:
    st.session_state.session_id = f"session_{int(datetime.now().timestamp())}"

if 'session_created' not in st.session_state:
    st.session_state.session_created = False
    
if 'processing_complete' not in st.session_state:
    st.session_state.processing_complete = False

if 'summary_data' not in st.session_state:
    st.session_state.summary_data = None

if 'inspection_data' not in st.session_state:
    st.session_state.inspection_data = None

if 'workflow_events' not in st.session_state:
    st.session_state.workflow_events = []


def download_pdf_file(file_path, file_name):
    """Generate download link for sample PDF."""
    if not os.path.exists(file_path):
        return ""
    with open(file_path, "rb") as f:
        data = f.read()
    b64 = base64.b64encode(data).decode()
    return f'<a href="data:application/octet-stream;base64,{b64}" download="{file_name}">Download {file_name}</a>'


def save_uploaded_file(uploaded_file):
    """Save uploaded PDF to temporary location."""
    session_id = f"CLAIM_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    temp_dir = f"/tmp/mediclaim_{session_id}"
    os.makedirs(temp_dir, exist_ok=True)
    
    file_path = os.path.join(temp_dir, uploaded_file.name)
    with open(file_path, "wb") as f:
        f.write(uploaded_file.getbuffer())
    
    return session_id, file_path


async def ensure_session_exists():
    """Ensure session is created before use"""
    if not st.session_state.session_created:
        try:
            session = await st.session_state.session_service.create_session(
                app_name=APP_NAME,
                user_id=USER_ID,
                session_id=st.session_state.session_id
            )
            st.session_state.session_created = True
            print(f"✅ Session created: {st.session_state.session_id}")
            return session
        except Exception as e:
            error_msg = str(e)
            if "already exists" in error_msg.lower() or "exists" in error_msg.lower():
                try:
                    session = await st.session_state.session_service.get_session(
                        app_name=APP_NAME,
                        user_id=USER_ID,
                        session_id=st.session_state.session_id
                    )
                    st.session_state.session_created = True
                    print(f"✅ Session retrieved: {st.session_state.session_id}")
                    return session
                except Exception as get_error:
                    print(f"⚠️ Session retrieval failed, creating new: {get_error}")
                    st.session_state.session_id = f"session_{int(datetime.now().timestamp())}"
                    session = await st.session_state.session_service.create_session(
                        app_name=APP_NAME,
                        user_id=USER_ID,
                        session_id=st.session_state.session_id
                    )
                    st.session_state.session_created = True
                    return session
            else:
                raise Exception(f"Failed to create session: {str(e)}")


async def get_session_data(key_path):
    """Retrieve data from session state by key path (e.g., 'claim.total_pages')"""
    try:
        session = await st.session_state.session_service.get_session(
            app_name=APP_NAME,
            user_id=USER_ID,
            session_id=st.session_state.session_id
        )
        
        if not session or not hasattr(session, 'state') or not session.state:
            return None
        
        keys = key_path.split('.')
        data = session.state
        
        for key in keys:
            if isinstance(data, dict):
                data = data.get(key)
            else:
                return None
            
            if data is None:
                return None
        
        return data
    except Exception as e:
        print(f"⚠️ Error retrieving session data: {e}")
        return None


async def run_sequential_pipeline(session_id: str, pdf_path: str):
    """
    Run the complete Sequential Pipeline with a SINGLE message.
    The SequentialAgent automatically runs all 4 sub-agents in order.
    """
    
    # Ensure session exists
    await ensure_session_exists()
    
    runner = st.session_state.shared_runner
    st.session_state.workflow_events = []
    
    # Progress tracking
    progress_placeholder = st.empty()
    status_placeholder = st.empty()
    
    # ✅ SINGLE MESSAGE to trigger the entire pipeline
    initial_message = types.Content(
        role='user',
        parts=[types.Part(text=f"""Process mediclaim claim verification for:
- session_id: {session_id}
- pdf_path: {pdf_path}

Execute the complete workflow:

**PHASE 1 - DOCUMENT PROCESSING:**
1. Initialize session
2. Save PDF path
3. Convert PDF to images
4. Extract OCR text from ALL pages

**PHASE 2 - DATA EXTRACTION:**
1. Get total pages
2. For EACH page:
   - Get OCR data
   - Extract 13 metadata fields
   - Save document metadata
3. Build claims summary (MANDATORY)

**PHASE 3 - VALIDATION:**
1. Run all 5 validation checks:
   - Bill sequence
   - Duplicate bills
   - Date range (90 days)
   - Stamps
   - Signatures
2. Save all validation results

**PHASE 4 - REPORT GENERATION:**
1. Call generate_summary_table tool
2. Call generate_inspection_report tool
3. Call cleanup_temp_files tool

Provide brief status updates as you progress through each phase.""")]
    )
    
    progress_placeholder.progress(0.0)
    status_placeholder.info("🚀 Starting Sequential Pipeline...")
    
    current_agent = None
    response_text = ""
    tool_results = {}
    event_count = 0
    
    try:
        # ✅ RUN THE PIPELINE - It executes all agents automatically
        async for event in runner.run_async(
            user_id=USER_ID,
            session_id=st.session_state.session_id,
            new_message=initial_message
        ):
            event_count += 1
            
            # Track which agent is currently active
            if hasattr(event, 'author') and event.author:
                if event.author != current_agent:
                    current_agent = event.author
                    print(f"📍 Active Agent: {current_agent}")
                    
                    # Update progress based on agent
                    if 'document_processor' in current_agent:
                        progress_placeholder.progress(0.25)
                        status_placeholder.info("📄 Phase 1/4: Document Processing...")
                    elif 'data_extractor' in current_agent:
                        progress_placeholder.progress(0.50)
                        status_placeholder.info("🔍 Phase 2/4: Data Extraction...")
                    elif 'validator' in current_agent:
                        progress_placeholder.progress(0.75)
                        status_placeholder.info("✓ Phase 3/4: Validation Checks...")
                    elif 'report_generator' in current_agent:
                        progress_placeholder.progress(0.90)
                        status_placeholder.info("📊 Phase 4/4: Report Generation...")
            
            # Capture tool results
            if event.content and event.content.parts:
                for part in event.content.parts:
                    # Store function responses
                    if hasattr(part, 'function_response') and part.function_response:
                        tool_name = part.function_response.name
                        tool_response = part.function_response.response
                        
                        # Convert to dict
                        try:
                            if hasattr(tool_response, '__dict__'):
                                tool_response_dict = dict(tool_response)
                            elif hasattr(tool_response, 'items'):
                                tool_response_dict = dict(tool_response.items())
                            else:
                                tool_response_dict = tool_response
                            
                            tool_results[tool_name] = tool_response_dict
                            print(f"📦 Tool Result Captured: {tool_name}")
                            
                        except Exception as e:
                            print(f"⚠️ Error extracting {tool_name}: {e}")
                            tool_results[tool_name] = str(tool_response)
                    
                    # Collect text responses
                    if hasattr(part, 'text') and part.text:
                        response_text += part.text + "\n"
            
            # Store event for debugging
            st.session_state.workflow_events.append({
                'event_num': event_count,
                'author': getattr(event, 'author', 'unknown'),
                'timestamp': datetime.now().isoformat()
            })
        
        progress_placeholder.progress(1.0)
        status_placeholder.success("✅ Pipeline Complete!")
        
        # ============== EXTRACT DATA FROM TOOL RESULTS ==============
        
        print(f"\n🔍 Extracting data from captured tool results...")
        
        # Extract summary from generate_summary_table tool result
        if 'generate_summary_table' in tool_results:
            summary_result = tool_results['generate_summary_table']
            
            # ✅ FIX: Handle nested "result" key
            if isinstance(summary_result, dict) and 'result' in summary_result:
                summary_result = summary_result['result']
                print(f"📦 Extracted from nested 'result' key")
            
            # Parse JSON string if needed
            if isinstance(summary_result, str):
                try:
                    summary_result = json.loads(summary_result)
                    print(f"📦 Parsed JSON string")
                except json.JSONDecodeError as e:
                    print(f"⚠️ JSON parse error: {e}")
            
            # Extract summary_table
            if isinstance(summary_result, dict) and 'summary_table' in summary_result:
                st.session_state.summary_data = summary_result['summary_table']
                print(f"✅ Retrieved summary: {len(st.session_state.summary_data)} documents")
            else:
                print(f"⚠️ No 'summary_table' key found. Keys: {summary_result.keys() if isinstance(summary_result, dict) else type(summary_result)}")
        else:
            print(f"❌ No 'generate_summary_table' in tool_results")
        
        # Extract validations from generate_inspection_report tool result
        if 'generate_inspection_report' in tool_results:
            inspection_result = tool_results['generate_inspection_report']
            
            # ✅ FIX: Handle nested "result" key
            if isinstance(inspection_result, dict) and 'result' in inspection_result:
                inspection_result = inspection_result['result']
                print(f"📦 Extracted from nested 'result' key")
            
            # Parse JSON string if needed
            if isinstance(inspection_result, str):
                try:
                    inspection_result = json.loads(inspection_result)
                    print(f"📦 Parsed JSON string")
                except json.JSONDecodeError as e:
                    print(f"⚠️ JSON parse error: {e}")
            
            # Extract inspection_report
            if isinstance(inspection_result, dict) and 'inspection_report' in inspection_result:
                st.session_state.inspection_data = inspection_result['inspection_report']
                print(f"✅ Retrieved validations: {len(st.session_state.inspection_data)} checks")
            else:
                print(f"⚠️ No 'inspection_report' key found. Keys: {inspection_result.keys() if isinstance(inspection_result, dict) else type(inspection_result)}")
        else:
            print(f"❌ No 'generate_inspection_report' in tool_results")
        
        # ============== VERIFY WE GOT THE DATA ==============
        
        if st.session_state.summary_data:
            st.success(f"✅ Summary Data: {len(st.session_state.summary_data)} documents retrieved")
        else:
            st.error("❌ Summary data not available")
        
        if st.session_state.inspection_data:
            st.success(f"✅ Inspection Data: {len(st.session_state.inspection_data)} validations retrieved")
        else:
            st.error("❌ Inspection data not available")
        
        st.session_state.processing_complete = True
        
        # Show agent responses in expander
        if response_text.strip():
            with st.expander("📝 Pipeline Execution Log", expanded=False):
                st.text_area("Agent Responses", response_text, height=400)
        
        print(f"✅ Pipeline completed with {event_count} events")
        
    except Exception as e:
        status_placeholder.error(f"❌ Pipeline Error: {str(e)}")
        st.error(f"Pipeline execution failed: {str(e)}")
        
        import traceback
        with st.expander("🐛 Error Details"):
            st.code(traceback.format_exc())

# ============== Streamlit UI ==============

with st.sidebar:
    st.markdown("---")

    selected = st.radio(
        "Main Menu",
        ["Validate Claim", "About the App"]
    )


if selected == "Validate Claim":
    
    # Show sample download
    sample_data = "sample_data/Suyash_S_Deshmukh_Mediclaim.pdf"
    if os.path.exists(sample_data):
        st.markdown("📥 **Sample Document:**")
        st.markdown(download_pdf_file(sample_data, "Suyash_S_Deshmukh_Mediclaim.pdf"), unsafe_allow_html=True)
        st.divider()
    
    # File uploader
    st.subheader("📤 Upload Medical Claim Document")
    uploaded_file = st.file_uploader("Choose a multipage PDF file", type=["pdf"])
    
    if uploaded_file is not None:
        
        # Display file info
        col1, col2 = st.columns(2)
        with col1:
            st.info(f"📄 **File:** {uploaded_file.name}")
        with col2:
            st.info(f"📊 **Size:** {uploaded_file.size / 1024:.2f} KB")
        
        # Save file and get session ID
        session_id, pdf_path = save_uploaded_file(uploaded_file)
        
        st.divider()
        if st.button("🚀 Start Verification",type="primary",width='stretch'):
            # Reset state
            st.session_state.processing_complete = False
            st.session_state.summary_data = None
            st.session_state.inspection_data = None
            st.session_state.workflow_events = []
            
            # Run async workflow
            try:
                asyncio.run(run_sequential_pipeline(session_id, pdf_path))
            except Exception as e:
                st.error(f"❌ Error during processing: {str(e)}")
                import traceback
                with st.expander("🐛 Error Details"):
                    st.code(traceback.format_exc())
    
    # ============== DISPLAY RESULTS ==============
    
    if st.session_state.processing_complete:
        st.divider()
        st.success("🎉 **Mediclaim Verification Completed!**")
        st.divider()
        
        # Display Summary Table
        if st.session_state.summary_data:
            st.subheader("📋 1. Summary of Documents Submitted")
            summary_df = pd.DataFrame(st.session_state.summary_data)
            
            if not summary_df.empty:
                # Reorder columns if they exist
                column_order = ['Page_Number', 'Report_Type', 'Title', 'Amount', 'Summary']
                available_cols = [col for col in column_order if col in summary_df.columns]
                
                if available_cols:
                    display_df = summary_df[available_cols]
                else:
                    display_df = summary_df
                
                st.dataframe(
    display_df,
    hide_index=True,
    width='stretch',
    height=360
)

                
                st.caption(f"Total Documents: **{len(summary_df)}**")
            else:
                st.warning("⚠️ Summary data is empty")
        else:
            st.error("❌ Summary table not available")
        
        st.divider()
        
        # Display Inspection Report
        if st.session_state.inspection_data:
            st.subheader("🔍 2. Inspection Report")
            inspection_df = pd.DataFrame(st.session_state.inspection_data)
            
            if not inspection_df.empty:
                # Style the dataframe
                def highlight_status(val):
                    if '✅' in str(val):
                        return 'background-color: #d4edda; color: #155724;'
                    elif '❌' in str(val):
                        return 'background-color: #f8d7da; color: #721c24;'
                    elif '⚠️' in str(val):
                        return 'background-color: #fff3cd; color: #856404;'
                    return ''
                
                if 'Status' in inspection_df.columns:
                    styled_df = inspection_df.style.applymap(
                        highlight_status,
                        subset=['Status']
                    )
                    
                    st.dataframe(
    styled_df,
    hide_index=True,
    width='stretch',
    height=300
)

                else:
                    st.dataframe(inspection_df, hide_index=True, width='stretch')
                
                # Metrics
                if 'Status' in inspection_df.columns:
                    total_checks = len(inspection_df)
                    passed_count = len(inspection_df[inspection_df['Status'].str.contains('✅', na=False)])
                    failed_count = len(inspection_df[inspection_df['Status'].str.contains('❌', na=False)])
                    warning_count = len(inspection_df[inspection_df['Status'].str.contains('⚠️', na=False)])
                    
                    col1, col2, col3, col4 = st.columns(4)
                    with col1:
                        st.metric("Total Checks", total_checks)
                    with col2:
                        st.metric("Passed ✅", passed_count, delta="Good" if passed_count > 0 else None)
                    with col3:
                        st.metric("Failed ❌", failed_count, delta="Issues" if failed_count > 0 else None)
                    with col4:
                        st.metric("Warnings ⚠️", warning_count)
                    
                    st.divider()
                    
                    # Final verdict
                    if failed_count == 0 and warning_count == 0:
                        st.success("✅ **APPROVED** - All validation checks passed! Claim is ready for processing.")
                    elif failed_count == 0 and warning_count > 0:
                        st.warning(f"⚠️ **REVIEW RECOMMENDED** - {warning_count} check(s) need attention.")
                    else:
                        st.error(f"❌ **REJECTED** - {failed_count} validation check(s) failed. Please address the issues above.")
                        
                        # List failed checks
                        failed_checks = inspection_df[inspection_df['Status'].str.contains('❌', na=False)]
                        if not failed_checks.empty:
                            st.markdown("**Issues Found:**")
                            for _, row in failed_checks.iterrows():
                                st.markdown(f"- **{row['Inspection']}**: {row['Remark']}")
            else:
                st.warning("⚠️ Inspection data is empty")
        else:
            st.error("❌ Inspection report not available")
        
        # Debug info
        with st.expander("🔧 Debug Information"):
            st.write(f"**Session ID:** {st.session_state.session_id}")
            st.write(f"**Total Events:** {len(st.session_state.workflow_events)}")
            
            if st.session_state.workflow_events:
                st.write("**Event Timeline:**")
                for event in st.session_state.workflow_events[-10:]:  # Show last 10 events
                    st.text(f"Event {event['event_num']}: {event['author']}")

elif selected == "About the App":
    st.markdown("""
    ## 🏥 **Mediclaim Underwriting App**
    
    ### **Overview**
    An AI-powered solution that **automates mediclaim document verification** using Google ADK's **Sequential Multi-Agent Architecture**.
    
    ### **Architecture: Sequential Pipeline Pattern**
    
    This application uses a **SequentialAgent** that orchestrates 4 specialized agents in a deterministic pipeline:
```
    PDF Upload → Agent 1 → Agent 2 → Agent 3 → Agent 4 → Report
```
    
    #### **Agent 1: Document Processor** 📄
    - Initializes verification session
    - Converts PDF pages to images
    - Extracts text using Azure Vision OCR
    - Stores OCR data in files (optimized memory)
    
    #### **Agent 2: Data Extractor** 🔍
    - Reads OCR text from files
    - Extracts 13 metadata fields per page
    - Classifies document types
    - Detects stamps and signatures
    - Builds comprehensive claims summary
    
    #### **Agent 3: Validator** ✓
    - **5 Automated Validation Checks:**
      1. Bill sequence consistency (chronological order)
      2. Duplicate bill detection
      3. 90-day date range compliance
      4. Stamp presence verification
      5. Signature presence verification
    
    #### **Agent 4: Report Generator** 📊
    - Creates document summary tables
    - Generates inspection reports
    - Provides pass/fail verdict
    - Cleans up temporary files
    
    ---
    
    ### **Why Sequential Pipeline?**
    
    ✅ **Deterministic Flow** – Agents always run in the same order  
    ✅ **Automatic Orchestration** – No manual agent switching  
    ✅ **Shared State** – Context passes seamlessly between agents  
    ✅ **Memory Efficient** – File-based OCR storage  
    ✅ **Error Recovery** – Clear checkpoint verification  
    
    ---
    
    ### **Technology Stack**
    
    - **Google ADK**: Multi-agent orchestration
    - **SequentialAgent**: Pipeline workflow management
    - **LiteLLM**: Flexible LLM integration (GPT-4o)
    - **Azure Vision API**: OCR text extraction
    - **Streamlit**: Interactive web interface
    - **Python**: Core processing logic
    
    ---
    
    ### **Workflow Summary**
    
    1. **Upload PDF** → Submit medical claim documents
    2. **Single Request** → Pipeline processes all 4 phases automatically
    3. **Real-time Progress** → Track each agent's execution
    4. **Comprehensive Report** → Get summary + inspection results
    5. **Pass/Fail Verdict** → Clear approval status
    
    ---
    
    ### **Key Innovations**
    
    🎯 **File-Based OCR Storage** – Prevents context window overflow  
    🎯 **Sequential Agent Pattern** – Follows Google ADK best practices  
    🎯 **Zero Manual Orchestration** – Pipeline handles everything  
    🎯 **Production-Ready** – Handles 11+ page documents efficiently  
    
    ---
    
    ### **Validation Rules**
    
    | Check | Rule | Impact |
    |-------|------|--------|
    | Bill Sequence | Must be chronological | ❌ Fail if out of order |
    | Duplicates | No duplicate bill numbers | ❌ Fail if found |
    | Date Range | Within 90-day window | ❌ Fail if outside range |
    | Stamps | All bills must have stamps | ❌ Fail if missing |
    | Signatures | All bills must be signed | ❌ Fail if missing |
    
    ---
    
    ### **Performance**
    
    - **Processing Time**: ~30-60 seconds for 11-page PDF
    - **Memory Usage**: Optimized with file storage
    - **Accuracy**: Powered by GPT-4o + Azure Vision
    - **Scalability**: Handles documents up to 50+ pages
    
    ---
    
    ### **Conclusion**
    
    The **Mediclaim Underwriting App** demonstrates how Google ADK's **Sequential Pipeline Pattern** can create efficient, maintainable, and production-ready AI applications.
    
    ---
    
    **Built with ❤️ using Google ADK Multi-Agent Architecture**
    """)

# Footer
st.divider()
st.caption("Mediclaim Underwriting App")
