<div align="center">

# Nahrain AI

**A digital twin of Iraq's water system: see today's risks, test "what if" scenarios, and ask questions in Arabic or English.**

</div>

What happens to Basra if the flow from Turkey drops by 30%? Nahrain AI runs that
scenario across Iraq's 18 governorates, shows who is affected, and suggests what
could help.

It is a research prototype. Its models learned from **simulated** scenarios, not
field measurements, so it should not be used for real water decisions.

<p align="center">
  <img src="docs/images/map.webp" width="23%" alt="Water map of Iraq with governorates colored by risk" />
  <img src="docs/images/simulation.webp" width="23%" alt="Scenario controls for reduced inflows from Turkey and Iran" />
  <img src="docs/images/results.webp" width="23%" alt="Simulated results before and after a decision" />
  <img src="docs/images/dams.webp" width="23%" alt="List of dams with estimated storage" />
</p>

## What it does

- **Water map:** rivers, dams, lakes and marshes, with each governorate's risk.
- **Scenarios:** change river inflow, rainfall, demand or dam storage and see the
  effect right away.
- **Forecasts:** risk, demand, water quality, drought and river flow.
- **Suggestions:** ranks possible actions by how much they reduce the risk.
- **Assistant:** answers questions using the results above, and says when data is
  missing or simulated.

## How it works

```mermaid
flowchart LR
    D[Water data] --> P[Physics simulation]
    P --> M[Machine-learning models]
    P --> T[Tools]
    M --> T
    W[Live weather, optional] --> T
    T --> A[AI assistant]
    T --> U[Mobile app]
    A --> U
```

1. A **physics simulation** works out supply, demand and shortage for each
   governorate.
2. **Machine-learning models** train on 20,000 scenarios made by that simulation.
3. The **assistant** doesn't produce the numbers. It calls the tools, then
   explains what they return.

More detail: [project overview](docs/OVERVIEW.md) ·
[the AI system](docs/AI_SYSTEM.md) ·
[known gaps](nahrain-backend/docs/digital-twin-audit.md)

## Try it

You need Python 3.12 and Node.js 22. On a Mac, also run `brew install libomp`.

**1. Start the backend**

```bash
git clone https://github.com/Ibr1hem/nahrain-ai.git
cd nahrain-ai/nahrain-backend
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m ml.train_all           # once, takes a few minutes
uvicorn main:app
```

The API and its documentation are now at http://localhost:8000/docs.

**2. Start the app** in a second terminal, from the `nahrain-ai` folder

```bash
cd mobile
npm install
npm run web
```

To use a phone instead, run `npm start`, scan the code with Expo Go, and start the
backend with `uvicorn main:app --host 0.0.0.0`. Do this only on a network you trust.

**Optional features** need your own keys. Copy `nahrain-backend/.env.example` to
`nahrain-backend/.env` and fill in what you want:

| Setting | Turns on |
|---|---|
| `OPENROUTER_API_KEY` | The AI assistant |
| `WEATHER_API_KEY` | Live weather |
| `EXPERT_SEED` | Expert accounts |
| `AI_ASR_PROVIDER_API_KEY` | Voice messages |

[Expert review through Telegram](n8n/README.md) is also optional.

## How accurate is it?

The risk model was tested on 12 groups of simulated scenarios it hadn't seen, 600
in each. "Balanced" accuracy counts every risk level equally.

| Test group | Accuracy | Balanced accuracy | Simple rule |
|---|---:|---:|---:|
| Normal conditions | 98.3% | 93.7% | 32.2% |
| Extreme drought | 99.0% | 96.2% | 80.2% |
| Low dam storage | 96.2% | 91.0% | 73.3% |
| Salinity in the south | 95.5% | 91.8% | 71.8% |
| Unseen combined crisis | 99.5% | 74.9% | 99.3% |

*Accuracy of the model, and of the simple rule it is compared with.*

These numbers show how well the model copies the simulation. **They don't show how
well it predicts real conditions.** The last row is a weak spot: in extreme
combined crises it barely beats the simple rule. See the
[full report](nahrain-backend/ml/trained_models/holdout_report.json) and the
[model cards](nahrain-backend/ml/trained_models/model_cards).

**Known issue:** for current conditions, the model is more optimistic than the
project's own data. It rates 11 of the 18 governorates at a lower risk, including
Basra (*danger* in the data, *warning* from the model) and Diyala (*danger* and
*safe*).

## Where the data comes from

River, dam and governorate data was collected from FAO AQUASTAT, ESCWA-BGR, USGS,
Fanack Water, published research and Iraqi ministry statements. Each
[data file](nahrain-backend/data) lists its sources. Current storage, demand and
water quality are estimates.

## Project layout

| Folder | What's inside |
|---|---|
| `nahrain-backend/` | API, simulation, models and assistant (Python, FastAPI) |
| `mobile/` | Arabic-first app (React Native, Expo) |
| `n8n/` | Optional expert-review workflow |
| `docs/` | Documentation |

## Tests

```bash
cd nahrain-backend
pytest -q
```

Tests that need trained models are skipped until you train them.

## Recognition

Received a *Very Good* evaluation at
[NURAI 2026](https://nurai.utq.edu.iq/make_certificate.php?q=AAADEgMAAAtKlKNTkchplPeRLPVG).

## Author

Built by [Ibrahim Qusay Jasim](https://ibrahimqusay.com).

## Licence

The code is available under the [MIT License](LICENSE). Facts and figures in the
data files come from the sources listed in each file.
