# Retrieval-Augmented Generation (RAG)

### Executive summary

*   Retrieval-Augmented Generation (RAG) is a technique that enables large language models (LLMs) to retrieve and incorporate information from external data sources beyond their pre-existing training data [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].
*   By integrating document retrieval into the inference process, RAG helps ground model responses in verifiable, updated, or domain-specific information [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].
*   The technique was formally introduced in a 2020 research paper that proposed combining a parametric language model with a non-parametric external memory [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].
*   While RAG improves accuracy and reduces the need for frequent model retraining, it does not eliminate hallucinations, as models may still misinterpret context or struggle with conflicting retrieved information [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].

---

## What is RAG?

Retrieval-augmented generation is an AI architectural approach that connects a large language model to external data repositories [https://en.wikipedia.org/wiki/Retrieval-augmented_generation]. In a standard LLM, responses are generated based solely on static knowledge acquired during training. In contrast, a RAG-enabled system performs a retrieval step at inference time, fetching relevant text from databases, documents, or web sources to supplement the model's output [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].

This process allows models to access current, non-public, or domain-specific information without requiring a full model retraining [https://en.wikipedia.org/wiki/Retrieval-augmented_generation]. By providing this additional context alongside the user's query, RAG encourages the model to prioritize supplied, verifiable facts, which helps increase transparency and reduce AI hallucinations [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].

## Origin and Introduction

The term "retrieval-augmented generation" was introduced in a 2020 paper [https://en.wikipedia.org/wiki/Retrieval-augmented_generation]. The authors proposed this framework as a way to combine a parametric language model—the LLM itself—with a non-parametric external memory that the model can access via a retrieval mechanism during inference [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].

## Main Limitations

Despite its benefits, RAG is not a perfect solution for the reliability issues of LLMs. Known limitations include:

*   **Contextual Misinterpretation:** Even when provided with factually correct source material, an LLM may fail to interpret the context correctly. For example, a model might retrieve a book title that poses a question and mistakenly report that question's content as a verified fact [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].
*   **Persistent Hallucinations:** RAG does not eliminate hallucinations. LLMs may still generate misinformation by hallucinating around the retrieved source material or by failing to recognize when the retrieved information is insufficient to answer the query [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].
*   **Conflicting or Misleading Data:** When retrieved documents contain conflicting information, models may struggle to determine which source is accurate. Furthermore, they may combine information from multiple sources in a way that merges outdated and updated data, leading to misleading conclusions [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].
*   **Retrieval Dependency:** The quality of the final response is inextricably linked to the success of the retrieval mechanism. If the system fails to retrieve relevant documents or retrieves noise, the LLM’s ability to provide a useful response is significantly diminished [https://en.wikipedia.org/wiki/Retrieval-augmented_generation].

---

### Open questions

*   While the provided text mentions various chunking strategies (fixed-length, recursive, and semantic), it does not offer a universal standard or benchmark for which strategy is superior across all types of document collections.
*   The sources do not provide a comparative analysis of the specific computational latency added by different retrieval architectures compared to standard inference.

---

## Sources

1. ✅ `https://en.wikipedia.org/wiki/Retrieval-augmented_generation`

## Verification

- citations: 1/1 verified (after 1 automatic repair round)
- ✅ the agent read the cited passage in this run · ⚠️ seen only as a search snippet · ❌ never read, out of range or missing
- Citation checks confirm *where* a claim comes from, not that the passage supports it.

## Run details

- Question: What is retrieval-augmented generation (RAG), who introduced it and when, and what are its main limitations?
- Generated: 2026-12-10 01:57
- Provider / model: gemini / gemini-3.1-flash-lite
- 9 model calls, 7 tool calls, 20,919 input / 2,115 output tokens, cost n/a, 78.8s
