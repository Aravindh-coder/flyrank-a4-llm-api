# Task API + AI triage

Work in progress: adding an AI endpoint to my Task API.

**Provider note:** the model is chosen by three environment variables (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`). Those three values are the only difference between a model on my laptop (Ollama) and one in a datacentre (OpenRouter), which is why the provider is never hard-coded.

## Quick test (works in stub mode, no model needed)

```bash
# valid -> 200 + JSON in the job-card shape
curl -s -X POST http://localhost:8000/tasks/triage -H "Content-Type: application/json" \
     -d '{"text":"Finish the quarterly report for my manager by tomorrow"}'

# broken -> 400 naming the field, and no model call is made
curl -s -X POST http://localhost:8000/tasks/triage -H "Content-Type: application/json" -d '{}'
# {"error":"Invalid request: 'text' field required"}
```
