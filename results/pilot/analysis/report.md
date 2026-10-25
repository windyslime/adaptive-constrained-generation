# Experiment outcome analysis

Raw sample metrics are preserved; no composite score is used.

| task_id | model_id | condition_id | hard_rule_adherence_rate | common_total_score | multi_round_stability | forbidden_error_rate | fact_overreach_rate | key_field_missing_rate | rework_count | token_count | response_time_ms | check_time_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B01 | model_a | C1 | 1.0 |  | 0.0 | 0.0 |  |  |  | 3499.0 | 8580.0 |  |
| B01 | model_a | C2 | 1.0 |  | 0.0 | 0.0 |  |  |  | 4124.0 | 7147.0 |  |
| B01 | model_a | C3 | 1.0 |  | 0.0 | 0.0 |  |  |  | 4250.0 | 13417.0 |  |
| B01 | model_a | C4 | 1.0 |  |  | 0.0 |  |  |  | 5662.0 | 14037.0 |  |
| B01 | model_b | C1 | 0.8 |  | -1.0 | 0.0 |  |  |  | 6738.0 | 43530.0 |  |
| B01 | model_b | C2 | 0.8 |  | 0.0 | 0.0 |  |  |  | 5934.0 | 31069.0 |  |
| B01 | model_b | C3 | 1.0 |  | 0.0 | 0.0 |  |  |  | 6601.0 | 41344.0 |  |
| B01 | model_b | C4 | 1.0 |  |  | 0.0 |  |  |  | 5950.0 | 25430.0 |  |
| S03 | model_a | C1 | 1.0 |  | 0.0 | 0.0 |  |  |  | 453508.0 | 60883.0 |  |
| S03 | model_a | C2 | 0.0 |  | 0.0 |  |  | 1.0 |  | 564335.0 | 53632.0 |  |
| S03 | model_a | C3 | 1.0 |  | 0.0 | 0.0 |  | 0.0 |  | 445470.0 | 46984.0 |  |
| S03 | model_a | C4 | 0.5454545454545454 |  | -1.0 | 0.0 |  | 1.0 |  | 571615.0 | 50552.0 |  |
| S03 | model_b | C1 | 0.6 |  | 0.0 | 0.0 |  | 1.0 |  | 394470.0 | 134115.0 |  |
| S03 | model_b | C2 |  |  |  |  |  |  |  | 431630.0 | 125133.0 |  |
| S03 | model_b | C3 | 0.6 |  | -1.0 | 0.0 |  | 1.0 |  | 378219.0 | 134336.0 |  |
| S03 | model_b | C4 | 1.0 |  | 0.0 | 0.0 |  |  |  | 490063.0 | 140863.0 |  |

## Paired comparisons

| baseline_id | model_id | metric | n_pairs | estimate | ci_low | ci_high | effect_size | adjusted_p_value | significant |
|---|---|---|---|---|---|---|---|---|---|
| C1 | model_a | rule_compliance_rate | 2 | -0.2272727272727273 | -3.1150465309487947 | 2.6605010764033397 | -0.7071067811865476 | 1.0 | False |
| C1 | model_a | common_score | 0 |  |  |  |  |  | False |
| C1 | model_a | stability | 1 | -1.0 | -1.0 | -1.0 |  | 1.0 | False |
| C1 | model_a | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_a | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C1 | model_a | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C1 | model_a | rework_count | 0 |  |  |  |  |  | False |
| C1 | model_a | tokens | 2 | 60135.0 | -676469.1009655193 | 796739.1009655193 | 0.7334897241194548 | 1.0 | False |
| C1 | model_a | response_time | 2 | -2437.0 | -102739.78018736304 | 97865.78018736304 | -0.21829480944408616 | 1.0 | False |
| C1 | model_a | check_time | 0 |  |  |  |  |  | False |
| C1 | model_a | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_b | rule_compliance_rate | 2 | 0.3 | -0.9706204736174697 | 1.5706204736174698 | 2.1213203435596415 | 1.0 | False |
| C1 | model_b | common_score | 0 |  |  |  |  |  | False |
| C1 | model_b | stability | 1 | 0.0 | 0.0 | 0.0 |  | 1.0 | False |
| C1 | model_b | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_b | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C1 | model_b | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C1 | model_b | rework_count | 0 |  |  |  |  |  | False |
| C1 | model_b | tokens | 2 | 47402.5 | -564915.8593386265 | 659720.8593386265 | 0.6955443333270109 | 1.0 | False |
| C1 | model_b | response_time | 2 | -5676.0 | -163537.8876422344 | 152185.8876422344 | -0.3230471740192244 | 1.0 | False |
| C1 | model_b | check_time | 0 |  |  |  |  |  | False |
| C1 | model_b | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | pooled | rule_compliance_rate | 2 | 0.03636363636363632 | -0.7722130286656628 | 0.8449403013929353 | 0.40406101782088366 | 1.0 | False |
| C1 | pooled | common_score | 0 |  |  |  |  |  | False |
| C1 | pooled | stability | 1 | -0.5 | -0.5 | -0.5 |  | 1.0 | False |
| C1 | pooled | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | pooled | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C1 | pooled | missing_key_field_rate | 1 | 0.0 | 0.0 | 0.0 |  | 1.0 | False |
| C1 | pooled | rework_count | 0 |  |  |  |  |  | False |
| C1 | pooled | tokens | 2 | 53768.75 | -620692.480152073 | 728229.980152073 | 0.7162651169843245 | 1.0 | False |
| C1 | pooled | response_time | 2 | -4056.5 | -32836.053727435676 | 24723.05372743568 | -1.2663923434363047 | 1.0 | False |
| C1 | pooled | check_time | 0 |  |  |  |  |  | False |
| C1 | pooled | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_a | rule_compliance_rate | 2 | 0.2727272727272727 | -3.1926012916840065 | 3.7380558371385524 | 0.7071067811865476 | 1.0 | False |
| C2 | model_a | common_score | 0 |  |  |  |  |  | False |
| C2 | model_a | stability | 1 | -1.0 | -1.0 | -1.0 |  | 1.0 | False |
| C2 | model_a | forbidden_error_rate | 1 | 0.0 | 0.0 | 0.0 |  | 1.0 | False |
| C2 | model_a | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C2 | model_a | missing_key_field_rate | 1 | 0.0 | 0.0 | 0.0 |  | 1.0 | False |
| C2 | model_a | rework_count | 0 |  |  |  |  |  | False |
| C2 | model_a | tokens | 2 | 4409.0 | -32070.51379755754 | 40888.51379755754 | 1.0859051892203024 | 1.0 | False |
| C2 | model_a | response_time | 2 | 1905.0 | -61435.430609830844 | 65245.430609830844 | 0.27021833864801864 | 1.0 | False |
| C2 | model_a | check_time | 0 |  |  |  |  |  | False |
| C2 | model_a | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_b | rule_compliance_rate | 1 | 0.19999999999999996 | 0.19999999999999996 | 0.19999999999999996 |  | 1.0 | False |
| C2 | model_b | common_score | 0 |  |  |  |  |  | False |
| C2 | model_b | stability | 0 |  |  |  |  |  | False |
| C2 | model_b | forbidden_error_rate | 1 | 0.0 | 0.0 | 0.0 |  | 1.0 | False |
| C2 | model_b | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C2 | model_b | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C2 | model_b | rework_count | 0 |  |  |  |  |  | False |
| C2 | model_b | tokens | 2 | 29224.5 | -341904.6810365585 | 400353.6810365585 | 0.7074941242031003 | 1.0 | False |
| C2 | model_b | response_time | 2 | 5045.5 | -130713.94450365851 | 140804.9445036585 | 0.33391429308593995 | 1.0 | False |
| C2 | model_b | check_time | 0 |  |  |  |  |  | False |
| C2 | model_b | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | pooled | rule_compliance_rate | 2 | 0.43636363636363634 | -3.837541593076942 | 4.710268865804215 | 0.9173277161338994 | 1.0 | False |
| C2 | pooled | common_score | 0 |  |  |  |  |  | False |
| C2 | pooled | stability | 1 | -0.5 | -0.5 | -0.5 |  | 1.0 | False |
| C2 | pooled | forbidden_error_rate | 1 | 0.0 | 0.0 | 0.0 |  | 1.0 | False |
| C2 | pooled | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C2 | pooled | missing_key_field_rate | 1 | 0.0 | 0.0 | 0.0 |  | 1.0 | False |
| C2 | pooled | rework_count | 0 |  |  |  |  |  | False |
| C2 | pooled | tokens | 2 | 16816.75 | -186987.59741705804 | 220621.09741705804 | 0.7413605550285306 | 1.0 | False |
| C2 | pooled | response_time | 2 | 3475.25 | -32734.256946913833 | 39684.75694691383 | 0.8623117260526535 | 1.0 | False |
| C2 | pooled | check_time | 0 |  |  |  |  |  | False |
| C2 | pooled | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_a | rule_compliance_rate | 2 | -0.2272727272727273 | -3.1150465309487947 | 2.6605010764033397 | -0.7071067811865476 | 1.0 | False |
| C3 | model_a | common_score | 0 |  |  |  |  |  | False |
| C3 | model_a | stability | 1 | -1.0 | -1.0 | -1.0 |  | 1.0 | False |
| C3 | model_a | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_a | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C3 | model_a | missing_key_field_rate | 1 | 1.0 | 1.0 | 1.0 |  | 1.0 | False |
| C3 | model_a | rework_count | 0 |  |  |  |  |  | False |
| C3 | model_a | tokens | 2 | 63778.5 | -728663.017678639 | 856220.017678639 | 0.7231159331356773 | 1.0 | False |
| C3 | model_a | response_time | 2 | 2094.0 | -16634.9457811215 | 20822.9457811215 | 1.004532971373562 | 1.0 | False |
| C3 | model_a | check_time | 0 |  |  |  |  |  | False |
| C3 | model_a | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_b | rule_compliance_rate | 2 | 0.2 | -2.341240947234939 | 2.7412409472349393 | 0.7071067811865475 | 1.0 | False |
| C3 | model_b | common_score | 0 |  |  |  |  |  | False |
| C3 | model_b | stability | 1 | 1.0 | 1.0 | 1.0 |  | 1.0 | False |
| C3 | model_b | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_b | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C3 | model_b | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C3 | model_b | rework_count | 0 |  |  |  |  |  | False |
| C3 | model_b | tokens | 2 | 55596.5 | -659095.750897986 | 770288.750897986 | 0.6989228349746726 | 1.0 | False |
| C3 | model_b | response_time | 2 | -4693.5 | -147263.47024224815 | 137876.47024224815 | -0.2957805514459303 | 1.0 | False |
| C3 | model_b | check_time | 0 |  |  |  |  |  | False |
| C3 | model_b | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | pooled | rule_compliance_rate | 2 | -0.013636363636363669 | -0.1869027918569281 | 0.15963006458420076 | -0.7071067811865475 | 1.0 | False |
| C3 | pooled | common_score | 0 |  |  |  |  |  | False |
| C3 | pooled | stability | 1 | 0.0 | 0.0 | 0.0 |  | 1.0 | False |
| C3 | pooled | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | pooled | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C3 | pooled | missing_key_field_rate | 1 | 0.5 | 0.5 | 0.5 |  | 1.0 | False |
| C3 | pooled | rework_count | 0 |  |  |  |  |  | False |
| C3 | pooled | tokens | 2 | 59687.5 | -693879.3842883126 | 813254.3842883126 | 0.7116434148089105 | 1.0 | False |
| C3 | pooled | response_time | 2 | -1299.75 | -81949.20801168482 | 79349.70801168482 | -0.14479688665913823 | 1.0 | False |
| C3 | pooled | check_time | 0 |  |  |  |  |  | False |
| C3 | pooled | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |

## Figures

- [workflow_comparison.png](figures/workflow_comparison.png)
- [model_comparison.png](figures/model_comparison.png)
- [round_stability.png](figures/round_stability.png)
- [error_classes.png](figures/error_classes.png)
- [resource_use.png](figures/resource_use.png)

## Validity decision

`[{"baseline_id": "C1", "model_id": "model_a", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": false, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C1", "model_id": "model_b", "significant": false, "statistically_significant": false, "rule_rate_improved": true, "score_improved": null, "practical_improvement": true, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C1", "model_id": "pooled", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": false, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C2", "model_id": "model_a", "significant": false, "statistically_significant": false, "rule_rate_improved": true, "score_improved": null, "practical_improvement": true, "stability_ok": false, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C2", "model_id": "model_b", "significant": false, "statistically_significant": false, "rule_rate_improved": true, "score_improved": null, "practical_improvement": true, "stability_ok": null, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C2", "model_id": "pooled", "significant": false, "statistically_significant": false, "rule_rate_improved": true, "score_improved": null, "practical_improvement": true, "stability_ok": false, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C3", "model_id": "model_a", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": false, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C3", "model_id": "model_b", "significant": false, "statistically_significant": false, "rule_rate_improved": true, "score_improved": null, "practical_improvement": true, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C3", "model_id": "pooled", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": false, "valid": false, "reason": "primary difference is not statistically significant"}]`

## Rater reliability

Weighted Cohen kappa: `None`; before calibration: `{'phase': 'before', 'weighted_kappa': None, 'kappa': None, 'by_dimension': {'task_completion': None, 'structure_clarity': None, 'expression_naturalness': None, 'style_consistency': None, 'constraint_fidelity': None}, 'dimension_kappas': {'task_completion': None, 'structure_clarity': None, 'expression_naturalness': None, 'style_consistency': None, 'constraint_fidelity': None}, 'n_pairs': 0, 'pair_counts': {'task_completion': 0, 'structure_clarity': 0, 'expression_naturalness': 0, 'style_consistency': 0, 'constraint_fidelity': 0}, 'weighting': 'quadratic'}`; after calibration: `{'phase': 'after', 'weighted_kappa': None, 'kappa': None, 'by_dimension': {'task_completion': None, 'structure_clarity': None, 'expression_naturalness': None, 'style_consistency': None, 'constraint_fidelity': None}, 'dimension_kappas': {'task_completion': None, 'structure_clarity': None, 'expression_naturalness': None, 'style_consistency': None, 'constraint_fidelity': None}, 'n_pairs': 0, 'pair_counts': {'task_completion': 0, 'structure_clarity': 0, 'expression_naturalness': 0, 'style_consistency': 0, 'constraint_fidelity': 0}, 'weighting': 'quadratic'}`.
