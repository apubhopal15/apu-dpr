from groq import AsyncGroq

from ..config import GROQ_API_KEY, GROQ_MODEL


async def groq_analyze(text: str, role: str = "Project Director") -> str:
    if not GROQ_API_KEY:
        return "GROQ_API_KEY missing in .env"
    client = AsyncGroq(api_key=GROQ_API_KEY)
    response = await client.chat.completions.create(
        model=GROQ_MODEL,
        messages=[
            {"role": "system", "content": f"You are {role} for APU Bhopal site. Reply short, practical, and action-wise."},
            {"role": "user", "content": text},
        ],
        temperature=0.2,
        max_tokens=700,
    )
    return response.choices[0].message.content or ""
