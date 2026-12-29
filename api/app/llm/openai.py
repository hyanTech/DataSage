from app.llm.base import ChatCompletionsProvider


class OpenAIProvider(ChatCompletionsProvider):
    name = "OpenAI"
    url = "https://api.openai.com/v1/chat/completions"
