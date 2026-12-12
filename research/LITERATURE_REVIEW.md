# Literature Review — AI-native information compression

**Verification protocol (read this first).** Every entry below was verified by fetching the
arXiv abstract page directly with WebFetch on 2026-12-10; the facts quoted are from the page
as fetched. Entries that could not be verified are listed in
[Unverified](#unverified-and-not-cited) and are **not** used to support claims elsewhere.
Live web search was unavailable in this environment (the search tool returned model
recollections rather than results and said so), so literature discovery was limited to
papers I could locate by known identifier and follow by citation. This is a real limitation
of this review: it is **not** a systematic search, and the absence of a paper here is not
evidence that it does not exist.

Scope of this review: methods that reduce the information a model consumes, or that change
the encoding in which information reaches a model. Byte-level compressors (gzip, zstd,
Brotli) are deliberately out of scope except as a storage baseline, because the question is
what an LLM can *directly* consume.

---

## A. Prompt and context compression

### LLMLingua
- **Authors**: Huiqiang Jiang, Qianhui Wu, Chin-Yew Lin, Yuqing Yang, Lili Qiu
- **Dates / venue**: arXiv v1 2023-10-09, v2 2023-12-06; EMNLP 2023
- **Source**: arXiv:2310.05736 — <https://arxiv.org/abs/2310.05736> (fetched)
- **Approach**: coarse-to-fine prompt compression with a budget controller, a token-level
  iterative compression algorithm that models interdependence between compressed tokens, and
  an instruction-tuning method for distribution alignment between models.
- **Reported**: "up to 20x compression with little performance loss"; evaluated on GSM8K, BBH,
  ShareGPT, and Arxiv-March23. The abstract reports no other numbers.
- **Limitations (as stated or evident)**: lossy; the abstract reports no encoder cost or
  latency; compression quality is tied to the alignment model.
- **Code**: abstract links <https://aka.ms/LLMLingua> (not fetched by me).
- **Relation to this project**: the strongest known *lossy* compressor for natural-language
  prompts. Ours targets structured information where syntax-level lossless reduction is
  possible; any comparison must account for LLMLingua's encoder model cost and must not be
  run on data where token deletion changes answers without recording that.

### LLMLingua-2
- **Authors**: Zhuoshi Pan, Qianhui Wu, Huiqiang Jiang, Menglin Xia, Xufang Luo, Jue Zhang,
  Qingwei Lin, Victor Rühle, Yuqing Yang, Chin-Yew Lin, H. Vicky Zhao, Lili Qiu, Dongmei Zhang
- **Dates**: v1 2024-03-19, v2 2024-08-12
- **Source**: arXiv:2403.12968 — <https://arxiv.org/abs/2403.12968> (fetched)
- **Approach**: reframes compression as token classification; trained by data distillation
  from larger models; encoder-only models (XLM-RoBERTa-large, mBERT) with bidirectional
  context; extractive.
- **Reported**: "3x-6x faster than existing prompt compression methods";
  end-to-end latency 1.6x–2.9x with compression ratios 2x–5x; evaluated on MeetingBank,
  LongBench, ZeroScrolls, GSM8K, BBH (in- and out-of-domain).
- **Limitations**: task-agnostic extractive deletion; requires a trained encoder at encode
  time (a different cost profile than pure syntax rewriting).
- **Code**: abstract links an aka.ms URL (not fetched).
- **Relation**: sets the bar for encode-side latency; our codecs are pure string transforms
  with no model in the loop, which must be compared on end-to-end cost, not just ratio.

### LongLLMLingua
- **Authors**: Huiqiang Jiang, Qianhui Wu, Xufang Luo, Dongsheng Li, Chin-Yew Lin,
  Yuqing Yang, Lili Qiu
- **Dates / venue**: v1 2023-10-10, v2 2024-08-12; ACL 2024
- **Source**: arXiv:2310.06839 — <https://arxiv.org/abs/2310.06839> (fetched)
- **Approach**: prompt compression designed for long-context scenarios, motivated by the
  claim that performance depends on "the density and position of key information".
- **Reported**: NaturalQuestions "up to 21.4% [gain] with around 4x fewer tokens" on
  GPT-3.5-Turbo; LooGLE 94.0% cost reduction; 2x–6x compression speeds inference by
  1.4x–2.6x.
- **Limitations**: gains on QA benchmarks; a lossy, query-aware compressor, so results do not
  transfer to arbitrary downstream queries without re-compression.
- **Code**: aka.ms link in abstract (not fetched).
- **Relation**: directly relevant evidence that *reordering/pruning* changes model behaviour
  (position sensitivity), which supports treating comprehension as separately measurable.

### Selective Context
- **Authors**: Yucheng Li, Bo Dong, Chenghua Lin, Frank Guerin
- **Dates / venue**: v1 2023-10-09; EMNLP 2023
- **Source**: arXiv:2310.06201 — <https://arxiv.org/abs/2310.06201> (fetched)
- **Approach**: prunes redundant context using self-information of lexical units.
- **Reported**: 50% reduction in context cost → 36% less inference memory, 32% less inference
  time, with a drop of .023 BERTscore and .038 in faithfulness (arXiv papers, news, long
  conversations; summarisation, QA, response generation).
- **Limitations**: abstract reports no code; self-information scoring needs a model.
- **Relation**: the .023/.038 figures are a useful anchor for "what a 2x lossy compression
  costs on comprehension-like metrics".

### 500xCompressor
- **Authors**: Zongqian Li, Yixuan Su, Nigel Collier
- **Dates**: v1 2024-08-06
- **Source**: arXiv:2408.03094 — <https://arxiv.org/abs/2408.03094> (fetched)
- **Approach**: compress arbitrary text into as few as one special token; ~0.3% extra
  parameters; pretrained on the Arxiv Corpus, fine-tuned on ArxivQA.
- **Reported**: compression ratios 6x to 480x; the LLM "retained 62.26–72.89% of its
  capabilities" on unseen QA datasets; KV values retain more than embeddings at high ratios.
- **Limitations**: retains 62–73% of capability at extreme ratios — i.e. a 27–38 point
  accuracy-style loss on QA. Trained per model family.
- **Relation**: the strongest evidence that *retraining-based* compression trades accuracy
  steeply at extreme ratios; motivates our no-retraining constraint and our accuracy-first
  framing.

## B. Learned/architectural context compression

### Gist Tokens
- **Authors**: Jesse Mu, Xiang Lisa Li, Noah Goodman
- **Dates / venue**: v1 2023-04-17, v3 2024-02-12 (camera-ready); NeurIPS 2023
- **Source**: arXiv:2304.08467 — <https://arxiv.org/abs/2304.08467> (fetched)
- **Approach**: train a model to compress prompts into "gist" tokens via modified attention
  masks during instruction finetuning.
- **Reported**: up to 26x prompt compression; up to 40% FLOPs reductions and 4.2% wall-time
  speedups; LLaMA-7B and FLAN-T5-XXL; "minimal loss in output quality".
- **Limitations**: requires model-specific training; no code URL on the page.
- **Relation**: establishes the ceiling of *soft-token* compression, which violates our
  no-retraining and cross-tokenizer constraints; useful as a reference point for what
  retraining buys in token terms.

### AutoCompressors
- **Authors**: Alexis Chevalier, Alexander Wettig, Anirudh Ajith, Danqi Chen
- **Dates / venue**: v1 2023-05-24, v2 2023-11-04; EMNLP 2023
- **Source**: arXiv:2305.14788 — <https://arxiv.org/abs/2305.14788> (fetched)
- **Approach**: adapt LMs to summarize segments into compact summary vectors used as soft
  prompts; trained on up to 30,720-token sequences on OPT and Llama-2.
- **Reported**: summary vectors improve perplexity and substitute for plain-text in-context
  demonstrations, "increasing accuracy while reducing inference costs". No numeric
  compression ratio in the abstract.
- **Limitations**: model-specific adaptation; numbers absent from the abstract must be read
  from the paper.
- **Relation**: soft-prompt compression again; excluded by our constraints, but relevant as
  "what information can fit in a vector" background.

### ICAE (In-context Autoencoder)
- **Authors**: Tao Ge, Jing Hu, Lei Wang, Xun Wang, Si-Qing Chen, Furu Wei
- **Dates / venue**: v1 2023-07-13, v4 2024-05-08 (ICLR'24 camera-ready)
- **Source**: arXiv:2307.06945 — <https://arxiv.org/abs/2307.06945> (fetched)
- **Approach**: an autoencoder over an LLM's context that compresses long context into short
  "memory slots" with ~1% additional parameters; trained with autoencoding + LM objectives,
  then instruction-tuned.
- **Reported**: 4x context compression on Llama; "improved latency and GPU memory cost".
- **Code**: <https://github.com/getao/icae> (link seen in abstract).
- **Relation**: the clearest published demonstration that *decompression is not needed for
  the model to use the content* — but it requires a trained adapter. Our lossless syntax
  transforms sit at the opposite end: no training, exact recovery, smaller but reliable
  gains.

## C. Cross-model cache and activation communication

### DroidSpeak
- **Authors**: Yuhan Liu, Yuyang Huang, Jiayi Yao, Shaoting Feng, Zhuohan Gu, Kuntai Du,
  Hanchen Li, Yihua Cheng, Junchen Jiang, Shan Lu, Madan Musuvathi, Esha Choukse
- **Dates**: v1 2024-11-05, v4 2025-07-14
- **Source**: arXiv:2411.02820 — <https://arxiv.org/abs/2411.02820> (fetched)
- **Approach**: reuse the prefix KV cache of one model in another model that shares an
  architecture, recomputing only selected layers, with layer recalculation overlapped with
  cache loading.
- **Reported**: up to 4x throughput and ~3.1x faster prefill/time-to-first-token; negligible
  drops in F1, Rouge-L and code-similarity vs a no-sharing baseline.
- **Limitations**: requires shared architecture/lineage; targets serving, not representation;
  no code link on the arXiv record.
- **Relation**: shows that *internal state* can be a cheaper inter-model channel than text —
  the "latent communication" branch that our text-representation work is compared against
  in the research-gap analysis.

### Cache-to-Cache (C2C)
- **Authors**: Tianyu Fu, Zihan Min, Hanling Zhang, Jichao Yan, Guohao Dai, Wanli Ouyang, Yu Wang
- **Dates**: v1 2025-10-03, v2 2026-03-02; ICLR'26
- **Source**: arXiv:2510.03215 — <https://arxiv.org/abs/2510.03215> (fetched)
- **Approach**: a learned projector fuses one model's KV cache into another's, with a
  learnable gate choosing which target layers benefit; no intermediate text.
- **Reported**: "6.4-14.2% higher average accuracy than individual models"; beats text
  communication by "approximately 3.1-5.4%"; "an average 2.5x speedup in latency".
- **Limitations**: requires training the fusion network; not a portable, inspectable format.
- **Relation**: the strongest evidence that latent communication can *beat* text on accuracy
  as well as cost. It does not compete with our setting (portable text for any consumer), but
  it is the main alternative channel and must be acknowledged.

### Communicating Activations Between Language Model Agents
- **Authors**: Vignav Ramesh, Kenneth Li
- **Dates**: v1 2025-01-23, v2 2025-05-07; listed as ICML 2025
- **Source**: arXiv:2501.14082 — <https://arxiv.org/abs/2501.14082> (fetched)
- **Approach**: pause LM B at an intermediate layer, combine its activation with LM A's via a
  function f, resume B's forward pass; zero additional parameters or data.
- **Reported**: "up to 27.0% improvement over natural language communication" at "<1/4 the
  compute" on coordination games and reasoning benchmarks.
- **Relation**: establishes that text is a lossy, expensive channel even between models — the
  premise behind our gap analysis, from the opposite direction (we ask what text formats make
  text itself cheaper).

### Cross-Family Speculative Prefill
- **Authors**: Shubhangi Upasani, Ravi Shanker Raju, Bo Li, Mengmeng Ji, John Long, Chen Wu,
  Urmish Thakker, Guangtao Wang
- **Dates**: v1 2026-03-03, v3 2026-03-13; ICLR 2026 (WS)
- **Source**: arXiv:2603.02631 — <https://arxiv.org/abs/2603.02631> (fetched)
- **Approach**: training-free attention-based prompt compression where the small draft model
  comes from a *different* model family than the target, so no shared tokenizer is required.
- **Reported**: "largely retains 90~100% of full-prompt baseline performance" across Qwen,
  LLaMA and DeepSeek pairings; attention-based importance "transfers reliably across different
  model families despite differences in model architectures and tokenizers".
- **Limitations**: lossy token selection; needs a small draft model at encode time.
- **Relation**: directly bears on the brief's "works across tokenizers" requirement: it is
  evidence that *token-importance* heuristics transfer across tokenizers, which is different
  from, and weaker than, evidence that a fixed string representation transfers. Our G6 remains
  the right test for representations.

## D. Tokenization and structured serialization

### Tokenization counts (arithmetic)
- **Authors**: Aaditya K. Singh, DJ Strouse
- **Dates**: v1 2024-02-22
- **Source**: arXiv:2402.14903 — <https://arxiv.org/abs/2402.14903> (fetched)
- **Finding**: right-to-left number tokenization (enforced by comma-separating numbers at
  inference) "leads to largely improved performance" on GPT-3.5/GPT-4 arithmetic; Left-to-right
  errors "follow stereotyped error patterns"; the gap narrows at scale.
- **Relation**: direct evidence that tokenization *mechanics* change reasoning, independent of
  information. It supports treating token-level representation choices as hypotheses to test,
  not implementation details.

### JTON (JSON Tabular Object Notation / Zen Grid)
- **Author**: Gowthamkumar Nandakishore
- **Dates**: v1 2026-04-07
- **Source**: arXiv:2604.05865 — <https://arxiv.org/abs/2604.05865> (fetched)
- **Approach**: a strict JSON superset for tabular arrays whose "Zen Grid" factors column
  headers into a single row and encodes values with semicolons — i.e. the same structural idea
  as this project's `CompactTable`, published earlier.
- **Reported**: "reduces token counts by 15-60% versus JSON compact (28.5% average; 32% with
  bare_strings)"; comprehension tests on 10 LLMs show "a net +0.3 pp accuracy gain over JSON";
  generation tests across 12 LLMs "100% syntactic validity".
- **Limitations**: single-author benchmark study; accuracy tests are comprehension-style, not
  task-specific verification; scope is tabular JSON.
- **Relation**: **closest prior art to our structural codecs** and a direct constraint on
  novelty. Our `compact_table` (0.50 of minified on random synthetic tables) is a rediscovery
  of this idea; our contribution must be the defaults-and-exceptions representation, the
  fidelity/round-trip discipline, and the cross-tokenizer measurement — not the compact table.

### Notation Matters (TOON/TRON benchmark)
- **Authors**: Lorenz Kutschka, Bernhard Geiger
- **Dates**: v1 2026-05-28, v2 2026-06-17
- **Source**: arXiv:2605.29676 — <https://arxiv.org/abs/2605.29676> (fetched)
- **Approach**: benchmark study of two token-optimized formats (TOON, TRON) replacing JSON in
  agentic loops (BFCL, MCPToolBenchPP, MCP-Universe, StableToolBench; five open-weight LLMs),
  separating input and output compression.
- **Reported**: "TRON reduces tokens by up to 27% with accuracy within 14pp of the JSON
  baseline"; "TOON achieves up to 18% reduction at a similar 9pp accuracy cost"; TOON
  "cascades on multi-turn parsing failures and collapses parallel tool-call output".
- **Relation**: **the most important prior result for this project.** It shows measurable
  accuracy costs (9–14 percentage points) for compact formats in agentic settings — i.e. a
  large "format tax" — which is exactly H9. Our E3 must be designed to detect this, and our
  accuracy claims must be verified per question class rather than assumed from token savings.
  Note the contrast with JTON's +0.3pp on comprehension: format effects are task- and
  context-dependent, which is itself the finding.

### Lost in the Middle
- **Authors**: Nelson F. Liu, Kevin Lin, John Hewitt, Ashwin Paranjape, Michele Bevilacqua,
  Fabio Petroni, Percy Liang
- **Dates**: v1 2023-07-06, v3 2023-11-20
- **Source**: arXiv:2307.03172 — <https://arxiv.org/abs/2307.03172> (fetched)
- **Finding**: performance is highest when relevant information is at the start or end of the
  context and degrades when it must be retrieved from the middle, even for long-context
  models.
- **Relation**: the primary empirical reason compression *can* help beyond token cost — and
  the reason accuracy must be measured per format rather than inferred from information
  content: identical information in a different layout can be used differently.

---

## Unverified and not cited

These were encountered but could not be confirmed, so no claim in this repository relies on
them:

| Claim | Status |
|---|---|
| Official DroidSpeak code repository | No link on the arXiv record; a repo search found only unrelated projects. Reported as "no repo located". |
| Published tiktoken cl100k_base token counts for JSON vs CSV on identical records | No verified **published** source found. We measure this ourselves (E1); adjacent published work (JTON, Notation Matters) is cited above and differs in baseline and setup. |
| FlexComp, SCOPE, EHPC, Perception Compressor (reported by a research assistant as training-free compressors) | Delegated search returned these with IDs, but they were not fetched by me. **Not cited.** |
| Any compression method simultaneously >20x, training-free, and loss-preserving | No verified example. |
| "Qwen summary compression" | No paper with this title located. |
| Furlanello "Invalid Tokens" (2016) | Not located on arXiv. Unverified. |
| Numeric accuracy results for AutoCompressors, ICAE, Gist Tokens | Absent from abstract pages; would need full PDFs. Not cited. |

### Note on delegated research (process correction)

One literature assistant initially reported four repository URLs that returned 404 and then
stated that those URLs had been fabricated rather than lost. Its later results were treated
as *leads only*: every item that appears in the verified sections above was fetched directly
(arXiv abstract page) by me. Items I verified from that lead set: Cache-to-Cache, Communicating
Activations, Cross-Family Speculative Prefill, Singh & Strouse, JTON, Notation Matters.
Items I did not verify are listed in the table above and are not cited.

### Standard results used for theory (textbook, not page-verified here)

- Shannon, C. E. (1948). *A Mathematical Theory of Communication*. Bell System Technical
  Journal 27(3), 379–423.
- Cover, T. M., & Thomas, J. A. (2006). *Elements of Information Theory* (2nd ed.). Wiley.
- Rissanen, J. (1978). Modeling by shortest data description. *Automatica* 14(5), 465–471.
- Grünwald, P. D. (2007). *The Minimum Description Length Principle*. MIT Press.
- Li, M., & Vitányi, P. (2008). *An Introduction to Kolmogorov Complexity and Its
  Applications* (3rd ed.). Springer.

These support the standard bounds in `THEORETICAL_LIMITS.md`; they are not novel claims and
are not presented as survey findings.

---

## What this review changes in the plan

1. **No retraining** rules out Gist/AutoCompressors/ICAE/500xCompressor as *targets*; they
   define the accuracy ceiling that retraining buys (500xCompressor: 62–73% capability
   retention), which our no-retraining methods must be compared against on cost, not on raw
   ratio.
2. **LLMLingua-class methods are lossy and model-assisted at encode time**; our claims must
   be scoped to lossless syntax transformation with zero model in the loop, and the
   end-to-end cost comparison must include their encoder.
3. **Position sensitivity (Liu et al.)** means a compressed format that changes layout can
   change accuracy even at equal information — so "information preservation" and "reasoning
   preservation" must be measured separately, as the project brief requires.
4. **No published measurement of JSON punctuation token cost was found**, so Experiment E1
   supplies it; this is a small, citable empirical contribution of the project (with a
   caveat that it may exist in blog posts we could not search).
