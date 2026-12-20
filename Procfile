web: uvicorn chatbot.entrypoints.web:app --host 0.0.0.0 --port ${PORT:-8000} --timeout-graceful-shutdown 25
worker: python -m chatbot.entrypoints.worker
