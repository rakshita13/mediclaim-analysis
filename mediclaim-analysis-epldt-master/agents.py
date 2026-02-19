"""Mediclaim Underwriting Workflow - Multi-Agent Setup with Sequential Pipeline."""

from google.adk.agents import LlmAgent, SequentialAgent
from google.adk.models.lite_llm import LiteLlm
from tools import (
    initialize_claim_session,
    save_uploaded_pdf,
    convert_pdf_to_images,
    extract_text_from_image,
    get_page_ocr_data,
    get_total_pages,
    save_document_metadata,
    build_claims_summary,
    validate_bill_sequence,
    validate_duplicate_bills,
    validate_date_range,
    validate_stamps,
    validate_signatures,
    save_validation_result,
    get_all_validations,
    generate_summary_table,
    generate_inspection_report,
    cleanup_temp_files
)
import prompts
import os
from dotenv import load_dotenv

load_dotenv()

MODEL_GPT_4O = "openai/gpt-4o"

# ========== SPECIALIZED AGENTS ==========

# Agent 1: Document Processing
document_processor_agent = LlmAgent(
    model=LiteLlm(model=MODEL_GPT_4O),
    name="document_processor",
    description="Processes PDF documents, converts to images, and extracts OCR text from all pages",
    instruction=prompts.DOCUMENT_PROCESSOR_INSTR,
    tools=[
        initialize_claim_session,
        save_uploaded_pdf,
        convert_pdf_to_images,
        extract_text_from_image,
        get_total_pages
    ],
    output_key="ocr_complete"  # ✅ Saves completion status to state
)

# Agent 2: Data Extraction
data_extraction_agent = LlmAgent(
    model=LiteLlm(model=MODEL_GPT_4O),
    name="data_extractor",
    description="Extracts structured metadata from OCR text for each document page",
    instruction=prompts.DATA_EXTRACTION_INSTR,
    tools=[
        get_page_ocr_data,
        get_total_pages,
        save_document_metadata,
        build_claims_summary
    ],
    output_key="extraction_complete"  # ✅ Saves completion status to state
)

# Agent 3: Validation
validation_agent = LlmAgent(
    model=LiteLlm(model=MODEL_GPT_4O),
    name="validator",
    description="Performs all mediclaim compliance validation checks",
    instruction=prompts.VALIDATION_AGENT_INSTR,
    tools=[
        validate_bill_sequence,
        validate_duplicate_bills,
        validate_date_range,
        validate_stamps,
        validate_signatures,
        save_validation_result,
        get_all_validations
    ],
    output_key="validation_complete"  # ✅ Saves completion status to state
)

# Agent 4: Report Generation
report_generation_agent = LlmAgent(
    model=LiteLlm(model=MODEL_GPT_4O),
    name="report_generator",
    description="Generates final summary tables and comprehensive inspection report",
    instruction=prompts.REPORT_GENERATION_INSTR,
    tools=[
        generate_summary_table,
        generate_inspection_report,
        cleanup_temp_files
    ],
    output_key="report_complete"  # ✅ Final report saved to state
)

# ========== SEQUENTIAL PIPELINE (ROOT AGENT) ==========

mediclaim_pipeline = SequentialAgent(
    name="mediclaim_underwriting_pipeline",
    sub_agents=[
        document_processor_agent,   # Step 1: OCR extraction
        data_extraction_agent,      # Step 2: Metadata extraction
        validation_agent,           # Step 3: Compliance checks
        report_generation_agent     # Step 4: Final report
    ]
)

# ✅ ROOT AGENT - The pipeline itself
root_agent = mediclaim_pipeline

# Export for external use
agents = {
    'pipeline': mediclaim_pipeline,
    'document_processor': document_processor_agent,
    'data_extractor': data_extraction_agent,
    'validator': validation_agent,
    'report_generator': report_generation_agent
}