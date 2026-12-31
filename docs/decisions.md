# Decision log

Each entry records what was compared, what the numbers showed, and what was chosen.

## How to read the numbers

- **Data:** 4,999 documents (34,883 chunks of up to 1,000 characters, 150 overlap), embedded with `BAAI/bge-small-en-v1.5`.
- **Questions:** 500, split into `dev` (350) and `heldout` (150). Choices are made on `dev`; `heldout` is reported.
- **Scored questions:** 329 dev and 141 held-out. The other 30 have no expected documents, so retrieval cannot be scored on them.
- **Metrics are per document, not per chunk.** Recall@5 is the share of a question's expected documents among the first five distinct documents returned. Precision@5 divides by 5, so a question with one expected document cannot score above 20%.
- **Noise:** with 329 questions, a recall near 88% has a 95% margin of roughly ±3.5 points (±5.5 on the 141 held-out questions). Differences smaller than that are not evidence that one configuration is better.
- **Latency** is retrieval only, per question, on one laptop CPU.

Reproduce with `uv run evaluate` in `ai/`. Results are written to `data/eval/results.json`.

## Results (30 December 2026)

| Configuration | Dev recall@5 | Dev MRR | Held-out recall@5 | Held-out precision@5 | Held-out MRR | P50 | P95 |
|---|---|---|---|---|---|---|---|
| Keyword (BM25), the baseline | 87.6% | 0.835 | 86.4% | 25.1% | 0.843 | 0.5 ms | 1 ms |
| Semantic | 71.3% | 0.684 | 70.8% | 19.7% | 0.681 | 70 ms | 84 ms |
| Semantic, query instruction | 74.6% | 0.698 | 73.0% | 20.3% | 0.701 | 77 ms | 98 ms |
| Hybrid (RRF) | 85.9% | 0.822 | 81.8% | 22.8% | 0.814 | 78 ms | 95 ms |
| Hybrid (RRF), query instruction | 86.6% | 0.816 | 81.4% | 23.0% | 0.811 | 78 ms | 86 ms |
| Hybrid (semantic weight 0.2) | 87.9% | 0.845 | 85.7% | 25.0% | 0.852 | 77 ms | 85 ms |
| Hybrid (semantic weight 0.3) | 88.8% | 0.852 | 86.1% | 24.8% | 0.853 | 71 ms | 89 ms |
| **Hybrid (semantic weight 0.4), chosen** | 88.9% | 0.862 | 86.5% | 24.5% | 0.859 | 70 ms | 77 ms |
| Hybrid (semantic weight 0.5) | 88.2% | 0.845 | 83.4% | 23.7% | 0.837 | 70 ms | 78 ms |
| Hybrid (semantic weight 0.7) | 79.2% | 0.760 | 76.6% | 21.0% | 0.743 | 70 ms | 78 ms |
| Hybrid (semantic weight 0.3), query instruction | 89.2% | 0.852 | 87.0% | 25.1% | 0.862 | 71 ms | 80 ms |
| Hybrid (semantic weight 0.5), query instruction | 88.3% | 0.838 | 83.8% | 23.7% | 0.837 | 71 ms | 78 ms |
| Keyword + rerank top 20 | 85.4% | 0.821 | 84.9% | 25.0% | 0.860 | 657 ms | 795 ms |
| Hybrid (semantic weight 0.4) + rerank top 20 | 86.5% | 0.819 | 85.4% | 24.3% | 0.876 | 736 ms | 912 ms |
| Hybrid (semantic weight 0.4) + rerank top 50 | 85.1% | 0.809 | 85.9% | 24.4% | 0.866 | 1,661 ms | 2,024 ms |

## 1. Keyword, semantic or hybrid

**Compared:** BM25 keyword search, semantic search, and two ways of combining them.

**Result:** keyword search alone reaches 87.6% dev recall@5. Semantic search alone is clearly worse at 71.3%, a gap far outside the noise. The questions in this dataset reuse the documents' own terms (product names, ticket IDs, endpoint names), which is where exact word matching is strongest.

**Chosen:** hybrid, because it is at least as good as keyword search on every measure and the dataset's paraphrased questions are the case semantic search exists for. This is a judgement, not a measured win: the hybrid's lead over the baseline (1.3 points on dev, 0.1 on held-out) is inside the noise.

## 2. How to combine: RRF or weighted scores

**Compared:** reciprocal rank fusion (RRF), which treats both searches as equally reliable, against a weighted mix of scaled scores at semantic weights 0.2 to 0.7.

**Result:** RRF scored below keyword search alone (85.9% dev). Treating the weaker semantic search as an equal pulls good keyword results down. Weighted fusion is flat between 0.2 and 0.5 and falls sharply at 0.7.

**Chosen:** weighted fusion with semantic weight 0.4, the highest dev MRR (0.862) and in the middle of the flat range, so the result does not depend on an exact value.

## 3. Query instruction for the embedding model

**Compared:** embedding the question as written, against prefixing the instruction that BGE models are trained with.

**Result:** semantic search alone improved by about 3 points (71.3% to 74.6% dev). Inside the hybrid the effect disappears (88.8% to 89.2% at weight 0.3).

**Chosen:** not used. It is supported in the code (`+instruct`) and worth re-testing if semantic search gets a larger share.

## 4. Reranker

**Compared:** re-ordering the top 20 or top 50 chunks with a cross-encoder (`Xenova/ms-marco-MiniLM-L-6-v2`).

**Result:** recall@5 dropped by 2 to 4 points on dev, inside the noise but in the wrong direction, while latency rose from 70 ms to over 700 ms with 20 candidates and to 1.6 seconds with 50. Giving the reranker more candidates did not help. Held-out MRR rose slightly (0.859 to 0.876 with 20), also inside the noise.

**Chosen:** off. A tenfold latency cost with no measurable gain is not justified. This model is small and trained on web search queries; a stronger reranker may behave differently.

## 5. Keyword search implementation

**Compared:** the `rank-bm25` package against an inverted index written for this project.

**Result:** 200 ms a question against 0.5 ms on 34,883 chunks. The package visits every chunk for every question word. Recall was the same within 1 point.

**Chosen:** the inverted index. The dependency was removed.

## 6. Answer generation

No measurements yet: these are design choices, to be tested once the factuality judge exists.

**One interface, three providers.** Claude, OpenAI and Groq sit behind the same two methods (write an answer, list models). Claude uses the Anthropic SDK; OpenAI and Groq share the OpenAI SDK, because Groq serves the same API at a different address. The rest of the service does not know which one is in use.

**The model and key are chosen in the UI.** The key is held in the AI service's memory and is never written to disk, logged or returned. The alternative, a key in `.env`, still works and is used when no key was entered. The list of models is asked from the provider with the user's key, so it is never out of date and doubles as a check that the key works.

**Citations are checked, not trusted.** The model is asked to cite every claim as `[n]`. The reply is then validated against the passages that were actually sent: a marker for a source that was not retrieved is removed, only cited sources are listed, and an answer left with no valid citation is shown with a warning.

**Refusal is explicit.** When the passages do not hold the answer the model must reply with a fixed token, which the service turns into a refusal. This is easier to detect reliably than a free-text apology. The closest passages are still listed so the refusal can be checked.

**The model reads redacted text.** It receives the indexed passages, where personal data has already been replaced, so nothing the index does not hold is sent to a provider.

**Only widely accepted request settings are sent.** The model is picked at run time, and newer models reject settings such as temperature that older ones accept, so the request carries only the model, the prompts and a length limit.

## What these results do not show

- **Chunking and the embedding model were not varied.** Each needs every chunk re-embedded, about 40 minutes a run on this machine. All rows use one chunking and one model.
- **The subset may be too easy.** Its distractor documents were picked at random, not for resembling the correct ones. Harder distractors could separate configurations that look alike here.
- **Vector index settings were not tested.** The index is exact (brute force) at this size, so there is no recall-against-speed trade-off to measure yet.
- **No answer quality yet.** Nothing here measures whether a generated answer is correct. That is stage 3.
- **Where recall is lost:** the `completeness` questions (65% dev) and `semantic` questions (75% dev) are the weak types. Completeness questions expect up to ten documents, which five results cannot cover.
