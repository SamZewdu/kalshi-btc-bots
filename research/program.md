# The research loop

The idea comes from Andrej Karpathy's [autoresearch](https://github.com/karpathy/autoresearch): an AI agent changes one file, a fixed judge scores it, and only what scores better is kept. His version trains a small language model and needs an NVIDIA graphics card. This one keeps the loop and swaps in this project's prices, so none of his code runs here.

| File | What it is | Who changes it |
|---|---|---|
| `judge.py` | Loads the markets, hides the answers, scores | nobody during a round |
| `experiment.py` | The best version so far: `predict` and `settings` | the agent |
| `program.md` | These rules | Sam |

## One round

1. Read `data/research/results.tsv`, so nothing is tried twice.
2. Change one thing in `experiment.py`. Say in plain words why it could work.
3. Score it: `uv run --no-sync --with scikit-learn python research/judge.py "what this tries"`. A few seconds each. To score several ideas at once, put each in its own file and set `IDEA=path`, at most three at a time.
4. Better than the best so far: keep it. Otherwise go back. If two are about equal, keep the simpler one.
5. Stop after about 40 experiments. A round is not left running: every extra try on the same markets finds more luck.

## What counts

- **predict**: how much closer than Kalshi's own price the chances are, on September to December, each month guessed from earlier months only. 0 is Kalshi's price.
- **settings**: average dollars a day at $10 a bet after fees, minus one standard error, so steady beats lucky. The Solo bot's rule is the one to beat.
- The likely range matters more than the score. If it includes zero, call it unproven.

## What keeps it honest

- The judge removes results and next-minute prices, and asks again with later minutes hidden. An answer that changes was looking ahead.
- April to June is an exam, with one look per track (`--exam`). December to March is a last look with the same code (`--last`). Both are recorded in `data/research/exams.json`. Never delete that file to try again.
- After those, only new markets count. Anything that passes runs as its own pretend bot first. Nothing here changes a live bot, a slider or `config.yaml`.
- It runs at low priority on two or three cores, because the live bots share this Mac.

## When to run the next round

When there are at least 3,000 new markets (about a month) since the last one, or when there's a new kind of data, such as the second-by-second prices saved in `data/prices` since 28 Dec 2026.
