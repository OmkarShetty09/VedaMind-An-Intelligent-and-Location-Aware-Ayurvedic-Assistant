# Performance

Measured on one 4-core, 15 GB machine that ran everything, including the load generator. The AI was a **stand-in** that
starts writing after 0.4 s and needs about 1.5 s in all. Real answers will take longer, by however much slower Gemini is.
The load test ran
with 1,850 passages, before the last sources and the second vote in the ranking were added, so search now takes about 50 ms longer. Repeat with `python -m app.evaluation.load`.

## Many people at once

Each person asks a new question as soon as the last is answered (9 seconds per step):

| People | Answers per second | First words, median | Whole answer, median | Whole answer, slowest 5% | Failed |
|---|---|---|---|---|---|
| 1 | 0.7 | 0.66 s | 1.59 s | 1.59 s | 0 |
| 10 | 6.4 | 0.71 s | 1.64 s | 2.00 s | 0 |
| 25 | 16.1 | 0.80 s | 1.75 s | 2.51 s | 0 |
| 50 | 18.6 | 1.55 s | 2.38 s | 3.86 s | 0 |

**A stall found this way.** At 50 people, chats held every web thread, and the safety check they were waiting for could
not get one. It gave up after 15 s and the question was refused. Answers now have their own limit (24 per web process of
32 threads); beyond it people are asked to try again in a minute. The first measurement used slightly different questions.

| 50 people | Before | After |
|---|---|---|
| Slowest 5% | 16.6 s | 3.9 s |
| Chats per second | 5.6 | 18.6 |

Conversation list with 50 people: 302 a second, 0.12 s median. 2 of 953 requests were dropped, as a web process was
being replaced after 2,000 requests; that now happens every 20,000.

## One question

| Step | Time |
|---|---|
| Search in 4,461 passages, meaning + words | 97 ms median, without the call to Gemini for the question's embedding |
| Search by words only | 59 ms median |
| Safety check | about 20 to 55 ms |
| Repeated question, from the cache | about 0.1 s to the end |

## Website

| | Size | Compressed |
|---|---|---|
| JavaScript | 302 kB | 94 kB |
| CSS | about 32 kB | about 7 kB |

## Cost

Each person has a daily limit of 200,000 AI tokens, now enforced (it was not before). Off-topic, urgent and unsafe
questions never reach the AI, and repeated questions come from the cache. Actual cost per answer: not measured.

## Not measured

Gemini's speed, a run of hours, more than 50 people, and phones on slow networks.
