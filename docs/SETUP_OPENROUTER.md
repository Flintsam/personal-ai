# OpenRouter Setup Guide (Base AI)

This guide sets up the shared cloud brain (`shared/llm/`) using OpenRouter's free tier.

---

## 1. Create an Account and API Key
1. Sign up or log in at [https://openrouter.ai](https://openrouter.ai).
2. Go to **Keys** and create a **new API key** named for the Base AI (for example, `personal-ai-base`).
   - Each component in `personal-ai` gets its own separate key and env var name.

---

## 2. Store Your Key Safely (Never Commit Keys)
Choose **one** of these two options. Never put API keys in `llm_config.json` or commit `.env` files. (`llm_config.json`, `usage.json`, and `.env` are all gitignored.)

### Option A — Windows Environment Variable (Recommended)
Run this in PowerShell or Command Prompt (replace `<your-key>` with your real key):
```powershell
setx OPENROUTER_API_KEY_BASE "<your-key>"
```
**Important:** Close your terminal and open a **NEW** terminal window so Windows picks up the new variable. The variable name must match `"api_key_env"` in `base/llm_config.json`.

### Option B — Windows Credential Manager (`keyring`)
If you prefer storing the key in Windows Credential Manager instead of an environment variable:
```powershell
.venv\Scripts\python.exe -c "import keyring; keyring.set_password('personal-ai-openrouter', 'base', '<your-key>')"
```
Then set `"use_keyring": true` in `base/llm_config.json`.

---

## 3. Create `base/llm_config.json`
Copy the example config:
```powershell
copy base\llm_config.json.example base\llm_config.json
```
Edit `base/llm_config.json` if you want to change `"models"`, `"max_tokens"`, or `"daily_request_budget"` (default `20`).

### Picking `:free` Models
- Browse current free models at [https://openrouter.ai/collections/free-models](https://openrouter.ai/collections/free-models).
- Free model IDs end with `:free`. Providers rotate or retire free models periodically, so list 2 text chat models and leave `"openrouter/free"` as the last entry (it automatically routes to an available free model). Only the **first 3** entries are sent per request (`max_models_per_request`), so keep `"openrouter/free"` within the first 3. Prefer models that answer directly: some free models (for example GLM 5.3) have reasoning always on, which can use up a small `max_tokens` and return an empty reply.

---

## 4. OpenRouter Free-Tier Limits
- **Shared cap:** All `:free` models share **20 requests/minute** and **50 requests/day per account** (1,000/day only applies after purchasing ~$10 in credits).
- **Reset time:** The daily counter resets at **UTC midnight**.
- **Failed attempts count:** Errors/timeouts that reach OpenRouter still count toward your 50/day cap.
- **Negative balance:** A negative credit balance blocks `:free` requests with HTTP `402`.

---

## 5. Run the Live Check
From the repository root, run:
```powershell
.venv\Scripts\python.exe tests/check_llm_live.py
```
This uses a temporary usage file (your real `usage.json` is untouched) and makes at most 3 tiny requests, then writes `report.txt` in the project root. Open `report.txt` to verify all checks show `PASS`.
