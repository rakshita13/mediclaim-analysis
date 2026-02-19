"""Mediclaim Underwriting Tools - Google ADK Function Tools."""
import os
import base64
import requests
import pandas as pd
import json
from pdf2image import convert_from_path
from typing import Optional
from datetime import datetime, timedelta
from dotenv import load_dotenv
from google.adk.tools import ToolContext

load_dotenv()

# Azure credentials
AZURE_VISION_SUBSCRIPTION_KEY = os.getenv('AZURE_VISION_SUBSCRIPTION_KEY')
AZURE_VISION_URL = os.getenv('AZURE_VISION_URL')
VISION_API_URL = f"{AZURE_VISION_URL}/computervision/imageanalysis:analyze?api-version=2023-10-01&features=read&model-version=latest&language=en"


# ============== Document Processing Tools ==============

def initialize_claim_session(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Initialize a new mediclaim verification session with temporary directories.
    
    Args:
        session_id (str): Unique identifier for this claim verification session.
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with status of initialization.
    """
    if not tool_context:
        return json.dumps({"status": "error", "message": "No context provided"})
    
    images_dir = f"/tmp/mediclaim_{session_id}/images"
    ocr_dir = f"/tmp/mediclaim_{session_id}/ocr"
    os.makedirs(images_dir, exist_ok=True)
    os.makedirs(ocr_dir, exist_ok=True)  # ✅ CREATE OCR DIR UPFRONT
    
    tool_context.state['claim'] = {
        'session_id': session_id,
        'pdf_path': None,
        'images_dir': images_dir,
        'ocr_dir': ocr_dir,  # ✅ STORE OCR DIR
        'ocr_files': {},
        'document_metadata': [],
        'validations': [],
        'created_at': datetime.now().isoformat()
    }
    
    return json.dumps({
        "status": "success",
        "session_id": session_id,
        "message": "Claim verification session initialized successfully"
    })


def save_uploaded_pdf(session_id: str, pdf_path: str, tool_context: ToolContext = None) -> str:
    """
    Save the path of uploaded PDF file for processing.
    
    Args:
        session_id (str): The session identifier.
        pdf_path (str): Full path where the PDF file is saved.
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with confirmation of PDF path saved.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    # ✅ VALIDATE FILE EXISTS
    if not os.path.exists(pdf_path):
        return json.dumps({"status": "error", "message": f"PDF file not found at: {pdf_path}"})
    
    tool_context.state['claim']['pdf_path'] = pdf_path
    
    return json.dumps({
        "status": "success",
        "pdf_path": pdf_path,
        "message": "PDF path saved successfully"
    })


def convert_pdf_to_images(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Convert all pages of the PDF document to JPEG images.
    
    Args:
        session_id (str): The session identifier.
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with total pages converted and image paths.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    pdf_path = claim.get('pdf_path')
    images_dir = claim.get('images_dir')
    
    if not pdf_path or not os.path.exists(pdf_path):
        return json.dumps({"status": "error", "message": "PDF file not found"})
    
    try:
        images = convert_from_path(pdf_path, fmt="jpeg", dpi=200)  # ✅ ADD DPI FOR BETTER OCR
        
        image_paths = []
        for i, image in enumerate(images, start=1):
            img_path = f"{images_dir}/page_{i}.jpeg"
            image.save(img_path, "JPEG", quality=95)  # ✅ HIGH QUALITY FOR OCR
            image_paths.append(img_path)
        
        claim['image_paths'] = image_paths
        claim['total_pages'] = len(image_paths)
        
        return json.dumps({
            "status": "success",
            "total_pages": len(image_paths),
            "message": f"Successfully converted {len(image_paths)} pages to images"
        })
    except Exception as e:
        return json.dumps({"status": "error", "message": f"PDF conversion failed: {str(e)}"})


def extract_text_from_image(session_id: str, page_number: int, tool_context: ToolContext = None) -> str:
    """
    Extract text from a specific page image using Azure Vision OCR API.
    Saves OCR text to file to avoid context window overflow.
    
    Args:
        session_id (str): The session identifier.
        page_number (int): Page number to extract text from (1-indexed).
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with extraction status (NOT the full text).
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    image_path = f"{claim['images_dir']}/page_{page_number}.jpeg"
    
    if not os.path.exists(image_path):
        return json.dumps({"status": "error", "message": f"Image for page {page_number} not found"})
    
    try:
        # Read and encode image
        with open(image_path, 'rb') as img_file:
            image_data = img_file.read()
        
        # Azure Vision API request
        headers = {
            'Ocp-Apim-Subscription-Key': AZURE_VISION_SUBSCRIPTION_KEY,
            'Content-Type': 'image/jpeg'
        }
        
        response = requests.post(VISION_API_URL, headers=headers, data=image_data, timeout=30)  # ✅ ADD TIMEOUT
        
        if response.status_code != 200:
            return json.dumps({
                "status": "error",
                "message": f"OCR failed with status {response.status_code}: {response.text[:200]}"
            })
        
        # Extract text
        result = response.json()
        read_result = result.get("readResult", {})
        
        extracted_text = ""
        for block in read_result.get("blocks", []):
            for line in block.get("lines", []):
                line_text = " ".join([word.get("text", "") for word in line.get("words", [])])
                extracted_text += line_text + "\n"
        
        # ✅ FIX: Use ocr_dir from claim state
        ocr_dir = claim.get('ocr_dir', f"/tmp/mediclaim_{session_id}/ocr")
        
        ocr_text_file = f"{ocr_dir}/page_{page_number}_text.txt"
        
        # Save text to file with error handling
        with open(ocr_text_file, 'w', encoding='utf-8', errors='ignore') as f:  # ✅ ADD errors='ignore'
            f.write(extracted_text.strip())
        
        # ✅ FIX: Use STRING keys for JSON compatibility
        if 'ocr_files' not in claim:
            claim['ocr_files'] = {}
        
        claim['ocr_files'][str(page_number)] = {  # ✅ CONVERT TO STRING
            'text_file': ocr_text_file,
            'text_length': len(extracted_text)
        }
        
        # ✅ Return minimal response - NO OCR TEXT
        return json.dumps({
            "status": "success",
            "page_number": page_number,
            "text_length": len(extracted_text),
            "message": f"OCR completed for page {page_number}, saved to file"
        })
        
    except requests.Timeout:
        return json.dumps({"status": "error", "message": f"OCR request timeout for page {page_number}"})
    except Exception as e:
        return json.dumps({"status": "error", "message": f"OCR extraction failed: {str(e)}"})


def get_page_ocr_data(session_id: str, page_number: int, tool_context: ToolContext = None) -> str:
    """
    Get OCR text for a specific page from file storage.
    
    Args:
        session_id (str): The session identifier.
        page_number (int): Page number to retrieve (1-indexed).
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with OCR text (read from file).
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    
    # ✅ FIX: Use STRING key
    page_key = str(page_number)
    
    if 'ocr_files' not in claim or page_key not in claim.get('ocr_files', {}):
        return json.dumps({"status": "error", "message": f"No OCR data for page {page_number}. Run extract_text_from_image first."})
    
    ocr_files = claim['ocr_files'][page_key]
    text_file = ocr_files['text_file']
    
    # ✅ VALIDATE FILE EXISTS
    if not os.path.exists(text_file):
        return json.dumps({"status": "error", "message": f"OCR text file not found: {text_file}"})
    
    try:
        # Read text from file
        with open(text_file, 'r', encoding='utf-8', errors='ignore') as f:  # ✅ ADD errors='ignore'
            ocr_text = f.read()
        
        # ✅ HANDLE EMPTY OCR RESULTS
        if not ocr_text.strip():
            return json.dumps({
                "status": "warning",
                "page_number": page_number,
                "text": "",
                "text_length": 0,
                "message": f"Page {page_number} has no extracted text (blank page or OCR failed)"
            })
        
        # Return only the text (no image to save tokens)
        return json.dumps({
            "status": "success",
            "page_number": page_number,
            "text": ocr_text,
            "text_length": len(ocr_text),
            "message": f"Retrieved OCR data for page {page_number}"
        })
        
    except Exception as e:
        return json.dumps({"status": "error", "message": f"Failed to read OCR file: {str(e)}"})


def get_total_pages(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Get total number of pages processed.
    
    Args:
        session_id (str): The session identifier.
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with total page count.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    total_pages = claim.get('total_pages', 0)
    
    return json.dumps({
        "status": "success",
        "total_pages": total_pages,
        "session_id": session_id,  # ✅ INCLUDE FOR VERIFICATION
        "message": f"Total pages: {total_pages}"
    })


# ============== Data Extraction Tools ==============

def save_document_metadata(
    page_number: int,
    title: str,
    report_type: str,
    patient_name: str,
    summary: str,
    bill_number: str = "N/A",
    bill_date: str = "N/A",
    discharge_date: str = "N/A",
    admitted_date: str = "N/A",
    doctor_name: str = "N/A",
    amount: str = "N/A",
    stamp: str = "False",
    signature: str = "False",
    tool_context: ToolContext = None
) -> str:
    """
    Save extracted document metadata for a page.
    
    Args:
        page_number (int): Page number of the document.
        title (str): Title of the report.
        report_type (str): Type of report (Discharge Summary, Medical bills, etc.).
        patient_name (str): Name of the patient.
        summary (str): Brief summary of the document.
        bill_number (str, optional): Bill number if applicable.
        bill_date (str, optional): Date of the bill.
        discharge_date (str, optional): Patient discharge date.
        admitted_date (str, optional): Patient admission date.
        doctor_name (str, optional): Name of the doctor.
        amount (str, optional): Total amount if mentioned.
        stamp (str, optional): Whether stamp is present (True/False).
        signature (str, optional): Whether signature is present (True/False).
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string confirming metadata saved.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    # ✅ NORMALIZE stamp and signature to proper boolean strings
    stamp_normalized = "True" if str(stamp).lower() in ['true', '1', 'yes'] else "False"
    signature_normalized = "True" if str(signature).lower() in ['true', '1', 'yes'] else "False"
    
    metadata = {
        'Page_Number': page_number,
        'Title': title.strip() if title else "N/A",  # ✅ STRIP WHITESPACE
        'Report_Type': report_type.strip() if report_type else "N/A",
        'Bill_number': bill_number.strip() if bill_number else "N/A",
        'Bill_date': bill_date.strip() if bill_date else "N/A",
        'Discharge_Date': discharge_date.strip() if discharge_date else "N/A",
        'Admitted_Date': admitted_date.strip() if admitted_date else "N/A",
        'Patient_Name': patient_name.strip() if patient_name else "N/A",
        'Doctor_name': doctor_name.strip() if doctor_name else "N/A",
        'Summary': summary.strip() if summary else "N/A",
        'Amount': amount.strip() if amount else "N/A",
        'Stamp': stamp_normalized,
        'Signature': signature_normalized
    }
    
    tool_context.state['claim']['document_metadata'].append(metadata)
    
    return json.dumps({
        "status": "success",
        "page_number": page_number,
        "report_type": report_type,
        "message": f"Metadata saved for page {page_number}"
    })


def build_claims_summary(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Build complete claims summary DataFrame from all document metadata.
    
    Args:
        session_id (str): The session identifier.
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with summary data and statistics.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    metadata_list = claim.get('document_metadata', [])
    
    if not metadata_list:
        return json.dumps({"status": "error", "message": "No document metadata found. Extract metadata first."})
    
    df = pd.DataFrame(metadata_list)
    claim['claims_dataframe'] = df.to_dict('records')
    
    return json.dumps({
        "status": "success",
        "total_documents": len(metadata_list),
        "message": f"Claims summary built successfully with {len(metadata_list)} documents"
    })


# ============== Validation Tools ==============

def validate_bill_sequence(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Validate if medical bills are in correct chronological sequence.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    
    if 'claims_dataframe' not in claim or not claim['claims_dataframe']:
        return json.dumps({
            "status": "error",
            "message": "No claims data found. Please run build_claims_summary first.",
            "validation": "Bill Sequence Consistency",
            "result": "❌",
            "remark": "Cannot validate - no document data available"
        })
    
    df = pd.DataFrame(claim['claims_dataframe'])
    
    medical_bills = df[df['Report_Type'] == 'Medical bills'].copy()
    
    if len(medical_bills) == 0:
        result = {
            'validation': 'Bill Sequence Consistency',
            'result': '✅',
            'remark': 'No medical bills found to validate sequence'
        }
    else:
        # ✅ FIX: Filter out "N/A" dates before parsing
        medical_bills = medical_bills[medical_bills['Bill_date'] != 'N/A'].copy()
        
        if len(medical_bills) == 0:
            result = {
                'validation': 'Bill Sequence Consistency',
                'result': '⚠️',
                'remark': 'Medical bills found but no valid dates to check sequence'
            }
        else:
            medical_bills['Bill_date'] = pd.to_datetime(medical_bills['Bill_date'], format='%d/%m/%Y', errors='coerce')
            
            # ✅ FIX: Remove NaT values
            medical_bills = medical_bills.dropna(subset=['Bill_date'])
            
            if len(medical_bills) == 0:
                result = {
                    'validation': 'Bill Sequence Consistency',
                    'result': '⚠️',
                    'remark': 'Medical bills found but dates could not be parsed'
                }
            else:
                is_sorted = medical_bills['Bill_date'].is_monotonic_increasing
                
                if is_sorted:
                    result = {
                        'validation': 'Bill Sequence Consistency',
                        'result': '✅',
                        'remark': f'All {len(medical_bills)} medical bills are in correct chronological order'
                    }
                else:
                    result = {
                        'validation': 'Bill Sequence Consistency',
                        'result': '❌',
                        'remark': f'Medical bills are not in chronological order'
                    }
    
    return json.dumps({"status": "success", **result})


def validate_duplicate_bills(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Check for duplicate bills based on bill numbers.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    
    if 'claims_dataframe' not in claim or not claim['claims_dataframe']:
        return json.dumps({
            "status": "error",
            "message": "No claims data found. Please run build_claims_summary first.",
            "validation": "Duplicate Bill Check",
            "result": "❌",
            "remark": "Cannot validate - no document data available"
        })
    
    df = pd.DataFrame(claim['claims_dataframe'])
    
    bills = df[df['Report_Type'].isin(['Medical bills', 'Lab reports and bills', 'Hospital Final Bills'])].copy()
    
    if len(bills) == 0:
        result = {
            'validation': 'Duplicate Bill Check',
            'result': '✅',
            'remark': 'No bills found to check for duplicates'
        }
    else:
        # ✅ FIX: Exclude "N/A" bill numbers from duplicate check
        bills_with_numbers = bills[bills['Bill_number'] != 'N/A'].copy()
        
        if len(bills_with_numbers) == 0:
            result = {
                'validation': 'Duplicate Bill Check',
                'result': '⚠️',
                'remark': 'Bills found but no valid bill numbers to check for duplicates'
            }
        else:
            duplicates = bills_with_numbers[bills_with_numbers.duplicated(subset=['Bill_number'], keep=False)]
            
            if len(duplicates) == 0:
                unique_bills = bills_with_numbers['Bill_number'].nunique()
                result = {
                    'validation': 'Duplicate Bill Check',
                    'result': '✅',
                    'remark': f'All {unique_bills} bills are unique, no duplicates found'
                }
            else:
                duplicate_numbers = duplicates['Bill_number'].unique().tolist()
                result = {
                    'validation': 'Duplicate Bill Check',
                    'result': '❌',
                    'remark': f'Found {len(duplicates)} duplicate bills: {", ".join(map(str, duplicate_numbers))}'
                }
    
    return json.dumps({"status": "success", **result})


def validate_date_range(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Validate if all documents are within 90-day window.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    
    if 'claims_dataframe' not in claim or not claim['claims_dataframe']:
        return json.dumps({
            "status": "error",
            "message": "No claims data found. Please run build_claims_summary first.",
            "validation": "Document Date Range (less than 90 days)",
            "result": "❌",
            "remark": "Cannot validate - no document data available"
        })
    
    df = pd.DataFrame(claim['claims_dataframe'])
    
    discharge_summary = df[df['Report_Type'] == 'Discharge Summary']
    
    if len(discharge_summary) == 0:
        result = {
            'validation': 'Document Date Range (less than 90 days)',
            'result': '❌',
            'remark': 'No Discharge Summary found to determine date range'
        }
    else:
        admitted_date_str = discharge_summary.iloc[0]['Admitted_Date']
        discharge_date_str = discharge_summary.iloc[0]['Discharge_Date']
        
        # ✅ FIX: Check for "N/A" before parsing
        if admitted_date_str == 'N/A' or discharge_date_str == 'N/A':
            result = {
                'validation': 'Document Date Range (less than 90 days)',
                'result': '❌',
                'remark': 'Discharge Summary missing admission or discharge dates'
            }
        else:
            admitted_date = pd.to_datetime(admitted_date_str, format='%d/%m/%Y', errors='coerce')
            discharge_date = pd.to_datetime(discharge_date_str, format='%d/%m/%Y', errors='coerce')
            
            if pd.isna(admitted_date) or pd.isna(discharge_date):
                result = {
                    'validation': 'Document Date Range (less than 90 days)',
                    'result': '❌',
                    'remark': 'Invalid admission or discharge dates in Discharge Summary'
                }
            else:
                valid_start = admitted_date - timedelta(days=30)
                valid_end = discharge_date + timedelta(days=60)
                
                bills = df[df['Report_Type'].isin(['Medical bills', 'Lab reports and bills', 'Hospital Final Bills'])].copy()
                
                # ✅ FIX: Filter out "N/A" dates
                bills = bills[bills['Bill_date'] != 'N/A'].copy()
                bills['Bill_date'] = pd.to_datetime(bills['Bill_date'], format='%d/%m/%Y', errors='coerce')
                bills = bills.dropna(subset=['Bill_date'])  # ✅ REMOVE NaT
                
                if len(bills) == 0:
                    result = {
                        'validation': 'Document Date Range (less than 90 days)',
                        'result': '⚠️',
                        'remark': 'No bills with valid dates found to validate range'
                    }
                else:
                    out_of_range = bills[(bills['Bill_date'] < valid_start) | (bills['Bill_date'] > valid_end)]
                    
                    if len(out_of_range) == 0:
                        result = {
                            'validation': 'Document Date Range (less than 90 days)',
                            'result': '✅',
                            'remark': f'All {len(bills)} bills are within valid range ({valid_start.strftime("%d/%m/%Y")} to {valid_end.strftime("%d/%m/%Y")})'
                        }
                    else:
                        result = {
                            'validation': 'Document Date Range (less than 90 days)',
                            'result': '❌',
                            'remark': f'{len(out_of_range)} of {len(bills)} bills are outside the valid 90-day window'
                        }
    
    return json.dumps({"status": "success", **result})


def validate_stamps(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Validate if all bills have stamps.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    
    if 'claims_dataframe' not in claim or not claim['claims_dataframe']:
        return json.dumps({
            "status": "error",
            "message": "No claims data found. Please run build_claims_summary first.",
            "validation": "Stamps in Bills",
            "result": "❌",
            "remark": "Cannot validate - no document data available"
        })
    
    df = pd.DataFrame(claim['claims_dataframe'])
    
    bills = df[df['Report_Type'].isin(['Hospital Final Bills', 'Medical bills', 'Lab reports and bills'])]
    
    if len(bills) == 0:
        result = {
            'validation': 'Stamps in Bills',
            'result': '✅',
            'remark': 'No bills found to check for stamps'
        }
    else:
        # ✅ FIX: Case-insensitive comparison
        missing_stamps = len(bills[bills['Stamp'].str.lower() != 'true'])
        
        if missing_stamps == 0:
            result = {
                'validation': 'Stamps in Bills',
                'result': '✅',
                'remark': f'All {len(bills)} bills have stamps'
            }
        else:
            result = {
                'validation': 'Stamps in Bills',
                'result': '❌',
                'remark': f'{missing_stamps} of {len(bills)} bills do not have stamps'
            }
    
    return json.dumps({"status": "success", **result})


def validate_signatures(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Validate if all bills have signatures.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    
    if 'claims_dataframe' not in claim or not claim['claims_dataframe']:
        return json.dumps({
            "status": "error",
            "message": "No claims data found. Please run build_claims_summary first.",
            "validation": "Signature in Bills",
            "result": "❌",
            "remark": "Cannot validate - no document data available"
        })
    
    df = pd.DataFrame(claim['claims_dataframe'])
    
    bills = df[df['Report_Type'].isin(['Hospital Final Bills', 'Medical bills', 'Lab reports and bills'])]
    
    if len(bills) == 0:
        result = {
            'validation': 'Signature in Bills',
            'result': '✅',
            'remark': 'No bills found to check for signatures'
        }
    else:
        # ✅ FIX: Case-insensitive comparison
        missing_signatures = len(bills[bills['Signature'].str.lower() != 'true'])
        
        if missing_signatures == 0:
            result = {
                'validation': 'Signature in Bills',
                'result': '✅',
                'remark': f'All {len(bills)} bills have signatures'
            }
        else:
            result = {
                'validation': 'Signature in Bills',
                'result': '❌',
                'remark': f'{missing_signatures} of {len(bills)} bills do not have signatures'
            }
    
    return json.dumps({"status": "success", **result})


def save_validation_result(
    validation_name: str,
    result_status: str,
    remark: str,
    tool_context: ToolContext = None
) -> str:
    """
    Save a validation check result.
    
    Args:
        validation_name (str): Name of the validation check.
        result_status (str): Status (✅ or ❌).
        remark (str): Detailed remark about the validation.
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string confirming validation saved.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    validation_result = {
        'Inspection': validation_name,
        'Status': result_status,
        'Remark': remark
    }
    
    tool_context.state['claim']['validations'].append(validation_result)
    
    return json.dumps({
        "status": "success",
        "message": f"Validation '{validation_name}' saved"
    })


def get_all_validations(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Get all validation results.
    
    Args:
        session_id (str): The session identifier.
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with all validations.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    validations = tool_context.state['claim'].get('validations', [])
    
    return json.dumps({
        "status": "success",
        "total_validations": len(validations),
        "validations": validations
    })


# ============== Report Generation Tools ==============

def generate_summary_table(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Generate summary table of all submitted documents.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    
    if 'claims_dataframe' not in claim or not claim['claims_dataframe']:
        return json.dumps({
            "status": "error",
            "message": "No claims summary found. build_claims_summary was not called.",
            "summary_table": []
        })
    
    df = pd.DataFrame(claim['claims_dataframe'])
    
    summary_df = df[['Page_Number', 'Report_Type', 'Title', 'Amount', 'Summary']]
    
    return json.dumps({
        "status": "success",
        "summary_table": summary_df.to_dict('records'),
        "total_documents": len(summary_df),
        "message": "Summary table generated"
    })


def generate_inspection_report(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Generate final inspection report with all validations.
    """
    if not tool_context or 'claim' not in tool_context.state:
        return json.dumps({"status": "error", "message": "Session not initialized"})
    
    claim = tool_context.state['claim']
    validations = claim.get('validations', [])
    
    if not validations:
        return json.dumps({
            "status": "error",
            "message": "No validation data found. Validations were not completed.",
            "inspection_report": []
        })
    
    # ✅ COUNT passed vs failed
    passed = sum(1 for v in validations if '✅' in v.get('Status', ''))
    total = len(validations)
    
    return json.dumps({
        "status": "success",
        "inspection_report": validations,
        "total_checks": total,
        "passed_checks": passed,
        "failed_checks": total - passed,
        "message": f"Inspection report generated: {passed}/{total} checks passed"
    })


def cleanup_temp_files(session_id: str, tool_context: ToolContext = None) -> str:
    """
    Clean up temporary files and directories for this session.
    
    Args:
        session_id (str): The session identifier.
        tool_context (ToolContext, optional): Context for sharing data between tools.
        
    Returns:
        str: JSON string with cleanup status.
    """
    import shutil
    temp_dir = f"/tmp/mediclaim_{session_id}"
    
    try:
        if os.path.exists(temp_dir):
            shutil.rmtree(temp_dir)
            files_removed = True
        else:
            files_removed = False
        
        # ✅ CLEAR CLAIM STATE
        if tool_context and 'claim' in tool_context.state:
            tool_context.state['claim'] = {}
        
        return json.dumps({
            "status": "success", 
            "files_removed": files_removed,
            "message": f"Cleanup complete for session {session_id}"
        })
    except Exception as e:
        return json.dumps({"status": "error", "message": f"Cleanup failed: {str(e)}"})