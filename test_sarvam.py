import os
from dotenv import load_dotenv
from sarvamai import SarvamAI

load_dotenv()

api_key = os.getenv("SARVAM_API_KEY")

if not api_key:
    raise ValueError("API key not found")

client = SarvamAI(api_subscription_key=api_key)

response = client.chat.completions_v2(
    model="sarvam-105b-conversations",
    messages=[
        {"role": "user", "content": "Say hello in one sentence."}
    ],
    max_tokens=100
)

print("Full response:")
print(response)
print("\nMessage content:")
print(repr(response.choices[0].message.content))
sarvamai>=0.1.52