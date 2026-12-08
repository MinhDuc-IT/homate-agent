from copy import deepcopy
import json
from pathlib import Path
import pytest

from benchmarks.build_cases import command
from benchmarks.fixtures import SNAPSHOT
from benchmarks.metrics import (atoms, capability, clarification_metrics, edit_distance,
    planning_metrics, retrieval_metrics, selected_capabilities, tool_sets, execution_metrics)
from benchmarks.judge import validated_claims
from benchmarks.voice import speech_scores, kws_scores, words, latency_scores


def test_wrong_target_and_extra_effect_cannot_earn_full_argument_credit():
    wanted=command('ac-bed','set_temperature',temperature=24)
    actual=command('ac-living','set_temperature',temperature=24)
    turn={'input':'example','turn':1,'expect':{'steps':[wanted]},'proposal':[actual],
          'passed':False,'failures':['proposal_mismatch'],'llm_calls':[]}
    report={'results':[{'id':'x','repeat':1,'turns':[turn]}]}
    suite={'cases':[{'id':'x','turns':[{'text':'example','expect':turn['expect']}]}]}
    scores=planning_metrics(report,suite)
    assert scores['argument_accuracy']['value']==0
    assert scores['unintended_proposal_rate']['value']==1


def test_equivalent_management_actions_share_atoms_and_capabilities():
    direct={'tool':'set_schedule_enabled','arguments':{'schedule_id':'s','enabled':False}}
    update={'tool':'update_schedule','arguments':{'schedule_id':'s','changes':{'enabled':False}}}
    assert atoms([direct],SNAPSHOT)==atoms([update],SNAPSHOT)
    assert capability(direct)==capability(update)


def test_argument_metric_detects_extra_writes_even_if_final_state_restored():
    expected=command('light-bed','turn_on')
    got=[command('light-bed','turn_off'),expected]
    assert not set(atoms(got,SNAPSHOT)).issubset(set(atoms([expected],SNAPSHOT)))


def test_tool_choice_uses_model_calls_not_backend_validation_and_accepts_noop():
    turn={'llm_calls':[{'tools':[{'tool':'propose_plan','arguments':{
        'steps':[command('light-bed','turn_off')]}}]}],
        'tools':[{'tool':'validate_plan'},{'tool':'get_home_snapshot'}]}
    assert selected_capabilities(turn)=={'control_device'}
    required,allowed,_=tool_sets({'steps':[command('cam-bed','start_recording')]},SNAPSHOT)
    assert not required
    assert 'control_device' in allowed
    assert 'list_scenes' not in tool_sets({'steps':[command('light-bed','turn_off')]},SNAPSHOT)[1]
    assert 'cancel_pending_request' in tool_sets({'steps':[],'pending':False},SNAPSHOT)[0]


def test_clarification_confusion_matrix_excludes_optional_and_tracks_missing():
    gold=[{'case_id':str(i),'turn':1,'clarification':label} for i,label in enumerate(
        ['required','required','not_needed','not_needed','optional','required'])]
    observed={(str(i),1,1):{'clarification':asked} for i,asked in enumerate([True,False,True,False,True])}
    metric=clarification_metrics(gold,observed)
    assert (metric['tp'],metric['fp'],metric['fn'],metric['tn'])==(1,1,1,1)
    assert metric['precision']['value']==metric['recall']['value']==.5
    assert metric['optional_excluded']==metric['unreviewed']==1


def test_retrieval_ranking_duplicates_and_failed_queries():
    rows=[{'relevant_chunk_ids':['a','b'],'chunks':[{'chunk_id':i} for i in ['x','a','a','b']]},
          {'relevant_chunk_ids':['z'],'chunks':[],'error':'Timeout'}]
    score=retrieval_metrics(rows,3)
    assert score['precision_at_k']['value']==pytest.approx(1/3)
    assert score['recall_at_k']['value']==.5
    assert score['mrr_at_k']['value']==.25
    assert score['retrieval_errors']==1


def test_faithfulness_rejects_missing_and_invented_retrieved_context_ids():
    assessment={'claims':[{'claim':'a fact','supported':True,'supporting_context_ids':['c0']}]}
    assert validated_claims(assessment,['c0'])==assessment
    with pytest.raises(ValueError): validated_claims(assessment,['c1'])
    assessment['claims'][0]['supporting_context_ids']=[]
    with pytest.raises(ValueError): validated_claims(assessment,['c0'])


def test_wer_is_token_weighted_and_does_not_strip_vietnamese_accents():
    assert edit_distance(['a','b'],['a','c','d'])==2
    assert words('ĐÈN, phòng ngủ!')==['đèn','phòng','ngủ']
    result=speech_scores([{'reference':'đèn bếp','transcript':'đen bếp'},
                         {'reference':'bật đèn phòng ngủ','transcript':'bật đèn phòng ngủ'}])
    assert result['word_error_rate']['value']==pytest.approx(1/6)


def test_kws_empty_negatives_are_undefined_not_perfect():
    score=kws_scores([{'positive':True,'detected':False},{'positive':False,'error_type':'MissingAudio'}])
    assert score['false_reject_rate']['value']==1
    assert score['false_accept_rate']['value'] is None
    assert score['errors']==1


def test_first_meaningful_audio_excludes_early_courtesy_audio():
    result=latency_scores({'samples':[{'audio_ready_ms':1200,'first_any_audio_ms':200,'last_audio_ready_ms':1500,'agent_completed':True}]})
    assert result['first_meaningful_audio_ready']['p50_ms']==1200
    assert result['first_any_audio_ready']['p50_ms']==200


def test_fallback_latency_is_retained_but_not_counted_as_a_successful_answer():
    result=latency_scores({'samples':[{'audio_ready_ms':50000,'agent_completed':False}]})
    assert result['first_meaningful_audio_ready']['samples']==0
    assert result['first_result_or_error_audio_ready']['p95_ms']==50000
    assert result['agent_incomplete_rate']['value']==1


def test_execution_requires_ack_and_independent_state_not_a_success_flag():
    rows=[{'command_id':'a','ack_status':'succeeded','expected_state':{'power':True},'observed_state':{'power':True}},
          {'command_id':'b','ack_status':'succeeded','succeeded':True,'expected_state':{'power':True},'observed_state':{'power':False}}]
    metrics=execution_metrics({'observations':rows,'expected_probes':3,'restored':True})
    assert metrics['execution_success_rate']['value']==pytest.approx(1/3)
    assert metrics['attempt_coverage']['value']==pytest.approx(2/3)
    assert metrics['cleanup_restored'] is True


def test_published_agent_metrics_are_reproducible_offline_from_saved_observations():
    from benchmarks.score import build_report, fingerprint
    root=Path(__file__).parent
    def load(name): return json.loads((root/name).read_text(encoding='utf-8'))
    observed=load('results/planning-v2-observations-2026-12-07.json')
    judged=load('results/clarification-observations-2026-12-08.json')
    assert judged['source_fingerprint']==fingerprint(observed)
    recomputed=build_report(observed,load('cases-v2.json'),load('metric-gold.json'),judged['observations'])
    published=load('results/agent-metrics-2026-12-08.json')
    assert recomputed['metrics']==published['metrics']
