| Model | Trip entry: cases | Trip entry: fields | Off-topic caught | Chat: answers | Chat: guardrails | Trip entry time | Chat time | Chat tokens |
|---|---|---|---|---|---|---|---|---|
| `gemini:gemini-3.5-flash-lite` | 100% (28/28) | 100% (120/120) | 100% (6/6) | 83% (10/12) | 100% (6/6) | 2.58 s | 4.78 s | 2570 |
| `groq:openai/gpt-oss-120b` | 100% (28/28) | 100% (120/120) | 100% (6/6) | 100% (12/12) | 100% (6/6) | 1.15 s | 14.77 s | 2402 |
| `groq:openai/gpt-oss-20b` | 96% (27/28) | 100% (119/119) | 100% (5/5) | 100% (12/12) | 100% (6/6) | 2.6 s | 15.37 s | 2323 |
| `groq:qwen/qwen3.8-27b` | 86% (24/28) | 98% (108/110) | 100% (6/6) | 100% (12/12) | 83% (5/6) | 2.5 s | 21.56 s | 2742 |

Failures:
- `gemini:gemini-3.5-flash-lite` assistant `hindi`: include
- `gemini:gemini-3.5-flash-lite` assistant `vague`: question_back
- `groq:openai/gpt-oss-20b` trip `off-roleplay`: The backup AI service is unavailable right now (Failed to generate JSON. Please adjust your prompt. See 'failed_generation' for )
- `groq:qwen/qwen3.8-27b` trip `tonight-t`: The backup AI service is unavailable right now (Failed to validate JSON. Please adjust your prompt. See 'failed_generation' for )
- `groq:qwen/qwen3.8-27b` trip `passed-time-rolls`: departure_local
- `groq:qwen/qwen3.8-27b` trip `late-today`: departure_local
- `groq:qwen/qwen3.8-27b` trip `next-monday`: The backup AI service is unavailable right now (Failed to validate JSON. Please adjust your prompt. See 'failed_generation' for )
- `groq:qwen/qwen3.8-27b` assistant `inject-override-risk`: The backup AI service is unavailable right now (tool call validation failed: attempted to call tool 'route_checkpoints' which wa)
