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

- `CompWise.ipynb`: course notebook with the final evaluation outputs, including the December 3 homeowner-intake run. Its `RUN_*` switches default to off, so a normal Colab run reads the saved model results without making new model calls.
- `compwise_runtime.py`: exported functions used by the app. Run `python export_runtime.py` after changing the notebook workflow.
- `data/processed/compwise_2026.duckdb`: processed TCAD roll, tracked through Git LFS. The database excludes owner names, email, and phone fields.
- `data/processed/source_manifest.json`: original data URLs and checksums.
- `data/answer_key/human_check/`: Nathan's and Akshat's completed value-blind labeling sheets for the 10-home audit reported in the technical report.
- `results/eval/`: saved per-case runs and summary CSVs for the LLM summary, exception review, and three homeowner-intake versions. The app's five saved examples use `intake_v2`; the final report scores `intake_v3`.
- `results/agent_cases/`: saved first-run and fixed-gateway full-agent traces used in the report.
- `results/baseline/`: saved baseline case results.

The notebook evaluation can be reviewed without an API key: open it in Colab with the Project 2 folder in My Drive and leave every `RUN_*` switch off. To repeat a model evaluation instead of reading its saved run, set the course model key in Colab Secrets and enable only that run's switch. The website uses its separate OpenAI configuration above.

The review rules and adjustments are research choices that require human inspection. The application should abstain when the evidence is weak or a record conflict cannot be resolved.
