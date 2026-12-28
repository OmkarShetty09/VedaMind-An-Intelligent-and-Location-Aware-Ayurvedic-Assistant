# RAG evaluation

Repeatable: `python -m app.evaluation.retrieval`, `.end_to_end` and `.coverage` (from `rag/`), with the questions in
`data/evaluation/cases.json`.

**Read this first.** Search by meaning was measured with a local model (multilingual e5-small), because no Gemini key was
available. The results show that the search works, not how well it works with Gemini. The limits (`MIN_SIMILARITY` 0.70,
word coverage 0.60) were chosen on these same questions, so expect somewhat lower figures on new ones.

## Does it find the right source?

Same 73 answerable and 10 off-topic questions:

| | 277 passages | 1,850 passages |
|---|---|---|
| Right source among those found, meaning + words | 49 of 73 | **70 of 73** |
| Right source first | not recorded | 52 of 73 |
| Mean reciprocal rank | not recorded | 0.80 |
| Off-topic questions stopped | 10 of 10 | 10 of 10 |
| Words only (when Gemini embeddings are down) | 45 of 73 | 61 of 73 |

Original code against the new code, on the first 53 questions and the original sources:

| | Original | New |
|---|---|---|
| Right source found, meaning + words | 42 of 43 | 43 of 43 |
| Right source first | 35 of 43 | 37 of 43 |
| Right source found, words only | 35 of 43 | 40 of 43 |
| **Off-topic questions stopped** | **0 of 10** | **10 of 10** |

The original could never call a question off-topic: its limit was below the lowest possible score.

## Through the whole app

| Measure | Result |
|---|---|
| Handled as expected | 128 of 129 |
| Right passage among the sources shown | 69 of 73 |
| Failed requests | 0 |
| Citations to sources that do not exist | Removed by code; tested, also with a model that invents them |
| Unsupported statements, accuracy of written answers | **Not measured** (no AI key) |

## Knowledge base

| Layer | Content | Label shown |
|---|---|---|
| Classical | Charaka Samhita, New Edition | classical |
| Reference | Ayurwiki: concepts, herbs, medicines, yoga, traditions | wiki |
| Ayurveda research | 157 articles: 71 on classical concepts, 59 reviews, 27 clinical studies | per article |
| Modern medicine, kept separate | 24 medical reviews | medical review |
| Summaries | Sushruta, Ashtanga Hridaya, Bhavaprakasha, Nighantus: short, no edition given | unreferenced summary |

Each article was checked for licence, retraction, readable text and length. Doses and trial protocols are left out. The
answers are told to keep tradition and modern research apart, and not to present one study as proof.

**Licences.** 148 of the 157 Ayurveda articles and the Charaka translation allow **non-commercial** use only; so do 4 of
the 24 medical reviews. A paid or advertising-funded VedaMind would have to remove them or get permission.

## Topics

`data/taxonomy.json` holds the 38 topics of Domains A, B and C, with 448 spellings in English, Hindi and Kannada. All 38
have sources. Passages carry their topics.

| Thin topics | Passages | Documents |
|---|---|---|
| Srotas involvement in disease | 1 | 1 |
| Vikriti | 5 | 3 |
| Purvarupa | 8 | 4 |
| Upashaya and Anupashaya | 9 | 3 |
| Dhatu involvement in disease | 14 | 4 |

The eight branches are covered as topics, not yet as the detailed tree of subcategories, conditions and references the
expansion brief asks for. That needs the rest of the brief, and the public-domain translations of Sushruta and others,
which are on sites this environment cannot reach.

## Changes to retrieval

The existing design (pgvector + full text, combined) was kept. Added: cleaning of link lists and duplicates, at most two
passages per chapter, herb names in several languages, a working off-topic limit, and cache keys that include the order
of sources, the place and the medicines.
