# Academic and open-source state of the art in AI shoplifting detection from video (VLM / zero-shot emphasis), as of 7 Dec 2026

Research conducted 9 Dec 2026. All numbers are from the cited source; "derived" means I computed it from the source's own figures. Two documentation hosts (docs.ultralytics.com, docs.frigate.video) were blocked by this session's network policy, so those items rely on search-result summaries and are flagged.

## 1. What does "Zero-Shot Retail Theft Detection via Orchestrated Vision Models" (Paza, arXiv 2604.14846, Apr 2026) propose and measure?

### Takeaway
Paza is a single-author preprint (16 Apr 2026) describing a 4-layer pipeline (YOLO11s + ByteTrack + YOLO11n-Pose always on; a rule-based suspicion pre-filter; a swappable VLM called only on trigger). Its only measurement is the VLM stage alone on 169 staged clips: precision 89.5%, recall 59.3%, F1 0.713, with 7.2% of normal clips flagged. The pre-filter, the end-to-end pipeline, the live latency and the cost model are all untested projections.

### Cited Findings
- Identity: author Haileab Yagersew; submitted 16 Apr 2026 (v1); 16 pages, 3 figures. Framed against commercial products at $200-500/store/month. — [arXiv abs 2604.14846](https://arxiv.org/abs/2604.14846)
- Pipeline. Layer 1 (every frame, local GPU): YOLO11s detection at 640x640, conf 0.5, "30+ FPS on an NVIDIA RTX 3070"; ByteTrack (high-conf threshold 0.25, track buffer 30 frames); YOLO11n-Pose, 17 COCO keypoints. Layer 2 (CPU): per-person circular buffer of the last 5 s of frames, kept 10 s after the track disappears; K=5 evenly spaced frames sampled per trigger. Layer 3 (CPU): suspicion pre-filter. Layer 4: VLM verdict with a retry queue (up to 2 retries in a 30 s window, capacity 100). — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Pre-filter rule: dwell >= 3 s AND (near_object OR hand_to_body OR pickup). Object distance threshold = 0.3 x person bbox diagonal. Hand-to-body = wrist keypoints (9, 10) within 0.3 x person height of the shoulder/hip centroid, keypoint confidence > 0.2. Pickup = nearby object count drops or a previously seen object class leaves the person's vicinity (state persists 10 s). Per-person cooldown 10 s; global rate limit 10 VLM calls/min. The paper says these parameters come from geometric reasoning and development testing, not formal ablation. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- VLM used for the evaluation: Qwen3.6-Plus via OpenRouter. Production design accepts any OpenAI-compatible endpoint (examples named: Gemma 4, Qwen3.5-Omni, GPT-4o), switched by two environment variables. Claude was not evaluated. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- VLM input and prompt: 5 cropped person images with 20% bbox padding, each labelled "[Frame 1/5]" etc. Prompt lists behaviours (items into pockets or bags, tucking under clothing, palming small items). Three verdicts: CONFIRMED (70-100% confidence), UNCERTAIN (30-70%), NORMAL (0-30%); CONFIRMED and UNCERTAIN both alert. The full prompt text is not in the paper. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Dataset as described by the paper: "DCSASS", 169 clips, 640x480, 30 FPS, controlled/synthesized retail setting; 86 shoplifting, 83 normal; all 169 evaluated, no split. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Results (VLM stage only): TP 51, FN 35, TN 77, FP 6. Recall 59.3%, specificity 92.8%, precision 89.5%, accuracy 75.7%, F1 0.713. FPR not stated; derived 6/83 = 7.2%. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- No metrics are reported for the detector, tracker, pose model or pre-filter on this dataset; person recall ">90%" is claimed but not measured there. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- The author attributes low recall to sparse 5-frame sampling and says live recall should be "substantially higher"; this is not tested. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Latency: 64 s per clip on average through OpenRouter (attributed to shared API infrastructure); "0.5-3 s per clip" is claimed for self-hosted, not measured. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Call volume: estimated 10-60 VLM calls/hour/store, i.e. 3,600-21,600/month at 12 h/day. The "240x reduction" compares the 10 calls/min cap with 4 cameras x 10 FPS = 2,400 frames/min. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Cost model (Table 3, 4 cameras, 12 h/day): VLM inference $20-60, Redis + PostgreSQL $5-15, network/hosting $5-10, total $30-85/store/month; local GPU $200-500 one-time, counted as $0 monthly. Shared RTX 4090 estimate: $0.40/h x 12 h x 30 d / 10 stores = about $14/store; one 4090 claimed to serve 10-20 stores. Evaluation run cost $0.99 for 169 clips (derived: about $0.006/clip). — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Internal inconsistency: abstract and conclusion say $50-100/store/month, Table 3 sums to $30-85. — [arXiv abs](https://arxiv.org/abs/2604.14846); [arXiv HTML](https://arxiv.org/html/2604.14846)
- Commercial comparison quoted by the paper (Table 4): Veesion $200-500, Deep North $300-600, StopLift $250-450 per store per month. These are the author's figures, not vendor price lists. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Stated limitations: staged dataset; hosting-dependent latency; VLM outage degrades detection; pre-filter misses concealment with no behavioural signal; VLM hallucination with live false-positive rate not quantified; un-ablated thresholds that may need per-store tuning; pose accuracy may vary across body types and clothing, bias audit recommended but not done. Includes a face-obfuscation privacy design. — [arXiv HTML 2604.14846](https://arxiv.org/html/2604.14846)
- Code: paper points to github.com/xHaileab/Paza-AI but the header says "Code to be released". — [search summary of arXiv PDF 2604.14846](https://arxiv.org/pdf/2604.14846.pdf)

### Inferences
- The headline numbers describe "a hosted Qwen model shown 5 person crops from short staged clips", not the Paza system. End-to-end recall can only be lower than 59.3% once pre-filter misses are multiplied in, unless denser sampling recovers more than the pre-filter loses.
- 7.2% of normal clips flagged is a per-clip rate on a 51%-positive test set. In a real store where theft is a tiny fraction of triggered clips, the same specificity gives far lower precision than 89.5%. Example (my arithmetic): at 20 triggers/hour and 1 true theft per 200 triggers, 92.8% specificity gives about 1.4 false alerts/hour versus about 0.06 true alerts/hour, i.e. precision near 4%.
- The 64 s/clip measured latency is not usable for intervention before the person leaves; the 0.5-3 s figure is an assumption.
- The dataset description (169 clips, 640x480, 30 FPS, "synthesized", normal vs shoplifting) closely matches the Mendeley "Shoplifting Dataset (2022)" from MNNIT Allahabad, not a dataset I could find under the name DCSASS. See section 3 gaps.

### Gaps
- No peer-reviewed version found; no independent replication found.
- Whether the Paza-AI repository is populated was not verified.
- No ablation of frame count K, crop vs full frame, or prompt wording.

## 2. What do other 2025-2026 papers report (pose-based, video foundation models, VLM benchmarks)?

### Takeaway
Three independent lines agree: results on staged data do not transfer to real incidents (AUC-ROC about 87-88 staged vs 61-63 real for the best pose model); trained video-foundation-model scorers reach pooled AUC-ROC 0.87-0.91 with 8-21% video-level false positives on small test sets; and zero-shot commercial multimodal LLMs are high-precision but very low-recall unless told what to look for. I found no paper that benchmarks Claude on shoplifting video.

### Cited Findings

Pose-based, real store (UNC Charlotte group)
- arXiv 2603.04723 (5 Mar 2026; Yao, Rashvand, Pazho, Tabkhi): unsupervised pose-based anomaly detection with periodic retraining on unlabeled store video; introduces the RetailS dataset. — [arXiv abs 2603.04723](https://arxiv.org/abs/2603.04723)
- Offline results (AUC-ROC / AUC-PR), trained on RetailS: STG-NF 87.24 / 86.60 on staged test vs 63.22 / 38.44 on real-world test; TSGAD 51.99 / 51.87 vs 62.16 / 38.32; SPARTA 74.93 / 72.42 vs 58.23 / 34.97. Trained on PoseLift: STG-NF 88.10 / 86.46 staged vs 61.35 / 33.72 real. — [arXiv HTML 2603.04723](https://arxiv.org/html/2603.04723)
- Periodic adaptation beat the offline baseline on AUC-ROC and AUC-PR in 91.6% of evaluations (about 11 of 12); half-day updates beat daily; thresholds chosen by H_PRS (harmonic mean of precision, recall, specificity) beat F1-chosen thresholds in 9 of 12. Absolute adapted numbers are only in figures. Adaptive thresholds gave about 1-2% gain but made the false-positive rate fluctuate, so thresholds were fixed. — [arXiv HTML 2603.04723](https://arxiv.org/html/2603.04723)
- Compute: retraining per update 3.5 min (half-day) / 7.3 min (day) for STG-NF, 2.05 / 3.2 for SPARTA, 26.8 / 65 for TSGAD; pipeline about 26 FPS with about 20 s end-to-end latency running six camera pipelines. Experiments ran on a server with three A6000 GPUs; the abstract says "edge-grade hardware" but no edge device is named. — [arXiv HTML 2603.04723](https://arxiv.org/html/2603.04723)
- PoseLift benchmark (Jan 2025, WACV 2025 workshop): STG-NF AUC-ROC 67.46 / AUC-PR 84.06 / EER 0.39; TSGAD 63.35 / 39.31 / 0.41; GEPC 60.61 / 50.38 / 0.38. — [arXiv 2501.06591](https://arxiv.org/html/2501.06591v1)
- Shopformer (Apr 2025) is a transformer pose model evaluated on PoseLift. — [arXiv 2504.19970](https://arxiv.org/pdf/2504.19970) (numbers not retrieved)

Video foundation models (Ricci, Biondi, Del Bimbo)
- arXiv 2612.05594 (3 Dec 2026; oral, 7th RetailVision Workshop, ECCV 2026): compares a pose-only pipeline with full-frame pipelines built on frozen V-JEPA2 (ViT-L) and RVM encoders plus six trained temporal scorers (UR-DMU, LSTM, LSTM+memory, gated Transformer, MLP, Linear) on three datasets, 707 videos total: Internal-Shoplifting 183 (130 train / 53 test), Kaggle-Shoplifting2 342 (233 normal, 109 shoplifting; 273 / 69), Shoplifting2022 182 (126 / 56). — [arXiv abs](https://arxiv.org/abs/2612.05594); [arXiv HTML](https://arxiv.org/html/2612.05594)
- Pose vs RGB on Shoplifting2022: STG-NF on YOLO11x-pose keypoints AUC-ROC 0.509, AUC-PR 0.161, EER 0.486 (chance level) vs V-JEPA2 + supervised scorer 0.849 / 0.488 / 0.252. Authors caution this is a system-level, uncontrolled comparison and may reflect poor fit to low-detail footage. — [arXiv HTML 2612.05594](https://arxiv.org/html/2612.05594)
- V-JEPA2 + UR-DMU per dataset at threshold 0.5 (video level): Internal AUC-ROC 0.832, F1 0.566, miss 28.1%, FPR 14.3% (TP 23, FP 3, FN 9, TN 18); Kaggle-Shoplifting2 0.987, F1 0.808, miss 0%, FPR 0% (22/0/0/47); Shoplifting2022 0.858, F1 0.612, miss 14.3%, FPR 21.4% (24/6/4/22). Pooled: AUC-ROC 0.874, AUC-PR 0.583, 69 of 82 theft videos caught, 87 of 96 normal correctly rejected (miss 15.9%, FPR 9.4%). — [arXiv HTML 2612.05594](https://arxiv.org/html/2612.05594)
- Encoder comparison with augmentation, pooled: V-JEPA2 AUC-ROC 0.909, miss 19.5%, FPR 8.3%; RVM 0.892, miss 14.6%, FPR 12.5% (a sensitivity/selectivity trade-off). Scorer choice matters: Linear probe misses 53.7% vs 17-23% for the others. — [arXiv HTML 2612.05594](https://arxiv.org/html/2612.05594)
- Caveats stated: single runs, no separate calibration set, single A100 offline, no latency/throughput/memory measured, internal corpus staged and restricted, temporal labels on public sets added by the authors. Position: scores are to "prioritize video segments for trained human review" and do not infer "identity, intent, or guilt". — [arXiv HTML 2612.05594](https://arxiv.org/html/2612.05594)

Zero-shot multimodal LLMs on surveillance anomaly detection
- "Are Multimodal LLMs Ready for Surveillance?" (arXiv 2603.04727, Mar 2026, same UNC Charlotte group): zero-shot binary anomaly classification of 1 s / 2 s / 3 s clips on ShanghaiTech and CHAD. Tables are labelled GPT instant, GPT think, Gemini fast, Gemini pro; the text says Gemini 2.5 Flash Lite was the primary engine (unexplained discrepancy). Not shoplifting-specific; no Claude. — [arXiv HTML 2603.04727v2](https://arxiv.org/html/2603.04727v2)
- Without class hints, models are extremely conservative: e.g. human-written prompt on ShanghaiTech 1 s clips F1 0.04, precision 100%, recall 1.85%; "GPT think medium" precision 100%, recall 0.69-1.37%. — [arXiv HTML 2603.04727v2](https://arxiv.org/html/2603.04727v2)
- Appending the list of anomaly classes ("fighting", "theft", ...) lifts recall sharply: Gemini pro short prompt, ShanghaiTech 1 s, F1 0.13 to 0.51 (recall 6.81% to 38.12%, precision 84.62% to 77.97%). Best overall: F1 0.64 on ShanghaiTech (GPT instant, medium prompt + classes, 3 s; precision 81.16%, recall 53.33%) and F1 0.48 on CHAD (Gemini pro, long prompt + classes, 2 s; precision 90.23%, recall 33.59%). — [arXiv HTML 2603.04727v2](https://arxiv.org/html/2603.04727v2)
- Medium-length prompts often beat long ones; longer clips helped on ShanghaiTech and not on CHAD; higher-resolution CHAD did not score better. Cost and latency not reported. — [arXiv HTML 2603.04727v2](https://arxiv.org/html/2603.04727v2)
- "A VLM Answer Is Not an Anomaly Score" (arXiv 2608.21244, v3 26 Sep 2026; Song and Lee, SKKU): frozen Qwen3-VL-8B, Qwen2.5-VL-7B, InternVL3.5-8B, MiniCPM-V-4.5-8B. On UCF-Crime frame-level AUROC, averaged over the four models: decoded Yes/No 72.20 vs probability-weighted Yes 85.32. Shoplifting class: 56.15 decoded vs 83.29 probability-weighted (+27.14), but Shoplifting AP is only 2.25 vs 4.81. Probability scoring won all 112 comparisons. Each 16-frame segment was judged from 8 frames sampled over a 300-frame window. — [arXiv HTML 2608.21244](https://arxiv.org/html/2608.21244)
- Vanguard (arXiv 2605.02912, Apr 2026): Qwen3-VL-4B with LoRA + classifier head, trained on UCF-Crime: AUC 0.9378, F1 0.836. Its comparison table lists training-free / zero-shot methods on UCF-Crime: ASK-Hint 0.8983, Flashback 0.8729, VERA 0.8655, LaVAD 0.8028; and Holmes-VAD 0.7299 (F1 0.3721). Zero-shot transfer to ShanghaiTech frame-level AUC 0.4732. — [arXiv HTML 2605.02912](https://arxiv.org/html/2605.02912)
- A search summary attributes to Vanguard a per-category Shoplifting accuracy of 66.7% and normal-video accuracy 72.7% (27.3% false positives); I could not confirm these in the first 100k characters of the paper. Treat as unverified. — [arXiv 2605.02912](https://arxiv.org/pdf/2605.02912)
- SmartHome-Bench (CVPR 2025 workshop) compares GPT-4o, Claude 3.5 Sonnet and Gemini 1.5 zero-shot on smart-home anomaly video (not retail). Search snippet rows: GPT-4o "68.41 | 80.09 | 55.16 | 65.33", Claude-3.5-Sonnet "70.82 | 69.66 | 81.36 | 75.05"; column order (likely accuracy / precision / recall / F1) was not verified. — [SmartHome-Bench PDF](https://openaccess.thecvf.com/content/CVPR2025W/VAND/papers/Zhao_SmartHome-Bench_A_Comprehensive_Benchmark_for_Video_Anomaly_Detection_in_Smart_CVPRW_2025_paper.pdf)
- KTU thesis (2026): CLIP-based human-object-interaction features with prototype memory on the 182-clip Shoplifting 2022 set; a YOLO person-detection baseline reaches clip-level ROC-AUC 0.8308 +/- 0.0073. — [KTU ePubl](https://epubl.ktu.edu/object/elaba:300254976/300254976.pdf) (search summary only)
- Classical baseline for scale: an open GitHub repo (R3D-18 features + BiGRU + MIL) gets 0.844 video-level AUC on UCF-Crime and is weakest on Shoplifting and Robbery (roughly 33-40%). — [GitHub Khurram32](https://github.com/Khurram32/ucf-crime-anomaly-detection) (search summary)

### Inferences
- A defensible expectation for an untuned zero-shot VLM reviewer on short, well-framed clips of concealment is roughly precision 80-90% and recall 35-60% on balanced test sets (Paza 89.5 / 59.3; 2603.04727 best 81 / 53 and 90 / 34). Real-store recall is likely lower: the only real-incident numbers (RetailS, 53 events) show a 25-point AUC drop from staged to real for trained pose models.
- A baseline that just detects a person scoring 0.83 AUC on Shoplifting 2022 suggests that dataset is separable by cues unrelated to theft; high scores on it (and on Kaggle-Shoplifting2 at 0.987) say little about real stores.
- Trained scorers on frozen video encoders currently beat zero-shot VLMs on in-domain data but need labelled store video; zero-shot VLMs trade recall for zero training.
- Naming the target behaviours in the prompt is the single best-evidenced lever for recall.

### Gaps
- No published benchmark of Claude (any version), and no head-to-head of GPT / Gemini / Claude / Qwen-VL, on a shoplifting dataset was found.
- MSAD results for commercial VLMs were not found in this search.
- Adapted (periodic) absolute metrics in 2603.04723 are figure-only.
- UCVL (arXiv 2502.09325), Flashback (2505.15205), MoG-VLM (2610.31478), NOVA (2609.06360) and the MDPI edge-VLM prompt-optimisation paper surfaced but were not read; the last reports a manual-prompt baseline of 71.82% AUC on UCF-Crime per a search summary only.

## 3. What public datasets exist (size, licence, limitations)?

### Takeaway
Every public shoplifting dataset is small (tens to a few hundred clips) and most are staged or synthetic; the only real-incident data released publicly is pose-only (PoseLift 43 events, RetailS 53 real events). None is adequate to estimate a real store's false-alarm rate.

### Cited Findings
- Shoplifting Dataset (2022), CV Laboratory MNNIT Allahabad (Mendeley Data, DOI 10.17632/r3yjf35hzr.1, published 8 Jun 2023): two classes (Normal, Shoplifting), 640x480, 30 fps, described as "synthesized" and lab-created with "clearly distinguishable" normal and stealing actions; needs preprocessing to clean scenes; licence CC BY 4.0. — [Mendeley Data](https://data.mendeley.com/datasets/r3yjf35hzr/1)
- Its size is given as 182 clips (90 normal, 92 shoplifting, clip-level labels only) by later users. — [KTU thesis via search](https://epubl.ktu.edu/object/elaba:300254976/300254976.pdf); [arXiv 2612.05594](https://arxiv.org/html/2612.05594); [Innovatiana listing](https://www.innovatiana.com/en/datasets/shoplifting-video-dataset)
- "DCSASS" as used by Paza: 169 clips (86 shoplifting, 83 normal), 640x480, 30 FPS, synthesized. — [arXiv 2604.14846](https://arxiv.org/html/2604.14846)
- PoseLift (Jan 2025; UNC Charlotte): real CCTV from one US store, 6 high-angle indoor cameras, 1920x1080, 15 FPS; 155 videos (43 shoplifting, 112 normal), 3,804 s total; test set 1,500 anomalous and 2,221 normal frames, train 53,353 normal frames. Released as pose only (17 COCO keypoints, boxes, track IDs), no pixels. Repo github.com/TeCSAR-UNCC/PoseLift; code licence Apache-2.0, dataset terms not separately stated. — [arXiv 2501.06591](https://arxiv.org/html/2501.06591v1); [search summary of repo](https://gitee.com/soon14/PoseLift)
- RetailS (Mar 2026; same group): one US store, 6 cameras, 10 consecutive days, 1080x720, 15 FPS; 19,971,589 normal training frames; staged test 898 incidents in five concealment categories at 15 shelves (20,335 shoplifting frames); real-world test 53 incidents from two years of security logs (1,933 shoplifting frames). Repo github.com/TeCSAR-UNCC/RetailS; no dataset licence stated in the paper. — [arXiv 2603.04723](https://arxiv.org/html/2603.04723)
- UCF-Crime: 1,900 untrimmed real surveillance videos, 13 anomaly classes including Shoplifting; test split 290 videos / 1,111,808 frames. Shoplifting subsets used by researchers are small: one study used 50 shoplifting + 44 normal; a review cites 28 retail-camera videos. — [arXiv 2005.02142](https://arxiv.org/pdf/2005.02142); [arXiv 2608.21244](https://arxiv.org/html/2608.21244); [NCI thesis](https://norma.ncirl.ie/8941/); [MDPI Applied Sciences 2023](https://www.mdpi.com/2076-3417/13/14/8341/xml)
- Kaggle-Shoplifting2 (as named in 2612.05594): 342 videos, 233 normal, 109 shoplifting. — [arXiv 2612.05594](https://arxiv.org/html/2612.05594)
- Simuletic "CCTV Shoplifting Detection Dataset - YOLO & VLM" (Kaggle): fully synthetic; free sample of about 400 frames from 8 videos under CC BY 4.0 (a third-party repo counts 456 frames); the full 5,000+ frame / 100+ video set with YOLO, pose and VLM labels is sold commercially. A user project flags the sim-to-real gap. — [Kaggle](https://www.kaggle.com/datasets/simuletic/cctv-shoplifting-detection-dataset-yolo-and-vlm); [Simuletic blog](https://simuletic.com/blog/cctv-shoplifting-dataset); [Simuletic product page](https://simuletic.com/datasets/cctv-shoplifting-detection-dataset); [GitHub hrshimpi](https://github.com/hrshimpi/cctv-shoplifting-detection)
- Roboflow Universe hosts community shoplifting image sets (e.g. "hifsasa/shoplifting"); size and licence not retrieved. — [Roboflow Universe](https://universe.roboflow.com/hifsasa/shoplifting-fd3jc)
- Paza's author calls for a public retail-theft benchmark, i.e. none is standard. — [arXiv 2604.14846](https://arxiv.org/pdf/2604.14846)

### Inferences
- Paza's "DCSASS" description matches the Mendeley Shoplifting 2022 set in resolution, frame rate, "synthesized" wording and class structure; the clip count differs (169 vs 182), possibly after cleaning. The paper may be using a different name for, or a subset of, the same data. Unconfirmed.
- For a solo builder, the usable recipe is: public sets for smoke tests only, then collect and label your own store's triggered clips, since staged-to-real transfer is demonstrably poor.

### Gaps
- I could not retrieve the Kaggle DCSASS page; its true size, class list, origin and licence are unverified. (From background knowledge, not verified here: the Kaggle DCSASS set is usually described as a UCF-Crime-derived multi-class clip collection, which would conflict with Paza's description.)
- UCF-Crime licence terms and exact Shoplifting video count not retrieved. MSAD details not retrieved.
- Licence for PoseLift / RetailS data (as opposed to code) not confirmed.

## 4. What are the known failure modes?

### Takeaway
The documented failures are low recall on subtle concealment, collapse from staged to real incidents, pose breakdown under occlusion and low-detail footage, false alarms on ordinary hand-to-body motions, and VLMs that default to "normal". Demographic fairness is asserted or recommended in these papers but not measured anywhere I found.

### Cited Findings
- Staged-to-real gap: best pose model 87.24 AUC-ROC staged vs 63.22 real; AUC-PR 86.60 vs 38.44 (RetailS). — [arXiv 2603.04723](https://arxiv.org/html/2603.04723)
- Occlusion / pose failure: pose pipeline at chance (AUC-ROC 0.509) on low-detail Shoplifting2022 footage; authors point to body occlusion and pose-estimation errors. RetailS authors list 2D keypoint tracking and occlusion noise as a limitation. — [arXiv 2612.05594](https://arxiv.org/html/2612.05594); [arXiv 2603.04723](https://arxiv.org/html/2603.04723)
- Subtle, short motions: "bag (standing)" concealment has the weakest AUC-PR in RetailS, attributed to false alarms from subtle short motions. PoseLift shows walking and phone use flagged as shoplifting. — [arXiv 2603.04723](https://arxiv.org/html/2603.04723); [arXiv 2501.06591](https://arxiv.org/html/2501.06591v1)
- Camera dependence: TSGAD overfits to single camera views; real incidents concentrate in 3 of 6 cameras and are skewed toward certain concealment types. — [arXiv 2603.04723](https://arxiv.org/html/2603.04723)
- Threshold drift: adaptive thresholds made false-positive rates fluctuate. Video-level FPR ranged 0% to 21.4% across datasets at one fixed threshold. — [arXiv 2603.04723](https://arxiv.org/html/2603.04723); [arXiv 2612.05594](https://arxiv.org/html/2612.05594)
- VLM conservative bias: zero-shot recall of 1-8% at 94-100% precision without class hints. — [arXiv 2603.04727v2](https://arxiv.org/html/2603.04727v2)
- Sparse sampling misses the act: Paza attributes 35 of 86 missed thefts to 5-frame sampling. — [arXiv 2604.14846](https://arxiv.org/html/2604.14846)
- Hard-decision scoring loses ranking: Yes/No answers give Shoplifting AUROC 56.15 on UCF-Crime vs 83.29 using token probabilities; even then Shoplifting AP is 4.81, meaning mostly false alarms at frame level. — [arXiv 2608.21244](https://arxiv.org/html/2608.21244)
- VLM hallucination is named as a risk with no live false-positive measurement. Pre-filters miss concealment that produces no dwell / hand-to-body signal. — [arXiv 2604.14846](https://arxiv.org/html/2604.14846)
- Cross-dataset transfer of VLM-based detectors can fall below chance (Vanguard ShanghaiTech frame-level AUC 0.4732). — [arXiv 2605.02912](https://arxiv.org/html/2605.02912)
- Fairness: Paza recommends bias audits (pose accuracy across body types and clothing) but performs none; PoseLift claims pose data addresses privacy and bias but does not measure bias; Vanguard notes inherited teacher-model bias. — [arXiv 2604.14846](https://arxiv.org/html/2604.14846); [arXiv 2501.06591](https://arxiv.org/html/2501.06591v1); [arXiv 2605.02912](https://arxiv.org/html/2605.02912)
- Regulatory precedent (face recognition, not behaviour analytics): the US FTC barred Rite Aid from facial-recognition surveillance for five years after its 2012-2020 system wrongly flagged shoppers, with higher false-positive rates in stores in predominantly Black and Asian communities. — [Computerworld](https://www.computerworld.com/article/1611383/rite-aid-hit-with-a-five-year-freeze-on-facial-recognition.html)
- Automation bias: Sainsbury's paused a facial-recognition trial after a shopper was wrongly ejected, blaming human error in acting on the alert. — [TechRepublic](https://www.techrepublic.com/article/news-sainsburys-facial-recognition-human-error-emea-uk/); [Biometric Update, Nov 2025](https://www.biometricupdate.com/202511/human-error-blamed-for-false-accusation-at-retailer-using-facial-recognition)

### Inferences
- With real-incident AUC-PR in the 30s and base rates far below test-set prevalence, alerts must be treated as "review this clip", never as an accusation; the 2612.05594 authors say the same.
- Crowding is not measured directly in any of these papers; the staged sets are mostly single-actor, so crowded-aisle performance is unknown and probably worse (tracking ID switches break per-person buffers).
- A VLM reviewer sees people's appearance, so demographic bias is possible in a way it is not for pose-only models; nobody has published a measurement for shoplifting.

### Gaps
- No study found on adversarial behaviour (shielding with the body, accomplices, booster bags, deliberate camera avoidance) against these systems.
- No demographic fairness audit of any shoplifting-detection model or VLM found.
- No quantified VLM hallucination rate on retail footage found.
- No controlled study of camera angle, resolution or lighting.

## 5. What open-source building blocks exist, and how do they run on edge devices such as Jetson Orin Nano?

### Takeaway
Detection, tracking and pose are solved commodity parts that run far above real time on an Orin Nano Super (vendor-reported 4.6-17 ms per frame for YOLO26 n-l with TensorRT). The VLM stage is the part that does not fit on that device in any supported configuration; NVIDIA's VSS blueprint targets far larger hardware.

### Cited Findings
- YOLO26 on Jetson Orin Nano Super, TensorRT FP16, 640 px, COCO128, Ultralytics 8.4.33, inference only: YOLO26n 4.57 ms, s 7.17 ms, m 13.59 ms, l 17.42 ms. Vendor-published; excludes pre/post-processing. — [Ultralytics blog](https://www.ultralytics.com/ja/blog/jetson-vs-raspberry-pi-5) (via search summary; docs.ultralytics.com was blocked)
- Ultralytics' Jetson guide benchmarks YOLO11 TensorRT precision modes on Jetson Orin NX 16GB, not the Orin Nano Super; a DeepStream guide for Jetson also exists. — [Ultralytics Jetson guide](https://docs.ultralytics.com/guides/nvidia-jetson) ; [DeepStream guide](https://docs.ultralytics.com/guides/deepstream-nvidia-jetson) (search summaries only)
- YOLO26 architecture and benchmarking paper. — [arXiv 2509.25164](https://arxiv.org/html/2509.25164v2) (not read)
- Reference stack with reported desktop speed: YOLO11s 640x640 at "30+ FPS" on RTX 3070 (COCO mAP50-95 46.7), ByteTrack (MOTA 80.3 on MOT17), YOLO11n-Pose. — [arXiv 2604.14846](https://arxiv.org/html/2604.14846)
- YOLO11x-pose keypoints fed to STG-NF is the pose pipeline used in the ECCV 2026 workshop paper. — [arXiv 2612.05594](https://arxiv.org/html/2612.05594)
- NVIDIA VSS (Video Search and Summarization) blueprint: validated on H100, GB300, RTX PRO 6000 Blackwell, L40S, DGX Spark, IGX Thor, AGX Thor. VSS 3.3.0 prerequisites list JetPack 7.2.2 for Jetson AGX Orin and Orin NX with a 128 GB RAM / 1 TB SSD baseline. Orin Nano is not listed. VLMs across versions: Cosmos Reason 7B (VSS 2.4), cosmos-reason2-8b (3.0), "Cosmos3 Nano Reasoner" with Nemotron LLM (3.3.0 warehouse docs). — [VSS prerequisites](https://docs.nvidia.com/vss/3.3.0/getting-started/prerequisites); [VSS Cosmos Reasoner](https://docs.nvidia.com/vss/latest/warehouse-docs/CR.html); [VSS 2.4.1 model details](https://docs.nvidia.com/vss/2.4.1/content/model_detail.html) (search summaries)
- Cosmos Reason 2B can be run with vLLM on Jetson AGX Orin and Orin Nano Super outside VSS: about 5 GB FP8 weights, NVMe required, "aggressive memory optimization" needed on the Nano. — [Hugging Face / NVIDIA blog](https://huggingface.co/blog/nvidia/cosmos-on-jetson)
- Frigate NVR (open source), from v0.17.0: GenAI "review summaries" send frames of a review item to a configured provider and classify it as dangerous, suspicious or normal; `additional_concerns` lets you list specific activity to flag; uses low-resolution preview frames by default, optionally recordings; supports local Ollama and cloud providers; per-camera MQTT toggle; CPU-only GenAI discouraged. — [Frigate docs](https://docs.frigate.video/configuration/genai/genai_review); [Frigate GenAI config](https://docs.frigate.video/configuration/genai/genai_config); [v0.17.0 release](https://github.com/blakeblackshear/frigate/releases/tag/v0.17.0) (search summaries; host blocked)
- GitHub repos: TeCSAR-UNCC/PoseLift and TeCSAR-UNCC/RetailS (pose data + baselines); xHaileab/Paza-AI (announced); hrshimpi/cctv-shoplifting-detection (OpenCV/SSIM motion vs fine-tuned YOLOv8 + VLM captioning on the Simuletic sample, one Colab notebook); Sukanth19/intelligent-shoplifitng-detection (course project). — [arXiv 2501.06591](https://arxiv.org/html/2501.06591v1); [arXiv 2603.04723](https://arxiv.org/html/2603.04723); [GitHub hrshimpi](https://github.com/hrshimpi/cctv-shoplifting-detection); [GitHub Sukanth19](https://github.com/Sukanth19/intelligent-shoplifitng-detection)
- Edge retraining is feasible for pose models: 2-7 minutes per update (STG-NF, SPARTA), though measured on A6000-class hardware. — [arXiv 2603.04723](https://arxiv.org/html/2603.04723)

### Inferences
- Derived from the vendor latencies: YOLO26s at 7.17 ms is a ceiling of about 140 inferences/s on Orin Nano Super, so detect + pose for 4 cameras at 10 FPS (about 80 inferences/s combined) is plausible on one device before decode and tracking overhead. Not measured end to end by any source here.
- The practical architecture for a small team is edge (or a used desktop GPU) for detect / track / pose / buffering, and a cloud VLM for the second stage; a local 2B VLM on the Nano would compete for the same 8 GB memory.
- Frigate already implements "detect, then ask a VLM whether the clip is suspicious" and is the fastest route to a working prototype, but it has no pose-based concealment pre-filter and no published accuracy for theft.

### Gaps
- No measured YOLO11 or pose-model latency on Orin Nano Super retrieved; no measured multi-stream throughput with tracking.
- RTMPose, BoT-SORT and Roboflow Workflows: no retail-theft-specific benchmarks or edge numbers retrieved in this search.
- Whether Frigate's provider list includes Anthropic/Claude natively, and how many frames it sends, could not be confirmed (docs host blocked).
- Ultralytics licensing (AGPL-3.0 vs enterprise licence) matters for a commercial product and was not verified here.

## 6. How many frames, what resolution and what prompting strategy work best for VLM concealment detection, and what does it cost in tokens?

### Takeaway
There is no controlled frame-count or resolution ablation for concealment. The evidence supports: person-cropped multi-frame input (5-8 frames), a medium-length prompt that names the specific concealment behaviours, and a graded confidence output instead of a bare yes/no. With Claude's published image-token formula, a 5-crop review costs on the order of $0.0003 (Haiku 5.5) to $0.01 (Opus 5.5) per call, so the VLM bill is small next to hardware and labour.

### Cited Findings
- Paza: 5 evenly spaced frames from a 5 s per-person buffer, person crops with 20% padding, frame-index labels, behaviour list in the prompt, three-level verdict with confidence bands. Result: precision 89.5%, recall 59.3%; author blames the 5-frame sparsity for misses. — [arXiv 2604.14846](https://arxiv.org/html/2604.14846)
- Paza's measured API cost: $0.99 for 169 five-frame calls to Qwen3.6-Plus via OpenRouter. — [arXiv 2604.14846](https://arxiv.org/html/2604.14846)
- Class-aware prompting roughly quadruples to sextuples recall with a precision cost of about 5-10 points (e.g. recall 6.81% to 38.12%, precision 84.62% to 77.97%). Medium prompts often beat long prompts. — [arXiv 2603.04727v2](https://arxiv.org/html/2603.04727v2)
- Clip length 1 s to 3 s helped on one dataset (up to +0.17 F1) and not the other; higher resolution did not help across datasets. — [arXiv 2603.04727v2](https://arxiv.org/html/2603.04727v2)
- Probability-weighted scoring beats decoded Yes/No in 112 of 112 comparisons (UCF-Crime Shoplifting AUROC 56.15 to 83.29). Finer answer scales help little because models use few distinct values; averaging up to 256 sampled answers still did not match token probabilities. Protocol used 8 frames per segment; MiniCPM received them as a 4x2 contact sheet. — [arXiv 2608.21244](https://arxiv.org/html/2608.21244)
- Claude image tokens: each image costs ceil(width/28) x ceil(height/28) visual tokens. Standard-tier models cap at 1,568 px long edge / 1,568 tokens; Claude 4.7 and later cap at 2,576 px / 4,784 tokens. Examples: 200x200 = 64 tokens; 1000x1000 = 1,296; 1920x1080 = 1,560 (standard) or 2,691 (high-res tier). — [Claude vision docs](https://platform.claude.com/docs/en/build-with-claude/vision)
- Claude limits and guidance: up to 100 images per request on 200k-context models, 600 on others; more than 20 images triggers a stricter per-image dimension limit; images before text works best; downsample to control cost; heavy JPEG compression can hurt. — [Claude vision docs](https://platform.claude.com/docs/en/build-with-claude/vision)
- Claude prices per million tokens (input / output) as listed: Haiku 5.5 $0.10 / $0.50 (prompts up to 100k tokens); Haiku 4.5 $1 / $5; Sonnet 5.5 and Sonnet 5 $2 / $10; Opus 5.5 $4 / $20; Fable 5.2 $8 / $40. Batch API is 50% off; cache reads 0.1x base input on most models. — [Claude pricing docs](https://platform.claude.com/docs/en/about-claude/pricing)

### Inferences
- Token cost per review call (my arithmetic from the formula and prices above; assumes about 500 text prompt tokens and 200 output tokens):
  - 5 crops at 448x448: 16x16 = 256 tokens each, 1,280 image tokens, about 1,780 input. Haiku 5.5 about $0.0003; Sonnet 5.5 about $0.0056; Opus 5.5 about $0.011.
  - 8 crops at 448x448: 2,048 image tokens. Haiku 5.5 about $0.0004; Sonnet 5.5 about $0.0071; Opus 5.5 about $0.014.
  - 8 full frames at 1000x1000: 10,368 image tokens. Haiku 5.5 about $0.0012; Sonnet 5.5 about $0.024; Opus 5.5 about $0.047.
- Monthly VLM cost at Paza's projected 3,600-21,600 calls/store/month with 5 crops: Haiku 5.5 about $1-6; Sonnet 5.5 about $20-120; Opus 5.5 about $40-240. Paza's $20-60 VLM line is therefore reachable with a mid-tier Claude model only at the low end of call volume, and easily with the smallest model. Accuracy of each Claude tier on this task is unmeasured.
- A two-tier cascade (cheap model on every trigger, stronger model only on "uncertain / suspicious") is a natural cost control; no paper tests it.
- Because cloud APIs generally do not expose token log-probabilities for the answer, the practical substitute for probability scoring is to request a numeric confidence and calibrate the alert threshold on your own labelled clips. The 2608.21244 result warns this is weaker than true probabilities.
- Person crops raise pixels-on-hands per token versus full frames; adding one wide context frame may help with shelf/basket context. Untested.
- Since 5 frames over 5 s can skip the half-second in which an item disappears, sampling denser around the pre-filter trigger moment (rather than uniformly) is a reasonable untested improvement.

### Gaps
- No published ablation of frame count, crop vs full frame, contact sheet vs sequence, or resolution for concealment detection.
- No published accuracy, latency or cost measurement for any Claude model on shoplifting clips.
- Real per-store trigger volume from a live deployment is not published; Paza's 10-60 calls/hour is an estimate.
- End-to-end latency for a cloud VLM second stage in a live store is unmeasured (only Paza's 64 s/clip via a shared router and the 20 s pose-pipeline latency in RetailS).
