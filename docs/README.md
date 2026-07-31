# Agentic HR AI

Agentic HR AI is an AI-powered recruitment assistant that automates resume intake, candidate parsing, matching against job requirements, ranking, explanation, reporting, and outreach. The system is designed around a multi-agent architecture that helps HR teams shortlist candidates faster and communicate with them more effectively.

## Overview

This project combines modern backend services with a lightweight dashboard to support the full recruiting workflow:

- Resume upload and parsing
- Candidate matching against job requirements
- Ranking and eligibility scoring
- AI-generated candidate explanations
- Excel export for recruiter reporting
- Interview email scheduling
- Optional voice call notifications via Twilio

## Core Multi-Agent Architecture

The application uses a modular agent-based approach:

- Parser Agent: extracts structured data from uploaded resumes
- Matching Agent: evaluates candidates against HR-defined requirements
- Ranker Agent: prioritizes and filters applicants based on score thresholds
- Explainer Agent: produces executive summaries and interview questions
- Email Agent: sends interview scheduling emails via SMTP
- Voice Agent: triggers phone call notifications using Twilio Voice API

## System Architecture

```text
+---------------------------+
| Resume Ingestion          |
| - PDF / DOCX Uploads      |
| - Parsed Resume Storage   |
+------------+--------------+
             |
             v
+---------------------------+
| Parser Agent              |
| Extracts: name, skills,   |
| education, experience     |
+------------+--------------+
             |
             v
+---------------------------+
| Matching Agent            |
| Scores candidates vs.     |
| job requirements          |
+------------+--------------+
             |
             v
+---------------------------+
| Ranker + Explainer       |
| - Eligibility filtering   |
| - Summary + interview     |
|   questions               |
+------------+--------------+
             |
             v
+---------------------------+
| Dashboard + Excel Export |
| - Ranked candidate view   |
| - Recruitment report     |
+------------+--------------+
             |
             v
+---------------------------+
| Email / Voice Dispatch   |
| - Interview emails        |
| - Twilio voice calls      |
+---------------------------+
```

## Tech Stack

### Backend
- Python 3
- FastAPI
- Pydantic
- Uvicorn

### AI / ML
- Gemini or OpenAI-compatible LLM integration
- Structured prompting for candidate explanations

### Data & Reporting
- Pandas
- OpenPyXL
- Excel workbook generation for recruiter exports

### Frontend
- Tailwind CSS
- Vanilla JavaScript
- Responsive dashboard served by FastAPI

### Communications
- SMTP for interview emails
- Twilio Voice API for outbound phone calls

## Environment Variables

Create a `.env` file in the backend project root using the following variables:

```env
# LLM configuration
GEMINI_API_KEY=your_gemini_api_key

# SMTP settings for interview emails
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=your_email@example.com
SMTP_PASSWORD=your_app_password
FROM_EMAIL=your_email@example.com

# Twilio settings for voice calls
TWILIO_ACCOUNT_SID=your_twilio_account_sid
TWILIO_AUTH_TOKEN=your_twilio_auth_token
TWILIO_PHONE_NUMBER=your_twilio_phone_number
```

## Quickstart

### 1. Create and activate a virtual environment

From the project root:

```bash
cd backend
python -m venv venv
venv\Scripts\activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

### 3. Configure environment variables

Create a `.env` file with the values shown above.

### 4. Run the FastAPI app

```bash
uvicorn main:app --reload
```

The application will be available at:

- http://127.0.0.1:8000/
- http://127.0.0.1:8000/dashboard
