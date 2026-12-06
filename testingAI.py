from dotenv import load_dotenv
import os
import requests

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

endpoint = os.getenv("AZURE_OPENAI_ENDPOINT")
deployment_name = os.getenv("AZURE_OPENAI_DEPLOYMENT")
api_key = os.getenv("AZURE_OPENAI_KEY") or os.getenv("AZURE_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")

if not api_key:
    raise ValueError(
        "API key tidak ditemukan: isi AZURE_OPENAI_KEY di file .env (atau set AZURE_OPENAI_KEY, "
        "AZURE_OPENAI_API_KEY, atau OPENAI_API_KEY di environment)."
    )

if not endpoint or not deployment_name:
    raise ValueError("Isi AZURE_OPENAI_ENDPOINT dan AZURE_OPENAI_DEPLOYMENT di file .env.")

api_version = os.getenv("AZURE_OPENAI_API_VERSION") or "2024-06-01"
response = requests.post(
    f"{endpoint.rstrip('/')}/openai/deployments/{deployment_name}/chat/completions",
    params={"api-version": api_version},
    headers={"api-key": api_key},
    json={
        "messages": [{"role": "user", "content": "Berikan laporan cuaca Jakarta hari ini?"}],
        "max_tokens": 300,
    },
    timeout=60,
)
response.raise_for_status()
answer = response.json()["choices"][0]["message"]["content"]

print(f"answer: {answer}")
