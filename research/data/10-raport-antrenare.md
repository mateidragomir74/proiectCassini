# Risk score: training report

## Summary (generated from the numbers below; saved model, main threshold)

Of the 25 vessels sanctioned in 2026 that we could score (out of 85 listed; of the other 60, 57 have no Black Sea activity in GFW in the 180 days before listing, 1 was not found in GFW, 2 are not of an allowed vessel type or have no valid IMO), 8 were above the alert threshold (score 90) on the day before listing and had been above it continuously for a median of 16 weeks; at the same threshold 8 of the 119 comparison vessels were also flagged.

Caveat on the weeks: the flagged comparison vessels have a sustained median lead of 16 weeks too, the score changes slowly (identity inputs are lifetime counts; see 'Score dynamics'), and the lead is capped at 26 weeks by the evaluation. Quote the counts (positives vs comparison vessels above the threshold), not the weeks.

## Funnel

| stage | positives | controls |
|---|---|---|
| list: listed | 690 | |
| list: valid_imo | 690 | |
| list: found_in_gfw | 687 | |
| list: type_allowed | 682 | |
| stored (files, incl. not-found stubs) | 685 | 1125 |
| found_in_gfw | 682 | 1125 |
| in_region | 225 | 1079 |
| enough_data | 225 | 1079 |
| insufficient_data | 0 | 0 |
| train | 200 | 960 |
| test | 25 | 119 |

'list: type_allowed' counts listed vessels found in GFW with an allowed type; 'stored' counts every vessel file, including listed vessels not found in GFW (not_found stubs, no type), so stored = type_allowed + not found.

Insufficient data ("date insuficiente", excluded, not scored): 0. Limit: ais_days is an upper bound (union of identity transmission ranges), so this gate almost never fires.

## Class x GFW vessel type (scored rows; type in the cutoff year)

| side | class | CARGO | OTHER_NON_FISHING |
|---|---|---|---|
| train | positive | 23 | 177 |
| train | control | 685 | 275 |
| test | positive | 6 | 19 |
| test | control | 82 | 37 |

Test packages, listed vessels: {"listed": 85, "source": "sanctions CSV, first listing in a test package", "stored": 83, "not_found_in_gfw": 1, "no_black_sea_event_in_window": 57, "insufficient_ais": 0, "scored": 25, "not_stored_invalid_imo_or_type": 2}

## Cohorts (package: cutoff = first publication date)

14th: 2024-06-24, 15th: 2024-12-16, 16th: 2025-02-24, 17th: 2025-05-20, 18th: 2025-07-19, 19th: 2025-10-23, unnumbered (Dec 2025): 2025-12-18, 20th: 2026-04-23, 21st: 2026-07-23

## Split

split date 2026-01-01; train cohorts 14th, 15th, 16th, 17th, 18th, 19th, unnumbered (Dec 2025); test cohorts 20th, 21st

## Model inputs (saved model)

feature set: no_region_volume; excluded: -

used: share_port_visits_ru, gaps_world_per30, gap_hours_world_per30, loitering_world_per30, loitering_hours_world_per30, port_visits_ru_world_per30, n_identities, n_flags, n_names

dropped (zero variance on train rows): gaps_per30, gap_hours_per30, gaps_intentional_per30, max_gap_hours

Why this set is the default: the comparison vessels were picked from vessels present in the Black Sea box in 4 sampled 7-day periods, so they are frequent Black Sea visitors by construction, while positives only need >= 1 in-region event. The in-region volume inputs (loitering_per30, loitering_hours_per30, port_visits_per30, port_visits_ru_per30) measure exactly that and are dropped. Caveat: the worldwide rates also include the in-region events, so the distortion is reduced, not removed.

## No-future scan of the stored dataset

101731 events of 1810 vessels checked; 0 end after the vessel's cutoff instant; 0 start before the fetch start.

## Metrics, saved model (PR-AUC, expected precision/recall@k; precision is a lower bound: never-listed is not proven clean)

precision/recall@k are the exact expected values under random order within tied scores; PR-AUC (sklearn AP) steps once per distinct score. Neither depends on row order.

- test / model: n=144, positives=25, PR-AUC=0.346 (0.202-0.558), prevalence=0.174
  - k=10: precision=0.500, recall=0.200
  - k=25: precision=0.320, recall=0.320
  - k=50: precision=0.240, recall=0.480
- test / baseline: n=144, positives=25, PR-AUC=0.174 (0.118-0.236), prevalence=0.174
  - k=10: precision=0.141, recall=0.056
  - k=25: precision=0.162, recall=0.162
  - k=50: precision=0.169, recall=0.338
- train_reference / model: n=1160, positives=200, PR-AUC=0.581, prevalence=0.172
  - k=10: precision=0.900, recall=0.045
  - k=25: precision=0.920, recall=0.115
  - k=50: precision=0.820, recall=0.205
  - k=200: precision=0.530, recall=0.530
- train_reference / baseline: n=1160, positives=200, PR-AUC=0.171, prevalence=0.172
  - k=10: precision=0.038, recall=0.002
  - k=25: precision=0.072, recall=0.009
  - k=50: precision=0.120, recall=0.030
  - k=200: precision=0.161, recall=0.161

## Feature-set comparison (same split, C, window, thresholds)

`all` is affected by the control selection (in-region volume inputs). Early-warning columns: main threshold, test positives vs test controls.

| set | inputs | test PR-AUC (95% CI) | P@10 | R@10 | P@25 | R@25 | pos above at cutoff | ctl above at cutoff | pos ever above | ctl ever above | train ctl >= thr |
|---|---|---|---|---|---|---|---|---|---|---|---|
| all | 13 | 0.435 (0.253-0.618) | 0.500 | 0.200 | 0.400 | 0.400 | 9/25 | 9/119 | 16/25 | 25/119 | 0.100 |
| no_region_volume (saved) | 9 | 0.346 (0.202-0.558) | 0.500 | 0.200 | 0.320 | 0.320 | 8/25 | 8/119 | 12/25 | 17/119 | 0.100 |
| identity_only | 3 | 0.298 (0.183-0.474) | 0.500 | 0.200 | 0.329 | 0.329 | 8/25 | 16/119 | 8/25 | 16/119 | 0.097 |
| world_only | 5 | 0.205 (0.126-0.360) | 0.100 | 0.040 | 0.200 | 0.200 | 3/25 | 13/119 | 6/25 | 30/119 | 0.100 |

Coefficients per set (standardised log1p inputs):

- all: loitering_per30 +0.16, loitering_hours_per30 -0.44, port_visits_per30 -0.87, port_visits_ru_per30 -0.94, share_port_visits_ru +0.49, gaps_world_per30 -0.74, gap_hours_world_per30 +0.48, loitering_world_per30 +0.19, loitering_hours_world_per30 +0.46, port_visits_ru_world_per30 +2.03, n_identities -0.33, n_flags +0.88, n_names +0.51
- no_region_volume: share_port_visits_ru +0.53, gaps_world_per30 -0.55, gap_hours_world_per30 +0.34, loitering_world_per30 +0.11, loitering_hours_world_per30 +0.46, port_visits_ru_world_per30 +0.47, n_identities -0.38, n_flags +0.94, n_names +0.44
- identity_only: n_identities -0.31, n_flags +0.78, n_names +0.42
- world_only: gaps_world_per30 -0.49, gap_hours_world_per30 +0.19, loitering_world_per30 +0.14, loitering_hours_world_per30 +0.71, port_visits_ru_world_per30 +0.61

Per-cohort test PR-AUC per set:

- all: 20th: 0.579 (0.310-0.817) (n=77, pos=13, prevalence 0.169); 21st: 0.266 (0.130-0.528) (n=67, pos=12, prevalence 0.179)
- no_region_volume: 20th: 0.427 (0.215-0.737) (n=77, pos=13, prevalence 0.169); 21st: 0.276 (0.110-0.494) (n=67, pos=12, prevalence 0.179)
- identity_only: 20th: 0.376 (0.185-0.655) (n=77, pos=13, prevalence 0.169); 21st: 0.211 (0.111-0.400) (n=67, pos=12, prevalence 0.179)
- world_only: 20th: 0.296 (0.132-0.526) (n=77, pos=13, prevalence 0.169); 21st: 0.167 (0.094-0.301) (n=67, pos=12, prevalence 0.179)

## Early warning (saved model; thresholds frozen before looking at test)

Checked as-of dates: every week from the cutoff back to 26 weeks before it (27 dates). Controls are scored at their cohort cutoff minus the same offsets. 'first above' = earliest checked date at which the vessel is above the threshold; 'sustained' = earliest checked date from which it stays above at every later checked date up to the cutoff (needs above at cutoff). A lead of w weeks means between w and w+1 weeks; a lead at the largest offset is censored ('>= 26'). A week where the vessel cannot be scored counts as not above and breaks a sustained streak (positives and controls alike). The pitch uses the sustained definition at the main threshold (90, declared before the test set was scored); 80 and 95 are shown so the choice of 90 can be checked.

### model

| threshold | positives above at cutoff | controls above at cutoff | positives ever above (26 w) | controls ever above (26 w) | positives sustained lead, weeks: median (q1-q3) | controls sustained median |
|---|---|---|---|---|---|---|
| 80 | 11/25 | 22/119 | 16/25 | 31/119 | 18 (9-23.5), n=11, censored=2 | 20 |
| 90 | 8/25 | 8/119 | 12/25 | 17/119 | 16 (11.5-23.75), n=8, censored=2 | 16 |
| 95 | 7/25 | 5/119 | 10/25 | 12/119 | 11 (5-17.5), n=7, censored=1 | 14 |

Sustained lead brackets (positives, main threshold): {'[6, 7)': 1, '[10, 11)': 1, '[12, 13)': 1, '[15, 16)': 1, '[17, 18)': 1, '[23, 24)': 1, '>= 26': 2}
First-above brackets (positives, main threshold): {'[6, 7)': 1, '[12, 13)': 1, '[15, 16)': 2, '[17, 18)': 2, '[23, 24)': 1, '>= 26': 5}
First-above brackets (controls, main threshold): {'[3, 4)': 1, '[10, 11)': 1, '[11, 12)': 1, '[15, 16)': 1, '[17, 18)': 1, '[18, 19)': 1, '[20, 21)': 2, '[25, 26)': 2, '>= 26': 7}

### baseline

| threshold | positives above at cutoff | controls above at cutoff | positives ever above (26 w) | controls ever above (26 w) | positives sustained lead, weeks: median (q1-q3) | controls sustained median |
|---|---|---|---|---|---|---|
| 80 | 0/25 | 2/119 | 1/25 | 4/119 | n/a (n/a-n/a), n=0, censored=0 | 15 |
| 90 | 0/25 | 2/119 | 1/25 | 4/119 | n/a (n/a-n/a), n=0, censored=0 | 15 |
| 95 | 0/25 | 2/119 | 1/25 | 4/119 | n/a (n/a-n/a), n=0, censored=0 | 15 |

Sustained lead brackets (positives, main threshold): {}
First-above brackets (positives, main threshold): {'>= 26': 1}
First-above brackets (controls, main threshold): {'[4, 5)': 1, '>= 26': 3}

## Per-cohort test metrics (saved model)

- 20th: model PR-AUC 0.427 (0.215-0.737), baseline 0.169, n=77, positives=13, prevalence 0.169
- 21st: model PR-AUC 0.276 (0.110-0.494), baseline 0.179, n=67, positives=12, prevalence 0.179

## Sensitivity: only GFW type OTHER_NON_FISHING (both classes, filtered before the split; not the saved model)

| run | train n (positives) | test n | test positives | prevalence | test PR-AUC (95% CI) | baseline PR-AUC | pos above 90 at cutoff | ctl above 90 at cutoff | permutation p |
|---|---|---|---|---|---|---|---|---|---|
| saved model (all allowed types) | 1160 (200) | 144 | 25 | 0.174 | 0.346 (0.202-0.558) | 0.174 | 8/25 | 8/119 | 0.0149 |
| only OTHER_NON_FISHING (sens_onf/) | 452 (177) | 56 | 19 | 0.339 | 0.747 (0.557-0.891) | 0.339 | 9/19 | 1/37 | 0.0050 |

Same feature set, C, window, split and threshold rule; the restricted run's score is calibrated on its own train controls. Judge its PR-AUC against its own prevalence.

## Score dynamics of the flagged test vessels (saved model, threshold 90)

n_identities, n_flags and n_names are lifetime counts up to the as-of date (identities first seen on or before it), not 180-day window counts.

| class | flagged at cutoff | scoreable 26 w before | median abs score change (26 w before -> cutoff) | max | identity inputs unchanged (26 w before vs cutoff) | identity share of above-average decision: median (min-max), n | flagged by GFW type |
|---|---|---|---|---|---|---|---|
| positives | 8 | 5 | 15.9 | 42.7 | 3/8 | 0.63 (0.40-0.84), n=8 | CARGO 1, OTHER_NON_FISHING 7 |
| controls | 8 | 7 | 4.7 | 22.9 | 7/8 | 0.67 (0.02-0.92), n=8 | CARGO 7, OTHER_NON_FISHING 1 |

Share = sum of coef*z over the identity inputs / sum of coef*z over all inputs, at the cutoff; only vessels with a positive total. The lead in weeks is capped at 26 by the evaluation design.

## Permutation test (saved model)

train labels shuffled within each train cohort, model refitted, test PR-AUC recorded; 200 permutations. Real test PR-AUC 0.346; permuted mean 0.201, 95th percentile 0.318, max 0.380; 2 permutations >= real; p = 0.0149.

## Train rows per class: median / mean of every raw feature and input

Shows the selection effect of the control sampling (controls are frequent Black Sea visitors by construction).

| feature | positives (n=200) median | mean | controls (n=960) median | mean |
|---|---|---|---|---|
| raw:n_gaps | 0.00 | 0.00 | 0.00 | 0.00 |
| raw:gap_hours | 0.00 | 0.00 | 0.00 | 0.00 |
| raw:n_gaps_intentional | 0.00 | 0.00 | 0.00 | 0.00 |
| raw:max_gap_hours | 0.00 | 0.00 | 0.00 | 0.00 |
| raw:n_loitering | 1.00 | 3.75 | 0.00 | 2.15 |
| raw:loitering_hours | 1.67 | 78.88 | 0.00 | 39.75 |
| raw:n_encounters | 0.00 | 0.00 | 0.00 | 0.00 |
| raw:n_port_visits | 4.00 | 7.42 | 7.00 | 11.43 |
| raw:n_port_visits_ru | 2.00 | 4.62 | 0.00 | 4.17 |
| raw:share_port_visits_ru | 0.50 | 0.49 | 0.00 | 0.27 |
| raw:n_gaps_world | 0.00 | 0.01 | 0.00 | 0.03 |
| raw:gap_hours_world | 0.00 | 0.82 | 0.00 | 1.64 |
| raw:n_loitering_world | 5.50 | 10.04 | 1.00 | 4.35 |
| raw:loitering_hours_world | 88.89 | 221.72 | 5.23 | 72.25 |
| raw:n_port_visits_world | 15.00 | 16.34 | 23.00 | 25.56 |
| raw:n_port_visits_ru_world | 4.00 | 6.10 | 0.00 | 4.77 |
| raw:n_identities | 4.00 | 3.60 | 2.00 | 2.49 |
| raw:n_flags | 3.00 | 3.30 | 2.00 | 2.20 |
| raw:n_names | 3.00 | 2.71 | 2.00 | 1.89 |
| inputs:gaps_per30 | 0.00 | 0.00 | 0.00 | 0.00 |
| inputs:gap_hours_per30 | 0.00 | 0.00 | 0.00 | 0.00 |
| inputs:gaps_intentional_per30 | 0.00 | 0.00 | 0.00 | 0.00 |
| inputs:max_gap_hours | 0.00 | 0.00 | 0.00 | 0.00 |
| inputs:loitering_per30 | 0.17 | 0.63 | 0.00 | 0.36 |
| inputs:loitering_hours_per30 | 0.28 | 13.25 | 0.00 | 6.63 |
| inputs:port_visits_per30 | 0.67 | 1.26 | 1.22 | 1.92 |
| inputs:port_visits_ru_per30 | 0.33 | 0.78 | 0.00 | 0.70 |
| inputs:share_port_visits_ru | 0.50 | 0.49 | 0.00 | 0.27 |
| inputs:gaps_world_per30 | 0.00 | 0.00 | 0.00 | 0.01 |
| inputs:gap_hours_world_per30 | 0.00 | 0.14 | 0.00 | 0.27 |
| inputs:loitering_world_per30 | 0.92 | 1.70 | 0.17 | 0.73 |
| inputs:loitering_hours_world_per30 | 14.82 | 37.39 | 0.87 | 12.07 |
| inputs:port_visits_ru_world_per30 | 0.67 | 1.03 | 0.00 | 0.80 |
| inputs:n_identities | 4.00 | 3.60 | 2.00 | 2.49 |
| inputs:n_flags | 3.00 | 3.30 | 2.00 | 2.20 |
| inputs:n_names | 3.00 | 2.71 | 2.00 | 1.89 |

Boosting comparison (train-time validation only): {'val_ap_logistic': 0.5605264933411772, 'val_ap_boosting': 0.5426383006698026, 'margin': 0.05, 'boosting_wins_clearly': False, 'saved_model': 'logistic', 'n_val': 290}

## Leak smoke check

Active: stop if test PR-AUC > 0.95 or one feature alone has AUC > 0.98, or a stored event ends after its cutoff. Warnings: 0.


## Parameters

```
{
 "window_days": 180,
 "min_ais_days": 30,
 "C": 1.0,
 "threshold_score": 90.0,
 "extra_thresholds": [
  80.0,
  95.0
 ],
 "ks": [
  10,
  25,
  50
 ],
 "seed": 0,
 "n_boot": 1000,
 "n_perm": 200,
 "offsets_weeks": [
  0,
  1,
  2,
  3,
  4,
  5,
  6,
  7,
  8,
  9,
  10,
  11,
  12,
  13,
  14,
  15,
  16,
  17,
  18,
  19,
  20,
  21,
  22,
  23,
  24,
  25,
  26
 ],
 "region_bbox": [
  27.0,
  40.9,
  42.0,
  47.4
 ],
 "feature_sets": {
  "all": [
   "gaps_per30",
   "gap_hours_per30",
   "gaps_intentional_per30",
   "max_gap_hours",
   "loitering_per30",
   "loitering_hours_per30",
   "port_visits_per30",
   "port_visits_ru_per30",
   "share_port_visits_ru",
   "gaps_world_per30",
   "gap_hours_world_per30",
   "loitering_world_per30",
   "loitering_hours_world_per30",
   "port_visits_ru_world_per30",
   "n_identities",
   "n_flags",
   "n_names"
  ],
  "no_region_volume": [
   "gaps_per30",
   "gap_hours_per30",
   "gaps_intentional_per30",
   "max_gap_hours",
   "share_port_visits_ru",
   "gaps_world_per30",
   "gap_hours_world_per30",
   "loitering_world_per30",
   "loitering_hours_world_per30",
   "port_visits_ru_world_per30",
   "n_identities",
   "n_flags",
   "n_names"
  ],
  "identity_only": [
   "n_identities",
   "n_flags",
   "n_names"
  ],
  "world_only": [
   "gaps_world_per30",
   "gap_hours_world_per30",
   "loitering_world_per30",
   "loitering_hours_world_per30",
   "port_visits_ru_world_per30"
  ]
 },
 "dataset_params": {
  "allowed_types": [
   "CARGO",
   "OTHER_NON_FISHING"
  ],
  "type_coverage": 0.9,
  "controls_per_positive": 5,
  "window_days": 180,
  "lookback_weeks": 26,
  "seed": 0,
  "kinds": [
   "gap",
   "loitering",
   "port_visit"
  ],
  "n_periods": 4,
  "period_days": 7,
  "bbox": [
   27.0,
   40.9,
   42.0,
   47.4
  ],
  "max_requests": 15000
 }
}
```

Radar features: not included (radar_passes = 0).

Powered by Global Fishing Watch
(GFW data: CC BY-NC 4.0, non-commercial use.)
