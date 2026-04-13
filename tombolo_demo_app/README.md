# Tombolo

**Tombolo** is a behavioural feasibility study and Flask demo app that tests a simple question:

> Will students commit predictable household purchases in advance if the savings are clear enough and collection is local enough?

The project sits within a wider research argument developed in *The Logistics Series*: that the affordability problem in everyday goods is not only about wages, but also about coordination, access, and pricing power.

[Read the full project write-up on Substack](https://thelogisticsseries.substack.com/p/the-tombolo-pilot-study)

**Jump to:** [Overview](#what-this-project-tests) · [Model](#how-the-model-works) · [App](#app-preview) · [Findings](#key-findings) · [Method](#methodology-notes) · [Run locally](#run-locally)

---

## What this project tests

Tombolo explores whether fragmented household demand can be:

- committed in advance
- grouped by location
- fulfilled through a shared collection point

If that coordination works, the resulting logistics begin to look closer to wholesale distribution than conventional e-commerce.

## How the model works

```mermaid
flowchart TB
    subgraph S1["Demand Formation"]
        direction LR
        A["Advance commitment"] --> B["Local aggregation"]
    end

    subgraph S2["Consolidated Delivery"]
        direction LR
        C["Bulk procurement"] --> D["Pallet delivery to host"]
    end

    subgraph S3["Local Distribution"]
        direction LR
        E["Sorting at host site"] --> F["Resident collection"]
    end

    S1 --> S2 --> S3
```

---

## App preview

The Flask application was built to test whether users understood the mechanism, responded to the savings, and progressed through the commitment funnel.

<table>
  <tr>
    <td valign="top" width="44%">

### Product set

<table>
  <tr>
    <td align="center"><img src="static/photos/toilet_roll.png" width="82"><br><sub>Toilet roll</sub></td>
    <td align="center"><img src="static/photos/wipes.png" width="58"><br><sub>Antibacterial wipes</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="static/photos/fairylqd.png" width="58"><br><sub>Washing-up liquid</sub></td>
    <td align="center"><img src="static/photos/carexwash.png" width="58"><br><sub>Hand wash</sub></td>
  </tr>
  <tr>
    <td align="center"><img src="static/photos/kitchenroll.png" width="70"><br><sub>Kitchen roll</sub></td>
    <td align="center"><img src="static/photos/adapter.png" width="66"><br><sub>UK travel adapter</sub></td>
  </tr>
</table>

  </td>
    <td valign="top" width="56%">

### What the interface captures

- price-anchor comprehension
- response to visible discounts
- willingness to enter the quantity-selection flow
- willingness to commit one or more units
- active rejection versus passive exit
- hesitation inside the funnel

### The app includes

- a public-facing deal page
- quantity picker and join flow
- explicit “not interested” capture
- event logging across the interaction funnel
- admin product management
- admin data dashboard and CSV export

  </td>
  </tr>
</table>

---

## Pilot setting

The study was run in **Robeson House**, an LSE master’s student hall in central London.

This setting was chosen because it offered:

- a dense, geographically concentrated user population
- a clear local collection point
- a student audience likely to be price-sensitive
- a controlled environment for testing advance commitment

---

## Key findings

<table>
  <tr>
    <td valign="top" width="38%">

The final dataset contained:

| Metric | Value |
| --- | ---: |
| Tracked events | 301 |
| Unique sessions | 94 |
| Mobile sessions | 53 |
| Desktop sessions | 41 |
| Join events | 25 |
| Total units committed | 35 |
| Sessions with at least one join | 9 |
| Session-level join rate | 9.6% |

  </td>
    <td valign="top" width="62%">

### What the results suggest

- The model generated **real but limited behavioural engagement**
- The strongest signals came from familiar staples like **toilet roll** and **washing-up liquid**
- Some users progressed beyond browsing and into the commitment flow, then dropped off before committing
- The main challenge appears to be not just attention, but **confidence at the point of commitment**

In short, Tombolo does not establish strong evidence of demand in a definitive sense, but it does suggest that the mechanism is behaviourally plausible enough to justify further testing.

  </td>
  </tr>
</table>

### At a glance

- **301** tracked events across **94** sessions
- **9.6%** of sessions included at least one join
- The clearest engagement came from **routine household staples**
- The main friction point appears to be **commitment confidence**, not basic interest

### Results snapshot

![Product interest versus conversion](docs/images/product-interest-vs-conversion.png)

This figure separates **interest** from **conversion**. Toilet roll generated the strongest overall attention signal, while several lower-volume staple products converted strongly once users entered the quantity-selection flow.

---

## Research thesis

The project was built around the following thesis:

> Students in London are more price-sensitive than time-sensitive for predictable household essentials, but lack the infrastructure that makes advance planning easy.

This led to three working assumptions:

- **A1. Students are predominantly price-sensitive**
- **A2. Students are not highly time-sensitive for predictable essentials**
- **A3. Students lack planning infrastructure, not planning capacity**

---

## Tech stack

- **Python**
- **Flask**
- **HTML / CSS**
- **SQLite / PostgreSQL-compatible analytics setup**
- **Gunicorn**
- **Railway** deployment

---

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 app.py
```

For production-style serving:

```bash
gunicorn app:app
```

---

## Repository structure

```text
.
├── app.py
├── Procfile
├── requirements.txt
├── static/
│   ├── style.css
│   └── photos/
├── templates/
│   ├── index.html
│   ├── admin.html
│   ├── admin_home.html
│   └── admin_data.html
└── README.md
```

---

## Why this matters

The project is a small test of a larger idea:

> if pricing power can be individualized by algorithm, perhaps bargaining power can be coordinated that way too.

Tombolo does not settle that argument. It does, however, make the next experiment harder not to run.

---

## Methodology notes

<details>
<summary><strong>Open methodology summary</strong></summary>

### Product strategy

The pilot focused on six products selected for:

- predictable household demand
- familiar quality expectations
- clear price anchors
- feasible sourcing margins

The set included:

- toilet roll
- antibacterial wipes
- washing-up liquid
- hand wash
- kitchen roll
- UK travel adapter

### Behavioural instrumentation

Rather than relying on page-level analytics alone, the app captured event data across the funnel:

- session start
- page view
- join click
- quantity selection
- confirmed quantity
- no-deal click
- exit without join

### Interpretation limits

This was a controlled-environment pilot. Robeson House is not a representative urban population: it is an LSE student residence with a high concentration of internationally mobile postgraduate students in central London.

That makes the project useful for behavioural testing, but results should be interpreted cautiously before any wider generalisation.

</details>

---

## Full write-up

For the complete research framing, design logic, figures, and interpretation:

**[The Tombolo Pilot Study](https://thelogisticsseries.substack.com/p/the-tombolo-pilot-study)**

---

## Author

**Vidip Bobba**  
*The Logistics Series*
