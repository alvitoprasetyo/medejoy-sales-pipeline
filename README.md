# Sales data from 31 distributors, in one table

A Python pipeline that turns 31 differently laid out sales files into one checked table, and a dashboard that shows the result. All data in this repository is fictional.

**[Open the dashboard](https://alvitoprasetyo.github.io/medejoy-sales-pipeline/)**

## Problem

A snack company sells through 31 distributors in three areas of Indonesia. Each one sends its monthly sales in its own spreadsheet layout. Column names, units, date formats, tax treatment and product spellings all differ, and some files repeat headers and totals between the rows. Nobody can add them up as they are.

## Solution

```mermaid
flowchart LR
    raw[31 raw files] --> read[Read: find the data rows]
    read --> standardize[Standardize: 22 layouts to one]
    standardize --> enrich[Enrich: match products, convert to pieces]
    enrich --> check[Check: compare with the raw files]
    check --> output[CSV, Excel and quality report]
    output --> dashboard[Dashboard]
```

Every step follows written rules, so the same input always gives the same output. If a check fails, the pipeline keeps the previous sales files and reports which source is wrong.

## Result

- 31 of 31 files match their raw version in row count and total value.
- 61,077 raw rows became 60,355 sales rows. The other 722 were titles, blank rows, totals, section labels and rows with zero quantity and value. Each one is listed with its reason.
- One table with 23 columns holds 6,393,070 units after returns, for April 2025.

The [dashboard](https://alvitoprasetyo.github.io/medejoy-sales-pipeline/) is one HTML file, `docs/index.html`, and also works offline.

## Run it

You need Git and Python 3.12. On Windows:

```powershell
git clone https://github.com/alvitoprasetyo/medejoy-sales-pipeline.git
cd medejoy-sales-pipeline
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python -m pipeline
python -m dashboard
```

On macOS or Linux, use `python3 -m venv .venv` and `source .venv/bin/activate`. The other commands are the same.

`python -m pipeline` rebuilds `data/output/`. `python -m dashboard` rebuilds the page and opens it. `python -m pytest` runs the tests.

## Assumptions and limits

- The data started as real files. Names, codes, brands and prices were replaced, some stores were removed, and cities were swapped between distributors.
- Each distributor's amounts were multiplied by its own secret factor. Do not add up or rank amounts across distributors, areas or products.
- Prices of D03, D05, D10, D11, D12, D17, D20, D23 and D28 are assumed to include 11% VAT. Their files have no column that confirms it.
- 1,128 rows were not yet delivered and are still counted, including 15 cancelled deliveries.
- Customers of D12, D16 and D28 are identified by store name, because their files have no customer code. Stores that share a name count as one.
- The data covers one month, and dates were moved by a different number of weeks for each distributor. It cannot show trends.
- 11 distributors have no return rows. The dashboard writes "no returns recorded" instead of 0%.

In the sales table, `dpp` is the value before VAT, `vat` is the tax and `net_price` is the two together. `type` is `I` for a sale, `R` for a return (negative) and `B` for a bonus (no value). Add up `qty_pcs`, not `qty`, because `qty` mixes pieces, packs and cartons.

The pipeline prints its messages in Indonesian. `cocok` means a source matches its raw file, and `Selesai` means finished.

## Project layout

| Folder | Content |
|---|---|
| `pipeline/` | reads, standardizes, enriches and checks the sales files |
| `dashboard/` | calculates the dashboard numbers and writes the page |
| `anonymize/` | created the fictional files and searches this repository for leaks. It needs the private originals, so only the data owner can run it |
| `data/raw/`, `data/master/` | input files and product and distributor lists |
| `data/output/` | sales table, one Excel file per area, and the quality report |
| `tests/` | tests for all three packages |
