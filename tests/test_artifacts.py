"""Cloud PDF export must deliver actual bytes, not a VM path or a completion claim."""
import io
import json
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest
from pypdf import PdfReader

import cloud_agent
import server
from test_app import client, session, HEADERS
from test_cloud import EventStream, fake_state


def template_bytes():
    return (Path(__file__).resolve().parents[1] / 'output/pdf/dwc001-browser-test/dwc001-browser-compatible.pdf').read_bytes()


def test_pdf_tool_saves_verified_bytes_and_serves_only_own_session(client, monkeypatch):
    import artifacts
    monkeypatch.setattr(artifacts, 'download_pdf', lambda _:template_bytes())
    one, other = session(client), session(client)
    fields = artifacts.fill_pdf({'source_url':artifacts.PDF_SOURCE, 'fields':{}}, server.DATA, one['id'])['fields']
    assert any(f['blocked'] and 'Social' in f['name'] for f in fields)
    name = '1 Name first middle last'
    result = artifacts.fill_pdf({'source_url':artifacts.PDF_SOURCE, 'fields':{name:'Synthetic Sample'}}, server.DATA, one['id'])
    assert result['filled_fields'] == 1 and result['pages'] == 3
    assert result['verified_fields'] == [name]
    response = client.get(result['url'])
    assert response.status_code == 200
    assert response.headers['cache-control'] == 'no-store'
    assert 'attachment' in response.headers['content-disposition']
    pdf = PdfReader(io.BytesIO(response.content))
    saved = pdf.get_fields()
    assert saved[name]['/V'] == 'Synthetic Sample'
    assert sum(f.get('/V') not in (None, '', '/Off') for f in saved.values()) == 1
    assert client.get(result['url'].replace(one['id'], other['id'])).status_code == 404
    assert client.get(result['url'].replace('.pdf','.txt')).status_code == 404
    client.delete('/api/sessions/'+one['id'],headers=HEADERS)
    assert not (server.DATA/'artifacts'/one['id']).exists()


def test_pdf_tool_blocks_unapproved_sources_sensitive_and_unknown_fields(tmp_path, monkeypatch):
    import artifacts
    download = Mock(return_value=template_bytes())
    monkeypatch.setattr(artifacts, 'download_pdf', download)
    with pytest.raises(ValueError):
        artifacts.fill_pdf({'source_url':'http://127.0.0.1/private.pdf','fields':{}}, tmp_path, 'test')
    assert not download.called
    fields = artifacts.fill_pdf({'source_url':artifacts.PDF_SOURCE,'fields':{}}, tmp_path, 'test')['fields']
    sensitive = next(f['name'] for f in fields if f['blocked'])
    for invalid in [{sensitive:'not permitted'}, {'unknown field':'value'}]:
        with pytest.raises(ValueError):
            artifacts.fill_pdf({'source_url':artifacts.PDF_SOURCE,'fields':invalid}, tmp_path, 'test')
    monkeypatch.setattr(artifacts, 'download_pdf', lambda _:b'not a PDF')
    with pytest.raises(ValueError):
        artifacts.fill_pdf({'source_url':artifacts.PDF_SOURCE,'fields':{}}, tmp_path, 'test')
    assert not (tmp_path/'artifacts').exists()


def test_managed_loop_resumes_after_publish_and_emits_real_download():
    aws, api = Mock(), Mock()
    aws.client.return_value = api
    state = fake_state({'profile':'test','region':'us-east-1','model_id':'test'})
    state['browser_session_id'] = 'owned-browser'
    call = {'id':'publish-1','name':'fill_pdf_form','input':json.dumps({'source_url':'https://www.tdi.texas.gov/forms/dwc/dwc001rpt.pdf','fields':{}})}
    first = EventStream([
        {'contentBlockStart':{'contentBlockIndex':0,'start':{'toolUse':{'toolUseId':call['id'],'name':call['name']}}}},
        {'contentBlockDelta':{'contentBlockIndex':0,'delta':{'toolUse':{'input':call['input']}}}},
        {'messageStop':{'stopReason':'tool_use'}},
    ])
    second = EventStream([{'messageStop':{'stopReason':'end_turn'}}])
    api.invoke_harness.side_effect = [{'stream':first},{'stream':second}]
    publish = Mock(return_value={'url':'/api/sessions/test/artifacts/test.pdf','pages':3,'filled_fields':2})
    events = []
    assert cloud_agent.invoke(aws,state,[],threading.Event(),events.append,lambda _:None,pdf_tool=publish) == 'complete'
    publish.assert_called_once_with(call)
    assert api.invoke_harness.call_count == 2
    resumed = api.invoke_harness.call_args.kwargs['messages'][0]['content'][0]['toolResult']
    assert resumed['toolUseId'] == 'publish-1'
    assert resumed['status'] == 'success'
    assert any('/api/sessions/test/artifacts/test.pdf' in e.get('text','') for e in events)
    assert first.closed and second.closed


def test_original_encrypted_government_template_fills_and_preserves_untouched_fields(tmp_path, monkeypatch):
    import artifacts
    original = (Path(__file__).parent/'fixtures/dwc001-original.pdf').read_bytes()
    monkeypatch.setattr(artifacts, 'download_pdf', lambda _:original)
    requested = {'1 Name first middle last':'Synthetic Sample',
                 '2 Address street or PO box city state ZIP code':'123 Example Street'}
    result = artifacts.fill_pdf({'source_url':artifacts.PDF_SOURCE,'fields':requested}, tmp_path, 'fixture-session')
    output = next((tmp_path/'artifacts/fixture-session').glob('*.pdf'))
    saved = PdfReader(output).get_fields()
    assert len(saved) == 99 and result['filled_fields'] == 2
    assert all(saved[name]['/V'] == value for name, value in requested.items())
    assert all(f.get('/V') in (None, '', '/Off') for name, f in saved.items() if name not in requested)
