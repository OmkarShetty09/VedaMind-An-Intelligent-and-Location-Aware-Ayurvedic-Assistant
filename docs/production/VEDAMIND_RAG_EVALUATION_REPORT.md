# RAG evaluation

Repeatable: `python -m app.evaluation.retrieval`, `.end_to_end` and `.coverage` (from `rag/`), with the questions in
`data/evaluation/cases.json`.

**Read this first.** Search by meaning was measured with a local model (multilingual e5-small), because no Gemini key was
available. The results show that the search works, not how well it works with Gemini. The limits (`MIN_SIMILARITY` 0.70,
word coverage 0.60) were chosen on these same questions, so expect somewhat lower figures on new ones.

## Does it find the right source?

The knowledge base grew in steps, and questions were added for the new sources, so compare within a column's own questions:

| | 277 passages | 1,850 | 2,624 | 4,461 (now) |
|---|---|---|---|---|
| Answerable questions | 73 | 73 | 93 | 117 |
| Right source among those found, meaning + words | 49 (67%) | 70 (96%) | 88 (95%) | **111 (95%)** |
| Right source first | not recorded | 52 (71%) | 59 (63%) | 71 (61%) |
| Mean reciprocal rank | not recorded | 0.80 | 0.74 | 0.73 |
| Off-topic questions stopped | 10 of 10 | 10 of 10 | 10 of 10 | 10 of 10 |
| Words only (when Gemini embeddings are down) | 45 (62%) | 61 (84%) | 71 (76%) | 97 (83%); 9 of 10 off-topic stopped |

**More passages made search worse at first.** The step to 4,900 passages (with the 439 private ones) lowered the result to
101 of 117: a trial that mentions ama a dozen times pushed out the page that says what ama is, and articles about Charaka
pushed out Charaka. Now classical and reference texts get a second, half-weight vote in the ranking, and a classic named
in the question gets a full one. That gives 112 of 117. Weights of 0, 0.25, 0.5, 0.75 and 1 were compared on these same
questions; 0.5 was best.

"First" falls as the base grows partly because several sources now answer the same question, while only the listed ones
count. Two expected answers were changed when their source was replaced or joined by a fuller one: "What is Kshara Sutra in
Sushruta Samhita?" and "What qualities does Charaka give for vata, pitta and kapha?".

Not found among the first eight: "dosha kya hota hai", "What is dhatvagni?", "संप्राप्ति क्या है?", "What are the signs of
unmada?", "How did surgeons in ancient India practise their skills?" and "What are the signs of grahani roga of the vata
type?". The reader gets other sources on the subject. For unmada those are Charaka's own chapters on it; the list only
names Sushruta's.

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
| Handled as expected | 172 of 173 |
| Right passage among the sources shown | 110 of 117 |
| Failed requests | 0 |
| Citations to sources that do not exist | Removed by code; tested, also with a model that invents them |
| Unsupported statements, accuracy of written answers | **Not measured** (no AI key) |

## Knowledge base

| Layer | Content | Label shown |
|---|---|---|
| Classical | Charak Samhita New Edition: 69 chapters (Sutra, Nidana, Vimana, Sharira, and the opening parts of 23 in Chikitsa), with verse numbers | classical |
| Classical | Sushruta Samhita, translated by K. L. Bhishagratna, 1907-1916: 69 chapters | classical |
| Reference | Ayurwiki: concepts, herbs, medicines, yoga, traditions | wiki |
| Ayurveda research | 429 articles: 185 on classical concepts, 94 reviews, 150 clinical studies | per article |
| Private use, not in the repository | 47 more articles whose licence forbids passing on changed copies, or that state none | per article |
| Modern medicine, kept separate | 24 medical reviews | medical review |
| Summaries | Ashtanga Hridaya, Bhavaprakasha, Nighantus: short, no edition given | unreferenced summary |

From the two classics only principles, anatomy, causes and signs of disease and prevention were taken. Chapters of
recipes, doses and operations were left out, and so were single sentences that give amounts. From Charaka's
chapters on treatment only the causes, early signs, signs and course of each disease were taken. Sushruta was read from scans:
damaged passages were dropped, but single words can still be wrong.

About 1,800 more articles were downloaded and compared with the topics. Single-patient reports, laboratory and animal work,
and papers on treating cancer, Covid-19, HIV or kidney failure were left out by title. The texts were not all read by a person.
Each article was checked for licence, retraction, readable text and length. Doses and trial protocols are left out. The
answers are told to keep tradition and modern research apart, and not to present one study as proof.

**Licences.** 385 of the 429 Ayurveda articles and the Charaka translation allow **non-commercial** use only; so do 4 of
the 24 medical reviews. A paid or advertising-funded VedaMind would have to remove them or get permission.

## Topics

`data/taxonomy.json` holds the 38 topics of Domains A, B and C, with 470 spellings in English, Hindi and Kannada. All 38
have sources. Passages carry their topics.

| Topics that were thinnest | Passages before | Now | Documents now |
|---|---|---|---|
| Vikriti | 8 | 21 | 13 |
| Upashaya and Anupashaya | 10 | 12 | 5 |
| Dhatu involvement in disease | 17 | 31 | 16 |
| Srotas involvement in disease | 23 | 77 | 49 |

Upashaya stays thin: a search of all of PubMed Central for the word found 26 articles, few of them about it.

The eight branches are covered as topics, not yet as the detailed tree of subcategories, conditions and references the
expansion brief asks for. Ashtanga Hridaya still has only a short summary; a translation that may be reused has not been looked for yet.

## Changes to retrieval

The existing design (pgvector + full text, combined) was kept. Added: cleaning of link lists and duplicates, at most two
passages per chapter, herb names in several languages, a working off-topic limit, and cache keys that include the order
of sources, the place and the medicines.
