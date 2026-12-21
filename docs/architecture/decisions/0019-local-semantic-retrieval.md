# ADR 0019: Local semantic guideline retrieval

- Status: **Accepted** (agent). The owner asked on 2026-12-21 for remaining
  free engineering work to be completed without reducing scope. This closes
  the open decision in ADR 0011.
- Spend: **$0.** The model runs on the application host, and no guideline
  text leaves it.

## Context

ADR 0011 shipped keyword (BM25) retrieval and left semantic retrieval open,
because the only candidates then considered were a paid provider (Titan Text
Embeddings V2) or a local model whose cost had not been assessed. Keyword
retrieval cannot find a passage that shares no word with the query. For
example, "beer or wine near our drink" does not find "Do not show alcohol in
any scene featuring the product".

## Options considered

| Option | Cost | Data leaves host | Verdict |
| :-- | :-- | :-- | :-- |
| Titan Text Embeddings V2 (Bedrock) | $0.00002 per 1K input tokens, official Price List 2026-12-11. That is about $0.002 for a 100-page guideline | yes, to Bedrock | Not chosen. It is paid, needs cloud authorization, and its request field names were not confirmed from the page read. |
| Nova Multimodal Embeddings (Bedrock) | $0.000135 per 1K text tokens | yes | Not chosen, for the same reasons. Its multimodal ability is not needed for text guidelines. |
| sentence-transformers (PyTorch) | free | no | Rejected. PyTorch adds over 700 MB for no quality gain at this size. |
| **fastembed + bge-small-en-v1.5 (ONNX)** | free | no | **Chosen.** fastembed is Apache-2.0, onnxruntime is MIT and the model is MIT. 384 dimensions, a 66 MB quantized model, and wheels for Python 3.11 and 3.14 on Windows and Linux. |
| MongoDB Atlas Vector Search | Atlas tier | n/a | Not needed. A project is capped at 50 documents x 2,000 chunks, so brute-force cosine with numpy is fast enough. Revisit only if that cap grows. |

## Decision

1. **Model and runtime.** `embeddings.py` loads
   `Qdrant/bge-small-en-v1.5-onnx-Q` at the **pinned commit**
   `aa8f8b06…`. Each of its five files is checked against a recorded SHA-256
   before onnxruntime opens it. A missing or altered file is refused (fail
   closed). The backend image fetches and verifies the model at **build**
   time and runs with `HF_HUB_OFFLINE=1`, so a container never downloads
   anything.
2. **Ingestion.** The durable ingestion worker embeds every chunk. Vectors
   are unit-length float32 values packed as bytes (1.5 KB per chunk) on the
   chunk row, with the model id. The document records `embedding_model`. If
   the model cannot load, the document is still indexed for keyword search,
   and it reports that.
3. **Retrieval.** The tenant filter is unchanged: owner, project and current
   version are part of the database query. A chunk is relevant if it clears
   the keyword bar (ADR 0011) **or** its cosine similarity with the query
   reaches `MIN_SIMILARITY = 0.58`. Vectors are compared only when they come
   from the same model id. Order is reciprocal-rank fusion (k = 60) of the
   two rankings. Each ranking holds only the passages that cleared its own
   bar. That rule was found by the labelled tests: an incidental shared word
   had been outvoting a correct semantic match. top-k stays capped at 8, and
   nothing above the bars still means an explicit abstention.
4. **Citations.** A passage that matched by meaning alone cites its closest
   sentence by similarity. This is bounded at 40 sentences per passage. Keyword
   excerpts would otherwise pick an arbitrary sentence, since such a passage
   shares no query word.
5. **API and UI.** `SearchResult.retrieval` is `hybrid` or `keyword`, and it
   reports what actually ran. Each passage carries `match` (`keyword`,
   `semantic` or `both`) and `similarity`. The UI says "Matched by meaning",
   and each document says whether it is "searchable by meaning". Similarity is
   not a probability and is never shown as a percentage.
6. **Configuration.** `EMBEDDING_PROVIDER=local` (default) or `none`, plus
   `EMBEDDING_MODEL_DIR` and `EMBEDDING_CACHE_DIR`. Tests default to `none`.
   The real-model tests opt in, and under `NOVAFLOW_REQUIRE_INTEGRATION=1`
   they fail rather than skip.

## Measured (tests/test_embeddings_model.py, 2026-12-21)

The fixture is the same 4-page guideline as ADR 0011.

| Set | Keyword recall@1 | Hybrid recall@1 |
| :-- | --: | --: |
| 7 keyword cases (ADR 0011) | 6/7 | 6/7 (the known miss is still ranked 2nd) |
| 6 paraphrases sharing no content word | **0/6** | **6/6** |
| 4 off-topic queries | abstain | abstain (strongest similarity 0.534) |

Hybrid recall@3 is 13/13. The weakest correct paraphrase scored 0.600. This
is a tiny synthetic set. It shows behaviour, **not real-world retrieval
accuracy**.

## Consequences

- The image grows by about 66 MB for the model and about 60 MB for
  onnxruntime and tokenizers. The API and the worker each hold the model in
  memory, about 150 MB, only once semantic retrieval is first used.
- Documents indexed before this change are keyword-only until reindexed. The
  UI says so per document.
- A paid embedding provider stays possible behind the same `embedding_model`
  field. Adding one would be an owner decision about spend and data
  residency.
