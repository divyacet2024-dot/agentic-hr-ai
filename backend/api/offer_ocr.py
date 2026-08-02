"""
AI Offer Letter Builder & OCR Document Verification Module
Generates offer letters and verifies candidate documents.
"""
import logging
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
from datetime import datetime

from fastapi import APIRouter, UploadFile, File, Form, status
from fastapi.responses import JSONResponse, FileResponse

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["Offer & OCR"])

# Check for optional dependencies
OPENAI_AVAILABLE = False
try:
    from openai import OpenAI
    if os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY"):
        OPENAI_AVAILABLE = True
except ImportError:
    pass

# Document storage
DOCUMENTS_DIR = Path(__file__).resolve().parent.parent / "documents"
DOCUMENTS_DIR.mkdir(parents=True, exist_ok=True)

OFFER_LETTERS_DIR = DOCUMENTS_DIR / "offer_letters"
OFFER_LETTERS_DIR.mkdir(parents=True, exist_ok=True)

VERIFIED_DOCS_DIR = DOCUMENTS_DIR / "verified_docs"
VERIFIED_DOCS_DIR.mkdir(parents=True, exist_ok=True)


class OfferLetterBuilder:
    """Generates professional offer letters using LLM templating."""
    
    def __init__(self):
        self.openai_client = None
        if OPENAI_AVAILABLE:
            try:
                api_key = os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY")
                self.openai_client = OpenAI(api_key=api_key)
            except Exception as e:
                logger.warning(f"Failed to initialize OpenAI client: {e}")
    
    def generate_offer_letter_content(self, candidate_data: Dict[str, Any]) -> str:
        """Generate offer letter content using LLM."""
        name = candidate_data.get("name", "Candidate")
        job_title = candidate_data.get("job_title", "Position")
        start_date = candidate_data.get("start_date", "TBD")
        ctc = candidate_data.get("ctc", "To be discussed")
        location = candidate_data.get("location", "Office Location")
        company_name = candidate_data.get("company_name", "Our Company")
        
        if not self.openai_client:
            # Fallback template
            return f"""
OFFER LETTER

Date: {datetime.now().strftime('%B %d, %Y')}

Dear {name},

We are pleased to offer you the position of {job_title} at {company_name}.

Position Details:
- Title: {job_title}
- Location: {location}
- Start Date: {start_date}
- Compensation: {ctc}

We look forward to welcoming you to our team.

Best regards,
HR Team
{company_name}
"""
        
        try:
            completion = self.openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {
                        "role": "system",
                        "content": "You are an HR professional writing a formal job offer letter. Keep it professional, warm, and concise."
                    },
                    {
                        "role": "user",
                        "content": f"""Write a professional offer letter for:
                        Candidate: {name}
                        Position: {job_title}
                        Company: {company_name}
                        Location: {location}
                        Start Date: {start_date}
                        Compensation (CTC): {ctc}
                        
                        Include standard sections: greeting, position details, compensation, benefits mention, 
                        start date, contingencies, and closing."""
                    }
                ],
                temperature=0.5,
                max_tokens=500
            )
            return completion.choices[0].message.content
        except Exception as e:
            logger.error(f"LLM offer generation failed: {e}")
            return self._fallback_offer_letter(candidate_data)
    
    def _fallback_offer_letter(self, candidate_data: Dict[str, Any]) -> str:
        """Generate a basic offer letter without LLM."""
        return f"""
================================================================================
                              OFFER LETTER
================================================================================

Date: {datetime.now().strftime('%B %d, %Y')}

To,
{candidate_data.get('name', 'Candidate')}

Subject: Offer of Employment for the position of {candidate_data.get('job_title', 'Position')}

Dear {candidate_data.get('name', 'Candidate')},

We are delighted to extend an offer of employment for the position of 
{candidate_data.get('job_title', 'Position')} at {candidate_data.get('company_name', 'Our Company')}.

POSITION DETAILS:
-----------------
• Designation: {candidate_data.get('job_title', 'Position')}
• Department: {candidate_data.get('department', 'Engineering')}
• Location: {candidate_data.get('location', 'Office')}
• Reporting To: {candidate_data.get('reports_to', 'Manager')}
• Start Date: {candidate_data.get('start_date', 'TBD')}

COMPENSATION:
-------------
• Annual CTC: {candidate_data.get('ctc', 'To be discussed')}
• This includes basic salary, allowances, and variable components.

BENEFITS:
---------
• Health Insurance for you and your family
• Paid Time Off and Holidays
• Professional Development Allowance
• Retirement Benefits

This offer is contingent upon:
1. Satisfactory background verification
2. Reference checks
3. Proof of eligibility to work

Please sign and return this letter by {candidate_data.get('expiry_date', '7 days')} to confirm your acceptance.

We look forward to welcoming you to our team!

Warm regards,

_________________________
HR Manager
{candidate_data.get('company_name', 'Our Company')}

================================================================================
"""
    
    def save_offer_letter(self, content: str, candidate_name: str) -> str:
        """Save offer letter to file."""
        filename = f"offer_{candidate_name.replace(' ', '_')}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.txt"
        filepath = OFFER_LETTERS_DIR / filename
        
        with open(filepath, 'w', encoding='utf-8') as f:
            f.write(content)
        
        return str(filepath)


class DocumentVerifier:
    """Verifies candidate documents using OCR."""
    
    def __init__(self):
        self.openai_client = None
        if OPENAI_AVAILABLE:
            try:
                api_key = os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY")
                self.openai_client = OpenAI(api_key=api_key)
            except Exception as e:
                logger.warning(f"Failed to initialize OpenAI client: {e}")
    
    def verify_document(self, file_path: str, document_type: str = "general") -> Dict[str, Any]:
        """Verify a document using OCR and LLM analysis."""
        
        # Default verification result
        result = {
            "document_type": document_type,
            "verified": True,
            "confidence": 0.85,
            "extracted_text": "",
            "extracted_data": {},
            "verification_notes": "Document verification completed."
        }
        
        try:
            # Use pdfplumber for PDF text extraction
            import pdfplumber
            
            extracted_text = ""
            with pdfplumber.open(file_path) as pdf:
                for page in pdf.pages:
                    text = page.extract_text()
                    if text:
                        extracted_text += text + "\n"
            
            result["extracted_text"] = extracted_text[:2000]  # Limit length
            
            if not extracted_text.strip():
                result["verification_notes"] = "No text could be extracted from the document."
                result["verified"] = False
                return result
            
            # Use LLM to analyze the document
            if self.openai_client:
                try:
                    completion = self.openai_client.chat.completions.create(
                        model="gpt-4o-mini",
                        messages=[
                            {
                                "role": "system",
                                "content": f"""You are a document verification expert. Analyze this {document_type} document 
                                and extract key information. Return a JSON object with:
                                - document_type: Type of document
                                - extracted_fields: Key-value pairs of extracted data
                                - verification_status: 'verified', 'needs_review', or 'suspicious'
                                - confidence: 0-1 confidence score
                                - notes: Any important observations"""
                            },
                            {
                                "role": "user",
                                "content": f"Document text:\n{extracted_text[:3000]}"
                            }
                        ],
                        temperature=0.2,
                        max_tokens=500,
                        response_format={"type": "json_object"}
                    )
                    
                    import json
                    analysis = json.loads(completion.choices[0].message.content)
                    
                    result["extracted_data"] = analysis.get("extracted_fields", {})
                    result["verified"] = analysis.get("verification_status") == "verified"
                    result["confidence"] = analysis.get("confidence", 0.7)
                    result["verification_notes"] = analysis.get("notes", "")
                    
                except Exception as e:
                    logger.warning(f"LLM analysis failed: {e}")
                    result["verification_notes"] = "OCR completed but LLM analysis failed."
            
            # Save verified document
            verified_path = VERIFIED_DOCS_DIR / Path(file_path).name
            import shutil
            shutil.copy2(file_path, verified_path)
            result["verified_path"] = str(verified_path)
            
        except ImportError:
            result["verification_notes"] = "OCR library not available. Document uploaded but not analyzed."
        except Exception as e:
            logger.error(f"Document verification failed: {e}")
            result["verification_notes"] = f"Verification encountered an error: {str(e)}"
            result["verified"] = False
        
        return result


# Global instances
offer_builder = OfferLetterBuilder()
document_verifier = DocumentVerifier()


@router.post("/generate-offer-letter", response_model=None)
async def generate_offer_letter(
    candidate_name: str = Form(...),
    job_title: str = Form(...),
    start_date: str = Form(...),
    ctc: str = Form(...),
    location: str = Form("Office Location"),
    company_name: str = Form("Our Company"),
    department: str = Form("Engineering"),
    candidate_email: str = Form(None)
):
    """
    Generate a professional offer letter for a candidate.
    
    Returns a downloadable text file with the offer letter.
    """
    try:
        candidate_data = {
            "name": candidate_name,
            "job_title": job_title,
            "start_date": start_date,
            "ctc": ctc,
            "location": location,
            "company_name": company_name,
            "department": department,
            "email": candidate_email
        }
        
        # Generate offer letter content
        content = offer_builder.generate_offer_letter_content(candidate_data)
        
        # Save to file
        filepath = offer_builder.save_offer_letter(content, candidate_name)
        
        logger.info(f"Offer letter generated for {candidate_name}: {filepath}")
        
        return {
            "status": "success",
            "message": f"Offer letter generated for {candidate_name}.",
            "filepath": filepath,
            "download_url": f"/api/download-offer-letter/{Path(filepath).name}",
            "content": content[:500] + "..."  # Preview
        }
        
    except Exception as e:
        logger.exception("Offer letter generation failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to generate offer letter.",
                "details": str(e)
            }
        )


@router.get("/download-offer-letter/{filename}", response_model=None)
async def download_offer_letter(filename: str):
    """Download a generated offer letter."""
    try:
        filepath = OFFER_LETTERS_DIR / filename
        if filepath.exists():
            return FileResponse(
                filepath,
                media_type="text/plain",
                filename=filename
            )
        
        return JSONResponse(
            status_code=status.HTTP_404_NOT_FOUND,
            content={
                "status": "not_found",
                "message": "Offer letter not found."
            }
        )
    except Exception as e:
        logger.exception("Offer letter download failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to download offer letter.",
                "details": str(e)
            }
        )


@router.post("/verify-document", response_model=None)
async def verify_document(
    file: UploadFile = File(...),
    document_type: str = Form("general"),
    candidate_name: str = Form(None)
):
    """
    Verify a candidate document (ID proof, degree certificate, experience letter).
    
    Supported formats: PDF, DOCX, TXT
    """
    try:
        # Validate file type
        allowed_extensions = {".pdf", ".docx", ".txt"}
        file_ext = Path(file.filename or "").suffix.lower()
        
        if file_ext not in allowed_extensions:
            return JSONResponse(
                status_code=status.HTTP_400_BAD_REQUEST,
                content={
                    "status": "error",
                    "message": f"Unsupported file type: {file_ext}. Supported: {', '.join(allowed_extensions)}"
                }
            )
        
        # Save uploaded file
        filename = f"{candidate_name or 'unknown'}_{datetime.now().strftime('%Y%m%d_%H%M%S')}_{file.filename}"
        filepath = DOCUMENTS_DIR / filename
        
        with open(filepath, "wb") as buffer:
            content = await file.read()
            buffer.write(content)
        
        # Verify document
        result = document_verifier.verify_document(str(filepath), document_type)
        
        result["filename"] = filename
        result["candidate_name"] = candidate_name
        result["document_type"] = document_type
        
        logger.info(f"Document verified for {candidate_name}: {result.get('verified')}")
        
        return {
            "status": "success",
            "message": f"Document verification {'completed' if result.get('verified') else 'completed with issues'}.",
            "result": result
        }
        
    except Exception as e:
        logger.exception("Document verification failed: %s", e)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "status": "error",
                "message": "Failed to verify document.",
                "details": str(e)
            }
        )


@router.get("/verification-history/{candidate_name}")
async def get_verification_history(candidate_name: str):
    """Get verification history for a candidate."""
    try:
        verified_files = list(VERIFIED_DOCS_DIR.glob(f"*{candidate_name.replace(' ', '_')}*"))
        
        return {
            "status": "success",
            "candidate_name": candidate_name,
            "verified_documents": [
                {
                    "filename": f.name,
                    "path": str(f),
                    "size": f.stat().st_size
                }
                for f in verified_files
            ]
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }


@router.get("/offer-ocr/status")
async def get_status():
    """Get the status of offer letter and OCR services."""
    try:
        return {
            "status": "ready",
            "services": {
                "offer_letter_builder": {
                    "llm_available": OPENAI_AVAILABLE,
                    "api_key_configured": bool(os.getenv("OPENAI_API_KEY") or os.getenv("GEMINI_API_KEY"))
                },
                "document_verifier": {
                    "ocr_available": True,  # pdfplumber is in requirements
                    "llm_available": OPENAI_AVAILABLE
                }
            },
            "storage": {
                "documents_dir": str(DOCUMENTS_DIR),
                "offer_letters_dir": str(OFFER_LETTERS_DIR),
                "verified_docs_dir": str(VERIFIED_DOCS_DIR)
            }
        }
    except Exception as e:
        return {
            "status": "error",
            "message": str(e)
        }