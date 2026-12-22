import json
from unittest.mock import Mock

import pytest

import server
import cloud_agent
from test_app import client, session, HEADERS, FixtureModel
from strands import Agent


def test_first_request_is_summarized_once_and_renames_are_preserved(client, monkeypatch):
    titles = []
    def summarize(config, prompt):
        titles.append(prompt)
        return 'Prepare workers compensation FROI'
    monkeypatch.setattr(server, 'summarize_request', summarize)
    monkeypatch.setattr(server, 'open_agent', lambda *args: Agent(model=FixtureModel(), callback_handler=None))
    one = session(client)
    for prompt in ['Could you help me prepare a first report of injury?', 'Continue the draft']:
        assert client.post('/api/sessions/'+one['id']+'/chat', json={'message':prompt}, headers=HEADERS).status_code == 200
    assert client.get('/api/sessions/'+one['id']).json()['title'] == 'Prepare workers compensation FROI'
    assert len(titles) == 1
    two = client.post('/api/sessions',json={'title':'My chosen title'},headers=HEADERS).json()
    client.post('/api/sessions/'+two['id']+'/chat',json={'message':'My request'},headers=HEADERS)
    assert client.get('/api/sessions/'+two['id']).json()['title'] == 'My chosen title'
    assert len(titles) == 1


def test_craft_bridge_failure_is_actionable_and_headless_needs_no_socket(monkeypatch):
    def closed(*args, **kwargs):
        raise ConnectionRefusedError()
    monkeypatch.setattr(server.socket, 'create_connection', closed)
    config = {'command':'/tmp/wordcraft-cli','args':['mcp','--connect','127.0.0.1:7981']}
    report = server.probe_mcp({'mcpServers':{'wordcraft-app':config}})[0]
    assert report['status'] == 'error'
    assert '--control 7981' in report['error'] and 'headless' in report['error']
    assert server.craft_bridge_error({'command':'gridcraft-cli','args':['mcp']}) is None


def test_craft_template_preserves_headless_and_disables_optional_bridges(client):
    servers = client.get('/api/mcp/craft').json()['mcpServers']
    assert servers['wordcraft']['args'] == ['mcp','--author','AI Agent']
    assert servers['gridcraft']['args'] == ['mcp']
    assert servers['wordcraft-app']['enabled'] is False
    assert servers['gridcraft-app']['enabled'] is False
    assert server.validate_mcp({'mcpServers':servers})


def fake_state(config):
    return {'runtime_session_id':'12345678-1234-1234-1234-123456789012','harness_arn':'arn:aws:bedrock-agentcore:us-east-1:123456789012:harness/TestCloud-1234567890',
            'runtime_arn':'runtime/test','browser_identifier':'ClaimHarnessSession_test-1234567890','browser_arn':'browser-custom/test',
            'browser_session_id':None,'browser_sessions':{},'name':'FROI Prep Agent','status':'ready','pending':[],
            'profile':config['profile'],'region':config['region'],'model_id':config['model_id']}


class EventStream:
    def __init__(self, events):
        self.events = events
        self.closed = False
    def __iter__(self):
        return iter(self.events)
    def close(self):
        self.closed = True


def handoff_events():
    return [
        {'contentBlockStart':{'contentBlockIndex':0,'start':{'toolUse':{'toolUseId':'input-1','name':'request_user_input'}}}},
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'toolUse':{'input':'{"reason":"Enter '}}}},
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'toolUse':{'input':'credentials"}'}}}},
        {'messageStop':{'stopReason':'tool_use'}},
    ]


def test_managed_handoff_resume_persistence_and_replay_protection(client, monkeypatch):
    saved = client.get('/api/settings').json()
    saved['cloud_harness_arn'] = 'arn:aws:bedrock-agentcore:us-east-1:123456789012:harness/TestCloud-1234567890'
    assert client.put('/api/settings',json=saved,headers=HEADERS).status_code == 200
    aws, runtime = Mock(), Mock()
    aws.client.return_value = runtime
    runtime.list_browser_sessions.return_value = {'items':[{'status':'READY','sessionId':'owned-browser-session'}]}
    runtime.get_browser_session.return_value = {'status':'READY'}
    first, second = EventStream(handoff_events()), EventStream([
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'text':'The FROI draft is ready.'}}},
        {'messageStop':{'stopReason':'end_turn'}},
    ])
    runtime.invoke_harness.side_effect = [{'stream':first},{'stream':second}]
    monkeypatch.setattr(server,'aws_session',lambda _:aws)
    monkeypatch.setattr(cloud_agent,'create_state',lambda a,c,n:fake_state(c))
    monkeypatch.setattr(server,'open_agent',lambda *args:pytest.fail('Cloud must not use the local agent loop'))
    one = session(client)
    endpoint = '/api/sessions/'+one['id']
    result = client.post(endpoint+'/chat',json={'message':'Prepare a FROI','mode':'cloud'},headers=HEADERS)
    events = [json.loads(line) for line in result.text.splitlines()]
    assert events[-1] == {'type':'done','status':'needs_input'}
    handoff = next(e for e in events if e['type']=='input_required')
    assert handoff['cloud']['browser_ready']
    server.initialize()
    restored = client.get(endpoint).json()
    assert restored['cloud']['name'] == 'FROI Prep Agent'
    assert restored['messages'][-1]['handoff'] == [{'id':'input-1','reason':'Enter credentials'}]
    assert first.closed
    assert client.post(endpoint+'/chat',json={'mode':'cloud','resume_id':'wrong'},headers=HEADERS).status_code == 409
    assert client.post(endpoint+'/chat',json={'mode':'cloud','message':'Another task'},headers=HEADERS).status_code == 409
    resumed = client.post(endpoint+'/chat',json={'mode':'cloud','resume_id':'input-1'},headers=HEADERS)
    assert json.loads(resumed.text.splitlines()[-1])['status'] == 'complete'
    calls = runtime.invoke_harness.call_args_list
    assert calls[0].kwargs['runtimeSessionId'] == calls[1].kwargs['runtimeSessionId']
    assert calls[1].kwargs['messages'][0]['content'][0]['toolResult']['toolUseId'] == 'input-1'
    assert calls[1].kwargs['allowedTools'] == ['*']
    assert calls[0].kwargs['tools'][0]['config']['agentCoreBrowser']['browserArn'] == 'browser-custom/test'
    assert client.post(endpoint+'/chat',json={'mode':'cloud','resume_id':'input-1'},headers=HEADERS).status_code == 409
    assert second.closed and not server.ACTIVE
    assert client.get(endpoint).json()['cloud']['status'] == 'ready'
    assert client.get(endpoint+'/live-view?runtime_session_id=wrong').status_code == 409


def test_browser_binding_refuses_ambiguity_and_never_switches_sessions():
    state = fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    runtime = Mock()
    runtime.list_browser_sessions.return_value = {'items':[{'sessionId':'one','status':'READY'},{'sessionId':'two','status':'READY'}]}
    with pytest.raises(ValueError,match='ambiguous'):
        cloud_agent.bind_browser(runtime,state)
    runtime.list_browser_sessions.return_value = {'items':[{'sessionId':'one','status':'READY'}]}
    assert cloud_agent.bind_browser(runtime,state)
    runtime.list_browser_sessions.return_value = {'items':[{'sessionId':'two','status':'READY'}]}
    assert not cloud_agent.bind_browser(runtime,state)
    assert state['browser_session_id'] == 'one'


def test_cloud_requires_configuration_without_altering_local_sessions(client):
    one = session(client)
    result = client.post('/api/sessions/'+one['id']+'/chat',json={'mode':'cloud','message':'Test'},headers=HEADERS)
    assert result.status_code == 422
    assert not client.get('/api/sessions/'+one['id']).json()['messages']
    assert not server.ACTIVE


def test_cloud_end_preserves_history_and_rejects_stale_identity(client, monkeypatch):
    one = session(client)
    state = fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    server.save_cloud(one['id'],state)
    server.save_message(one['id'],'assistant','Synthetic cloud draft',mode='cloud')
    closed = []
    def finish(aws, value):
        closed.append(value['runtime_session_id'])
        value.update(status='ended',pending=[])
    monkeypatch.setattr(cloud_agent,'end_session',finish)
    monkeypatch.setattr(server,'aws_session',lambda _:None)
    endpoint='/api/sessions/'+one['id']+'/cloud/end'
    assert client.post(endpoint,json={'runtime_session_id':'wrong'},headers=HEADERS).status_code==409
    for _ in range(2):
        assert client.post(endpoint,json={'runtime_session_id':state['runtime_session_id']},headers=HEADERS).json()['cloud']['status']=='ended'
    assert closed == [state['runtime_session_id']]
    assert client.get('/api/sessions/'+one['id']).json()['messages'][0]['content']=='Synthetic cloud draft'


def test_stop_cloud_stops_owned_resources_and_releases_run(client, monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    one=session(client)
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    server.save_cloud(one['id'],state)
    started,finished=threading.Event(),threading.Event()
    monkeypatch.setattr(server,'aws_session',lambda _:None)
    def run(aws,state,messages,cancel,emit,persist,pdf_tool=None):
        started.set()
        assert finished.wait(5)
        return 'stopped'
    def end(aws,state):
        state.update(status='ended',pending=[])
        finished.set()
    monkeypatch.setattr(cloud_agent,'invoke',run)
    monkeypatch.setattr(cloud_agent,'end_session',end)
    endpoint='/api/sessions/'+one['id']
    with ThreadPoolExecutor(max_workers=1) as pool:
        response=pool.submit(client.post,endpoint+'/chat',json={'mode':'cloud','message':'Synthetic task'},headers=HEADERS)
        assert started.wait(5)
        assert client.post(endpoint+'/stop',headers=HEADERS).status_code==200
        events=[json.loads(line) for line in response.result(timeout=5).text.splitlines()]
    assert events[-1]=={'type':'done','status':'stopped'}
    assert server.cloud_state(one['id'])['status']=='ended'
    assert not server.ACTIVE


def test_live_view_uses_owned_identity_and_does_not_store_signed_url(client,monkeypatch):
    one=session(client)
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    server.save_cloud(one['id'],state)
    monkeypatch.setattr(server,'aws_session',lambda _:None)
    monkeypatch.setattr(cloud_agent,'live_view',lambda aws,bound:{'signedUrl':'https://synthetic.invalid/?secret=never-persist','runtimeSessionId':bound['runtime_session_id']})
    response=client.get('/api/sessions/'+one['id']+'/live-view',params={'runtime_session_id':state['runtime_session_id']})
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert 'signedUrl' not in str(server.cloud_state(one['id']))
    assert 'never-persist' not in client.get('/api/sessions/'+one['id']).text
    assert 'bedrock-agentcore.us-east-1.amazonaws.com' in response.headers['content-security-policy']


def test_deployment_manifest_matches_sdk_shapes_and_scopes_identity():
    from pathlib import Path
    from botocore.session import Session
    from botocore.validate import validate_parameters
    manifest=json.loads((server.ROOT/'deployment/cloud.json').read_text())
    model=Session().get_service_model('bedrock-agentcore-control')
    request={**manifest['harness'],'executionRoleArn':'arn:aws:iam::123456789012:role/'+manifest['roleName']}
    validate_parameters(request,model.operation_model('CreateHarness').input_shape)
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    validate_parameters({'harnessArn':state['harness_arn'],'runtimeSessionId':state['runtime_session_id'],
                         'tools':cloud_agent.tools_for(state),'allowedTools':['*'],
                         'messages':[{'role':'user','content':[{'text':'Synthetic test'}]}]},
                        Session().get_service_model('bedrock-agentcore').operation_model('InvokeHarness').input_shape)
    trust=manifest['trustPolicy']['Statement'][0]['Condition']
    assert trust['StringEquals']['aws:SourceAccount']=='123456789012'
    import fnmatch
    patterns=trust['ArnLike']['aws:SourceArn']
    assert len(patterns)==2
    for resource in ['harness/ClaimHarnessCloud-example123','runtime/harness_ClaimHarnessCloud-example123']:
        assert any(fnmatch.fnmatchcase('arn:aws:bedrock-agentcore:us-east-1:123456789012:'+resource,p) for p in patterns)
    assert not any(fnmatch.fnmatchcase('arn:aws:bedrock-agentcore:us-east-1:123456789012:runtime/unrelated-example123',p) for p in patterns)
    assert all(statement['Action']!='*' for statement in manifest['permissionsPolicy']['Statement'])
    assert all('iam:' not in str(statement['Action']) for statement in manifest['permissionsPolicy']['Statement'])


def test_human_control_preserves_managed_browser_connection():
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state.update(status='needs_input',browser_session_id='owned-browser')
    aws,runtime=Mock(),Mock()
    aws.client.return_value=runtime
    runtime.get_browser_session.return_value={'status':'READY'}
    cloud_agent.control_browser(aws,state,True)
    cloud_agent.control_browser(aws,state,False)
    assert runtime.get_browser_session.call_count==2
    runtime.update_browser_stream.assert_not_called()


def test_end_managed_session_uses_harness_and_skips_terminated_browser():
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state['browser_session_id']='owned-browser'
    aws,runtime,control=Mock(),Mock(),Mock()
    aws.client.side_effect=lambda service,**kwargs: runtime if service=='bedrock-agentcore' else control
    runtime.get_browser_session.return_value={'status':'TERMINATED'}
    cloud_agent.end_session(aws,state)
    runtime.stop_runtime_session.assert_called_once_with(runtimeSessionId=state['runtime_session_id'],agentRuntimeArn=state['harness_arn'])
    runtime.stop_browser_session.assert_not_called()
    control.delete_browser.assert_called_once_with(browserId=state['browser_identifier'])
    assert state['status']=='ended'


@pytest.mark.parametrize("stop_reason", ["max_iterations_exceeded", "max_tokens", "max_output_tokens_exceeded", "timeout_exceeded"])
def test_iteration_limit_keeps_browser_available_for_human_takeover(client, monkeypatch, stop_reason):
    one=session(client)
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state['browser_session_id']='owned-browser'
    server.save_cloud(one['id'],state)
    aws,runtime=Mock(),Mock()
    aws.client.return_value=runtime
    runtime.get_browser_session.return_value={'status':'READY'}
    runtime.invoke_harness.return_value={'stream':EventStream([
        {'messageStop':{'stopReason':stop_reason}},
    ])}
    monkeypatch.setattr(server,'aws_session',lambda _:aws)
    endpoint='/api/sessions/'+one['id']
    response=client.post(endpoint+'/chat',json={'mode':'cloud','message':'Fill this synthetic form'},headers=HEADERS)
    events=[json.loads(line) for line in response.text.splitlines()]
    assert events[-1]['status']=='paused'
    assert server.cloud_state(one['id'])['status']=='paused'
    assert not server.ACTIVE
    control=client.post(endpoint+'/browser-control',json={'runtime_session_id':state['runtime_session_id'],'take':True},headers=HEADERS)
    assert control.status_code==200,control.text


def test_handoff_keeps_specific_action_phrase():
    import threading
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    aws,runtime=Mock(),Mock()
    aws.client.return_value=runtime
    runtime.list_browser_sessions.return_value={'items':[{'status':'READY','sessionId':'owned-browser'}]}
    reason='Enter SSN and date of birth in the employee section'
    runtime.invoke_harness.return_value={'stream':EventStream([
        {'contentBlockStart':{'contentBlockIndex':0,'start':{'toolUse':{'toolUseId':'input-specific','name':'request_user_input'}}}},
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'toolUse':{'input':json.dumps({'reason':reason})}}}},
        {'messageStop':{'stopReason':'tool_use'}},
    ])}
    assert cloud_agent.invoke(aws,state,[],threading.Event(),lambda _:None,lambda _:None)=='needs_input'
    assert state['pending']==[{'id':'input-specific','reason':reason}]


def test_takeover_stops_active_runtime_but_preserves_browser(client,monkeypatch):
    import threading
    from concurrent.futures import ThreadPoolExecutor
    one=session(client)
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state['browser_session_id']='owned-browser'
    server.save_cloud(one['id'],state)
    aws,runtime=Mock(),Mock()
    aws.client.return_value=runtime
    runtime.get_browser_session.return_value={'status':'READY'}
    started,finished,release=threading.Event(),threading.Event(),threading.Event()
    runtime.stop_runtime_session.side_effect=lambda **kwargs:finished.set()
    monkeypatch.setattr(server,'aws_session',lambda _:aws)
    def run(aws,state,messages,cancel,emit,persist,pdf_tool=None):
        state['status']='working'
        persist(state)
        started.set()
        assert finished.wait(5)
        release.wait(4)  # Simulate an old HTTP stream that outlives the stopped runtime.
        return 'stopped'
    monkeypatch.setattr(cloud_agent,'invoke',run)
    endpoint='/api/sessions/'+one['id']
    with ThreadPoolExecutor(max_workers=1) as pool:
        response=pool.submit(client.post,endpoint+'/chat',json={'mode':'cloud','message':'Synthetic browser task'},headers=HEADERS)
        assert started.wait(5)
        result=client.post(endpoint+'/browser-control',json={'runtime_session_id':state['runtime_session_id'],'take':True},headers=HEADERS)
        try:
            assert result.status_code==200,result.text
            assert not response.done(), 'Takeover waited for the stale response stream'
        finally:
            release.set()
        response.result(timeout=5)
    assert server.cloud_state(one['id'])['status']=='manual'
    assert not server.ACTIVE
    runtime.stop_runtime_session.assert_called_once_with(runtimeSessionId=state['runtime_session_id'],agentRuntimeArn=state['harness_arn'])
    runtime.stop_browser_session.assert_not_called()
    assert client.post(endpoint+'/chat',json={'mode':'cloud','message':'Continue'},headers=HEADERS).status_code==409


def test_error_takeover_stops_uncertain_runtime_and_rejects_stale_identity(client,monkeypatch):
    one=session(client)
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state.update(status='error',browser_session_id='owned-browser')
    server.save_cloud(one['id'],state)
    aws,runtime=Mock(),Mock()
    aws.client.return_value=runtime
    runtime.get_browser_session.return_value={'status':'READY'}
    monkeypatch.setattr(server,'aws_session',lambda _:aws)
    endpoint='/api/sessions/'+one['id']+'/browser-control'
    assert client.post(endpoint,json={'runtime_session_id':'old-runtime','take':True},headers=HEADERS).status_code==409
    runtime.stop_runtime_session.assert_not_called()
    response=client.post(endpoint,json={'runtime_session_id':state['runtime_session_id'],'take':True},headers=HEADERS)
    assert response.status_code==200
    assert response.json()['cloud']['status']=='manual'
    runtime.stop_runtime_session.assert_called_once()
    runtime.stop_browser_session.assert_not_called()


@pytest.mark.parametrize('wrapped', [False, True])
def test_viewer_follows_the_browser_session_used_by_the_agent(wrapped):
    import threading
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state.update(browser_session_id='old-browser', browser_sessions={'old-task':'old-browser'})
    aws,runtime=Mock(),Mock()
    aws.client.return_value=runtime
    runtime.list_browser_sessions.return_value={'items':[
        {'status':'READY','sessionId':'old-browser'},
        {'status':'READY','sessionId':'billing-browser'}]}
    action={'action':{'type':'init_session','session_name':'billing','description':'BillingCenter'}}
    if wrapped:
        action={'browser_input':action}
    runtime.invoke_harness.return_value={'stream':EventStream([
        {'contentBlockStart':{'contentBlockIndex':0,'start':{'toolUse':{'toolUseId':'browser-new','name':'browser'}}}},
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'toolUse':{'input':json.dumps(action)}}}},
        {'messageStop':{'stopReason':'tool_use'}},
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'toolResult':[{'json':{'sessionName':'billing'}}]}}},
        *handoff_events(),
    ])}
    assert cloud_agent.invoke(aws,state,[],threading.Event(),lambda _:None,lambda _:None)=='needs_input'
    assert state['browser_session_id']=='billing-browser', 'Live View is still showing the previous task browser'
    assert state['browser_sessions']['billing']=='billing-browser'
    assert cloud_agent.public_state(state)['browser_session_id']=='billing-browser'


@pytest.mark.parametrize('wrapped', [False, True])
def test_viewer_returns_to_an_existing_named_browser(wrapped):
    import threading
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state.update(browser_session_id='billing-browser', browser_sessions={'claims':'claims-browser','billing':'billing-browser'})
    aws,runtime=Mock(),Mock()
    aws.client.return_value=runtime
    arguments={'action':{'type':'navigate','session_name':'claims','url':'https://example.com'}}
    if wrapped:
        arguments={'browser_input':arguments}
    runtime.invoke_harness.return_value={'stream':EventStream([
        {'contentBlockStart':{'contentBlockIndex':0,'start':{'toolUse':{'toolUseId':'browser-existing','name':'browser'}}}},
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'toolUse':{'input':json.dumps(arguments)}}}},
        {'messageStop':{'stopReason':'tool_use'}},
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'toolResult':[{'text':'Navigated'}]}}},
        *handoff_events(),
    ])}
    assert cloud_agent.invoke(aws,state,[],threading.Event(),lambda _:None,lambda _:None)=='needs_input'
    assert state['browser_session_id']=='claims-browser', 'Live View must follow the named session, not whichever was created last'


def test_stale_browser_view_and_control_are_rejected_even_in_same_runtime(client, monkeypatch):
    one=session(client)
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state.update(browser_session_id='billing-browser',status='needs_input')
    server.save_cloud(one['id'],state)
    monkeypatch.setattr(server,'aws_session',lambda _:pytest.fail('Stale viewer must not reach AWS'))
    endpoint='/api/sessions/'+one['id']
    identity={'runtime_session_id':state['runtime_session_id'],'browser_session_id':'old-browser'}
    assert client.get(endpoint+'/live-view',params=identity).status_code==409
    assert client.post(endpoint+'/browser-control',json={**identity,'take':True},headers=HEADERS).status_code==409


def test_legacy_session_does_not_show_an_unverified_browser():
    state=fake_state({'profile':'','region':'us-east-1','model_id':'fixture'})
    state.pop('browser_sessions')
    state['browser_session_id']='old-browser'
    aws,runtime=Mock(),Mock()
    aws.client.return_value=runtime
    runtime.list_browser_sessions.return_value={'items':[{'status':'READY','sessionId':'old-browser'},{'status':'READY','sessionId':'billing-browser'}]}
    with pytest.raises(ValueError,match='older cloud session'):
        cloud_agent.browser_session(aws,state)
    runtime.get_browser_session.assert_not_called()
