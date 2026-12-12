# Token usage and cost

Run: the full scored set, 158 model call(s) made, 157 answered, 1 failed.
Per-request averages use 500 scored requests.

| model | provider | calls | input tokens | output tokens |
| --- | --- | --- | --- | --- |
| gemini-3.5-flash-lite | gemini | 157 | 2,453,330 | 683,237 |
| **total** | | **157** | **2,453,330** | **683,237** |

- Total tokens: 3,136,567 (input 2,453,330, output 683,237)
- Average per request: input 4,907, output 1,366, total 6,273
- Model calls per request: 0.31
- Rows answered per call: 3.18
- Rows whose answer needed a constraint fix or carried a warning: 12
- Estimated cost at USD 0.3/1M input and 2.5/1M output: **USD 2.4441** total, USD 0.00489 per request

## Rows that failed

- case_116,case_117,case_118,case_119: Extra data: line 1 column 10489 (char 10488)

Cost model: four scored requests per model call. The prompt carries, for each request, the
request, the campaign brief, the case's scopes, the campaign's ads, the delivery and derived performance table, the
outcome and secondary records at the cutoff, the spend limits, any completed comparison, and
the video segment metrics. Retrieval, joins, metric arithmetic, CSV writing, validation and
the evaluator are deterministic Python and make no model calls.
