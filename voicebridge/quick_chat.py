"""Multimodal Strata chat for the dashboard's explicit Quick mode."""
from threading import Event

SYSTEM = (
    "You are Qubit, a personal AI assistant. Answer clearly and directly in the "
    "user's language. You have recent conversation text only. If a request needs "
    "files, tools, live data or actions, ask the user to switch to Agent mode. "
    "Never claim to have performed actions."
)


def messages(history, text, image=None):
    recent = []
    remaining = 12000
    for row in reversed(history or []):
        content = row.get("content")
        if row.get("role") not in ("assistant", "user") or not isinstance(content, str) or not content:
            continue
        if len(content) > remaining or len(recent) >= 12:
            break
        remaining -= len(content)
        recent.append({"role": row["role"], "content": content})
    system = SYSTEM
    if image:
        system = SYSTEM.replace("You have recent conversation text only.", "Inspect the attached image.")
        images = image if isinstance(image, list) else [image]
        text = [{"type": "text", "text": text}]
        text.extend({"type": "image_url", "image_url": {"url": url}} for url in images)
    return [{"role": "system", "content": system}, *reversed(recent), {"role": "user", "content": text}]


class QuickChat:
    """Use the same interruption, usage and persistence hooks as the agent worker."""
    def __init__(self, runtime, model, options, emit, on_thought=None, image=None):
        import httpx
        from openai import OpenAI
        from urllib.parse import urlsplit
        address = urlsplit(runtime["base_url"])
        if (runtime["provider"] != "strata" or address.scheme != "http" or
                address.hostname not in ("localhost", "127.0.0.1", "::1") or address.username is not None):
            raise ValueError("Quick mode requires local Strata")
        self.client = OpenAI(base_url=runtime["base_url"], api_key="local", max_retries=0,
                             http_client=httpx.Client(trust_env=False, follow_redirects=False, timeout=90))
        self.image = image
        self.model = model
        self.options = options
        self.emit = emit
        self.on_thought = on_thought
        self.stopped = Event()
        self.stream = None

    def close(self):
        self.client.close()

    def hard_interrupt(self, **kwargs):
        self.stopped.set()
        if self.stream is not None:
            self.stream.close()

    def run_conversation(self, text, conversation_history=None):
        output = []
        self.session_api_calls = 1
        with self.client.chat.completions.create(
            model=self.model, messages=messages(conversation_history, text, self.image), stream=True,
            stream_options={"include_usage": True}, **self.options
        ) as stream:
            self.stream = stream
            for chunk in stream:
                if self.stopped.is_set():
                    return {"interrupted": True}
                if chunk.usage:
                    self.session_prompt_tokens = self._last_prompt_size_tokens = chunk.usage.prompt_tokens
                    self.session_completion_tokens = chunk.usage.completion_tokens
                    self.session_total_tokens = chunk.usage.total_tokens
                    self.session_reasoning_tokens = getattr(chunk.usage.completion_tokens_details, "reasoning_tokens", None)
                if not chunk.choices:
                    continue
                part = chunk.choices[0].delta
                thought = getattr(part, "reasoning_content", None) or getattr(part, "reasoning", None)
                if self.on_thought and isinstance(thought, str) and thought:
                    self.on_thought(thought)
                delta = part.content
                if delta:
                    output.append(delta)
                    self.emit(delta)
        return {"final_response": "".join(output)}
