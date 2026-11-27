from openai import OpenAI

client = OpenAI(
    api_key="YOUR_API_KEY",
    base_url="https://api.gapgpt.app/v1"
)

models = client.models.list()

print("Available models:")

for model in models.data:
    print(model.id)