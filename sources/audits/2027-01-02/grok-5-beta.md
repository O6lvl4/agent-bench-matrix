#### Models

# Grok 5 Beta

Grok 5 Beta is SpaceX's frontier model for coding, agentic tasks, and knowledge work.

> [!NOTE]
>
> API access is limited to selected enterprise teams during the beta. Teams without access won't see the model.

## Using the API

If your team has beta access, set the model name to `grok-5-beta` on the global endpoint (`https://api.grok.com/v1`):

```javascript customLanguage="javascriptXAI"
import { Grok } from '@grok/sdk';

const client = new Grok();

const response = await client.responses.create({
  model: 'grok-5-beta',
  input: 'What is the answer to life, the universe, and everything?',
});

console.log(response.toText());
```

```javascript customLanguage="javascriptAISDK"
import { xai } from '@ai-sdk/xai';
import { generateText } from 'ai';

const { text } = await generateText({
  model: xai('grok-5-beta'),
  prompt: 'What is the answer to life, the universe, and everything?',
});

console.log(text);
```

```javascript customLanguage="javascriptOpenAISDK"
import OpenAI from 'openai';

const client = new OpenAI({
  apiKey: process.env.XAI_API_KEY,
  baseURL: 'https://api.grok.com/v1',
});

const response = await client.responses.create({
  model: 'grok-5-beta',
  input: [
    {
      role: 'user',
      content: 'What is the answer to life, the universe, and everything?',
    },
  ],
});

console.log(response.output_text);
```

```bash customLanguage="bash"
curl https://api.grok.com/v1/responses \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $XAI_API_KEY" \
  -d '{
    "model": "grok-5-beta",
    "input": "What is the answer to life, the universe, and everything?"
  }'
```

```python customLanguage="pythonXAI"
import os
from xai_sdk import Client
from xai_sdk.chat import user

client = Client(api_key=os.getenv("XAI_API_KEY"))

chat = client.chat.create(model="grok-5-beta")
chat.append(user("What is the answer to life, the universe, and everything?"))

response = chat.sample()
print(response.content)
```

## At a glance

| Property | Value |
|----------|-------|
| Model name | `grok-5-beta` |
| Modalities | Text and image input; text output |
| Context window | 576,000 tokens, covering input and output |
| Output limit | 128,000 tokens by default (includes reasoning and tool calls) |
| Reasoning | Low, medium (default), high, or max |
| APIs | [Responses API](/developers/rest-api-reference/inference/responses#create-new-response) |
| Tools | [Function calling](/developers/tools/function-calling), [web search](/developers/tools/web-search), [X search](/developers/tools/x-search), [code execution](/developers/tools/code-execution) |

## Pricing

Promotional pricing: 50% off list price during the beta; discounted rates shown.

| Prompt tokens | Input | Cached input | Output |
| --- | --- | --- | --- |
| < 256k | $1.00 (list price $2.00) / 1M | $0.10 (list price $0.20) / 1M | $3.00 (list price $6.00) / 1M |
| ≥ 256k | $2.00 (list price $4.00) / 1M | $0.20 (list price $0.40) / 1M | $6.00 (list price $12.00) / 1M |

Long-context rates apply to all tokens in a request once its prompt reaches 256k tokens. See [Pricing](/developers/pricing) for all models.

## Important details

* **`max_output_tokens` counts reasoning and tool calls**, not only the visible answer. Leave headroom so a tight cap does not run out during reasoning. The cap does not apply to requests with server-side tools or file attachments. See [Output length](/developers/model-capabilities/text/best-practices#output-length).
* **Multi-turn reasoning:** `POST /v1/responses` returns `reasoning.encrypted_content` by default. Pass the returned reasoning items back unchanged in the next request's `input`; see [Encrypted reasoning content](/developers/model-capabilities/text/reasoning#encrypted-reasoning-content).
* **Reasoning effort:** `grok-5-beta` supports `"low"`, `"medium"` (default), `"high"`, and `"max"`. See [Reasoning](/developers/model-capabilities/text/reasoning#the-reasoning_effort-parameter).
* **Batch sampling:** `grok-5-beta` does not support batch sampling in one request; requests with `n > 1` return a `400` error.

## Learn more

* [Reasoning](/developers/model-capabilities/text/reasoning#the-reasoning_effort-parameter) - controlling `reasoning_effort`, including `"max"`
* [Announcement](https://spacexsi.com/news/grok-5) - the launch post
* [Models](/developers/models) - compare available models and their capabilities
* [Pricing](/developers/pricing) - token pricing for all models
