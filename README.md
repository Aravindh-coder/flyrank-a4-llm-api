# Task API + AI triage

Work in progress: adding an AI endpoint to my Task API.

**Provider note:** the model is chosen by three environment variables (`LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL`). Those three values are the only difference between a model on my laptop (Ollama) and one in a datacentre (OpenRouter), which is why the provider is never hard-coded.
