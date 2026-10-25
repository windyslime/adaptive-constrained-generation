# Experiment outcome analysis

Raw sample metrics are preserved; no composite score is used.

| task_id | model_id | condition_id | hard_rule_adherence_rate | common_total_score | multi_round_stability | forbidden_error_rate | fact_overreach_rate | key_field_missing_rate | rework_count | token_count | response_time_ms | check_time_ms |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| B01 | model_a | C1 | 1.0 | 4.0 | 0.0 | 0.0 |  |  |  | 54.0 | 3.0 |  |
| B01 | model_a | C2 | 1.0 |  | 0.0 | 0.0 |  |  |  | 54.0 | 3.0 |  |
| B01 | model_a | C3 | 1.0 |  | 0.0 | 0.0 |  |  |  | 54.0 | 3.0 |  |
| B01 | model_a | C4 | 1.0 |  | 0.0 | 0.0 |  |  |  | 54.0 | 3.0 |  |
| B01 | model_b | C1 | 1.0 |  | 0.0 | 0.0 |  |  |  | 54.0 | 3.0 |  |
| B01 | model_b | C2 | 1.0 |  | 0.0 | 0.0 |  |  |  | 54.0 | 3.0 |  |
| B01 | model_b | C3 | 1.0 |  | 0.0 | 0.0 |  |  |  | 54.0 | 3.0 |  |
| B01 | model_b | C4 | 1.0 |  | 0.0 | 0.0 |  |  |  | 54.0 | 3.0 |  |
| S03 | model_a | C1 | 1.0 |  | 0.0 | 0.0 |  |  |  | 162.0 | 9.0 |  |
| S03 | model_a | C2 | 1.0 |  | 0.0 | 0.0 |  |  |  | 162.0 | 9.0 |  |
| S03 | model_a | C3 | 1.0 |  | 0.0 | 0.0 |  |  |  | 162.0 | 9.0 |  |
| S03 | model_a | C4 | 1.0 |  | 0.0 | 0.0 |  |  |  | 162.0 | 9.0 |  |
| S03 | model_b | C1 | 1.0 |  | 0.0 | 0.0 |  |  |  | 162.0 | 9.0 |  |
| S03 | model_b | C2 | 1.0 |  | 0.0 | 0.0 |  |  |  | 162.0 | 9.0 |  |
| S03 | model_b | C3 | 1.0 |  | 0.0 | 0.0 |  |  |  | 162.0 | 9.0 |  |
| S03 | model_b | C4 | 1.0 |  | 0.0 | 0.0 |  |  |  | 162.0 | 9.0 |  |

## Paired comparisons

| baseline_id | model_id | metric | n_pairs | estimate | ci_low | ci_high | effect_size | adjusted_p_value | significant |
|---|---|---|---|---|---|---|---|---|---|
| C1 | model_a | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_a | common_score | 0 |  |  |  |  |  | False |
| C1 | model_a | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_a | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_a | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C1 | model_a | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C1 | model_a | rework_count | 0 |  |  |  |  |  | False |
| C1 | model_a | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_a | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_a | check_time | 0 |  |  |  |  |  | False |
| C1 | model_a | rating_count | 2 | -0.5 | -6.853102368087347 | 5.853102368087347 | -0.7071067811865475 | 1.0 | False |
| C1 | model_b | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_b | common_score | 0 |  |  |  |  |  | False |
| C1 | model_b | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_b | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_b | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C1 | model_b | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C1 | model_b | rework_count | 0 |  |  |  |  |  | False |
| C1 | model_b | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_b | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | model_b | check_time | 0 |  |  |  |  |  | False |
| C1 | model_b | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | pooled | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | pooled | common_score | 0 |  |  |  |  |  | False |
| C1 | pooled | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | pooled | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | pooled | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C1 | pooled | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C1 | pooled | rework_count | 0 |  |  |  |  |  | False |
| C1 | pooled | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | pooled | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C1 | pooled | check_time | 0 |  |  |  |  |  | False |
| C1 | pooled | rating_count | 2 | -0.25 | -3.4265511840436735 | 2.9265511840436735 | -0.7071067811865475 | 1.0 | False |
| C2 | model_a | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_a | common_score | 0 |  |  |  |  |  | False |
| C2 | model_a | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_a | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_a | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C2 | model_a | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C2 | model_a | rework_count | 0 |  |  |  |  |  | False |
| C2 | model_a | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_a | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_a | check_time | 0 |  |  |  |  |  | False |
| C2 | model_a | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_b | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_b | common_score | 0 |  |  |  |  |  | False |
| C2 | model_b | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_b | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_b | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C2 | model_b | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C2 | model_b | rework_count | 0 |  |  |  |  |  | False |
| C2 | model_b | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_b | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | model_b | check_time | 0 |  |  |  |  |  | False |
| C2 | model_b | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | pooled | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | pooled | common_score | 0 |  |  |  |  |  | False |
| C2 | pooled | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | pooled | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | pooled | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C2 | pooled | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C2 | pooled | rework_count | 0 |  |  |  |  |  | False |
| C2 | pooled | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | pooled | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C2 | pooled | check_time | 0 |  |  |  |  |  | False |
| C2 | pooled | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_a | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_a | common_score | 0 |  |  |  |  |  | False |
| C3 | model_a | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_a | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_a | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C3 | model_a | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C3 | model_a | rework_count | 0 |  |  |  |  |  | False |
| C3 | model_a | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_a | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_a | check_time | 0 |  |  |  |  |  | False |
| C3 | model_a | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_b | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_b | common_score | 0 |  |  |  |  |  | False |
| C3 | model_b | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_b | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_b | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C3 | model_b | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C3 | model_b | rework_count | 0 |  |  |  |  |  | False |
| C3 | model_b | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_b | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | model_b | check_time | 0 |  |  |  |  |  | False |
| C3 | model_b | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | pooled | rule_compliance_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | pooled | common_score | 0 |  |  |  |  |  | False |
| C3 | pooled | stability | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | pooled | forbidden_error_rate | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | pooled | fact_overreach_rate | 0 |  |  |  |  |  | False |
| C3 | pooled | missing_key_field_rate | 0 |  |  |  |  |  | False |
| C3 | pooled | rework_count | 0 |  |  |  |  |  | False |
| C3 | pooled | tokens | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | pooled | response_time | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |
| C3 | pooled | check_time | 0 |  |  |  |  |  | False |
| C3 | pooled | rating_count | 2 | 0.0 | 0.0 | 0.0 | 0.0 | 1.0 | False |

## Figures

- [workflow_comparison.png](figures/workflow_comparison.png)
- [model_comparison.png](figures/model_comparison.png)
- [round_stability.png](figures/round_stability.png)
- [error_classes.png](figures/error_classes.png)
- [resource_use.png](figures/resource_use.png)

## Validity decision

`[{"baseline_id": "C1", "model_id": "model_a", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C1", "model_id": "model_b", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C1", "model_id": "pooled", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C2", "model_id": "model_a", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C2", "model_id": "model_b", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C2", "model_id": "pooled", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C3", "model_id": "model_a", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C3", "model_id": "model_b", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}, {"baseline_id": "C3", "model_id": "pooled", "significant": false, "statistically_significant": false, "rule_rate_improved": false, "score_improved": null, "practical_improvement": false, "stability_ok": true, "valid": false, "reason": "primary difference is not statistically significant"}]`

## Rater reliability

Weighted Cohen kappa: `None`; before calibration: `{'phase': 'before', 'weighted_kappa': None, 'kappa': None, 'by_dimension': {'task_completion': None, 'structure_clarity': None, 'expression_naturalness': None, 'style_consistency': None, 'constraint_fidelity': None}, 'dimension_kappas': {'task_completion': None, 'structure_clarity': None, 'expression_naturalness': None, 'style_consistency': None, 'constraint_fidelity': None}, 'n_pairs': 0, 'pair_counts': {'task_completion': 0, 'structure_clarity': 0, 'expression_naturalness': 0, 'style_consistency': 0, 'constraint_fidelity': 0}, 'weighting': 'quadratic'}`; after calibration: `{'phase': 'after', 'weighted_kappa': None, 'kappa': None, 'by_dimension': {'task_completion': None, 'structure_clarity': None, 'expression_naturalness': None, 'style_consistency': None, 'constraint_fidelity': None}, 'dimension_kappas': {'task_completion': None, 'structure_clarity': None, 'expression_naturalness': None, 'style_consistency': None, 'constraint_fidelity': None}, 'n_pairs': 0, 'pair_counts': {'task_completion': 0, 'structure_clarity': 0, 'expression_naturalness': 0, 'style_consistency': 0, 'constraint_fidelity': 0}, 'weighting': 'quadratic'}`.
