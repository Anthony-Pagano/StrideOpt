# M7 Phase A — source review

Checked 2–3 December 2026. No result sets were downloaded and no scraping code exists yet.

**This is not legal advice.** Before approving any source, read its terms yourself at the links given. Where this report says a clause was read second-hand or not read at all, that matters: treat it as unverified.

## Summary

| | Finding |
|---|---|
| IRONMAN 70.3 | **No results website is open to automated access**, but a **CC BY 4.0 de-identified dataset on Zenodo (A7)** covers IRONMAN and 70.3 races 2002–2026 with all five splits. It was found in a second search on 3 December and is the chosen route. A CC0 Kaggle dataset (A8) is a fallback. |
| Marathons | **Two CC BY 4.0 datasets on Zenodo** cover London, New York, Chicago and eight other US marathons. These are file downloads, not scraping. Every live results site checked either blocks automated clients or has unread or missing terms. |
| Half marathons | **No usable source found.** |
| Australian running races | Not usable today: the timing provider's site refused the fetch tool, so its terms are unread. |

The milestone's "done when" needs a real ingestion for at least one 70.3 race. A7 makes that possible without scraping any results website. See "Decisions" at the end.

## How the checks were done

- `robots.txt` was fetched once per host with a plain client.
- Terms pages and one results page per source were read through the fetch tool, at most five pages per site.
- Three IRONMAN hosts name AI agents (including the one that wrote this report) in `robots.txt` and disallow them. No page on those hosts was opened beyond `robots.txt`. Their terms are quoted second-hand from a news article.
- Where a host answered 403, a challenge page or a queue, the check stopped there. Nothing was retried with a different identity.
- Athlete names seen on structure pages were not recorded anywhere.

## A. IRONMAN 70.3

### A1. IRONMAN official results

| Field | Content |
|---|---|
| Source | `ironman.com` race pages; results app on `labs-v2.competitor.com`, data from `api.competitor.com`. URL patterns not confirmed, because no page was opened. |
| Coverage | Expected: every IRONMAN 70.3 race, including all Australian ones, with splits, gender, division and status. **Not verified.** |
| Access method | A JavaScript results app over a JSON API. `robots.txt` puts `/api/` off limits to every agent. No official public API or export was found. |
| Terms of use | **Forbidden.** Terms at <https://www.ironman.com/terms-use> (not opened). As quoted by [Slowtwitch, 30 July 2026](https://slowtwitch.com/triathlon/fyi-your-ironman-athlete-profile-including-photos-is-being-scraped-by-third-parties/), users may not "access the Site manually or with any robot, spider, web crawler, extraction software" to scrape or copy it. The same passage bars putting site content into any database or cache, and counts non-profit use as commercial. |
| robots.txt | `labs-v2.competitor.com`: `/api/` and `/h/` disallowed for all agents; `Scrapy` and named third-party scrapers disallowed entirely. A comment in the file prohibits "Automated scraping of athlete results, AWA rankings, club standings, or registration data" for AI training, search answers or redistribution, and reserves text-and-data-mining rights. The file also mentions traps. `ironman.com` and `api.competitor.com` allow general crawlers but disallow AI agents. |
| Recommendation | **Do not scrape. Ask the provider.** Only written consent from IRONMAN would clear this. The Slowtwitch article reports that IRONMAN had a results-aggregation site shut down under these terms. |

### A2. Sportstats

| Field | Content |
|---|---|
| Source | `sportstats.one` (also `.ca`, `.us`, `.asia`). No results URL pattern was found: the event list is rendered by JavaScript. |
| Coverage | **Unknown.** Whether it carries Australian 70.3 races was not established. |
| Access method | JavaScript pages over an API under `/api/`. No export or public API is mentioned in the terms. |
| Terms of use | **Forbidden without permission.** [Terms of Service](https://www.sportstats.one/help/terms) §2 lists as prohibited: "Scrape, harvest, or bulk-copy Site content or results data without prior written permission". The [Copyright page](https://www.sportstats.one/help/copyright) directs permission requests to a Permissions Coordinator. |
| robots.txt | `/api/`, `/_next/` and `/static/` disallowed; pages allowed. |
| Recommendation | **Skip.** Coverage is unproven and the terms forbid it. Ask for permission only if A3 fails and Sportstats turns out to hold the Australian races. |

### A3. CoachCox Ironman statistics

| Field | Content |
|---|---|
| Source | `coachcox.co.uk/imstats/`. Series: `/imstats/series/{id}/`. One race: `/imstats/race/{id}/` with views `/results/`, `/distro/`, `/averages/`. |
| Coverage | About 180 IRONMAN 70.3 series worldwide. The 70.3 index appears to list Busselton, Cairns, Geelong, Melbourne, Port Macquarie, Sunshine Coast, Western Australia and Western Sydney; **this list was read from a truncated page and is unverified.** The one series checked (Mallorca) runs 2011–2026. Results columns include gender, division, overall, swim, bike, run and finish status. T1 and T2 appear as display options, but no transition values were seen. |
| Access method | Tables are filled in by JavaScript; the data endpoint was not visible. Each race's results page has a **"Download … results data" button**. Format unknown. Served HTML carries only headline counts and the overall average. |
| Terms of use | **Unclear.** There is no terms page. Every page carries "Copyright © 2007 - 2026 Russell Cox. All Rights Reserved." and also "I'm committed to openly sharing the results of this work". The download prompt asks users to say what they do with the data. Automated access is not addressed. |
| robots.txt | `/imstats/` allowed, with `Crawl-delay: 2`. |
| Recommendation | **Ask the provider; do not crawl.** Email the author for permission to use the per-race downloads for the Australian 70.3 races. If he agrees, the adapter reads downloaded files and needs no crawler. **Caveat:** the underlying results are IRONMAN's, and IRONMAN's terms (A1) bar compiling them into a database. The author's permission does not remove that question. |

### A4. Academic Torrents collection (2016)

| Field | Content |
|---|---|
| Source | <https://academictorrents.com/details/2269d7d1c77375aea732eea0905e370d4741575f> |
| Coverage | "IRONMAN, IRONMAN 70.3 and Ultra-triathlon race results". Races, years and columns are not stated. 55 MB zip. |
| Access method | Torrent download. |
| Terms of use | **Unclear.** Licence and terms fields are empty. The abstract says it "was scraped from the web". |
| robots.txt | Not applicable. |
| Recommendation | **Skip.** No licence, unknown contents, and it inherits the problem in A1. |

### A5. Multisport Australia / Sportsplits

| Field | Content |
|---|---|
| Source | `multisportaustralia.com.au`, `sportsplits.com` |
| Coverage | Timing provider for the Sydney Marathon, per [MYLAPS](https://mylaps.com/?p=43518). Probably also carries non-IRONMAN half-distance triathlons. **Not verified.** |
| Access method | Not determined. |
| Terms of use | **Not read.** The home pages of both sites returned 403 to the fetch tool, so no terms link could be found. |
| robots.txt | Readable. General agents allowed; AI-training crawlers disallowed. |
| Recommendation | **Do not scrape. Ask the provider.** Being refused at the home page counts as bot protection under §5.3. You could read the terms in a browser and contact them for an export. Note that non-IRONMAN races would need an owner decision on whether they belong in `ironman_70_3`. |

### A6. Athlinks

| Field | Content |
|---|---|
| Source | `athlinks.com` (aggregator across many timers) |
| Coverage | Broad, including IRONMAN-branded races. Not verified. |
| Access method | Not determined. No public API was confirmed. |
| Terms of use | **Not read.** The terms page returned 403 to the fetch tool. |
| robots.txt | `/search/events` and `/search/athletes` disallowed; the rest allowed. |
| Recommendation | **Skip.** Terms unread, and it is a second-hand copy of other organisers' data. |

### A7. Zenodo IRONMAN dataset (Seffrin et al.) — chosen

| Field | Content |
|---|---|
| Source | <https://zenodo.org/records/23421027>, version 4.0.0, 20 October 2026, DOI 10.5281/zenodo.23421027. File `ironman_dataset_deidentified.csv`, 626 MB, md5 `e72f60e8412dc2dc85b81200ea338bd4`. Described in Seffrin et al., *Sci* 2026, 8(9), 265, <https://doi.org/10.3390/sci8090265> (the article describes version 3.0.0). |
| Coverage | 3.6 million records from IRONMAN and IRONMAN 70.3 races, 2002–2026, about 64 % of them 70.3. **Header confirmed** from the first 4 KB of the file: `age_group` (carries gender, e.g. `M45-49`), `event_name`, `event_id`, `race_type`, `race_year`, `swim_sec`, `t1_sec`, `bike_sec`, `t2_sec`, `run_sec`, `overall_sec`, `finish_status`. Statuses include finisher, DNF, DNS and disqualified. Early rows show `0` for missing splits and transitions; the article reports split coverage of about 83–86 %. Australian races are expected but not yet counted. |
| Access method | **Official export**: one CSV from a research repository. |
| Terms of use | **Allowed, with attribution.** Licence: "Creative Commons Attribution 4.0 International". |
| robots.txt | `zenodo.org`: record file paths allowed, `Crawl-delay: 10`. One request is needed. |
| Personal data | Names are already removed. **Bib numbers are kept**; the article says "The released dataset is de-identified rather than anonymous." The reader must drop `bib` and the rank columns as it reads. |
| Recommendation | **Use the official export.** |

Two caveats, both for the owner to weigh:

- The authors built the dataset from IRONMAN's results API and from CoachCox. The licence is theirs to grant for their compilation, but IRONMAN's site terms (A1) are not thereby waived. The article is reported to say that reuse remains subject to the underlying platforms' terms; that sentence was not read first-hand. This project never contacts IRONMAN's hosts, stores only quantiles, and is non-commercial.
- Version 4.0.0 is newer than the peer-reviewed description. The record notes that some counts in the article are overstated. Pin the version and checksum.

### A8. Kaggle "Ironman 70.3 races 2004 - 2020" — fallback

| Field | Content |
|---|---|
| Source | <https://www.kaggle.com/datasets/aiaiaidavid/ironman-703-race-data-between-2004-and-2020> |
| Coverage | 70.3 races worldwide 2004–2020. Per its description: gender, age group, country, year, race location, and swim, bike, run, transition and finish times in seconds. 70 MB. The same data appears in several open-access papers (about 840,000 records). No names are described. |
| Access method | Kaggle download, which needs a Kaggle account. |
| Terms of use | **Allowed.** Licence field: "CC0: Public Domain". The same caveat about the underlying source applies as for A7. |
| robots.txt | Not applicable. |
| Recommendation | **Fallback only.** A7 is larger, newer, has DNF statuses, and needs no account. |

## B. Marathons and half marathons

### B1. Zenodo "Marathon Data 2000-2019"

| Field | Content |
|---|---|
| Source | <https://zenodo.org/record/6959864>, DOI 10.5281/zenodo.6959864. Albrecht, Ring-Jarvi and Hammerling, Colorado School of Mines. |
| Coverage | Chicago, New York, Los Angeles, Houston, Philadelphia, Marine Corps, Twin Cities, Honolulu, California International and Grandma's, 2000–2019. **Header confirmed** from the first 4 KB of the file: `Name`, `Sex`, `Age` (integer), `Gun Time` (`h:mm:ss`), `Time` (minutes), `Agegroup`, `Country`, `Year`, `Marathon`, plus place columns. Finishers only, so no DNF counts are expected. **The file contains names**, so it must be parsed as a stream and never saved. |
| Access method | **Official export**: one CSV, 354 MB. |
| Terms of use | **Allowed, with attribution.** Licence: "Creative Commons Attribution 4.0 International". |
| robots.txt | Not applicable: one file from a repository built for downloads. |
| Recommendation | **Use the official export.** The adapter reads the download as a stream and drops `Name`, `Country` and the place columns as each line is read. |

### B2. Zenodo "London Marathon Data"

| Field | Content |
|---|---|
| Source | <https://zenodo.org/records/10960982>, DOI 10.5281/zenodo.10960982. Burke, University College Cork. |
| Coverage | London 2018, 2019, 2021, 2022, 2023. Elites and non-finishers excluded, so there are no DNF counts. Has rank within gender and within age category; the full column list is not on the record page. |
| Access method | **Official export**: one `.xlsx`, 13 MB. |
| Terms of use | **Allowed, with attribution.** Licence: "Creative Commons Attribution 4.0 International". The university's own portal page for the same dataset carries a blanket "All rights are reserved" footer, which looks like site boilerplate. The Zenodo record is the licence of record. |
| robots.txt | Not applicable. |
| Recommendation | **Use the official export**, subject to the same column check. Reading `.xlsx` needs one more dependency than §4 lists, or a one-off manual conversion to CSV. |

### B3. Boston Marathon 2001–2014 (GitHub)

| Field | Content |
|---|---|
| Source | <https://github.com/llimllib/bostonmarathon>, files `results/{year}/results.csv` |
| Coverage | Boston 2001–2014, finishers only. Gender and division rank present; **age is not confirmed**. |
| Access method | Repository download. |
| Terms of use | **Unclear.** The repository is MIT-licensed, but its author scraped the organiser's site and writes "It's the BAA's data anyway." |
| robots.txt | Not applicable. |
| Recommendation | **Skip for now.** The licence covers the author's work, not clearly the data. B1 and B2 are cleaner. |

### B4. Running with Rock cutoff dataset (Kaggle)

| Field | Content |
|---|---|
| Source | <https://runningwithrock.com/boston-cutoff-time-dataset/>, linking to a Kaggle dataset |
| Coverage | Over a million results from US and Canadian marathons, plus London and Berlin, across two recent qualifying periods. Age, five-year age group, gender, chip time; a zero time marks a non-finisher. **Contains names.** |
| Access method | Kaggle download (needs a Kaggle account). |
| Terms of use | **Unclear.** The blog says "Feel free to use this data any way that you see fit." The Kaggle licence field could not be read. The source sites are not described. |
| robots.txt | Not applicable. |
| Recommendation | **Optional, and only after you read the Kaggle licence field.** It is the only source found with recent data and DNF markers. |

### B5. Mika Timing results sites (Boston, London, Chicago, Berlin)

| Field | Content |
|---|---|
| Source | `results.baa.org`, `boston.r.mikatiming.com`, `results.tcslondonmarathon.com`, `results.chicagomarathon.com` |
| Coverage | Full results with age group and gender. Not verified, because no page was opened. |
| Access method | HTML result lists. |
| Terms of use | **Unclear.** The B.A.A. site has no terms of use, only a [privacy policy](https://www.baa.org/privacy-legal/). [Mika Timing's GTC](https://www.mikatiming.com/legal-notice/gtc) do not mention scraping; they say organisers "may only provide third parties access to these systems with our prior written permission". |
| robots.txt | **Could not be read: all four hosts answered the `robots.txt` request with 403.** |
| Recommendation | **Skip.** A host that refuses a plain client is bot-protected under §5.3. London and Chicago are covered by B1 and B2. |

### B6. New York Road Runners

| Field | Content |
|---|---|
| Source | `results.nyrr.org` |
| Coverage | NYRR races including the New York City Marathon. Not verified. |
| Access method | JavaScript app over a JSON API. |
| Terms of use | **Not read.** `www.nyrr.org` redirected to a waiting-room queue. |
| robots.txt | `results.nyrr.org/robots.txt` returns the app's HTML, so there is no robots file. |
| Recommendation | **Skip.** New York 2000–2019 is in B1. |

### B7. MarathonGuide

| Field | Content |
|---|---|
| Source | `marathonguide.com/races/run/{race-slug}/{year}/results/` |
| Coverage | Says it has tracked results since 2000 across 15,000 marathons and half marathons. Gender and age-group filters exist. Australian coverage was not checked. |
| Access method | Paged HTML (`page`, `limit` query parameters). No export. |
| Terms of use | **Unclear.** No terms page is linked; only a [privacy policy](https://marathonguide.com/privacy/), which says nothing about automated access. |
| robots.txt | Results pages allowed. `/print/` (the printable results view) disallowed. |
| Recommendation | **Do not scrape. Ask the provider** if half marathons matter enough. It is the only half-marathon source found, and it republishes other organisers' results. |

### B8. Australian marathons

| Race | Finding | Recommendation |
|---|---|---|
| Sydney Marathon | Timed by Multisport Australia (A5), whose terms could not be read. | Ask the provider |
| Gold Coast Marathon | `robots.txt` request met a "Just a moment" challenge page. | Skip: bot protection |
| Melbourne Marathon | The marketing site's `robots.txt` is permissive, but where results are hosted was not established. | Not assessed; ask the organiser |

## Decisions

Owner's reply, 3 December 2026: the marathon recommendations are accepted; for 70.3, find openly available data rather than wait on permission requests, accepting lower accuracy because the project is a portfolio piece.

| # | Question | Outcome |
|---|---|---|
| 1 | Marathons | **B1 approved** (3 Dec 2026). B2 approved in principle; whether to build it is settled in the design, because `.xlsx` needs either a new dependency or a hand-written reader. B4 not pursued. |
| 2 | 70.3 | **A7 approved** (3 Dec 2026), with the design in `m7-design.md`. No permission emails are being sent. |
| 3 | Half marathons, Australian running races | Stay on the synthetic fixture. |

The owner should still read the licence on each Zenodo record, and the two A7 caveats, before the first download.

## Notes for Phase B

- For approved file downloads, the "adapter" is a file reader, and the polite-fetching helper is needed only for one request per file (or you download the file by hand and no network code runs at all).
- The brief (§5.3) says not to cache raw pages because they hold names. Spec §5.1 says "cache raw pages locally". The brief is the more protective reading and I intend to follow it; the spec line should be amended to match.
- The brief puts tests in `tests/events/` and the plan in `docs/plans/`. The repository so far uses `tests/unit/` etc. and `docs/superpowers/plans/`. I will follow the brief unless you say otherwise.
- The sum-of-segments check (§5.5) is new behaviour in `ingest.py`. The existing synthetic fixture builds totals as exact sums, so it should pass any tolerance.

## First real download (3 Dec 2026)

Both approved files were fetched through the polite client (robots.txt allowed the path; Zenodo's `Crawl-delay: 10` was honoured), and their md5 checksums matched the record pages. The IRONMAN file was streamed once. The marathon file was streamed five times that day: the first fetch, three counts-only diagnostic passes that kept nothing, and a final fetch after the parser was improved. Counts are in `quality-report.md`.

- **IRONMAN file (A7):** 3,632,230 rows read, 2,023,554 kept. The rest are full-distance races (1,299,237), entrants who did not start (274,249), professionals (32,207), rows with no usable gender or age group (2,571) and relay or team entries (412). 307 distinct 70.3 races; the 13 Australian venues in `real_data.yaml` hold 108,946 rows.
- **Marathon file (B1):** 3,343,216 rows read, 3,114,724 kept.
  - 468,877 rows have no age: the `Age` cell holds the file's missing-value marker for whole race-years (Honolulu 2004-2005 and 2008-2019, Chicago 2015 and 2018-2019, Marine Corps 2019, Houston 2011 and 2019, Twin Cities 2004, Grandma's 2004). For these the file's own `Agegroup` band is used, but only when the whole band sits inside one of our age groups (`35-39` ... `65-69`, and `70-74`, `75-79`, `80+` into `70+`). That recovers about 289,000 rows.
  - 171,191 rows are left out as `age_band_straddles`: the file's band is wider than ours, almost always `18-34`. **So in the race-years listed above there are no runners under 35.** A race's `Years:` line in the report is the union across its age groups; for Honolulu the three youngest groups rest on 2000-2003 and 2006-2007 only.
  - 48,876 runners were under 18, 2,908 rows have neither an age nor a band, and 5,517 rows are counted `malformed`. All of the malformed rows are in the New York and Los Angeles results, which the first fetch had kept; the likely cause (an inference, not measured) is a line break inside a quoted cell, which the parser now refuses because a record that spans lines cannot be told apart from a broken one.
  - The file lists finishers only, so every marathon curve has zero non-finishers.
- In the IRONMAN file, a finisher with any blank split is left out of every segment's curve (existing ingest rule). This is uneven across races and years: 18 of 15,226 rows at Cairns, but 1,822 of 2,751 at Mandurah, whose curves rest on 772 finishers from 2015 alone. The report's `Years:` line shows which editions contribute.
- No finisher in the 13 selected 70.3 races failed the 5 s sum-of-segments check.
- The IRONMAN cache was built before the final review's stricter record checks were added. Every one of its 333 race names passes the new name check, so it was not fetched again.
