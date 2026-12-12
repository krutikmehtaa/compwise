# CompWise

CompWise is a research demo for Travis County homeowners who want to understand whether similar homes were appraised for less. Enter a street address or TCAD property ID to see a 2026 comparison, then describe a concern about one of the selected homes. The agent checks the property records before accepting a correction. Five saved cases show completed reviews without a model key.

The demo uses **historical 2026 certified appraisal data**. Its comparisons and downloadable draft are for review; the app does not file a protest or promise a tax reduction.

## Run locally

Install [Git LFS](https://git-lfs.com/) before cloning so the appraisal database downloads with the repository. Then run:

```bash
python -m pip install -r requirements.txt
streamlit run app.py
```

Starting a case and opening saved examples work without a model key. The interactive map uses the [Travis County parcel layer](https://services1.arcgis.com/HGcSYZ5bvjRswoCb/ArcGIS/rest/services/TCAD_Parcels_Dec_2025/FeatureServer/0) to locate the visible homes and [OpenStreetMap tiles](https://www.openstreetmap.org/copyright) for streets. The Leaflet 1.9.4 library is bundled in `static/leaflet` under its BSD license, so the map's controls do not depend on a JavaScript CDN. Map positions are not used in the 2026 comparison. To ask a new question, set `OPENAI_API_KEY` in your environment or in a local `.streamlit/secrets.toml` file:

```toml
OPENAI_API_KEY = "your-openai-api-key"
OPENAI_MODEL = "gpt-5-nano"  # optional; this is the default
```

The website calls the OpenAI API directly; leave `OPENAI_BASE_URL` unset. The key must never be committed. The notebook's course evaluation configuration is separate from the website. The app keeps cases in the current browser session; refreshing the server does not provide permanent case storage. A follow-up to a clarification request carries that earlier concern forward. Otherwise, each question reviews the original comparison independently.

## Deploy on Streamlit Community Cloud

Choose this repository, the `main` branch, and `app.py` at [share.streamlit.io](https://share.streamlit.io/). The root `requirements.txt` and `.streamlit/config.toml` are ready for Cloud. Git LFS stores `data/processed/compwise_2026.duckdb`; Cloud must download that file when building the app.

The hosted app can show saved examples and calculate new starting comparisons without a secret. Add your working OpenAI key as `OPENAI_API_KEY` in Streamlit's **Advanced settings → Secrets**, replacing the old course key. You may also set `OPENAI_MODEL`; the default is `gpt-5-nano`. Keep access to the hosted app limited to intended testers because every live review uses the configured key's budget.

## Project files

- `CompWise.ipynb`: course notebook with saved evaluation outputs, including the December 3 homeowner-intake run and the one-call intake baseline. Its `RUN_*` switches default to off, so a normal run reads the saved model results without making new model calls.
- `compwise_runtime.py`: exported functions used by the app. Run `python export_runtime.py` after changing the notebook workflow.
- `data/processed/compwise_2026.duckdb`: processed TCAD roll, tracked through Git LFS. The database excludes owner names, email, and phone fields.
- `data/processed/source_manifest.json`: original data URLs and checksums.
- `data/answer_key/human_check/`: value-blind labeling worksheets for the human audit. The `Akshat.xlsx` copy here is a first-pass sheet; the final workbook used for the report still needs to be added.
- `results/eval/`: saved per-case runs and summary CSVs for the LLM summary, exception review, three homeowner-intake versions, and the one-call intake baseline. The app's five saved examples use `intake_v2`; the final report scores `intake_v3` and `intake_onecall`.
- `results/agent_cases/`: saved first-run and fixed-gateway full-agent traces used in the report.
- `results/baseline/`: saved baseline case results.

## Reproduce the report's results

The notebook reads its saved evaluation runs with the `RUN_*` switches off, so reviewing the existing results does not require an API key. Install Git LFS before cloning so `data/processed/compwise_2026.duckdb` is downloaded rather than left as an LFS pointer.

**Locally:** from the cloned repository root, install the requirements and Jupyter, then run all cells in the notebook:

```bash
python -m pip install -r requirements.txt notebook
jupyter notebook CompWise.ipynb
```

The notebook uses the current directory as its project root outside Colab. Start Jupyter from the repository root so it can find the database and saved results.

**In Google Colab:** copy the cloned repository folder to Google Drive, open `CompWise.ipynb` there, and run all cells. The notebook looks for `My Drive/Project 2` and several other common locations. If your copy is elsewhere, set `COMPWISE_DRIVE_DIR` to its full `/content/drive/MyDrive/...` folder path before running the setup cell. The folder must contain both `CompWise.ipynb` and `data/processed/compwise_2026.duckdb`.

**To repeat a model run:** configure the course gateway key as `OPENAI_API_KEY` in Colab Secrets and turn on only the relevant switch: `RUN_LLM`, `RUN_REVIEW_EVAL`, `RUN_AGENT_V2_EVAL`, `RUN_INTAKE_EVAL`, or `RUN_ONECALL_EVAL`. The saved evaluation used `gpt-5-nano` through the course gateway. A fresh run may vary because model responses are not deterministic. The website uses its separate OpenAI configuration above.

**To rebuild the database from TCAD's public files:** run the build script on your own computer. It downloads the source files into `data/raw/` and rebuilds the processed DuckDB file. The download is roughly 600 MB; the script notes that TCAD may refuse cloud-hosted downloads. Source URLs and checksums are recorded in `data/processed/source_manifest.json`.

```bash
python -m pip install pyarrow
python scripts/build_db.py --root .
```

**To run the tests:**

```bash
python -m pip install pytest
python -m pytest tests/
```

The review rules and adjustments are research choices that require human inspection. The application should abstain when the evidence is weak or a record conflict cannot be resolved.
