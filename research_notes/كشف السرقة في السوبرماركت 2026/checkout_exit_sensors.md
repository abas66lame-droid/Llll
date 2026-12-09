# Non-aisle approaches to supermarket shrink detection (checkout/self-checkout vision, exit verification, POS/inventory analytics, shelf weight sensors, RFID) — state as of 7 Dec 2026

> Method note for the writer: research done 9 Dec 2026. Direct page fetches were blocked in this session (le.ac.uk, nrf.com, thegrocer.co.uk, fmi.org, kioskmarketplace.com all failed DNS resolution), so every finding below rests on search-result summaries/snippets of the linked pages, not on a full read of the primary document. Figures that I could not see in a primary source are flagged. "VENDOR" = vendor claim; "INDEP" = independent/academic/trade-body evidence.

## 1. Where does supermarket shrink actually come from?

### Takeaway
No single 2025-2026 source gives a clean grocery-specific split, but all the independent ones agree that external theft is a minority of loss (roughly a quarter to a third); the rest is employee theft, process/admin error, waste and self-checkout leakage. The ECR 2026 self-checkout study (Univ. of Leicester, 39 retailers) found losses rise ~22% in the first year after SCO is installed; a "33% higher than comparable non-SCO stores" figure appears in trade coverage only and I could not verify it in the report itself.

### Cited Findings
- INDEP (ECR Retail Loss "Self-Checkout Loss Report 2026", led by Dr Matt Hopkins, University of Leicester, published June 2026): 39 retailers; 54% of store transactions now go through self-checkout; store losses rose 22% on average in the first year SCO was introduced. — [University of Leicester news, June 2026](https://le.ac.uk/news/2026/june/retail-loss-self-checkout); [The Grocer](https://www.thegrocer.co.uk/news/self-checkouts-increase-store-losses-by-22-in-first-year-major-study-finds/720246.article)
- Trade coverage of the same study states stores with self-checkout "reported losses that were, on average, 33% higher than comparable locations without the technology". This wording was surfaced only via trade-press search snippets; not confirmed against the report or the Leicester release (which headline 22%). Treat 22% (before/after) and 33% (SCO vs non-SCO stores) as two different comparisons, the second unverified. — [Kiosk Marketplace](https://www.kioskmarketplace.com/news/self-checkouts-shrink-problem-persists-report-says/); [Retail Customer Experience](https://www.retailcustomerexperience.com/news/self-checkout-shrink-problem-ongoing/)
- Same ECR 2026 study: missed scans are the most frequent SCO problem, occurring in roughly 1% to 4.8% of transactions; walkaways (leaving without paying) give the highest average loss per incident; retailers' own estimates of how much SCO loss is deliberate theft range from 6% to 80% (i.e., nobody really knows the malicious/non-malicious split). — [University of Leicester](https://le.ac.uk/news/2026/june/retail-loss-self-checkout)
- Same study, measured intervention effects: one retailer saw walkaways fall 28% after adding exit gates; personal display monitors (shopper sees themselves on a screen at the till) cut losses 12%; missed-scan identification technology cut losses 9%. — [University of Leicester](https://le.ac.uk/news/2026/june/retail-loss-self-checkout)
- ECR spokesperson context: total losses are "no higher today than in 2018", attributed to retailers learning to manage SCO. — [Retail Customer Experience](https://www.retailcustomerexperience.com/news/self-checkout-shrink-problem-ongoing/)
- Earlier ECR study (Adrian Beck, 2022, ~3/4 of respondents grocers): SCO estimated to account for as much as 23% of unknown store losses, about 48% of those judged malicious. — [ECR Global Study on Self-Checkout in Retail (PDF)](https://www.rgis.co.uk/wp-content/uploads/2023/04/ECR_Global_Study_on_Self-checkout_in_Retail.pdf)
- INDEP (IHL Group / Sensormatic "Beyond Shrink: 2026 Global Total Retail Loss Study", 915 retail decision-makers, all retail not just grocery; Sensormatic is a sponsor so semi-vendor): external theft is the largest single source at 25%, but 75% of losses originate elsewhere in the business; administrative process errors average $103.40 per incident vs $107.00 for an employee-theft incident. — [Retail TouchPoints](https://www.retailtouchpoints.com/?p=621895); [Retail Dive](https://www.retaildive.com/trendline/loss-prevention-retail/539/)
- Sensormatic Global Shrink Index landing page: global shrink "running higher than previously reported, at 1.82% of annual retail sales" (year of this figure not confirmed in snippet). — [Sensormatic](https://www.sensormatic.com/landing/shrink-index-sensormatic)
- NRF (2026 report on 2025 data; 66 companies, $1.7 trillion sales): shoplifting incidents down 12.4% and merchandise theft down 8.1% in 2025 vs 2024 while other fraud/scams rose; 63% of retailers report fewer than half of theft incidents. NRF stopped publishing an industry-average shrink % in 2023, saying it is no longer an accurate benchmark, and stresses shrink includes admin errors, damage, expiry/spoilage. — [NRF press release](https://nrf.com/media-center/press-releases/retailers-see-fraud-schemes-evolve-as-shoplifting-declines-nrf-study-finds); [NRF blog](https://nrf.com/blog/the-misperception-of-shrink-and-its-impact-on-organized-retail-crime)
- Secondary/vendor compilations of older NRF data: external theft ~36% of shrink; employee theft ~29% (Appriss Retail 2026 benchmark cited as $26bn/yr in US); process/control failures and errors (admin mistakes, vendor fraud, receiving errors) ~27%. These are second-hand and vendor-compiled. — [Everseen blog](https://everseen.com/blog/retail-shrink-statistics); [eMarketer](https://www.emarketer.com/content/retail-theft-declines-loss-prevention-strategy-2026)
- BRC Crime Report 2026 (UK, published Feb 2026): ~5.5 million *detected* customer-theft incidents, known losses £408m (BRC says true cost much higher); retailers spent almost £1bn on loss prevention in the year; gangs cost the sector ~£400m. The 2025 survey had reported 20.4 million incidents and £2bn+ losses — the 2026 number is a methodology change (detected incidents only), not a 75% fall. — [BRC Crime Report 2026](https://brc.org.uk/news-and-events/news/operations/2026/ungated/brc-crime-report-2026/); [Retail Gazette, Feb 2026](https://www.retailgazette.co.uk/blog/2026/02/retail-crime-remains-endemic/); [BRC 2025 survey PDF](https://brc.org.uk/media/hmkpy3nl/crime-survey_2025_final.pdf)
- FMI (US food retail): "Asset Protection in Food Retail 2026" says retailers are making progress; a secondary source says 85% of food retailers report at least some success meeting shrink goals; 84% of food retailers named theft and fraud among their biggest challenges in 2025. Full source breakdown is in the paid report ($200 non-members). — [FMI blog, 22 Jul 2026](https://www.fmi.org/blog/view/fmi-blog/2026/07/22/the-shrink-story-is-changing); [FMI report page](https://www.fmi.org/forms/store/ProductFormPublic/asset-protection-2026)
- Internal theft detection is weak: a vendor blog cites ECR researchers estimating retailers detect and close only ~2% of employee theft cases even with exception analytics (second-hand, unverified). — [Spot AI blog](https://www.spot.ai/blog/cash-register-theft)

### Inferences
- For a supermarket with staffed lanes only (no SCO), the SCO-specific 22%/33% uplift does not apply; its loss mix is then dominated by shoplifting from the floor, cashier collusion/sweethearting, and process/waste error — the last two are addressable with data and a few checkout cameras rather than store-wide hardware.
- Because 6%-80% is the range of retailers' guesses of the malicious share of SCO loss, any vendor ROI model that assumes a fixed "theft share" is speculative.
- Since external theft is ~25-36% of loss in the available breakdowns, a theft-only technology can address at most about a third of total shrink.

### Gaps
- No grocery-specific 2025-2026 percentage split (external / internal / SCO / admin / waste / vendor fraud) was retrievable; ECR and FMI detailed tables are in reports I could not open.
- The 33% figure needs checking against the ECR report at ecrloss.com (definition of "comparable stores", sample).
- Vendor fraud share alone: no source found.

## 2. Self-checkout / cashier-lane vision systems

### Takeaway
All products work the same way: an overhead camera per lane plus a computer-vision model compares what is seen with what is scanned, then nudges the shopper (video replay) and escalates to staff. Independent evidence of effect is modest (ECR 2026: missed-scan tech cut losses ~9%, cheaper personal display monitors ~12%); big vendor numbers are unaudited and no vendor publishes cost per lane.

### Cited Findings
- How Everseen Evercheck works at Morrisons (UK): overhead camera + computer vision detects when a shopper fails to scan an item or picks the wrong product on the touchscreen; first miss triggers an on-screen video replay of the error and a prompt to retry; second failure alerts staff. Rollout to 200 stores announced Aug 2026 after a trial. — [The Grocer](https://www.thegrocer.co.uk/news/morrisons-rolling-out-self-checkout-ai-tech-to-detect-mis-scans/722169.article); [Retail Gazette, Aug 2026](https://www.retailgazette.co.uk/blog/2026/08/morrisons-rolls-out-ai-powered-self-checkouts-to-200-stores/)
- VENDOR: Everseen says customers achieve "up to 20% margin improvement" from reduced shrink and efficiency — a general customer-base claim, not a Morrisons result. No Morrisons-specific detection rate or loss figure published. — [Everseen](https://everseen.com/blog/morrisons-partners-with-everseen-to-improve-customer-experience-at-self-checkout)
- Kroger/Everseen (rollout to ~1,700 stores, reported from 2020 onward): Kroger reports over 75% of self-checkout errors are corrected by the customer without employee intervention. This is an operational metric (fewer interventions), not a shrink-reduction figure; sources are trade press and a Lenovo (hardware partner) case study. — [Chain Store Age](https://chainstoreage.com/kroger-rolls-out-visual-ai-based-self-checkout); [Lenovo case study](https://www.lenovo.com/us/en/resources/data-center-solutions/case-studies/Kroger/)
- Diebold Nixdorf Vynamic Smart Vision | Shrink Reduction (launched Jan 2024, built on SeeChange's platform): AI video analytics for missed scans, barcode switching, walk-aways and suspicious behaviour, on both self-checkout and attended lanes, pitched as deployable without replacing existing infrastructure. No named-retailer shrink results found; an "up to 90%" figure in a DN/Intel NRF 2026 post could not be tied to a defined metric. — [PYMNTS](https://www.pymnts.com/news/retail/2024/diebold-nixdorf-adds-ai-tool-to-combat-self-checkout-shrinkage); [Diebold Nixdorf product page](https://www.dieboldnixdorf.com//retail/portfolio/software/shrink-reduction); [DN/Intel NRF26 post](https://builders.intel.com/docs/networkbuilders/dn_blogpost_nrf26_final.pdf)
- NCR Voyix sells visual-AI add-ons (e.g., Picklist Assist) that integrate into existing NCR self-checkouts; no price published. — [NCR](https://www.ncr.com/resources/blog/how-to-reduce-shrink-at-self-checkout-with-visual-ai)
- INDEP (ECR 2026): missed-scan identification technology reduced losses by 9%; personal display monitors reduced losses by 12%. — [University of Leicester](https://le.ac.uk/news/2026/june/retail-loss-self-checkout)
- Sweethearting (cashier deliberately not scanning for an accomplice) does not show up reliably in exception reports because those only see scanned items; video analytics at the staffed lane (StopLift, now part of NCR) flags each un-scanned item. An older Supermarket News piece quotes a retailer citing a 50-basis-point improvement in grocery shrink (retailer, period and method not visible; treat as unverified). — [Supermarket News](https://www.supermarketnews.com/technology/watchful-eyes)
- Cost context: self-checkout hardware itself runs about $10,000-$30,000 per unit, or $100,000-$150,000 for a four-lane install (vendor-affiliated guides). Most effective vision deployments run inference on edge hardware in the store. — [IT Retail](https://www.itretail.com/blog/how-much-does-a-self-checkout-machine-cost); [Shopify](https://www.shopify.com/blog/self-checkout); [Retail TouchPoints](https://www.retailtouchpoints.com/?p=619223)

### Inferences
- Hardware footprint is small and bounded by lane count (one camera per till + one edge PC), which is why checkout vision is the lowest-hardware camera approach: a 6-lane store needs ~6 cameras, versus dozens for aisle coverage.
- The independent 9% loss reduction for missed-scan AI versus 12% for a passive screen suggests deterrence (the shopper knows they are watched) delivers most of the benefit; a cheap public-view monitor at each till is the first thing to try.
- For cheap, high-volume items (snacks, drinks), per-incident loss is tiny, so systems must be justified by frequency of missed scans (1-4.8% of transactions) rather than by catching big thefts.
- A small store can replicate the core function (camera over the lane + POS log time-sync for review of voids/no-sales) without an enterprise vendor.

### Gaps
- No public cost per lane for Everseen, Diebold Nixdorf, NCR, SeeChange, Zebra, or Sai; all are quote-only and sold to chains.
- No findings at all for Zebra, Sai Group, or Shopic's checkout products in this search; no independent false-alert rate for any product.
- No 2025-2026 published Morrisons trial numbers.

## 3. Exit verification (AI arches, receipt gates, cart wheel locks, smart carts)

### Takeaway
Exit controls target walkaways and full-cart pushouts, not small concealed items. Receipt-scan gates have one independent data point (28% fewer walkaways) and repeated customer backlash; Gatekeeper wheel locks have only vendor-sourced ROI; smart carts are expensive and the leading vendor (Instacart Caper) announced in Oct 2026 that it is exiting the business.

### Cited Findings
- Receipt-scan exit gates: INDEP (ECR 2026) one retailer reported a 28% drop in walkaways after introducing exit gates. — [University of Leicester](https://le.ac.uk/news/2026/june/retail-loss-self-checkout)
- Backlash: Sainsbury's (UK, from Dec 2022) criticised for making shoppers "feel like thieves"; Loblaw (Canada, 2024 pilot at four Ontario stores) faced public backlash, an alarm sounds if the gate is opened without a scan; Safeway (Hyattsville, Maryland) gates drew complaints of being criminalised, and legal commentators warned that blocking customers without cause can create liability. Almost all this coverage is 2022-2024; little new for 2025-2026. — [Retail Gazette](https://www.retailgazette.co.uk/blog/2022/12/sainsburys-scan-receipts-exit/); [CBC](https://amp.cbc.ca/news/business/loblaw-receipt-scanners-1.7141850); [NewsOne](https://newsone.com/6601069/safeway-new-exit-gates-smart-security-overreach)
- Sam's Club AI exit arches: multiple cameras image the cart as it passes under an arch and computer vision checks items against the paid transaction (register, SCO or Scan & Go); no facial recognition. In 120+ clubs by April 2024 with a stated plan for all clubs by end-2024; company page still says "coming soon to every club". Lane removal in favour of Scan & Go + arches was described in June 2025 as successful at one Texas test store "but still just a test". No independent accuracy or shrink data exists; all figures are company statements. Some members criticised the arches as "a waste of money". — [Walmart Global Tech](https://tech.walmart.com/content/walmart-global-tech/en_us/blog/post/sams-club-ai-exit-technology.html); [Walmart corporate, 30 Apr 2024](https://corporate.walmart.com/about/samsclub/news/2024/04/30/sams-club-deploys-ai-powered-exit-technology-at-120-locations-leading-retail-industry-with-customer-experience-innovation); [Modern Retail, 26 Jun 2025](https://www.modernretail.co/technology/sams-club-sees-success-in-removing-checkout-lanes-at-one-store-but-its-still-just-a-test/); [IBTimes](https://www.ibtimes.co.uk/sams-club-members-say-new-receipt-scanners-are-waste-money-i-wish-theyd-pay-their-employees-1728167)
- Gatekeeper Purchek (wheel locks a cart that leaves without passing an active checkout): average reported US pushout loss $1,112 per incident in 2024 (figure from a Gatekeeper-linked news site); UK study estimates £224 per trolley push-out, some over £2,000, and ~£31,500/yr loss for an elevated-risk supermarket with ~£40m sales. — [Shelby Report, Aug 2025](https://theshelbyreport.com/2025/08/31/if-this-happened-in-your-store-today-could-you-stop-it); [Security Matters](https://securitymattersmagazine.com/gatekeeper-systems-determines-to-put-brakes-on-trolley-push-out-crime)
- VENDOR case: The Markets (Estes) went from ~5 pushouts/week to ~1 attempt per two weeks, payback in 21 weeks vs 18-month projection; Gatekeeper claims average payback under 12 months. No independent dataset; system price not published. — [Retail IT Insights](https://www.retailitinsights.com/doc/stop-pushout-theft-0001); [Retail Insight Network](https://www.retail-insight-network.com/news/unveiling-gatekeepers-anti-retail-theft-breakthrough/)
- Smart carts: Instacart announced in late Oct 2026 it is winding down the Caper Cart business (completion expected by end of Q2 2027; $55-80m charge per SEC filing) because retailer adoption did not scale fast enough. Caper's own site carries the notice. — [Grocery Dive](https://www.grocerydive.com/news/instacart-stops-smart-carts-business/872824/); [Supermarket News](https://www.supermarketnews.com/grocery-technology/instacart-s-caper-carts-to-be-phased-out); [caper.ai](https://caper.ai/)
- Remaining smart-cart vendors: Shopic (clip-on device for existing trolleys), Cust2Mate (ShopMate retrofit; Yochananof in Israel, Monoprix and Morton Williams announced), Hanshow/shopreme, Veeve. Cust2Mate's CEO claims 30% larger baskets (VENDOR). No per-cart prices or independent shrink results published. — [Retail Systems](https://retail-systems.com/rs/Smart_Carts_Rolling_Towards_A_New_Era_Of_Self_Service.php); [Grocery Trade News](https://www.grocerytradenews.com/smart-cart-companies-supermarkets/)

### Inferences
- Exit gates and wheel locks address high-value-per-incident loss (walkaways, full carts). They do nothing for a pocketed chocolate bar or a cashier passing items, so for a small store selling cheap items they matter only if cart pushouts or SCO walkaways are actually occurring.
- The £31,500/yr pushout estimate for a £40m store implies pushout is <0.1% of sales even at elevated risk; a small independent would rarely recover the cost of a wheel-lock fleet.
- Caper's exit after five years and a $350m acquisition is strong market evidence that smart carts do not pay for themselves in grocery today; an independent should not consider them.
- A staffed receipt check or a simple one-way gate beside the tills delivers the same walkaway deterrent as an AI arch with near-zero technology.

### Gaps
- No prices for Purchek, exit gates, arches or any smart cart.
- Amazon Dash Cart 2025-2026 status and Sam's Club 2026 coverage/accuracy: nothing reliable found.
- Adrian Beck's evaluation of cart push-out controls exists (TalkLP webinar) but its findings were not retrievable.

## 4. Data-only approaches (POS exception reporting, inventory reconciliation, cycle counts, LLMs)

### Takeaway
Data analytics needs no new hardware and reaches the two-thirds of shrink that is not shoplifting (employee fraud, process error, inventory inaccuracy), but published effect sizes are mostly vendor claims; the best independent evidence is ECR's finding that fixing inventory-record errors lifts sales 4-8%.

### Cited Findings
- Exception-based reporting (EBR) mines POS data for transactions outside policy or peer norms — high void counts, no-receipt refunds, line voids after tender, no-sale drawer opens, price overrides — and modern tools link each flagged transaction to the matching video clip. — [Agilence](https://agilenceinc.com/exception-based-reporting); [Securitas Technology](https://www.securitastechnology.com/uk/blog/how-detect-and-prevent-sweethearting-retail)
- Limitation: EBR only sees what was scanned, so pure sweethearting (item never scanned) is not caught consistently without video. — [Supermarket News](https://www.supermarketnews.com/technology/watchful-eyes)
- Pricing: Agilence is custom annual SaaS priced on locations/transaction volume, no public price; Solink (cloud video + POS integration) is listed by directories from about $175 per month, and AWS Marketplace lists a 12-month Solink Core subscription with 12 TB storage at $2,784. — [rfp.wiki Solink vs Agilence](https://www.rfp.wiki/retail-ecommerce/retail-loss-prevention-software/solink/agilence)
- VENDOR: Agilence claims a "proven ROI of 33x". Not independently verified. — [Agilence](https://agilenceinc.com)
- Internal-theft methods most reported: merchandise theft, refund fraud, cash theft, sweethearting. — [ASIS Security Management, Dec 2023](https://www.asisonline.org/security-management-magazine/articles/2023/12/retail-theft/internal-theft-sours-retail-relationships/)
- INDEP (ECR / Cardiff Univ., Rekik, Syntetos & Glock 2019, test-vs-control stores): about 60% of SKUs had inventory-record inaccuracy; correcting records via stock counts raised sales 4-8%, even at retailers considered accurate; accuracy decays again after each count. — [Cardiff ORCA report](https://orca.cardiff.ac.uk/142664/1/84486%20ECR%20Inventory%20Inaccuracy%20Report.pdf); [Checkpoint summary](https://checkpointsystems.com/insights/inventory-inaccuracy-in-retailing/)
- INDEP (later ECR/Cardiff "Smart IRI Prediction and Management" report): a data-driven model correctly identifies genuine record errors about nine times in ten and finds ~19% more errors than conventional methods — i.e., analytics can tell staff which SKUs to count instead of counting everything. — [Cardiff University news](https://www.cardiff.ac.uk/news/view/3073980-cardiff-university-research-shows-retailers-can-dramatically-improve-stock-accuracy-and-sales-by-counting-smarter)
- Admin process errors cost about as much per incident ($103.40) as employee theft ($107.00) in the IHL/Sensormatic 2026 study, supporting a process-first approach. — [Retail TouchPoints](https://www.retailtouchpoints.com/?p=621895)

### Inferences
- An independent store already owns the two datasets needed (POS item-level sales and purchase/receiving records). Book-vs-physical reconciliation per SKU (received − sold − recorded waste − counted on hand) localises unknown loss to specific SKUs and weeks at zero hardware cost; weekly cycle counts on the top ~50 loss SKUs (typically small, cheap, concealable items) turn an annual shrink number into a targeted signal.
- Cashier-level ratios (voids, refunds, no-sales, manual price keys, average basket per cashier vs peers) are computable in a spreadsheet or script; an LLM is useful for querying/summarising logs but the detection logic is simple statistics.
- Pairing those flags with one camera over each till (time-synced to the POS log) closes the sweethearting blind spot at very low cost — this is what Solink-type products package.

### Gaps
- No independent, quantified shrink-reduction result for Appriss Retail, Agilence, Solink or ThinkLP was found; ThinkLP and Appriss pricing not found.
- No published evaluation of LLM-based POS-log analysis for shrink (as of Dec 2026) was found; any such claim would be speculative.
- No 2025-2026 grocery case study with a percentage result for EBR.

## 5. Shelf weight sensors and smart shelves

### Takeaway
Weight-sensing shelves work technically but are the most hardware-intensive option (a scale under every shelf or facing), have no public pricing, and academic surveys class them as cost- and scale-constrained; light products such as chip bags are the hardest case, and DIY HX711 builds suffer drift that swamps a single light item.

### Cited Findings
- INDEP (academic, 2025): traditional weight-sensing shelves are "densely deployed weight scales, incurring intensive sensor consumption and high costs", growing with store size; weight- and RFID-based methods face scalability and cost constraints. A proposed alternative (WeVibe) estimates weight change from audio-induced shelf vibration with one sensor per shelf. — [WeVibe, arXiv 2502.12093](https://ar5iv.labs.arxiv.org/html/2502.12093); [Survey of sensing in autonomous retail, arXiv 2503.07997](https://arxiv.org/html/2503.07997v1)
- VENDOR: Shekel's WeightAI claims to verify every product pick in real time at 99.8% accuracy; no independent test found and no data on light items. — [Shekel blog](https://www.shekel.ai/blog/retailers-spent-more-on-store-technology-last-year-inefficiencies-still-rose-heres-whats-missing/)
- DIY realities (forum/hobbyist evidence, anecdotal): the HX711 amplifier is usually fine, the load cell itself creeps under sustained load; small temperature changes cause visible weight drift; each cell has its own sensitivity, complicating multi-cell shelves; bridge-completion resistors and noisy switch-mode/ESP32 Wi-Fi power cause erratic readings; one user found a 50 kg-cell setup dependable only to ~0.5 kg without warm-up/temperature compensation. — [SparkFun forum](https://community.sparkfun.com/t/hx711-drift-problem/38266); [Hackaday.io 50 kg load cell tests](https://hackaday.io/project/182680-testing-out-50kg-load-cells); [newscrewdriver.com 24 h of HX711 data](https://newscrewdriver.com/2023/07/13/observations-on-24-hours-of-hx711-data); [Arduino forum](https://forum.arduino.cc/t/drifting-load-cell-in-a-stable-environment/1048252)

### Inferences
- A snack bag weighs tens of grams while a loaded shelf weighs kilograms; with drift of tens to hundreds of grams over hours on cheap cells, a DIY shelf can detect "shelf emptied quickly" (a sweep event) but cannot count single light items reliably without per-facing cells and frequent re-zeroing. This is my reasoning from the anecdotal drift data, not a measured result.
- A weight shelf tells you an item left the shelf, not whether it was paid for; it must be fused with POS data or cameras, so it adds hardware without replacing anything.
- Sensible only for a handful of high-loss, high-value facings (spirits, razors, baby formula), not for a store of cheap fast movers.

### Gaps
- No per-shelf or per-facing prices found for Shekel, AWM, VusionGroup (SES-imagotag), Trax or Pensa; nothing retrieved on AWM, Trax or Pensa at all (the latter two are camera-based shelf monitoring for out-of-stocks, per my background knowledge — unverified here).
- No independent accuracy benchmark for light products on commercial weight shelves.

## 6. RFID in grocery, 2025-2026

### Takeaway
Grocery RFID in 2025-2026 is advancing for freshness/waste and supply-chain visibility at Walmart and Kroger, not for theft; at $0.10-0.25 per tag and with foil and liquid detuning, item-level tagging of cheap snacks and drinks is not economically ready for an independent store.

### Cited Findings
- Cost: Food Trade News (13 Jan 2026) says the technology is "still prohibitively expensive" for many grocers, with $0.10-$0.25 per tag compounding across thousands of SKUs; a vendor explainer gives "a few cents to 10+ cents". — [Food Trade News](https://foodtradenews.com/2026/01/13/grocery-rfid-a-question-of-when-not-if/); [as-rfid.com (vendor)](https://www.as-rfid.com/info/why-don-t-grocery-stores-use-rfid-103466570.html)
- Physics: metallised foil bags behave like metal and, like liquids, detune UHF tags; a trade article notes nearly half of grocery products contain metal or liquid. Special on-metal/foil tags exist (Avery Dennison Midas Flagtag etc.) at higher cost; a 2015 foil cap tag was 15-19 cents. — [MHL News](https://www.mhlnews.com/transportation-amp-distribution/rfid-optimizing-label-placement); [Packaging World](https://www.packworld.com/machinery/coding-printing-labeling/article/13345039/liquids-metals-and-rfid); [RFID Journal](https://www.rfidjournal.com/?p=73161)
- INDEP (Axia Institute, Michigan State, published in MDPI Electronics): with the right tag design, placement and reader position, read rates above 99.7% were achieved on foil-wrapped and liquid-filled goods in controlled tests — feasible but engineering-dependent. — [MDPI Electronics 14(2):278](https://mdpi.com/2079-9292/14/2/278)
- Walmart + Avery Dennison (announced 22 Oct 2025): item-level RFID labels for bakery, meat and deli, with a new sensor/label construction for high-moisture cold cases; purpose is freshness, date management, markdowns and waste reduction (staff scan a whole case at once). Store count and timeline not given. Kroger earlier announced RFID on packaged bakery items across most of its ~2,750 stores. — [Walmart corporate](https://corporate.walmart.com/news/2025/10/22/walmart-and-avery-dennison-collaborate-to-enhance-freshness-and-increase-operational-efficiency-using-rfid); [Retail Dive](https://www.retaildive.com/news/walmart-rfid-technology-fresh-categories-meat-deli/803617)
- Wiliot ambient IoT at Walmart (announced Oct 2025): battery-free Bluetooth "IoT Pixels" harvesting ambient energy, attached to grocery *pallets* (location and condition), about 90 million by end of 2026 across 4,600 stores and 40+ distribution centres; live in ~500 locations at announcement. ABI Research estimates ~$20m for tags plus $20-30m recurring software. Pallet-level, not item-level and not anti-theft. — [RFID Journal](https://www.rfidjournal.com/?p=224112); [ABI Research](https://www.abiresearch.com/market-research/insight/7787010-walmart-goes-full-steam-ahead-on-wiliot-hi); [FoodNavigator](https://www.foodnavigator.com/Article/2026/08/10/wiliots-internet-of-things-is-transforming-walmarts-supply-chain/)

### Inferences
- ABI's ~$20m for ~90m tags implies roughly $0.22 per Wiliot tag (my arithmetic on an analyst estimate, not a quoted price) — fine for a pallet, far too much for a bag of chips.
- A $0.10-0.25 tag on a low-priced snack would consume a large share of the item's margin, and source-tagging by suppliers (which made apparel RFID viable) does not exist for snacks and drinks; an independent grocer would have to apply tags by hand.
- RFID for theft also needs exit readers and still fails against foil-lined bags; none of the 2025-2026 grocery deployments are aimed at theft.

### Gaps
- No evidence found of a Walmart RFID *mandate* on ambient food suppliers as of Dec 2026; the food programmes found are collaborations in fresh categories and pallet tracking.
- No 2026 price for on-metal/foil-tolerant tags; no information found on chipless/printed RFID readiness.
- Fixed/exit reader costs not found.

## 7. Best combination for an independent supermarket with limited budget

### Takeaway
The evidence favours a data-first stack: POS exception analysis plus SKU-level inventory reconciliation and targeted cycle counts (no hardware), then one camera per checkout lane with a visible customer-facing monitor (hardware scales with lanes, not floor area); exit gates only if self-checkout walkaways exist; RFID, weight shelves and smart carts are not justified for cheap fast-moving goods.

### Cited Findings
- Only three interventions have independent measured effects in the 2026 ECR study: personal display monitors (−12% losses), missed-scan identification (−9%), exit gates (−28% walkaways at one retailer). — [University of Leicester](https://le.ac.uk/news/2026/june/retail-loss-self-checkout)
- 75% of total retail loss originates outside external theft (IHL/Sensormatic 2026), and process errors cost about as much per incident as employee theft. — [Retail TouchPoints](https://www.retailtouchpoints.com/?p=621895)
- Correcting inventory records raised sales 4-8% in controlled ECR/Cardiff tests, and model-guided counting finds ~19% more record errors than conventional methods. — [Cardiff ORCA](https://orca.cardiff.ac.uk/142664/1/84486%20ECR%20Inventory%20Inaccuracy%20Report.pdf); [Cardiff University](https://www.cardiff.ac.uk/news/view/3073980-cardiff-university-research-shows-retailers-can-dramatically-improve-stock-accuracy-and-sales-by-counting-smarter)
- Off-the-shelf video+POS linkage for small operators starts around $175/month (Solink, directory listing). — [rfp.wiki](https://www.rfp.wiki/retail-ecommerce/retail-loss-prevention-software/solink/agilence)
- Instacart is exiting smart carts (Oct 2026); grocers find item RFID prohibitively expensive at $0.10-0.25/tag (Jan 2026); weight shelves carry high sensor cost that grows with store size. — [Grocery Dive](https://www.grocerydive.com/news/instacart-stops-smart-carts-business/872824/); [Food Trade News](https://foodtradenews.com/2026/01/13/grocery-rfid-a-question-of-when-not-if/); [arXiv 2502.12093](https://ar5iv.labs.arxiv.org/html/2502.12093)

### Inferences
- Ranking by shrink addressed per unit of hardware (my synthesis):
  1. POS exception analytics + perpetual-inventory reconciliation + targeted cycle counts — zero hardware; covers employee fraud, process error, receiving/vendor discrepancies, and tells you which SKUs are being stolen.
  2. One camera per till time-synced to the POS log, plus a public-view monitor — a handful of devices; covers sweethearting, missed scans, voids/refund fraud, and gives the deterrence effect ECR measured.
  3. Simple controlled exit (one-way gate, staff greeter/receipt check at peak) — only if walkaways/pushouts are real.
  4. Aisle cameras only on the few SKU zones the data in step 1 identifies as loss hotspots (covered by another researcher).
  5. Not recommended: item-level RFID, weight shelves store-wide, smart carts, AI arches.
- Step 1 output is what makes every later hardware purchase targeted; buying hardware before knowing where loss occurs is the main way small stores overspend.

### Gaps
- No independent study compares these approaches head-to-head on cost per unit of shrink removed, and none is specific to independent/single-store grocers; the ranking above is inference from partial evidence.
- All price points for enterprise products are missing, so ROI cannot be computed numerically.
