# Screenshot click coordinates

How often does the first proposed click land inside the target under different coordinate instructions?

| Model | Instruction | Hits as pixels | Hits as 0–1000 | Median centre error |
| --- | --- | ---: | ---: | ---: |
| GPT-6.1 Terra | No units | 37/37 | 0/37 | 0.27 px |
| GPT-6.1 Terra | Pixels | 37/37 | 0/37 | 0.27 px |
| GPT-6.1 Terra | Grid | 0/37 | 37/37 | 0.56 px |
| GPT-6 Luna | No units | 37/37 | 0/37 | 0.64 px |
| GPT-6 Luna | Pixels | 37/37 | 0/37 | 0.27 px |
| GPT-6 Luna | Grid | 8/37 | 26/37 | 2.16 px |

Both hit columns score the same response. One Luna grid response hit under both interpretations. Of the 11 grid misses, seven hit as pixels and four missed either way. All 11 were in the allowed 0–1000 range. Median distance uses the requested units, or pixels when no units were specified.

## Method

Each model saw 37 image–target pairs across 17 PNGs, once per condition, for 111 trials per model. Within each triple, only the unit instruction changed. The click tool accepted numeric x and y without a range hint. The model saw the PNG and task without the reference rectangle or written image dimensions.

GPT-6.1 Terra used the original runner. GPT-6 Luna used the reconstructed [runner](run.py) in a separate session with the same archived plan. Both used Codex CLI 0.180.0, low reasoning effort and a fresh thread per trial. The plans preserve the shuffled order, split into batches of 75 and 36 trials with three workers per batch.

The [scorer](score.py) interprets each point as screenshot pixels, a 0–1000 grid scaled separately on each axis, or source desktop pixels scaled to the image. It measures continuous coordinates before driver rounding. Target rectangles include the top and left edges and exclude the bottom and right.

Seven PNGs and corrected target bounds come from [Opensky’s pointing test](https://github.com/saadkamal/opensky/blob/439b937442f34adc927578cde1195b868888394a/scripts/pointing.js#L1-L15) under its [MIT license](LICENSE-Opensky.txt). The other ten are Chromium renders of a synthetic form. Six vary the viewport and four show two simulated desktops at native and reduced resolution. Repeated layouts limit generalization.

The model calls were live. No clicks were executed. This isolated test uses a different tool from Opensky’s desktop tool and does not measure end-to-end performance of [draft #1225](https://github.com/saadkamal/opensky/pull/1225). That draft only changes the Terra X11 CLI path.

## Verify offline

Run this from the extracted benchmark directory with Python 3.10 or newer. It uses the standard library, checks image hashes, verifies the JSONL files in [terra](terra/) and [luna](luna/) against the plans, and reproduces [results.csv](results.csv).

```sh
python3 score.py
```

## Optional live run

Use a clean Codex profile signed in to an account with access to the chosen vision model. Put `codex` on your PATH. Review [the first plan](plan.json) and [the scaling plan](hi-plan.json) before running. A fresh run sends 111 image requests to OpenAI and consumes account usage. The model flag overrides the archived model name. Use a new output directory for each run. Reusing the same directory resumes unfinished trials.

```sh
python3 run.py --live --model gpt-6-luna --out my-run
python3 score.py my-run --csv my-results.csv
```
