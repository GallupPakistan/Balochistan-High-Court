# Balochistan High Court cause list

```
app.py                          Streamlit dashboard
data/balochistan/cases/         har mahine ki alag Parquet file
data/balochistan/update_log.csv kis din, kis bench ki kitni rows hain
scripts/download_causelists.py  PDF downloader (purana, tabdeel nahi hua)
scraper/                        naya PDF parser aur monthly update
.github/workflows/              roz ka automatic update
```

`streamlit run app.py`

## Data ki haalat

Yeh data asal PDFs se nahi, purani Excel ke text se bahal kiya gaya hai (PDFs maujood nahi thin).

`Quality` column:
- `ok`         row pehle se theek thi
- `repaired`   alag ki gayi; naam usi Case ID ki doosri row se liye gaye ya sirf column theek kiye gaye
- `estimated`  petitioner ka naam andazay se alag kiya gaya (test mein taqreeban 7% mein farq nikla)
- `partial`    koi naam nahi mil saka; bacha hua text `Raw_Text` mein ho sakta hai

Kami:
- PDFs ke kam az kam 345 pages (taqreeban 7%) purane extractor ne parhe hi nahi; woh cases is data mein nahi hain.
- August 2026 se CMAs aksar ghalat case ke sath lage thay, is liye `CMAs_Unverified` mein hain aur charts mein shamil nahi.
- Court room October 2026 se khali hai.

## Naya parser

`python scripts/download_causelists.py` phir `python scraper/update_balochistan.py`

Parser asal PDFs dekhe baghair, purane code aur data se maloom layout par bana hai. Is liye jo PDF jaanch mein
fail ho us ka data save nahi hota: woh `rejected/` mein jati hai aur run fail hota hai. Jaanch: har Case ID ka apna
case, judge, section, petitioner aur respondent maujood, aur kisi khanay mein doosra text nahi.
Downloader sirf division aur single bench ki files dhoondhta hai; larger bench ki lists nahi aatin.
