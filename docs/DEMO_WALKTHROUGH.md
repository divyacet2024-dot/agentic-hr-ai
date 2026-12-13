# RecruitAI five-minute demo walkthrough

The seed data is synthetic and clearly marked as demo data. The leave-policy
document is only a sample, not an official company policy.

## Seed the local SQLite demo database

In PowerShell, run from the backend directory. This example uses the repository
root's `hr_demo.db`; change `DATABASE_URL` if your demo database is elsewhere.
The seeder uses the explicit environment value and does not load `.env`.

```powershell
Set-Location -LiteralPath 'C:\Users\DIVYA B\Desktop\agentic-hr-ai\backend'
$env:DATABASE_URL = 'sqlite:///../hr_demo.db'
python -m scripts.seed_demo
```

To clear only records and the knowledge document owned by this seeder, then
recreate them:

```powershell
python -m scripts.seed_demo --reset
```

The seeder creates missing SQLite tables and leaves existing tables untouched.
If the database has an older schema with missing columns, apply the project
migrations first. Start the backend and frontend using the project's normal
development commands, then sign in with an HR manager/recruiter account so the
Meetings navigation item is visible.

## Timed demo script

| Time | Exact click path | Demo narration / action |
|---|---|---|
| 0:00–0:25 | Sign in → **Command center** (sidebar; `/dashboard`) | “This is the hiring workspace. The following records are synthetic and seeded specifically for this walkthrough.” |
| 0:25–0:55 | Sidebar → **Jobs** (`/jobs`) | Point out the three seeded open roles: **AI Engineer**, **Python Developer**, and **HR Executive**. The page may also show three pre-existing hosted-careers listings, so six cards can appear in total. |
| 0:55–1:35 | Sidebar → **Talent pool** (`/talent-pool`) → **Job requirement** dropdown → **AI Engineer** → scroll to **Recent intake results** | The backend contains 100 complete synthetic candidate profiles and PDF resumes. The page shows the 12 most recent applications in this panel; use the job-matching section above to screen candidates. Sources span careers page, Naukri, LinkedIn, AICTE internship, email, and bulk upload. No live portal imports are performed. |
| 1:35–2:05 | Sidebar → **Shortlisted** (`/shortlisted`) → **Job requirement** dropdown → **AI Engineer** | Show the shortlisted candidates and the sample match scores. Use **Explain** if you want to open and then close a candidate explanation. |
| 2:05–2:30 | Sidebar → **Waiting list** (`/waiting-list`) → **Job requirement** dropdown → **AI Engineer** | Show the waiting-list candidates; explain that they are retained for review rather than automatically rejected. |
| 2:30–3:25 | Sidebar → **Interviews** (`/interviews`) → **View details** on any record (`/interviews/[id]`) | Review candidate, job, status, rubric scores with quoted evidence, resume-vs-answer inconsistencies, summary, and the AI recommendation marked as pending human review. Approve, reject, or mark for another round; the last option records the decision but does not schedule another interview. Scores and evidence are synthetic demo data. |
| 3:25–3:55 | Sidebar → **Meetings** (`/meetings`) | Show the two confirmed upcoming demo meetings. |
| 3:55–4:45 | Sidebar → **Knowledge** (`/knowledge`) → **Knowledge base** dropdown → **hr_policies** → Question: `How many annual leave days are included in this sample?` → **Search knowledge** | Show the indexed sample leave-policy document and its answer/citation. Reiterate that this is not an approved company policy. |
| 4:45–5:00 | Sidebar → **Command center** (`/dashboard`) | Wrap up by noting that seed execution can be repeated safely, and `--reset` refreshes only this script's demo records. |

## Agent and voice smoke test

This is a separate test from the five-minute data walkthrough:

1. Sign in, open **Command center**, and open the assistant/conversation panel.
2. Send a text request such as: `Help me create an AI Engineer job.`
3. If it asks a follow-up question, reply with the requested detail (for example, location or required skills). Confirm the assistant continues the same workflow instead of treating the reply as a new unrelated request.
4. Click the microphone, allow microphone access, speak a short reply, and stop recording. Confirm recognized text appears and is submitted. If the browser reports an unsupported speech service, denied permission, or network error, the UI should show an error; this browser speech-recognition path requires a compatible browser, microphone access, and network access.
5. To verify server-side LLM chat, send a general question and confirm an assistant answer. This requires an OpenAI or Gemini provider configured for the backend. Do not put provider keys in browser code. In the latest smoke test, general assistant chat returned HTTP 503 (“temporarily unavailable”); provider configuration and successful LLM chat are therefore not verified. Check backend logs and the provider's deployment configuration without exposing secrets before promising this feature in a demo.

Typed multi-turn workflow replies were verified. Physical microphone input was not tested; browser speech recognition still depends on microphone permission, browser support, and a network speech service. The demo does not train a new foundation model. Verify job creation, resume matching, and any hiring decision with a human before using real applicants.
