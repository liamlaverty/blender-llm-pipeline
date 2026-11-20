# Sub-agent audit: {{role}} — {{description}}

| | |
|---|---|
| **Branch** | `{{branch}}` |
| **Role** | {{role}} |
| **Agent ID** | `{{agent_id}}` |
| **Model / effort** | {{model}} / {{effort}} |
| **Started / finished** | {{started}} → {{finished}} |

## Totals

| Measure | Value |
|---|---|
| Wall-clock time | {{wall_time}} |
| Model time (generating, thinking, waiting on the API) | {{model_time}} ({{model_time_pct}}) |
| Tool time (commands and file tools running) | {{tool_time}} ({{tool_time_pct}}) |
| API calls | {{api_calls}} |
| Tool calls | {{tool_calls}} |
| New context tokens (uncached input + cache writes) | {{new_context_tokens}} |
| Cache-read tokens (context re-read on each call) | {{cache_read_tokens}} |
| Output tokens (of which thinking) | {{output_tokens}} ({{thinking_tokens}}) |
| Peak context (largest single call) | {{peak_context}} |
| Harness-reported tokens / tool uses / duration | {{reported}} |

## Time by activity

Tool time is measured from each tool call to its result. Calls made in parallel overlap, so the rows
can add up to more than the tool time in the totals. Model time is every call's generation and
thinking time, from the inputs it received to its last streamed block.

{{time_table}}

## Tokens by activity

- **New context** is the context that a tool's results added: the uncached input and cache writes of
  the next API call, shared between the results that call received. The first call's new context is
  the prompt, the system prompt and the tools.
- **Output** is the tokens the model wrote in the calls that made these tool calls, including
  thinking. A call that made no tool call is counted as "Reasoning and report".
- **Cache reads** are left out. They come from re-reading the context on every call, so they grow
  with the number of calls and the size of the context, not with any one activity.

{{token_table}}

## Slowest tool calls

{{slowest_table}}

## Notes

{{notes}}

<!-- audit-data: {{json}} -->
