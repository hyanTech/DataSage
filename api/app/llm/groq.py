from app.llm.base import ChatCompletionsProvider


class GroqProvider(ChatCompletionsProvider):
    name = "Groq"
    url = "https://api.groq.com/openai/v1/chat/completions"
