from app.llm.base import ChatCompletionsProvider


class MistralProvider(ChatCompletionsProvider):
    name = "Mistral"
    url = "https://api.mistral.ai/v1/chat/completions"
