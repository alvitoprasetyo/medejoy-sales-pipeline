# Automated Processing of Distributor Sales Data

A Python pipeline that turns 31 differently laid out sales files into one checked table, and a dashboard that shows the result. All data in this repository is fictional.

**[Open the dashboard](https://alvitoprasetyo.github.io/medejoy-sales-pipeline/)**

## Problem

A snack company sells through 31 distributors in three areas of Indonesia. Each one sends its monthly sales in its own spreadsheet layout. Column names, units, date formats, tax treatment and product spellings all differ, and some files repeat headers and totals between the rows. Nobody can add them up as they are, so the files are combined by hand every month. This project replaces that work with one command.

## Solution

```mermaid
flowchart LR
    raw[31 raw files] --> read[Read: find the data rows]
    read --> standardize[Standardize: 22 layouts to one]
    standardize --> enrich[Enrich: match products and channels, convert to pieces]
    enrich --> check[Check: compare with the raw files]
    check --> output[CSV, Excel and quality report]
    output --> dashboard[Dashboard]
```

Every step follows written rules, so the same input always gives the same output. If a check fails, the pipeline keeps the previous sales files and reports which source is wrong.

## Result

- 31 of 31 files match their raw version in row count and total value.
- 61,077 raw rows became 60,279 sales rows. The other 798 were titles, blank rows, totals, section labels, repeated rows and rows with zero quantity and value. Each one is listed with its reason.
- One table with 24 columns holds 6,392,261 units after returns, for April 2025.

The [dashboard](https://alvitoprasetyo.github.io/medejoy-sales-pipeline/) is one HTML file, `docs/index.html`, and also works offline.

## Assumptions and limits

- The data started as real files. Names, codes, brands and prices were replaced, some stores were removed, and cities were swapped between distributors.
- Each distributor's amounts were multiplied by its own secret factor. Do not add up or rank amounts across distributors, areas or products.
- Prices of D03, D05, D10, D11, D12, D17, D20, D23 and D28 are assumed to include 11% VAT. Their files have no column that confirms it.
- The file of D03 has no unit column. A 24 g row is counted in packs, unless its price is a full carton price: 1 row was counted as a carton for that reason.
- 1,128 rows were not yet delivered and are still counted, including 15 cancelled deliveries.
- Customers of D12, D16 and D28 are identified by store name, because their files have no customer code. Stores that share a name count as one.
- Distributors are named after fruits in Indonesian, such as Dist. Apel. `data/raw/manifest.csv` lists which name belongs to which code, such as D03.
- `channel` is GT, MTI, NKA or SUBDIST (a sub-distributor, not a store) and comes from the customer list, by customer number and then by store name. MTI 2 counts as MTI. `kosong` means the customer is not in the list yet, so it is a new store.
- A row that is identical to an earlier row of the same file is removed. Its value is listed in the quality report.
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
| `data/raw/`, `data/master/` | input files and product, distributor and customer lists |
| `data/output/` | sales table, one Excel file per area, and the quality report |
| `tests/` | tests for all three packages |
