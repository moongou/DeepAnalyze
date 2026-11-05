"""OpenAI-shaped compatibility boundary backed only by the standard Hub SDK.

This adapter buffers one Hub response; streaming consumers receive that completed
response as a chunk. It never opens provider URLs or reads provider credentials.
"""
from __future__ import annotations

import asyncio
import math
import re
from types import SimpleNamespace

PAYLOAD_FIELDS = {'messages', 'temperature', 'max_tokens', 'response_format', 'top_p',
                  'stop', 'seed', 'tools', 'tool_choice', 'thinking', 'reasoning_effort'}


def finish_reason(data):
    """Map only verified Responses API terminal statuses; do not invent a stop."""
    if data.get('protocol') != 'responses':
        return data.get('finish_reason')
    raw = data.get('raw') if isinstance(data.get('raw'), dict) else {}
    if raw.get('status') == 'completed':
        return 'stop'
    details = raw.get('incomplete_details') if isinstance(raw.get('incomplete_details'), dict) else {}
    if raw.get('status') == 'incomplete':
        return {'max_output_tokens': 'length', 'content_filter': 'content_filter'}.get(details.get('reason'))
    return None


class HubEmptyCompletionError(RuntimeError):
    """A successful Hub response has no usable content; retain safe diagnostic metadata."""
    def __init__(self, response, data):
        super().__init__('Hub model returned no usable content')
        trace = response.get('trace_id')
        self.hub_trace_id = trace if isinstance(trace, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', trace) else ''
        self.hub_empty_response = True
        resource = response.get('resource_id')
        self.hub_resource_id = resource if isinstance(resource, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', resource) else ''
        model = response.get('actual_model') or data.get('actual_model')
        self.hub_actual_model = model if isinstance(model, str) and len(model) <= 128 else ''
        self.hub_finish_reason = finish_reason(data) if finish_reason(data) in {
            'stop', 'length', 'content_filter', 'tool_calls'} else ''


def bounded_timeout(value):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or not math.isfinite(value) or not 1 <= value <= 1800):
        raise ValueError('Hub model timeout must be between 1 and 1800 seconds')
    return value


class Record(SimpleNamespace):
    def model_dump(self, **_):
        def plain(value):
            if isinstance(value, Record):
                return {key: plain(item) for key, item in vars(value).items()}
            if isinstance(value, list):
                return [plain(item) for item in value]
            return value
        return plain(self)

    def to_dict(self):
        return self.model_dump()


class HubStream:
    def __init__(self, chunks):
        self._iterator = iter(chunks)

    def __iter__(self):
        return self

    def __next__(self):
        return next(self._iterator)

    def close(self):
        self._iterator = iter(())

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class AsyncHubStream:
    def __init__(self, chunks):
        self._iterator = iter(chunks)

    def __aiter__(self):
        return self

    async def __anext__(self):
        try:
            return next(self._iterator)
        except StopIteration:
            raise StopAsyncIteration from None

    async def close(self):
        self._iterator = iter(())

    aclose = close


def completion(response):
    data = response.get('result') or {}
    content = data.get('content') or data.get('output_text') or ''
    calls = [Record(**{**call, 'index': index, 'function': Record(**call.get('function', {}))})
             for index, call in enumerate(data.get('tool_calls') or []) if isinstance(call, dict)]
    refusal = data.get('refusal')
    if not isinstance(content, str) or (not content.strip() and not calls and not refusal):
        raise HubEmptyCompletionError(response, data)
    usage = data.get('usage') or {}
    prompt, output = usage.get('prompt_tokens', 0), usage.get('completion_tokens', 0)
    return Record(id=response.get('trace_id') or '', object='chat.completion', created=0,
        model=response.get('actual_model') or data.get('actual_model') or response.get('resource_name') or 'hub-route',
        hub_trace_id=response.get('trace_id'), hub_resource_id=response.get('resource_id'),
        hub_actual_model=response.get('actual_model') or data.get('actual_model'),
        choices=[Record(index=0, message=Record(role='assistant', content=content,
                                              tool_calls=calls or None, refusal=refusal,
                                              reasoning_content=data.get('reasoning_content')),
                        finish_reason=finish_reason(data))],
        usage=Record(prompt_tokens=prompt, completion_tokens=output, total_tokens=prompt + output))


def chunks(response):
    item = completion(response)
    return [Record(id=item.id, object='chat.completion.chunk', created=item.created,
        model=item.model, hub_trace_id=item.hub_trace_id, hub_resource_id=item.hub_resource_id,
        choices=[Record(index=0, delta=Record(role='assistant', content=item.choices[0].message.content,
                                               tool_calls=item.choices[0].message.tool_calls,
                                               refusal=item.choices[0].message.refusal,
                                               reasoning_content=item.choices[0].message.reasoning_content), finish_reason=None)], usage=None),
        Record(id=item.id, object='chat.completion.chunk', created=item.created, model=item.model,
               choices=[Record(index=0, delta=Record(content=None, tool_calls=None),
                               finish_reason=item.choices[0].finish_reason)], usage=item.usage)]


class HubOpenAI:
    def __init__(self, hub_factory, task='analysis', purpose='business', resource_id=None,
                 timeout_factory=None, timeout=None):
        self.hub_factory = hub_factory
        self.task, self.purpose = task, purpose
        self.resource_id = resource_id
        self.timeout_factory, self.timeout = timeout_factory, timeout
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def response(self, **kwargs):
        extra = kwargs.get('extra_body') if isinstance(kwargs.get('extra_body'), dict) else {}
        payload = {key: value for key, value in {**kwargs, **extra}.items() if key in PAYLOAD_FIELDS}
        timeout = kwargs.get('timeout', self.timeout)
        if timeout is not None:
            timeout = bounded_timeout(timeout)
        hub = self.timeout_factory(timeout) if self.timeout_factory and timeout is not None else self.hub_factory()
        response = hub.invoke('llm.chat', 'chat', payload, task=self.task, purpose=self.purpose,
                              **({'resource_id': self.resource_id} if self.resource_id else {}))
        if self.resource_id and response.get('resource_id') != self.resource_id:
            raise RuntimeError('Hub returned a different model resource; selected resource was not used')
        return response

    def with_options(self, *, timeout=None, max_retries=None, **_):
        """Preserve pinned routing for callers using the OpenAI options API.

        The portable transport makes one request and has no SDK retries.
        """
        return type(self)(self.hub_factory, task=self.task, purpose=self.purpose,
                          resource_id=self.resource_id, timeout_factory=self.timeout_factory,
                          timeout=self.timeout if timeout is None else timeout)

    def create(self, **kwargs):
        response = self.response(**kwargs)
        return HubStream(chunks(response)) if kwargs.get('stream') else completion(response)

    def close(self):
        return None


class AsyncHubOpenAI(HubOpenAI):
    async def create(self, **kwargs):
        response = await asyncio.to_thread(self.response, **kwargs)
        return AsyncHubStream(chunks(response)) if kwargs.get('stream') else completion(response)

    async def close(self):
        return None
